"""Toplantı kayıt arayüzü (Mac + Windows).
Mikrofon ve hoparlör/sistem sesi seçilir, Başlat/Durdur ile kaydedilir. Bitince iki ses tek parçaya
karıştırılıp 'YYYY-MM-DD HH-MM-SS.mkv' adıyla kuyruk klasörüne konur (klasörü izleyen bir betik işleyebilir).
  Mac:     ffmpeg + avfoundation. Sistem sesi için BlackHole 2ch (Multi-Output Device) gerekir.
  Windows: Python 'soundcard' paketi (WASAPI; hoparlör loopback) + ffmpeg.
Ayarlar ayarlar.json'da saklanır (kuyruk klasörü, son seçilen cihazlar).
"""
import datetime, json, os, re, shutil, subprocess, sys, tempfile, threading
try:  # taşınabilir Windows Python'da Tkinter yok; tarayıcı arayüzü onsuz çalışır
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
except ImportError:
    import types
    tk = types.SimpleNamespace(Tk=object)

WIN = sys.platform.startswith("win")
MAC = sys.platform == "darwin"  # Mac: ffmpeg/avfoundation; Windows ve Linux: soundcard (WASAPI / PulseAudio)
BURASI = os.path.dirname(os.path.abspath(__file__))
AYAR = os.path.join(BURASI, "ayarlar.json")
FFMPEG = shutil.which("ffmpeg") or ("/opt/homebrew/bin/ffmpeg" if not WIN else "ffmpeg")
VARS_KUYRUK = os.path.expanduser("~/Movies/toplanti_kuyruk") if not WIN else os.path.expanduser("~/Videos/toplanti_kuyruk")
# Kayıt bitince çalışacak isteğe bağlı komut: sonra_komut.txt (repoya girmez) ya da TOPLANTI_SONRASI_KOMUT.
# {dosya} kayıt dosyasının yoluyla değiştirilir. Örnek: python not_cikar.py {dosya}
SONRA_KOMUT = os.path.join(BURASI, "sonra_komut.txt")
YOK = "(kaydetme)"


def ayar_oku():
    try:
        with open(AYAR, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def ayar_yaz(d):
    with open(AYAR, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)


# ---------- cihaz listeleri ----------
def mac_cihazlar():
    out = subprocess.run([FFMPEG, "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
                         capture_output=True, text=True).stderr
    ses, ekran, bolum = [], [], None
    for l in out.splitlines():
        if "video devices" in l: bolum = "v"
        elif "audio devices" in l: bolum = "a"
        m = re.search(r"\] \[(\d+)\] (.+)$", l)
        if m and bolum == "a": ses.append(m.group(2))
        if m and bolum == "v" and "Capture screen" in m.group(2): ekran.append(m.group(2))
    mik_mi = lambda n: any(x in n for x in ("Microphone", "Mikrofon", "Headset", "Arctis", "AirPods"))
    sanal = [n for n in ses if not mik_mi(n)]          # BlackHole, Zoom/Teams sanal cihazları
    gercek = [n for n in ses if mik_mi(n)] or ses
    return gercek, sanal, ekran   # mikrofonlar, sistem sesi kaynakları, ekranlar


def win_cihazlar():
    import soundcard as sc
    mik = [m.name for m in sc.all_microphones(include_loopback=False)]
    hop = [s.name for s in sc.all_speakers()]
    return mik, hop, ["desktop"]


GUNLUK = print  # web arayüzü kendi günlük fonksiyonunu atar

# ---------- kaydediciler ----------
class MacKayit:
    def __init__(self, cihaz, dosya):
        self.dosya = dosya
        self.p = subprocess.Popen([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-f", "avfoundation",
                                   "-i", ":" + cihaz, "-ac", "1", "-ar", "16000", "-flush_packets", "1", "-y", dosya], stdin=subprocess.DEVNULL)

    def durdur(self):
        self.p.send_signal(2)  # SIGINT: ffmpeg dosyayı düzgün kapatır
        try: self.p.wait(10)
        except subprocess.TimeoutExpired: self.p.kill()


class WinKayit:
    """soundcard ile WASAPI kaydı; loopback=True ise hoparlörden çalanı alır.
    Cihaz koparsa/yeniden takılırsa kayıt ölmez: aynı (ya da benzer adlı, yoksa varsayılan) cihaza yeniden bağlanır,
    aradaki süre sessizlikle doldurulur (zaman çizelgesi kareler/transkriptle uyumlu kalır)."""
    HZ = 48000

    def __init__(self, cihaz, dosya, loopback):
        self.dur = threading.Event()
        self.dosya, self.seviye, self.uyari = dosya, 0.0, ""
        self.t = threading.Thread(target=self._kos, args=(cihaz, dosya, loopback), daemon=True)
        self.t.start()

    @staticmethod
    def _cekirdek(ad):  # "Headphones (2- Arctis GameBuds X)" -> "arctis gamebuds x"
        import re
        m = re.search(r"\(([^)]*)\)", ad)
        return re.sub(r"^\d+-\s*", "", (m.group(1) if m else ad)).strip().lower()

    def _bul(self, cihaz, loopback):
        import soundcard as sc
        hepsi = sc.all_microphones(include_loopback=loopback)
        if loopback: hepsi = [m for m in hepsi if getattr(m, "isloopback", False)]
        ds = getattr(self, "desteksiz", set())
        hepsi = [m for m in hepsi if m.name not in ds]
        for m in hepsi:
            if m.name == cihaz: return m, False
        c = self._cekirdek(cihaz)
        for m in hepsi:
            if c and (c in m.name.lower() or self._cekirdek(m.name) == c): return m, False
        if loopback:
            v = sc.default_speaker()
            return sc.get_microphone(v.name, include_loopback=True), True
        v = sc.default_microphone()
        if v.name in ds:  # varsayılan da desteklenmiyorsa çalışan başka bir mikrofon
            v = next((m for m in hepsi if not getattr(m, "isloopback", False)), v)
        return v, True

    def _kos(self, cihaz, dosya, loopback):
        import ctypes, time
        if WIN: ctypes.windll.ole32.CoInitializeEx(None, 0)  # thread'de COM başlat (0x800401f0 hatası)
        import soundcard as sc, numpy as np, wave
        w = wave.open(dosya, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(self.HZ)
        yazilan, bas = 0, time.monotonic()
        try:
            while not self.dur.is_set():
                mik = None
                try:
                    mik, varsayilan = self._bul(cihaz, loopback)
                    with mik.recorder(samplerate=self.HZ, channels=1) as r:
                        if self.uyari: GUNLUK(f"Ses cihazı bağlandı: {mik.name}")
                        self.uyari = f"Varsayılan cihaz kullanılıyor: {mik.name}" if varsayilan else ""
                        while not self.dur.is_set():
                            a = r.record(numframes=self.HZ // 10)
                            if not a.size: continue
                            a = a[:, 0]
                            self.seviye = float(np.abs(a).max())
                            w.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes()); yazilan += len(a)
                except AssertionError as e:
                    # soundcard yalnızca float (WAVE_FORMAT_EXTENSIBLE) karışım formatını destekliyor; Bluetooth
                    # kulaklık mikrofonu (HFP) gibi cihazlarda bu assert her denemede tekrarlar -> cihazı bırak.
                    self.seviye = 0.0
                    if not hasattr(self, "desteksiz"): self.desteksiz = set()
                    if mik is not None: self.desteksiz.add(mik.name)
                    self.uyari = f"{mik.name if mik else cihaz} bu formatta kaydedilemiyor; başka mikrofona geçiliyor"
                    GUNLUK(f"Ses cihazı desteklenmiyor ({mik.name if mik else cihaz}): ses formatı uyumsuz — başka cihaza geçiliyor")
                    self.dur.wait(0.5)
                except Exception as e:
                    self.seviye = 0.0
                    self.uyari = f"Ses cihazı koptu, yeniden bağlanılıyor… ({type(e).__name__})"
                    GUNLUK(f"Ses kaydı hatası ({cihaz}): {e!r} — yeniden bağlanılıyor")
                    self.dur.wait(2)
                # kopukluk süresini sessizlikle doldur
                eksik = int((time.monotonic() - bas) * self.HZ) - yazilan
                if eksik > self.HZ // 2:
                    w.writeframes(b"\0\0" * eksik); yazilan += eksik
        finally:
            w.close()

    def durdur(self):
        self.dur.set(); self.t.join(10)


class EkranKayit:
    def __init__(self, ekran, dosya):
        g = (["-f", "gdigrab", "-framerate", "2", "-i", "desktop"] if WIN else
             ["-f", "avfoundation", "-capture_cursor", "1", "-framerate", "2", "-i", ekran + ":none"])
        self.p = subprocess.Popen([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", *g, "-c:v", "libx264",
                                   "-preset", "ultrafast", "-crf", "30", "-pix_fmt", "yuv420p", "-y", dosya],
                                  stdin=subprocess.PIPE)

    def durdur(self):
        try:
            self.p.stdin.write(b"q"); self.p.stdin.flush()  # Windows'ta da çalışan düzgün kapatma
        except Exception:
            pass
        try: self.p.wait(15)
        except subprocess.TimeoutExpired: self.p.kill()


# ---------- arayüz ----------
class Uygulama(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Toplantı Kaydı")
        self.resizable(False, False)
        self.a = ayar_oku()
        self.kayitlar, self.gecici, self.basla_zaman = [], None, None
        try:
            mik, hop, ekr = win_cihazlar() if WIN else mac_cihazlar()
        except Exception as e:
            messagebox.showerror("Cihazlar okunamadı", str(e)); mik, hop, ekr = [], [], []
        f = ttk.Frame(self, padding=12); f.grid()
        r = 0
        def satir(etiket, w):
            nonlocal r
            ttk.Label(f, text=etiket).grid(row=r, column=0, sticky="w", pady=3)
            w.grid(row=r, column=1, columnspan=2, sticky="we", pady=3); r += 1

        self.mik = ttk.Combobox(f, values=[YOK] + mik, state="readonly", width=42)
        self.mik.set(self.a.get("mik") if self.a.get("mik") in mik else (next((m for m in mik if "Microphone" in m or "Mikrofon" in m), mik[0] if mik else YOK)))
        satir("Mikrofon (ben):", self.mik)
        self.hop = ttk.Combobox(f, values=[YOK] + hop, state="readonly", width=42)
        vars_hop = next((h for h in hop if "BlackHole" in h), hop[0] if hop else YOK)
        self.hop.set(self.a.get("hop") if self.a.get("hop") in hop else vars_hop)
        satir("Hoparlör / sistem sesi:" if WIN else "Sistem sesi (BlackHole):", self.hop)
        self.ekr = ttk.Combobox(f, values=[YOK] + ekr, state="readonly", width=42)
        self.ekr.set(self.a.get("ekr") if self.a.get("ekr") in ekr + [YOK] else YOK)
        satir("Ekran kaydı:", self.ekr)

        self.kuyruk = tk.StringVar(value=self.a.get("kuyruk", VARS_KUYRUK))
        ttk.Label(f, text="Kuyruk klasörü:").grid(row=r, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.kuyruk, width=34).grid(row=r, column=1, sticky="we")
        ttk.Button(f, text="Seç…", command=self.klasor_sec).grid(row=r, column=2); r += 1

        ttk.Label(f, text="Kayıt bitince:").grid(row=r, column=0, sticky="nw", pady=(8, 0))
        self.sonra = tk.StringVar(value=self.a.get("sonra", "kuyruk"))
        k = ttk.Frame(f); k.grid(row=r, column=1, columnspan=2, sticky="w", pady=(8, 0)); r += 1
        ttk.Radiobutton(k, text="Kuyruğa bırak", variable=self.sonra, value="kuyruk").pack(anchor="w")
        ttk.Radiobutton(k, text="Kuyruğa koyma, kayıt sonrası komutu çalıştır", variable=self.sonra, value="komut").pack(anchor="w")
        ttk.Radiobutton(k, text="Sadece kaydet", variable=self.sonra, value="yok").pack(anchor="w")

        b = ttk.Frame(f); b.grid(row=r, column=0, columnspan=3, pady=10); r += 1
        self.bas = ttk.Button(b, text="● Başlat", command=self.baslat); self.bas.pack(side="left", padx=5)
        self.dur = ttk.Button(b, text="■ Durdur", command=self.durdur, state="disabled"); self.dur.pack(side="left", padx=5)
        self.durum = tk.StringVar(value="Hazır.")
        ttk.Label(f, textvariable=self.durum, wraplength=420).grid(row=r, column=0, columnspan=3, sticky="w")
        self.protocol("WM_DELETE_WINDOW", self.kapat)

    def klasor_sec(self):
        d = filedialog.askdirectory(initialdir=self.kuyruk.get())
        if d: self.kuyruk.set(d)

    def kaydet_ayar(self):
        self.a.update(mik=self.mik.get(), hop=self.hop.get(), ekr=self.ekr.get(), kuyruk=self.kuyruk.get(), sonra=self.sonra.get())
        ayar_yaz(self.a)

    def baslat(self):
        if self.mik.get() == YOK and self.hop.get() == YOK:
            messagebox.showwarning("Cihaz yok", "En az bir ses kaynağı seç."); return
        self.kaydet_ayar()
        self.gecici = tempfile.mkdtemp(prefix="toplanti_")
        self.basla_zaman = datetime.datetime.now()
        try:
            for ad, cihaz, lb in (("diger", self.hop.get(), True), ("ben", self.mik.get(), False)):
                if cihaz == YOK: continue
                d = os.path.join(self.gecici, ad + ".wav")
                self.kayitlar.append(WinKayit(cihaz, d, lb) if WIN else MacKayit(cihaz, d))
            if self.ekr.get() != YOK:
                self.kayitlar.append(EkranKayit(self.ekr.get(), os.path.join(self.gecici, "ekran.mp4")))
        except Exception as e:
            messagebox.showerror("Kayıt başlamadı", str(e)); self.durdur_ic(); return
        self.bas["state"], self.dur["state"] = "disabled", "normal"
        self.sayac()

    def sayac(self):
        if not self.basla_zaman: return
        s = int((datetime.datetime.now() - self.basla_zaman).total_seconds())
        self.durum.set(f"Kaydediliyor… {s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}")
        self.after(1000, self.sayac)

    def durdur_ic(self):
        for k in self.kayitlar: k.durdur()
        self.kayitlar = []

    def durdur(self):
        self.dur["state"] = "disabled"; self.durum.set("Durduruluyor, dosya hazırlanıyor…")
        self.update()
        self.durdur_ic()
        bz, self.basla_zaman = self.basla_zaman, None
        threading.Thread(target=self.birlestir, args=(bz,), daemon=True).start()

    def birlestir(self, bz):
        g = self.gecici
        sesler = [s for s in [os.path.join(g, "diger.wav"), os.path.join(g, "ben.wav")] if os.path.exists(s) and os.path.getsize(s) > 1000]
        ekran = os.path.join(g, "ekran.mp4")
        # komut seçeneğinde kuyruğa konmaz (iki kez işlenmesin)
        hedef_dir = self.kuyruk.get() if self.sonra.get() == "kuyruk" else os.path.join(os.path.expanduser("~/Movies" if not WIN else "~/Videos"), "toplanti_kayit")
        os.makedirs(hedef_dir, exist_ok=True)
        ad = f"{bz:%Y-%m-%d %H-%M-%S}.mkv"
        # Önce geçici klasörde üret, sonra taşı (kuyruk yarım dosyayı görmesin)
        cikis = os.path.join(g, ad)
        cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y"]
        for s in sesler: cmd += ["-i", s]
        if os.path.exists(ekran): cmd += ["-i", ekran]
        if not sesler:
            self.after(0, lambda: self.bitti(None, "Ses kaydedilemedi (cihaz izni/seçimi?).")); return
        if len(sesler) == 2:
            cmd += ["-filter_complex", "[0:a][1:a]amix=inputs=2:duration=longest:normalize=0[a]", "-map", "[a]"]
        else:
            cmd += ["-map", "0:a"]
        if os.path.exists(ekran): cmd += ["-map", f"{len(sesler)}:v", "-c:v", "copy"]
        cmd += ["-c:a", "aac", "-b:a", "96k", "-ar", "16000", "-ac", "1", cikis]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            self.after(0, lambda: self.bitti(None, "Birleştirme hatası: " + r.stderr[-300:])); return
        # Ayrı ses dosyaları da yanında dursun (ben/diğer ayrımı gerekirse)
        arsiv = os.path.join(os.path.expanduser("~/Movies" if not WIN else "~/Videos"), "toplanti_ham", ad[:-4])
        os.makedirs(arsiv, exist_ok=True)
        for s in sesler: shutil.move(s, os.path.join(arsiv, os.path.basename(s)))
        son = os.path.join(hedef_dir, ad)
        shutil.move(cikis, son)
        shutil.rmtree(g, ignore_errors=True)
        mesaj = f"Bitti: {son}\nAyrı sesler: {arsiv}"
        if self.sonra.get() == "komut":
            mesaj += "\n" + self.komut_calistir(son)
        self.after(0, lambda: self.bitti(son, mesaj))

    def komut_calistir(self, dosya):
        komut = os.environ.get("TOPLANTI_SONRASI_KOMUT", "")
        if not komut and os.path.exists(SONRA_KOMUT):
            with open(SONRA_KOMUT, encoding="utf-8") as f: komut = f.read().strip()
        if not komut: return "Kayıt sonrası komut tanımlı değil (sonra_komut.txt); kayıt yerinde bekliyor."
        import shlex
        tam = komut.replace("{dosya}", shlex.quote(dosya) if not WIN else f'"{dosya}"')
        log = os.path.join(os.path.dirname(dosya), os.path.basename(dosya)[:-4] + "_komut.log")
        subprocess.Popen(tam, shell=True, cwd=BURASI, stdout=open(log, "w"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        return f"Kayıt sonrası komut arka planda çalışıyor (günlük: {log})."

    def bitti(self, dosya, mesaj):
        self.durum.set(mesaj); self.bas["state"] = "normal"

    def kapat(self):
        if self.kayitlar and not messagebox.askyesno("Kayıt sürüyor", "Kayıt durdurulup kapatılsın mı?"): return
        if self.kayitlar: self.durdur_ic()
        self.destroy()


if __name__ == "__main__":
    Uygulama().mainloop()


def seviye(kayitci):
    """0-1 arası anlık tepe seviyesi. Windows kaydedicisi kendisi tutar; Mac'te büyüyen wav'ın sonu okunur."""
    if hasattr(kayitci, "seviye"): return kayitci.seviye
    try:
        with open(kayitci.dosya, "rb") as f:
            f.seek(0, 2); n = f.tell()
            if n < 4000: return 0.0
            f.seek(n - 3200 - (n % 2)); b = f.read(3200)  # son 0,1 sn (16 kHz, 16 bit)
        import array
        a = array.array("h", b)
        return max(abs(x) for x in a) / 32768 if a else 0.0
    except Exception:
        return 0.0
