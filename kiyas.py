"""Aynı kayıttan farklı modellerle not çıkarıp süre, bellek ve çıktı boyutunu karşılaştırır.

Kullanım:
  python kiyas.py <kayit.zip> gemma3-4b qwen2.5-7b claude:claude-opus-5-5 openai:gpt-5 ...
Her model ayrı süreçte çalışır (bellek ölçümü temiz olsun diye). Sonuçlar <ad>_kiyas/ altına yazılır:
  <model>.md, sonuc.json
"""
import json, os, shutil, subprocess, sys, time

BURASI = os.path.dirname(os.path.abspath(__file__))


def tek(zip_yol, hedef, cikti_kl):
    import not_cikar as nc
    servis, model = (hedef.split(":", 1) if ":" in hedef else ("yerel", hedef))
    a = json.load(open(os.path.join(BURASI, "ayarlar.json"), encoding="utf-8")) if os.path.exists(os.path.join(BURASI, "ayarlar.json")) else {}
    adimlar, t0 = [], time.time()

    def durum(m, y=None):
        adimlar.append((round(time.time() - t0, 1), y, m)); print(f"  [{time.time() - t0:7.1f} sn] {m}", flush=True)

    hata = None
    try:
        klasor, _ = nc.cikar(zip_yol, model, kareleri_oku=True, durum=durum, saglayici=servis,
                             anahtar=a.get(f"anahtar_{servis}"))
    except Exception as e:
        import traceback
        hata, klasor = repr(e) + " || " + traceback.format_exc().strip().replace("\n", " | ")[-500:], None
    sure = time.time() - t0
    try:
        import resource  # Windows'ta yok
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (2**30 if sys.platform == "darwin" else 2**20)
    except ImportError:
        rss = 0
    md = None
    if klasor:  # cikar() notun .md yolunu döndürür
        md = os.path.join(cikti_kl, hedef.replace(":", "_").replace("/", "_") + ".md")
        shutil.copy(klasor, md)
    # model indirme süresi ölçüme girmesin diye ayrı tutulur
    indirme = sum(1 for _, _, m in adimlar if "indiriliyor" in m)
    return {"model": hedef, "servis": servis, "sure_sn": round(sure, 1), "tepe_bellek_gb": round(rss, 2),
            "karakter": len(open(md, encoding="utf-8").read()) if md else 0, "hata": hata, "indirdi": bool(indirme), "adimlar": adimlar}


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--tek":
        r = tek(sys.argv[2], sys.argv[3], sys.argv[4])
        print("SONUC " + json.dumps(r, ensure_ascii=False)); return
    zip_yol, modeller = os.path.abspath(sys.argv[1]), sys.argv[2:]  # alt süreç uygulama klasöründen çalıştığı için mutlak yol
    cikti = zip_yol[:-4] + "_kiyas"; os.makedirs(cikti, exist_ok=True)
    yol = os.path.join(cikti, "sonuc.json")
    sonuc = json.load(open(yol, encoding="utf-8")) if os.path.exists(yol) else {}
    for m in modeller:
        print(f"== {m}", flush=True)
        p = subprocess.run([sys.executable, __file__, "--tek", zip_yol, m, cikti], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=BURASI,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        satir = [l for l in p.stdout.splitlines() if l.startswith("SONUC ")]
        r = json.loads(satir[-1][6:]) if satir else {"model": m, "hata": (p.stderr or p.stdout)[-600:]}
        sonuc[m] = r; json.dump(sonuc, open(yol, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"   süre {r.get('sure_sn')} sn, bellek {r.get('tepe_bellek_gb')} GB, {r.get('karakter')} karakter, hata: {r.get('hata')}", flush=True)


if __name__ == "__main__":
    sys.path.insert(0, BURASI)
    main()
