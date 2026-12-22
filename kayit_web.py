"""Toplantı kaydı - tarayıcı arayüzü (Mac + Windows). Çalıştırınca http://127.0.0.1:8765 açılır.
Kayıt mantığı kayit_arayuz.py ile ortaktır (Tk penceresi yeni macOS'ta tıklama kaçırdığı için bu tercih edilir).
"""
import shutil, shlex, subprocess, datetime, glob, json, os, sys, tempfile, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
BURASI_ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI_)
import kayit_arayuz as k
import kayit_islem as ki
import not_cikar as nc
VARS_SERVIS = "claude_cli" if shutil.which("claude") else "yerel"  # varsayılan not servisi: Claude Code (kuruluysa)

PORT = 8765
VARS_CIKTI = os.path.expanduser("~/Movies/toplanti_zip" if k.MAC else "~/Videos/ToplantiKayitlari")
D = {"kayitlar": [], "gecici": None, "bas": None, "mesaj": "Hazır.", "mesgul": False, "durduruluyor": False, "bekleyen": 0}
import queue
ISLER_LISTE = []  # arayüzdeki "İşler" tablosu: {ad, durum, mesaj, saat}


def gunluk(metin):
    """Hem konsola hem zip klasöründeki kayit_gunlugu.txt dosyasına yazar."""
    satir = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  {metin}"
    print(satir, flush=True)
    try:
        kl = (D.get("ayar") or {}).get("cikti") or k.ayar_oku().get("cikti") or VARS_CIKTI
        os.makedirs(kl, exist_ok=True)
        with open(os.path.join(kl, "kayit_gunlugu.txt"), "a", encoding="utf-8") as f: f.write(satir + "\n")
    except Exception:
        pass


k.GUNLUK = gunluk
IPTALLER = {}  # kayıt adı -> threading.Event; "Sonra Mac'te" düğmesi bunu kurar
ISLER = queue.Queue()  # durdurulan kayıtlar sırayla yazıya dökülür; bu sırada yeni kayıt başlatılabilir


def _isci():
    while True:
        gecici, bas, bit, ayar, kayit = ISLER.get()
        ad = f"{bas:%H:%M}"
        kayit.update(durum="dökülüyor"); gunluk(f"[{kayit['ad']}] yazıya dökme başladı")
        def durum_(m, yuzde=None):
            kayit["mesaj"] = m
            if yuzde is not None: kayit["yuzde"] = yuzde
            D["mesaj"] = f"[{ad} kaydı] {m}" + (f" (sırada {D['bekleyen'] - 1} kayıt daha)" if D["bekleyen"] > 1 else "")
        try:
            hedef, m = ki.bitir(gecici, bas, bit, ayar, durum_)
            IPTALLER.pop(kayit["ad"], None)
            kayit.update(durum="bitti" if not str(m).startswith(("Hata", "Ses kaydedilemedi")) else "hata", mesaj=m, yuzde=None)
            if hedef and ayar.get("otomatik_not"):
                h = not_baslat(dict(not_ayari(), zip=hedef))
                if h: gunluk(f"[{kayit['ad']}] otomatik not başlatılamadı: {h}")
        except Exception as e:
            import traceback
            m = f"Hata: {e!r} (geçici dosyalar: {gecici})"
            kayit.update(durum="hata", mesaj=m); gunluk(traceback.format_exc())
        kayit["saat"] = f"{datetime.datetime.now():%H:%M}"
        gunluk(f"[{kayit['ad']}] {kayit['durum'].upper()}: {m}")
        D["bekleyen"] -= 1
        D["mesaj"] = f"[{ad} kaydı] {m}"


threading.Thread(target=_isci, daemon=True).start()

NOTLAR = queue.Queue()  # "Not çıkar" işleri; kayıtla aynı anda çalışabilir


def _not_isci():
    while True:
        a, kayit = NOTLAR.get()
        kayit["durum"] = "not çıkarılıyor"; gunluk(f"[{kayit['ad']}] not çıkarma başladı ({a['servis']}, {a['llm_model']})")
        def durum_(m, yuzde=None):
            kayit["mesaj"] = m
            if yuzde is not None: kayit["yuzde"] = yuzde
        try:
            nc.NOT_KLASORU = k.ayar_oku().get("cikti") or VARS_CIKTI
            _, m = nc.cikar(a["zip"], a["llm_model"], a.get("llm_url", ""), bool(a.get("kareleri_oku")), a.get("model"), durum_,
                            saglayici=a["servis"], anahtar=a.get("anahtar"))
            hedef = nc.not_klasoru(a["zip"])
            kayit.update(durum="bitti", mesaj=m, yuzde=None, klasor=hedef)
            komut = k.ayar_oku().get("not_sonra_komut")  # isteğe bağlı: not klasörünü arşive yerleştiren betik
            if komut:
                subprocess.Popen([*shlex.split(komut), hedef], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                gunluk(f"[{kayit['ad']}] not sonrası komut çalıştırıldı: {komut}")
        except Exception as e:
            import traceback
            m = f"Hata: {e}"; kayit.update(durum="hata", mesaj=m, yuzde=None); gunluk(traceback.format_exc())
        kayit["saat"] = f"{datetime.datetime.now():%H:%M}"
        gunluk(f"[{kayit['ad']}] NOT {kayit['durum'].upper()}: {m}")


threading.Thread(target=_not_isci, daemon=True).start()


def zipler():
    """Zip klasöründeki kayıtlar (yeniden eskiye): ad, boyut, süre, transkript ve not durumu."""
    import zipfile
    kl = k.ayar_oku().get("cikti") or VARS_CIKTI
    out = []
    for z in sorted(glob.glob(os.path.join(kl, "*.zip")), key=os.path.getmtime, reverse=True)[:60]:
        ad = os.path.basename(z)[:-4]
        b = {"yol": z, "ad": ad, "mb": round(os.path.getsize(z) / 2**20, 1), "transkript": False, "kare": 0, "sure_dk": None,
             "not": os.path.isdir(os.path.join(kl, ad + "_not")) and any(glob.glob(os.path.join(kl, ad + "_not", "*.md")))}
        try:
            with zipfile.ZipFile(z) as f:
                adlar = f.namelist()
                b["transkript"] = any(x.endswith(".txt") and "kayit_" not in os.path.basename(x) for x in adlar)
                b["kare"] = sum(1 for x in adlar if x.endswith(".jpg"))
                lg = next((x for x in adlar if x.endswith("kayit_log.json")), None)
                if lg:
                    j = json.loads(f.read(lg)); b["sure_dk"] = round((j.get("kayit_sn") or 0) / 60)
        except Exception:
            pass
        b["notyol"] = os.path.join(kl, ad + "_not")
        out.append(b)
    vk = k.ayar_oku().get("video_klasoru"); nc.NOT_KLASORU = kl
    for v in sorted({f for d in {kl, vk} if d and os.path.isdir(d) for f in glob.glob(os.path.join(d, "*"))
                     if f.lower().endswith(nc.VIDEO)}, key=os.path.getmtime, reverse=True)[:60]:
        ad, ny = os.path.splitext(os.path.basename(v))[0], nc.not_klasoru(v)
        out.append({"yol": v, "ad": ad, "mb": round(os.path.getsize(v) / 2**20, 1), "transkript": False, "kare": 0,
                    "sure_dk": None, "video": True, "notyol": ny, "not": os.path.isdir(ny) and any(glob.glob(os.path.join(ny, "*.md")))})
    return out


def not_ayari():
    """Kayıtlı not çıkarma seçimleri (otomatik not için)."""
    a = k.ayar_oku(); servis = a.get("llm_servis", VARS_SERVIS)
    return {"servis": servis, "llm_url": a.get("llm_url", "") if servis == "yerel" else "",
            "llm_model": a.get(f"llm_model_{servis}", nc.CEVRIMICI[servis]["model"]) if servis in nc.CEVRIMICI else a.get("llm_model", nc.VARS_MODEL),
            "kareleri_oku": a.get("llm_kareleri_oku", True)}


def llm(servis=None, url=None):
    """Arayüzdeki 'Kayıttan not çıkar' bölümünün seçenekleri."""
    a = k.ayar_oku()
    servis = servis or a.get("llm_servis", VARS_SERVIS)
    url = a.get("llm_url", "") if url is None else url
    if servis in nc.CEVRIMICI:
        b = nc.CEVRIMICI[servis]
        liste = [{"ad": m, "aciklama": d, "hazir": True, "gorsel": True} for m, d in b["modeller"]]
        secili = a.get(f"llm_model_{servis}", b["model"])
        anahtar_var = bool(a.get(f"anahtar_{servis}") or (b["ortam"] and os.environ.get(b["ortam"])))
        if "komut" in b and not shutil.which(b["komut"]):
            liste = [dict(x, aciklama=x["aciklama"] + f" · ⚠ '{b['komut']}' bulunamadı") for x in liste]
    else:
        liste, secili, anahtar_var = nc.modeller(url), a.get("llm_model", nc.VARS_MODEL), False
    return {"servis": servis, "url": url, "model": secili, "modeller": liste, "anahtar_var": anahtar_var,
            "kareleri_oku": a.get("llm_kareleri_oku", True), "zipler": zipler(), "mac": k.MAC}


def not_baslat(a):
    z = (a.get("zip") or "").strip().strip('"')
    if not os.path.exists(nc.bol(z)[0]): return "Bulunamadı: " + z
    if z.lower().endswith(".zip") and "::" not in z:  # zip'te birden çok kayıt varsa her biri ayrı not
        try: alt = nc.kayit_klasorleri(z)
        except Exception: alt = []
        if len(alt) > 1:
            for x in alt:
                if not glob.glob(os.path.join(nc.not_klasoru(z + "::" + x), "*.md")):
                    h = not_baslat({**a, "zip": z + "::" + x})
                    if h: return h
            return None
    if os.path.isdir(z) and not glob.glob(os.path.join(z, "**", "kayit_log.json"), recursive=True):  # video/zip klasörü
        l = sorted(f for f in glob.glob(os.path.join(z, "*")) if f.lower().endswith(nc.VIDEO + (".zip",)))
        if not l: return "Klasörde video ya da zip yok: " + z
        for f in l:
            h = not_baslat({**a, "zip": f})
            if h: return h
        return None
    if not a.get("llm_model"): return "Model seç."
    a["zip"], servis = z, a.get("servis", "yerel")
    ay = k.ayar_oku()
    ay.update(llm_servis=servis, llm_kareleri_oku=bool(a.get("kareleri_oku")))
    if servis in nc.CEVRIMICI:
        ay[f"llm_model_{servis}"] = a["llm_model"]
        if a.get("anahtar"): ay[f"anahtar_{servis}"] = a["anahtar"].strip()
        a["anahtar"] = ay.get(f"anahtar_{servis}")
    else:
        ay.update(llm_model=a["llm_model"], llm_url=a.get("llm_url", ""))
    k.ayar_yaz(ay)
    a["model"] = ay.get("model")
    kayit = {"ad": os.path.basename(nc.not_klasoru(z))[:-4] + " (not)", "durum": "sırada", "mesaj": "", "saat": f"{datetime.datetime.now():%H:%M}"}
    ISLER_LISTE.insert(0, kayit); NOTLAR.put((a, kayit))
    return None


class Deger:
    def __init__(self, v): self.v = v
    def get(self): return self.v


class Is:  # kayit_arayuz.Uygulama.birlestir'in beklediği arayüz
    def __init__(self, a):
        self.a, self.gecici = a, D["gecici"]
        self.kuyruk, self.sonra = Deger(a["kuyruk"]), Deger(a["sonra"])
    def after(self, _, f): f()
    def bitti(self, d, m): D["mesaj"], D["mesgul"] = m, False
    komut_calistir = k.Uygulama.komut_calistir


def com_hazirla():
    """HTTP istekleri yeni thread'de çalışır; Windows ses API'si (COM) her thread'de ayrıca başlatılmalı (0x800401f0)."""
    if k.WIN:
        import ctypes
        import soundcard  # noqa: önce soundcard kendi COM başlatmasını yapsın (ilk import); sonra bu thread için başlat
        try: ctypes.windll.ole32.CoInitializeEx(None, 0)  # zaten başlatılmışsa S_FALSE döner, zararsız
        except Exception: pass


def cihazlar():
    com_hazirla()
    mik, hop, ekr = k.mac_cihazlar() if k.MAC else k.win_cihazlar()
    if k.WIN: ekr = [e for e, _ in ki.win_ekranlar()]
    elif not k.MAC: ekr = ["Tüm ekranlar"]
    a = k.ayar_oku()
    vh = next((h for h in hop if "BlackHole" in h), hop[0] if hop else k.YOK)
    vm = next((m for m in mik if "Microphone" in m or "Mikrofon" in m), mik[0] if mik else k.YOK)
    return {"mik": [k.YOK] + mik, "hop": [k.YOK] + hop, "ekr": [k.YOK] + ekr,
            "sec": {"mik": a.get("mik") if a.get("mik") in mik else vm, "hop": a.get("hop") if a.get("hop") in hop else vh,
                    "ekr": a.get("ekr", k.YOK), "kuyruk": a.get("kuyruk", k.VARS_KUYRUK), "sonra": a.get("sonra", "zip"),
                    "dokum": a.get("dokum", "burada"), "model": a.get("model", next(iter(ki.MODELLER))),
                    "aralik": a.get("aralik", 10), "cikti": a.get("cikti", VARS_CIKTI), "otomatik_not": a.get("otomatik_not", False), "konu": a.get("konu", "")},
            "modeller": list(ki.MODELLER),
            "win": not k.MAC}  # Mac'e özel seçenekler (kuyruk, komut) yalnızca Mac'te


def baslat(a):
    if D["kayitlar"] or D["mesgul"] or D["durduruluyor"]: return "Zaten çalışıyor."
    if a["mik"] == k.YOK and a["hop"] == k.YOK: return "En az bir ses kaynağı seç."
    a["otomatik_not"] = bool(a.get("otomatik_not"))
    a["aralik"] = max(2, int(a.get("aralik") or 10))
    k.ayar_yaz({**k.ayar_oku(), **{x: a[x] for x in ("mik", "hop", "ekr", "kuyruk", "sonra", "dokum", "model", "aralik", "cikti", "otomatik_not")}, "konu": a.get("konu", "")})
    D["gecici"], D["bas"], D["ayar"] = tempfile.mkdtemp(prefix="toplanti_"), datetime.datetime.now(), a
    # Mac: BlackHole'a ses gitsin diye çıkışı Multi-Output'a al, bitince geri dön
    D["eski_cikis"] = None
    sc = os.path.join(BURASI_, "..", "ses_cikis")
    if k.MAC and "BlackHole" in a["hop"] and os.path.isfile(sc):
        import subprocess
        eski = subprocess.run([sc], capture_output=True, text=True).stdout.strip()
        if "Multi-Output" not in eski and subprocess.run([sc, "Multi-Output Device"]).returncode == 0:
            D["eski_cikis"] = eski
    try:
        for ad, c, lb in (("diger", a["hop"], True), ("ben", a["mik"], False)):
            if c != k.YOK:
                f = os.path.join(D["gecici"], ad + ".wav")
                D["kayitlar"].append(k.MacKayit(c, f) if k.MAC else k.WinKayit(c, f, lb))
        if a["ekr"] != k.YOK:
            alan = dict(ki.win_ekranlar()).get(a["ekr"]) if k.WIN else None
            D["kayitlar"].append(ki.KareKayit(a["ekr"], os.path.join(D["gecici"], "kareler"), a["aralik"], alan))
    except Exception as e:
        durdur_ic(); return f"Kayıt başlamadı: {e}"
    return None


def durdur_ic():
    # hepsini aynı anda durdur (sırayla beklemek her biri için saniyeler sürüyordu)
    ts = [threading.Thread(target=x.durdur) for x in list(D["kayitlar"])]
    for t in ts: t.start()
    for t in ts: t.join()
    D["kayitlar"] = []
    if D.get("eski_cikis"):
        import subprocess
        subprocess.run([os.path.join(BURASI_, "..", "ses_cikis"), D["eski_cikis"]])
        D["eski_cikis"] = None


def durdur():
    if not D["kayitlar"]: return "Kayıt yok."
    # sayaç hemen dursun: zaman kaydedilir, kaydediciler arka planda kapatılır
    bit = datetime.datetime.now()
    bas, D["bas"] = D["bas"], None
    if D["ayar"]["sonra"] == "zip":
        D["durduruluyor"], D["mesaj"] = True, "Durduruluyor…"
        gecici, ayar = D["gecici"], D["ayar"]
        def is_():
            try: durdur_ic()
            finally: D["durduruluyor"] = False
            D["bekleyen"] += 1; D["mesaj"] = "Kayıt alındı, yazıya dökme sırasına eklendi. Yeni kayıt başlatabilirsin."
            kayit = {"ad": f"{bas:%Y-%m-%d %H-%M-%S}", "durum": "sırada", "mesaj": "", "saat": f"{bit:%H:%M}",
                     "dokum": ayar.get("dokum")}
            ayar2 = dict(ayar, _iptal=threading.Event()); IPTALLER[kayit["ad"]] = ayar2["_iptal"]
            ISLER_LISTE.insert(0, kayit); gunluk(f"[{kayit['ad']}] kayıt durduruldu, sıraya eklendi")
            ISLER.put((gecici, bas, bit, ayar2, kayit))
        threading.Thread(target=is_, daemon=True).start()
    else:
        D["mesgul"] = True
        durdur_ic()
        threading.Thread(target=k.Uygulama.birlestir, args=(Is(D["ayar"]), bas), daemon=True).start()


def durum():
    if D["bas"] and D["kayitlar"]:
        s = int((datetime.datetime.now() - D["bas"]).total_seconds())
        sv = {}
        for x in D["kayitlar"]:
            if hasattr(x, "dosya"): sv[os.path.basename(x.dosya)[:-4]] = round(k.seviye(x), 3)
        uy = " · ".join(x.uyari for x in D["kayitlar"] if getattr(x, "uyari", ""))
        return {"kayit": True, "seviye": sv, "mesaj": f"● Kaydediliyor… {s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}" + (f"  ⚠ {uy}" if uy else "")
                + (f"  · Arka planda: {D['mesaj']}" if D["bekleyen"] else "")}
    return {"kayit": False, "mesgul": D["mesgul"] or D["durduruluyor"], "mesaj": D["mesaj"]}


SAYFA = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "kayit_web.html"), encoding="utf-8").read()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def yanit(self, obj, tur="application/json"):
        b = (obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)).encode()
        try:
            self.send_response(200); self.send_header("Content-Type", tur + "; charset=utf-8")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass  # tarayıcı sekmesi kapandı/yenilendi; zararsız

    def do_GET(self):
        if self.path == "/": self.yanit(SAYFA, "text/html")
        elif self.path == "/cihazlar": self.yanit(cihazlar())
        elif self.path == "/seviye": self.yanit(durum().get("seviye", {}))
        elif self.path == "/durum": self.yanit(durum())
        elif self.path == "/isler": self.yanit([i for i in ISLER_LISTE if i.get("durum") not in ("bitti", "hata")] + [i for i in ISLER_LISTE if i.get("durum") in ("bitti", "hata")][:20])  # süren/bekleyenlerin hepsi
        elif self.path == "/llm": self.yanit(llm())
        elif self.path == "/zipler": self.yanit(zipler())
        elif self.path == "/video_klasoru": self.yanit({"yol": k.ayar_oku().get("video_klasoru", "")})
        else: self.send_error(404)

    def do_POST(self):
        if self.headers.get("Origin") not in (None, f"http://127.0.0.1:{PORT}"): return self.send_error(403)
        n = int(self.headers.get("Content-Length") or 0)
        a = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/baslat": self.yanit({"hata": baslat(a)})
        elif self.path == "/durdur": self.yanit({"hata": durdur()})
        elif self.path == "/not_cikar": self.yanit({"hata": not_baslat(a)})
        elif self.path == "/video_klasoru":
            v = (a.get("yol") or "").strip().strip('"')
            if v and not os.path.isdir(v): return self.yanit({"hata": "Klasör bulunamadı: " + v})
            k.ayar_yaz({**k.ayar_oku(), "video_klasoru": v}); self.yanit({"hata": None})
        elif self.path == "/ac":
            y = os.path.realpath(a.get("yol", ""))
            izin = [os.path.realpath(x) for x in (k.ayar_oku().get("cikti") or VARS_CIKTI, k.ayar_oku().get("video_klasoru")) if x]
            if not any(y.startswith(x + os.sep) for x in izin): return self.yanit({"hata": "yalnızca zip ve video klasöründekiler açılabilir"})
            if os.path.exists(y):
                import subprocess
                if k.WIN: os.startfile(y)
                else: subprocess.Popen(["open" if k.MAC else "xdg-open", y])
            self.yanit({"hata": None if os.path.exists(y) else "bulunamadı"})
        elif self.path == "/llm": self.yanit(llm(a.get("servis"), a.get("url")))
        elif self.path == "/dokum_iptal":
            e = IPTALLER.get(a.get("ad"))
            if e: e.set(); gunluk(f"[{a.get('ad')}] yazıya döküm durduruldu, Mac'te dökülecek")
            for i in ISLER_LISTE:
                if i["ad"] == a.get("ad") and i["durum"] in ("sırada", "dökülüyor"): i["mesaj"] = "Durduruluyor, ses ve kareler zip'leniyor…"
            self.yanit({"hata": None if e else "iş bulunamadı"})
        else: self.send_error(404)


if __name__ == "__main__":
    nc.eski_gecicileri_sil()
    if k.WIN:
        import soundcard  # noqa: ana thread'de yükle
    url = f"http://127.0.0.1:{PORT}/"
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    except OSError:  # zaten açık: sadece sayfayı aç
        webbrowser.open(url); sys.exit()
    webbrowser.open(url)
    print("Arayüz:", url, "(kapatmak için Ctrl-C)")
    try: srv.serve_forever()
    except KeyboardInterrupt: durdur_ic()
