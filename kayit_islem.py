"""Kayıt sırası ekran kareleri + kayıt sonrası işleme (Mac + Windows).
Kayıt bitince: sesler '<ad>-diger.wav' / '<ad>-ben.wav', kareler 'kareler/SS-DD-ss.jpg' (saat), isteğe bağlı
yazıya döküm ('<ad>.txt' + '<ad>.srt') ve 'kayit_log.json' tek bir '<ad>.zip' içine konur.
Zip, not çıkarmak için olduğu gibi kullanılabilir; transkript varsa yeniden yazıya dökmek gerekmez.
Her kaydın özeti ayrıca uygulama klasöründeki 'kayit_gunlugu.jsonl' dosyasına eklenir (Mac/Windows karşılaştırması için).
"""
import datetime, glob, json, os, platform, shutil, subprocess, sys, time, zipfile

WIN = sys.platform.startswith("win")
MAC = sys.platform == "darwin"
MLX = MAC and platform.machine() == "arm64"  # Apple Silicon: mlx_whisper; diğer her yerde faster-whisper (CPU ya da NVIDIA)
BURASI = os.path.dirname(os.path.abspath(__file__))
FFMPEG = shutil.which("ffmpeg") or ("ffmpeg" if WIN else "/opt/homebrew/bin/ffmpeg")
FFPROBE = shutil.which("ffprobe") or ("ffprobe" if WIN else "/opt/homebrew/bin/ffprobe")
GUNLUK = os.path.join(BURASI, "kayit_gunlugu.jsonl")
MODELLER = {  # arayüzdeki ad -> (Mac mlx modeli, Windows faster-whisper modeli); ilk = varsayılan (en doğru)
    "large-v3": ("mlx-community/whisper-large-v3-mlx", "large-v3"),
    "large-v3-turbo": ("mlx-community/whisper-large-v3-turbo", "large-v3-turbo"),
    "medium": ("mlx-community/whisper-medium-mlx", "medium"),
    "small": ("mlx-community/whisper-small-mlx", "small"),
}
UYDURMA = ("altyazı m.k", "izlediğiniz için teşekkür", "abone ol")


# ---------- ekranlar ve kareler ----------
def win_ekranlar():
    """[(ad, (x, y, w, h))] — her monitör ayrı; ilk öğe tüm masaüstü."""
    import ctypes
    from ctypes import wintypes
    try: ctypes.windll.user32.SetProcessDPIAware()
    except Exception: pass
    liste = []
    CB = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    def cb(h, dc, r, l):
        r = r.contents; liste.append((r.left, r.top, r.right - r.left, r.bottom - r.top)); return 1
    ctypes.windll.user32.EnumDisplayMonitors(0, 0, CB(cb), 0)
    return [("Tüm ekranlar", None)] + [(f"Ekran {i + 1} ({w}x{h})", (x, y, w, h)) for i, (x, y, w, h) in enumerate(liste)]


class KareKayit:
    """Her 'aralik' saniyede bir ham ekran karesi (JPEG). Ad: kare numarası; bitince saate çevrilir."""
    def __init__(self, ekran, klasor, aralik, win_alan=None):
        os.makedirs(klasor, exist_ok=True)
        self.klasor, self.aralik, self.bas = klasor, aralik, datetime.datetime.now()
        if MAC:  # Mac: screencapture (ekran_izle.py ile aynı); uygulamaya Ekran Kaydı izni gerekir
            import threading
            self.dur, self.p = threading.Event(), None
            no = str(int(ekran.split()[-1]) + 1) if ekran.split()[-1].isdigit() else "1"
            def dongu():
                while not self.dur.is_set():
                    t = datetime.datetime.now()
                    subprocess.run(["screencapture", "-x", "-D", no, "-t", "jpg",
                                    os.path.join(klasor, f"{t:%H-%M-%S}.jpg")], capture_output=True)
                    self.dur.wait(max(0.5, aralik - (datetime.datetime.now() - t).total_seconds()))
            self.t = threading.Thread(target=dongu, daemon=True); self.t.start()
            return
        if WIN:
            g = ["-f", "gdigrab", "-framerate", "1", "-draw_mouse", "1"]
            g += ["-i", "desktop"]
            vf = f"fps=1/{aralik}"
            if win_alan:
                # ffmpeg DPI ölçekli (mantıksal) koordinat görebilir; tüm masaüstünü alıp oransal kırp
                x, y, w, h = win_alan
                ek = [a for _, a in win_ekranlar() if a]
                X0, Y0 = min(a[0] for a in ek), min(a[1] for a in ek)
                W = max(a[0] + a[2] for a in ek) - X0; H = max(a[1] + a[3] for a in ek) - Y0
                vf = (f"crop=trunc(iw*{w / W:.6f}/2)*2:trunc(ih*{h / H:.6f}/2)*2:"
                      f"iw*{(x - X0) / W:.6f}:ih*{(y - Y0) / H:.6f},{vf}")
        else:  # Linux (X11): tüm masaüstü
            g = ["-f", "x11grab", "-framerate", "1", "-i", os.environ.get("DISPLAY", ":0")]
        self.p = subprocess.Popen([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", *g,
                                   "-vf", vf if WIN else f"fps=1/{aralik}", "-q:v", "3", os.path.join(klasor, "k%05d.jpg")],
                                  stdin=subprocess.PIPE)

    def durdur(self):
        if self.p is None:
            self.dur.set(); self.t.join(10); return
        try: self.p.stdin.write(b"q"); self.p.stdin.flush()
        except Exception: pass
        try: self.p.wait(15)
        except subprocess.TimeoutExpired: self.p.kill()
        for f in sorted(glob.glob(os.path.join(self.klasor, "k*.jpg"))):  # k00001.jpg -> 10-15-30.jpg
            n = int(os.path.basename(f)[1:6])
            t = self.bas + datetime.timedelta(seconds=(n - 1) * self.aralik)
            os.replace(f, os.path.join(self.klasor, f"{t:%H-%M-%S}.jpg"))


# ---------- yazıya döküm ----------
def sure(f):
    try:
        return float(subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f],
                                    capture_output=True, text=True).stdout.strip())
    except Exception:
        return 0.0


def wav_16k(yol):
    """16-bit wav'ı 16 kHz mono float32 diziye çevirir (PyAV 19 faster-whisper ile uyumsuz olduğu için)."""
    import wave, numpy as np
    with wave.open(yol, "rb") as w:
        sr, ch = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    if ch > 1: x = x.reshape(-1, ch).mean(axis=1)
    if sr != 16000:
        from math import gcd
        g = gcd(sr, 16000); up, down = 16000 // g, sr // g
        if up == 1:  # 48k -> 16k: alçak geçiren FIR (Kaiser pencereli sinc) + seyreltme
            n = 64 * down + 1; t = np.arange(n) - n // 2
            h = np.sinc(t / down * 0.9) * np.kaiser(n, 8.0); h /= h.sum()
            x = np.convolve(x, h, mode="same")[::down]
        else:
            x = np.interp(np.arange(0, len(x) * 16000 / sr) * sr / 16000, np.arange(len(x)), x)
    return x.astype(np.float32)


def terimler(kisa=False):
    """terimler.txt (uygulamanın yanında ya da araclar/ altında). kisa=True: Whisper ön metni için kısaltılmış hâli
    (Whisper ön metne en fazla ~220 token ayırır; aşınca 'positions >= 448' hatası verir)."""
    for y in (os.path.join(BURASI, "terimler.txt"), os.path.join(BURASI, "..", "terimler.txt")):
        if os.path.isfile(y):
            t = " ".join(l.strip() for l in open(y, encoding="utf-8") if l.strip() and not l.startswith("#")) or None
            if t and kisa and len(t) > 400:
                t = t[:400].rsplit(" ", 1)[0]
            return t
    return None


class Iptal(Exception):
    """Kullanıcı yazıya dökmeyi durdurdu; kayıt Mac'te dökülmek üzere zip'lenir."""


def model_yolu(model):
    """faster-whisper model klasörü. Taşınabilir pakette ToplantiKaydi/modeller (uygulamanın bir üstü), yoksa uygulama/modeller."""
    ust = os.path.normpath(os.path.join(BURASI, "..", "modeller"))
    kok = ust if os.path.isdir(ust) else os.path.join(BURASI, "modeller")
    return os.path.join(kok, MODELLER[model][1])  # düz klasör: model.bin, config.json, tokenizer.json…


def model_indir(model, yol):
    """Model bu bilgisayarda yoksa bir kez Hugging Face'ten indirilir (large-v3 ~3 GB). Sonraki kullanımlar çevrimdışı."""
    print(f"'{model}' modeli bulunamadı, indiriliyor: {yol}", flush=True)
    os.environ.pop("HF_HUB_OFFLINE", None)
    try:
        from faster_whisper.utils import download_model
        os.makedirs(yol, exist_ok=True)
        download_model(MODELLER[model][1], output_dir=yol)
    except Exception as e:
        raise RuntimeError(f"'{model}' modeli indirilemedi ({e!r}). İnternet yoksa modeli başka bir bilgisayardan "
                           f"bu klasöre kopyala: {yol}") from e


def cuda_dll_yollari():
    """Windows'ta pip ile kurulan NVIDIA kütüphanelerini (nvidia-cublas-cu12, nvidia-cudnn-cu12) bulunur kıl."""
    if not WIN: return
    for p in sys.path:
        for b in glob.glob(os.path.join(p, "nvidia", "*", "bin")):
            try: os.add_dll_directory(b); os.environ["PATH"] = b + os.pathsep + os.environ.get("PATH", "")
            except Exception: pass


def dok(ses, model, iptal=None, ilerleme=None):
    """Segment listesi [(bas, son, metin)] ve ayrıntı sözlüğü döndürür. ilerleme(oran): 0..1 arası canlı ilerleme."""
    t0 = time.time()
    if not MLX:
        cuda_dll_yollari()
        yol = model_yolu(model)
        if not os.path.isfile(os.path.join(yol, "model.bin")):
            model_indir(model, yol)
        os.environ["HF_HUB_OFFLINE"] = "1"  # yerel klasörden yüklenir; internete çıkmaz
        from faster_whisper import WhisperModel
        wav = wav_16k(ses)

        def calistir(cihaz, tur):
            m = WhisperModel(yol, device=cihaz, compute_type=tur, **({"cpu_threads": max(2, (os.cpu_count() or 4) - 2)} if cihaz == "cpu" else {}))  # kayıt için çekirdek bırak
            it, _ = m.transcribe(wav, language="tr", condition_on_previous_text=False, vad_filter=True,
                                 beam_size=5, word_timestamps=True, initial_prompt=terimler(kisa=True))
            out, toplam = [], max(1.0, len(wav) / 16000)
            for s in it:
                if iptal is not None and iptal.is_set(): raise Iptal()
                out.append((s.start, s.end, s.text.strip()))
                if ilerleme:
                    try: ilerleme(min(1.0, s.end / toplam))
                    except Exception: pass
            return out

        # NVIDIA kart + ToplantiKaydi_GPU.zip varsa ekran kartı, yoksa (ya da hata olursa) CPU
        seg = None
        try:
            import ctranslate2
            if ctranslate2.get_cuda_device_count() > 0:
                t1 = time.time()
                seg = calistir("cuda", "float16")
                motor = "faster-whisper (NVIDIA GPU float16)"
        except Iptal:
            raise
        except Exception as e:
            print(f"GPU kullanılamadı, CPU'ya geçiliyor: {e}", flush=True)
            seg = None
        if seg is None:
            t1 = time.time()
            seg = calistir("cpu", "int8")
            motor = "faster-whisper (CPU int8)"
    else:
        import mlx_whisper, importlib, types
        mt = importlib.import_module("mlx_whisper.transcribe")
        eski_tqdm = mt.tqdm
        if ilerleme:  # mlx_whisper'ın kendi ilerleme çubuğunu dinle (ekrana basmadan)
            class T(eski_tqdm.tqdm):
                def __init__(self, *a, **k):
                    k["disable"], k["file"] = False, open(os.devnull, "w")
                    super().__init__(*a, **k)
                def update(self, n=1):
                    r = super().update(n)
                    try: ilerleme(min(1.0, self.n / max(1, self.total or 1)))
                    except Exception: pass
                    return r
            mt.tqdm = types.SimpleNamespace(tqdm=T)
        t1 = time.time()
        try:
          r = mlx_whisper.transcribe(ses, path_or_hf_repo=MODELLER[model][0], language="tr",
                                   condition_on_previous_text=False, word_timestamps=True,
                                   hallucination_silence_threshold=2, verbose=None,
                                   initial_prompt=terimler(kisa=True))
        finally:
            mt.tqdm = eski_tqdm
        seg = [(s["start"], s["end"], s["text"].strip()) for s in r["segments"]]
        motor = "mlx_whisper (Apple GPU)"
    seg = [s for s in seg if s[2] and not any(u in s[2].replace("İ", "i").replace("I", "ı").lower() for u in UYDURMA)]
    try:
        sys.path.insert(0, BURASI); sys.path.insert(0, os.path.join(BURASI, ".."))
        from duzelt import duzelt
        seg = [(a, b, duzelt(t)) for a, b, t in seg]
    except ImportError:
        pass
    return seg, {"motor": motor, "model": model, "model_yukleme_sn": round(t1 - t0, 1), "dokum_sn": round(time.time() - t1, 1)}


def srt_zaman(s):
    return f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{int(s % 60):02d},{int(s * 1000 % 1000):03d}"


# ---------- kayıt sonrası ----------
def cihaz_bilgisi():
    b = {"platform": platform.platform(), "bilgisayar": platform.node(), "islemci": platform.processor() or platform.machine(),
         "cekirdek": os.cpu_count()}
    try:
        if MAC:
            b["islemci"] = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip()
            b["bellek_gb"] = round(int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout) / 2**30)
        else:
            import ctypes
            class M(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("y", ctypes.c_ulong), ("t", ctypes.c_ulonglong)] + [(f"x{i}", ctypes.c_ulonglong) for i in range(6)]
            m = M(); m.l = ctypes.sizeof(M); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            b["bellek_gb"] = round(m.t / 2**30)
    except Exception:
        pass
    return b


def bitir(gecici, bas, bit, ayar, durum):
    """ayar: dokum ('mac'|'burada'), model, cikti (zip klasörü), aralik, mik, hop, ekr. durum(metin) ilerleme bildirir."""
    ad = f"{bas:%Y-%m-%d %H-%M-%S}"
    klasor = os.path.join(gecici, ad); os.makedirs(klasor, exist_ok=True)
    log = {"ad": ad, "baslangic": bas.isoformat(timespec="seconds"), "bitis": bit.isoformat(timespec="seconds"),
           "kayit_sn": round((bit - bas).total_seconds()), "konu": ayar.get("konu") or None, "cihaz": cihaz_bilgisi(),
           "secimler": {k: ayar.get(k) for k in ("mik", "hop", "ekr", "aralik", "dokum", "model")}, "dosyalar": {}}
    sesler = []
    for o in ("diger", "ben"):
        f = os.path.join(gecici, o + ".wav")
        if os.path.exists(f) and os.path.getsize(f) > 1000:
            h = os.path.join(klasor, f"{ad}-{o}.wav"); shutil.move(f, h); sesler.append(h)
            ss = sure(h)
            log["dosyalar"][o] = {"sure_sn": round(ss, 1), "mb": round(os.path.getsize(h) / 2**20, 1),
                                  "baslama_gecikmesi_sn": round(max(0.0, (bit - bas).total_seconds() - ss), 1)}
    if os.path.isdir(os.path.join(gecici, "kareler")):
        shutil.move(os.path.join(gecici, "kareler"), os.path.join(klasor, "kareler"))
        log["dosyalar"]["kare_sayisi"] = len(os.listdir(os.path.join(klasor, "kareler")))
    if ayar.get("ekr") not in (None, "(kaydetme)") and not log["dosyalar"].get("kare_sayisi"):
        log["uyari"] = ("Ekran karesi alınamadı (Mac: Sistem Ayarları > Gizlilik > Ekran Kaydı izni)" if MAC else "Ekran karesi alınamadı (ekran seçimini 'Tüm ekranlar' yapıp deneyin; konsoldaki ffmpeg hatasına bakın)")
    if not sesler:
        return None, "Ses kaydedilemedi (cihaz izni/seçimi?)."

    iptal = ayar.get("_iptal")
    if ayar.get("dokum") == "burada" and not (iptal and iptal.is_set()):
        log["dokum"] = {"yer": "burada"}
        tum = []
        for n, h in enumerate(sesler):
            etiket = "Diğerleri" if h.endswith("-diger.wav") else "Ben"
            msj = f"Yazıya dökülüyor: {etiket} ({ayar['model']})"
            durum(msj, 100 * n // len(sesler))
            try:
                seg, bilgi = dok(h, ayar["model"], iptal,
                                 lambda o, n=n, msj=msj: durum(msj, int(100 * (n + o) / len(sesler))))
            except Iptal:
                log["dokum"] = {"yer": "mac (burada başlandı, kullanıcı durdurdu)"}; tum = None; break
            except Exception as e:
                log["dokum"][etiket] = {"hata": repr(e)}; durum(f"Yazıya döküm hatası: {e}"); continue
            ss = log["dosyalar"]["diger" if etiket == "Diğerleri" else "ben"]["sure_sn"]
            bilgi["hiz_kati"] = round(ss / bilgi["dokum_sn"], 2) if bilgi["dokum_sn"] else None  # 1'den büyük = gerçek zamandan hızlı
            bilgi["segment"] = len(seg); log["dokum"][etiket] = bilgi
            kayma = log["dosyalar"]["diger" if etiket == "Diğerleri" else "ben"]["baslama_gecikmesi_sn"]
            tum += [(a + kayma, b + kayma, etiket, t) for a, b, t in seg]
    if ayar.get("dokum") == "burada" and log.get("dokum", {}).get("yer") == "burada":
        tum.sort()
        with open(os.path.join(klasor, ad + ".txt"), "w", encoding="utf-8") as f:
            for a, b, e, t in tum:
                f.write(f"[{(bas + datetime.timedelta(seconds=a)):%H:%M:%S}] {e}: {t}\n")
        with open(os.path.join(klasor, ad + ".srt"), "w", encoding="utf-8") as f:
            for i, (a, b, e, t) in enumerate(tum, 1):
                f.write(f"{i}\n{srt_zaman(a)} --> {srt_zaman(b)}\n{e}: {t}\n\n")
    elif "dokum" not in log:
        log["dokum"] = {"yer": "mac (sonra)" if ayar.get("dokum") != "burada" else "mac (sırada iptal edildi)"}

    durum("Zip hazırlanıyor…")
    t0 = time.time()
    log["toplam_isleme_sn"] = round((datetime.datetime.now() - bit).total_seconds(), 1)
    with open(os.path.join(klasor, "kayit_log.json"), "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=2)
    os.makedirs(ayar["cikti"], exist_ok=True)
    gecici_zip = os.path.join(gecici, ad + ".zip")
    with zipfile.ZipFile(gecici_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for kok, _, dosyalar in os.walk(klasor):
            for d in dosyalar:
                tam = os.path.join(kok, d)
                z.write(tam, os.path.relpath(tam, gecici),
                        compress_type=zipfile.ZIP_STORED if d.endswith(".jpg") else zipfile.ZIP_DEFLATED)
    hedef = os.path.join(ayar["cikti"], ad + ".zip")
    shutil.move(gecici_zip, hedef)
    log["zip_mb"] = round(os.path.getsize(hedef) / 2**20, 1); log["zip_sn"] = round(time.time() - t0, 1)
    with open(GUNLUK, "a", encoding="utf-8") as f:
        f.write(json.dumps(log, ensure_ascii=False) + "\n")
    shutil.rmtree(gecici, ignore_errors=True)

    msj = f"Bitti: {hedef} ({log['zip_mb']} MB, {log['dosyalar'].get('kare_sayisi', 0)} ekran karesi)"
    if log.get("uyari"): msj += "\nUYARI: " + log["uyari"]
    for e in ("Diğerleri", "Ben"):
        b = log["dokum"].get(e)
        if b and "dokum_sn" in b:
            msj += f"\n{e}: {b['dokum_sn']} sn'de yazıya döküldü (gerçek zamandan {b['hiz_kati']} kat hızlı)"
    return hedef, msj
