"""Windows komut satırı toplantı kaydı (canli.sh eşdeğeri). Ctrl-C ile durur.
Kullanım:  python kayit_windows.py --liste
           python kayit_windows.py [--mik "ad parçası"] [--hop "ad parçası"] [--ekran] [--kuyruk KLASOR]
Varsayılan: varsayılan mikrofon + varsayılan hoparlörün loopback'i (WASAPI). Çıktı: --cikti klasörüne
'YYYY-MM-DD HH-MM-SS.zip' (sesler, --ekran ile kareler, --dokum burada ile transkript, kayit_log.json).
"""
import argparse, datetime, os, shutil, signal, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kayit_arayuz as k  # kaydedici sınıfları ortak

p = argparse.ArgumentParser()
p.add_argument("--liste", action="store_true")
p.add_argument("--mik"); p.add_argument("--hop")
p.add_argument("--mik-yok", action="store_true"); p.add_argument("--ekran", action="store_true")
p.add_argument("--cikti", default=k.ayar_oku().get("cikti", os.path.expanduser("~/Videos/ToplantiKayitlari")))
p.add_argument("--aralik", type=int, default=10)
p.add_argument("--dokum", choices=["mac", "burada"], default="mac")
p.add_argument("--model", default="large-v3")
a = p.parse_args()

import soundcard as sc
if a.liste:
    print("Mikrofonlar:"); [print("  ", m.name) for m in sc.all_microphones()]
    print("Hoparlörler (loopback):"); [print("  ", s.name) for s in sc.all_speakers()]
    sys.exit()

mik = None if a.mik_yok else (sc.get_microphone(a.mik).name if a.mik else sc.default_microphone().name)
hop = sc.get_speaker(a.hop).name if a.hop else sc.default_speaker().name
g = tempfile.mkdtemp(prefix="toplanti_")
bas = datetime.datetime.now()
kay = [k.WinKayit(hop, os.path.join(g, "diger.wav"), True)]
if mik: kay.append(k.WinKayit(mik, os.path.join(g, "ben.wav"), False))
if a.ekran:
    import kayit_islem as ki
    kay.append(ki.KareKayit("Tüm ekranlar", os.path.join(g, "kareler"), a.aralik))
print(f"Kaydediliyor  hoparlör: {hop} | mikrofon: {mik} | ekran: {a.ekran}\nDurdurmak için Ctrl-C")
try:
    while True: time.sleep(1)
except KeyboardInterrupt:
    pass
print("Durduruluyor…")
bit = datetime.datetime.now()
for x in kay: x.durdur()
import kayit_islem as ki
_, m = ki.bitir(g, bas, bit, {"dokum": a.dokum, "model": a.model, "cikti": a.cikti, "aralik": a.aralik,
                              "mik": mik, "hop": hop, "ekr": "Tüm ekranlar" if a.ekran else "(kaydetme)"}, print)
print(m)
