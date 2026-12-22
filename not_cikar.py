"""Kayıt zip'inden (ya da açılmış klasöründen) bu bilgisayardaki bir dil modeliyle toplantı notu çıkarır.

Dil modeli bu bilgisayarda çalışır. Seçilen model yoksa ilk kullanımda bir kez Hugging Face'ten indirilir
(Whisper modelleri gibi); sonraki kullanımlar çevrimdışıdır.
  Mac (Apple Silicon): mlx-lm (Apple GPU). Ekran kareleri için mlx-vlm.
  Windows / Linux:     llama.cpp (llama-cpp-python, GGUF). NVIDIA kart varsa GPU, yoksa CPU.
İstenirse yerleşik model yerine OpenAI uyumlu bir sunucu da kullanılabilir (Ollama, LM Studio, llama.cpp server).
Akış:
  1. Zip açılır. Transkript (.txt) yoksa sesler kayit_islem.dok ile (Whisper) yazıya dökülür.
  2. Transkript temizlenir (Whisper'ın tekrar döngüleri atılır) ve parçalara bölünür; her parça için ara not alınır.
  3. İsteğe bağlı: seçilen ekran kareleri görüntü okuyabilen bir modelle kısaca anlatılır.
  4. Ara notlar tek bir nota birleştirilir: özet, konular, kararlar, aksiyonlar, açık sorular.
  5. Zip'in yanına '<ad>_not/' klasörü: '<ad>.md', '<ad>.docx', bölüm notları, transkript, seçilen kareler.
Çevrimiçi seçenek: transkript ve seçilen kareler Claude (Anthropic) ya da ChatGPT'ye (OpenAI) gönderilir; API anahtarı gerekir.
Komut satırı: python not_cikar.py <zip> [--model qwen2.5-7b] [--kareleri-oku] [--servis claude|openai] [--url http://127.0.0.1:11434]
"""
import argparse, base64, datetime, glob, json, os, platform, re, shutil, subprocess, sys, tempfile, time, urllib.request, zipfile

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
import kayit_islem as ki

MLX = ki.MLX
# ad -> (Mac mlx deposu, (GGUF deposu, dosya), yaklaşık GB, görüntü okur mu, açıklama). İlk = en hafif.
LLM_MODELLER = {
    "gemma3-4b":   ("mlx-community/gemma-3-4b-it-4bit", ("bartowski/google_gemma-3-4b-it-GGUF", "google_gemma-3-4b-it-Q4_K_M.gguf"),
                    3.3, True, "hafif, 8 GB RAM'e uygun; ekran karelerini de okur (Mac)"),
    "qwen2.5-3b":  ("mlx-community/Qwen2.5-3B-Instruct-4bit", ("bartowski/Qwen2.5-3B-Instruct-GGUF", "Qwen2.5-3B-Instruct-Q4_K_M.gguf"),
                    2.0, False, "en hızlı, en zayıf"),
    "qwen2.5-7b":  ("mlx-community/Qwen2.5-7B-Instruct-4bit", ("bartowski/Qwen2.5-7B-Instruct-GGUF", "Qwen2.5-7B-Instruct-Q4_K_M.gguf"),
                    4.7, False, "dengeli; 16 GB RAM önerilir"),
    "gemma3-12b":  ("mlx-community/gemma-3-12b-it-4bit", ("bartowski/google_gemma-3-12b-it-GGUF", "google_gemma-3-12b-it-Q4_K_M.gguf"),
                    8.1, True, "daha iyi Türkçe; 16 GB+ RAM"),
    "qwen2.5-14b": ("mlx-community/Qwen2.5-14B-Instruct-4bit", ("bartowski/Qwen2.5-14B-Instruct-GGUF", "Qwen2.5-14B-Instruct-Q4_K_M.gguf"),
                    9.0, False, "en iyi sonuç; 24 GB+ RAM ya da NVIDIA kart"),
}
VARS_URL = ""              # boş = yerleşik model; doluysa OpenAI uyumlu sunucu (ör. Ollama http://127.0.0.1:11434)
PARCA_KARAKTER = 9000      # bir parçaya giren transkript (~3.000 token)
BAGLAM = 12288             # bağlam uzunluğu (token)
CEVAP = 2048               # bir cevabın en fazla uzunluğu (token)
KARE_SAYISI = 8            # nota konacak en fazla ekran karesi
DOKUM_PAYI = 30            # transkript yoksa ilerlemenin yazıya dökmeye ayrılan yüzdesi


def yazdir(m, yuzde=None):
    print(f"[%{yuzde:3d}] {m}" if yuzde is not None else m, flush=True)


def bellek_gb():
    return ki.cihaz_bilgisi().get("bellek_gb") or 8


def vars_model():
    """Belleğe göre varsayılan: 12 GB altı gemma3-4b, üstü qwen2.5-7b."""
    return "gemma3-4b" if bellek_gb() < 12 else "qwen2.5-7b"


VARS_MODEL = vars_model()


# ---------- paket ve model kurulumu ----------
def paket(ithal, kur, ek=()):
    """Gerekli Python paketi yoksa bir kez pip ile kurar (Whisper modelinin ilk kullanımda inmesi gibi)."""
    try:
        return __import__(ithal)
    except ImportError:
        print(f"'{kur}' kuruluyor (yalnızca ilk seferde)…", flush=True)
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", kur, *ek], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"'{kur}' kurulamadı. İnternet yoksa başka bir bilgisayarda kurup paketi kopyala.\n{r.stderr[-400:]}")
        import importlib; importlib.invalidate_caches()
        return __import__(ithal)


def llm_klasoru():
    """GGUF modellerinin yeri: taşınabilir pakette ToplantiKaydi/modeller/llm, yoksa uygulama/modeller/llm."""
    ust = os.path.normpath(os.path.join(BURASI, "..", "modeller"))
    return os.path.join(ust if os.path.isdir(ust) else os.path.join(BURASI, "modeller"), "llm")


def model_hazir_mi(ad):
    m = LLM_MODELLER[ad]
    if MLX:
        kok = os.path.join(os.path.expanduser("~/.cache/huggingface/hub"), "models--" + m[0].replace("/", "--"), "snapshots")
        return any(glob.glob(os.path.join(kok, "*", "*.safetensors")))
    return os.path.isfile(os.path.join(llm_klasoru(), m[1][1]))


def _indir(url, yol, ad, durum):
    """Dosyayı doğrudan indirir (çevrimdışı ayarından etkilenmez), yarıda kalırsa kaldığı yerden sürer, yüzde bildirir."""
    import urllib.request, ssl
    try:
        import truststore; bag = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # şirket ağlarındaki sistem sertifikaları
    except Exception:
        try:
            import certifi; bag = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            bag = ssl.create_default_context()
    gecici = yol + ".part"
    var = os.path.getsize(gecici) if os.path.exists(gecici) else 0
    ist = urllib.request.Request(url, headers={"User-Agent": "toplanti-kayit", **({"Range": f"bytes={var}-"} if var else {})})
    with urllib.request.urlopen(ist, context=bag, timeout=60) as r:
        if var and r.status != 206: var = 0
        toplam = var + int(r.headers.get("Content-Length") or 0)
        with open(gecici, "ab" if var else "wb") as f:
            n, son = var, -1
            while True:
                b = r.read(1 << 20)
                if not b: break
                f.write(b); n += len(b)
                y = int(100 * n / toplam) if toplam else 0
                if y != son:
                    son = y
                    try: durum(f"'{ad}' modeli indiriliyor: {n / 2**30:.2f} / {toplam / 2**30:.2f} GB (yalnızca ilk seferde)", y)
                    except TypeError: durum(f"'{ad}' indiriliyor %{y}")
    if toplam and os.path.getsize(gecici) < toplam:
        raise RuntimeError("indirme yarıda kaldı, tekrar dene (kaldığı yerden sürer)")
    os.replace(gecici, yol)


def model_indir(ad, durum=yazdir):
    """Model yoksa indirir; yerel yolunu döndürür."""
    m = LLM_MODELLER[ad]
    if not model_hazir_mi(ad):
        durum(f"'{ad}' modeli indiriliyor (~{m[2]} GB, yalnızca ilk seferde)…")
        os.environ.pop("HF_HUB_OFFLINE", None)
    try:
        if MLX:
            hf = paket("huggingface_hub", "huggingface_hub")
            return hf.snapshot_download(m[0], local_files_only=model_hazir_mi(ad))
        os.makedirs(llm_klasoru(), exist_ok=True)
        yol = os.path.join(llm_klasoru(), m[1][1])
        if not os.path.isfile(yol):
            _indir(f"https://huggingface.co/{m[1][0]}/resolve/main/{m[1][1]}", yol, ad, durum)
        return yol
    except Exception as e:
        hedef = "~/.cache/huggingface" if MLX else llm_klasoru()
        raise RuntimeError(f"'{ad}' modeli indirilemedi ({e!r}). İnternet ya da huggingface.co erişimi yoksa model dosyasını ({m[1][1]}) başka bir bilgisayardan şuraya kopyala: {hedef}") from e


# ---------- yerleşik model ----------
_YUKLU = {}


def _yukle(ad, gorsel, durum):
    anahtar = (ad, gorsel)
    if anahtar in _YUKLU: return _YUKLU[anahtar]
    _YUKLU.clear()  # bellekte tek model dursun
    yol = model_indir(ad, durum)
    durum(f"'{ad}' modeli yükleniyor…")
    if MLX and gorsel:
        paket("PIL", "pillow"); mv = paket("mlx_vlm", "mlx-vlm")
        from mlx_vlm import load
        _YUKLU[anahtar] = ("vlm",) + tuple(load(yol))
    elif MLX:
        paket("mlx_lm", "mlx-lm")
        from mlx_lm import load
        _YUKLU[anahtar] = ("lm",) + tuple(load(yol))
    else:
        gpu = shutil.which("nvidia-smi") is not None
        ek = ("--extra-index-url", "https://abetlen.github.io/llama-cpp-python/whl/" + ("cu124" if gpu else "cpu"),
              "--prefer-binary")
        paket("llama_cpp", "llama-cpp-python", ek)
        from llama_cpp import Llama
        ki.cuda_dll_yollari()
        _YUKLU[anahtar] = ("gguf", Llama(model_path=yol, n_ctx=BAGLAM, n_gpu_layers=-1 if gpu else 0,
                                         n_threads=max(2, (os.cpu_count() or 4) - 1), verbose=False))
    return _YUKLU[anahtar]


def _yerel(ad, sistem, metin, resim, durum):
    tur, *m = _yukle(ad, bool(resim), durum)
    mesajlar = [{"role": "system", "content": sistem}, {"role": "user", "content": metin}]
    if tur == "gguf":
        y = m[0].create_chat_completion(messages=mesajlar, temperature=0.2, max_tokens=CEVAP, repeat_penalty=1.15)
        return y["choices"][0]["message"]["content"].strip()
    if tur == "lm":
        model, tok = m
        from mlx_lm import generate
        istem = tok.apply_chat_template(mesajlar, add_generation_prompt=True, tokenize=False)
        try:
            from mlx_lm.sample_utils import make_sampler, make_logits_processors
            return generate(model, tok, prompt=istem, max_tokens=CEVAP, sampler=make_sampler(temp=0.2),
                            logits_processors=make_logits_processors(repetition_penalty=1.15)).strip()
        except ImportError:
            return generate(model, tok, prompt=istem, max_tokens=CEVAP, temp=0.2).strip()
    model, islemci = m  # vlm
    from mlx_vlm import generate
    from mlx_vlm.prompt_utils import apply_chat_template
    istem = apply_chat_template(islemci, model.config, sistem + "\n\n" + metin, num_images=1)
    y = generate(model, islemci, istem, [resim], max_tokens=400, temperature=0.2, verbose=False)
    return (getattr(y, "text", y) or "").strip()


# ---------- harici sunucu (isteğe bağlı) ----------
def _istek(url, veri, sure=1800):
    r = urllib.request.Request(url, data=json.dumps(veri).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=sure) as y:
        return json.loads(y.read().decode())


def sunucu_turu(url):
    """'ollama' (yerel API, bağlam uzunluğu ayarlanabilir) ya da 'openai' (/v1/chat/completions)."""
    try:
        with urllib.request.urlopen(url.rstrip("/").removesuffix("/v1") + "/api/tags", timeout=5) as y:
            json.loads(y.read()); return "ollama"
    except Exception:
        return "openai"


def modeller(url=VARS_URL):
    """Arayüz listesi: url boşsa yerleşik modeller [(ad, açıklama, indirilmiş mi)], doluysa sunucudaki model adları."""
    if not url:
        return [{"ad": a, "aciklama": f"{m[4]} · ~{m[2]} GB", "hazir": model_hazir_mi(a), "gorsel": m[3] and MLX}
                for a, m in LLM_MODELLER.items()]
    try:
        if sunucu_turu(url) == "ollama":
            with urllib.request.urlopen(url.rstrip("/").removesuffix("/v1") + "/api/tags", timeout=5) as y:
                return [{"ad": m["name"], "aciklama": "sunucu", "hazir": True, "gorsel": True} for m in json.loads(y.read())["models"]]
        u = url.rstrip("/"); u = u if u.endswith("/v1") else u + "/v1"
        with urllib.request.urlopen(u + "/models", timeout=5) as y:
            return [{"ad": m["id"], "aciklama": "sunucu", "hazir": True, "gorsel": True} for m in json.loads(y.read())["data"]]
    except Exception:
        return []


def sor(url, model, sistem, metin, resim=None, durum=None):
    """Tek soru-cevap. url boşsa yerleşik model. resim: jpg yolu (görüntü okuyabilen modeller için)."""
    if not url:
        return _yerel(model, sistem, metin, resim, durum or yazdir)
    if sunucu_turu(url) == "ollama":
        k = {"role": "user", "content": metin}
        if resim: k["images"] = [base64.b64encode(open(resim, "rb").read()).decode()]
        y = _istek(url.rstrip("/").removesuffix("/v1") + "/api/chat",
                   {"model": model, "stream": False, "messages": [{"role": "system", "content": sistem}, k],
                    "options": {"temperature": 0.2, "num_ctx": BAGLAM}})
        return y["message"]["content"].strip()
    u = url.rstrip("/"); u = u if u.endswith("/v1") else u + "/v1"
    icerik = metin if not resim else [{"type": "text", "text": metin}, {"type": "image_url", "image_url": {
        "url": "data:image/jpeg;base64," + base64.b64encode(open(resim, "rb").read()).decode()}}]
    y = _istek(u + "/chat/completions", {"model": model, "temperature": 0.2,
                                         "messages": [{"role": "system", "content": sistem}, {"role": "user", "content": icerik}]})
    return y["choices"][0]["message"]["content"].strip()


# ---------- çevrimiçi servis (isteğe bağlı): Claude ya da ChatGPT ----------
# Transkript ve seçilen kareler tek istekte gönderilir (bu modellerin bağlamı tüm toplantıya yeter).
# Anahtar: ayarlar.json'daki 'anahtar_claude' / 'anahtar_openai' ya da ANTHROPIC_API_KEY / OPENAI_API_KEY.
CEVRIMICI = {
    "claude": {"ad": "Claude (Anthropic)", "model": "claude-opus-5-5", "ortam": "ANTHROPIC_API_KEY", "modeller": [
        ("claude-opus-5-5", "önerilen: en iyi denge"),
        ("claude-sonnet-5-5", "daha ucuz, hızlı"),
        ("claude-haiku-5-5", "en ucuz, en hızlı"),
        ("claude-fable-5-2", "en yetenekli, en pahalı")]},
    "openai": {"ad": "ChatGPT (OpenAI)", "model": "gpt-5", "ortam": "OPENAI_API_KEY", "modeller": [
        ("gpt-5", "önerilen"),
        ("gpt-5-mini", "daha ucuz, hızlı"),
        ("gpt-4.1", "eski nesil")]},
}
CEVRIMICI["claude_cli"] = {"ad": "Claude Code (abonelik)", "model": "opus", "ortam": None, "komut": "claude", "modeller": [
    ("opus", "önerilen"), ("sonnet", "daha hızlı"), ("haiku", "en hızlı")]}
CEVRIMICI["codex_cli"] = {"ad": "Codex / ChatGPT (abonelik)", "model": "varsayılan", "ortam": None, "komut": "codex", "modeller": [
    ("varsayılan", "Codex'te seçili model (~/.codex/config.toml)")]}
YEDEKLI = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2")  # reddedilirse sunucu tarafında yedek modele geçebilenler

TEK_ISTEM = """Aşağıda bir toplantının otomatik yazıya dökülmüş transkriptinin tamamı{kare_notu} var.
Satırlar "[saat] Konuşan: metin" biçiminde olabilir; "Ben" kaydı alan kişi, "Diğerleri" toplantıdaki diğer kişiler.
Yazıya dökmede yanlış duyulmuş kelimeler olabilir; bağlamdan ve ekran görüntülerindeki isim/terimlerden doğrusunu çıkar.{terim}
Ekran görüntülerinde ne gösterildiğini ilgili konunun altında belirt.

Ayrıntılı bir toplantı notu yaz. Çıktı Markdown olsun ve tam olarak şu yapıda:

# <Toplantının konusunu anlatan kısa başlık>

## Kısa özet
<3-5 cümle>

## Konuşulan konular
### <Konu başlığı> [SS:DD]
- <madde>

## Alınan kararlar
1. <karar>

## Aksiyon maddeleri
| Kim | Ne | Ne zamana kadar |
|---|---|---|

## Açık sorular / takip edilecekler
- <madde>

Kurallar: transkriptte olmayan bir şey ekleme; kimin söylediği net değilse isim verme; boş bölüm kalırsa "Yok." yaz.

TRANSKRİPT:
{metin}"""


def _b64(f):
    return base64.b64encode(open(f, "rb").read()).decode()


def sor_cevrimici(saglayici, model, anahtar, sistem, metin, resimler=()):
    if saglayici.endswith("_cli"):
        return sor_cli(saglayici, model, sistem, metin, resimler)
    if saglayici == "claude":
        anthropic = paket("anthropic", "anthropic")
        istemci = anthropic.Anthropic(api_key=anahtar) if anahtar else anthropic.Anthropic()
        icerik = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _b64(r)}} for r in resimler]
        icerik.append({"type": "text", "text": metin})
        ek = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"} if model in YEDEKLI else {}
        y = istemci.beta.messages.create(model=model, max_tokens=16000, system=sistem,
                                         messages=[{"role": "user", "content": icerik}], **ek)
        if y.stop_reason == "refusal":
            raise RuntimeError("Model isteği reddetti.")
        return "".join(b.text for b in y.content if b.type == "text").strip()
    openai = paket("openai", "openai")
    istemci = openai.OpenAI(api_key=anahtar) if anahtar else openai.OpenAI()
    icerik = [{"type": "text", "text": metin}] + [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _b64(r)}} for r in resimler]
    y = istemci.chat.completions.create(model=model, messages=[{"role": "system", "content": sistem},
                                                               {"role": "user", "content": icerik}])
    return y.choices[0].message.content.strip()


def sor_cli(saglayici, model, sistem, metin, resimler):
    """Abonelikle giriş yapılmış terminal aracını (claude / codex) çalıştırır; API anahtarı gerekmez.
    Transkript istemle birlikte stdin'den gider, ekran kareleri dosya olarak verilir."""
    komut = shutil.which(CEVRIMICI[saglayici]["komut"])
    if not komut:
        raise RuntimeError(f"'{CEVRIMICI[saglayici]['komut']}' komutu bulunamadı. Aracı kurup bir kez giriş yap.")
    kl = os.path.dirname(resimler[0]) if resimler else tempfile.mkdtemp()
    adlar = [os.path.basename(r) for r in resimler]
    istem = sistem + "\n\n" + metin
    if saglayici == "claude_cli":
        if adlar:
            istem += ("\n\nEkran kareleri bu klasörde: " + ", ".join(adlar) + ". Her birini Read aracıyla aç ve notta kullan.")
        istem += "\n\nYalnızca notun Markdown metnini yaz; dosya oluşturma, açıklama ekleme."
        arg = [komut, "-p", "--model", model, "--allowedTools", "Read", "--output-format", "text"]
    else:
        cikti = os.path.join(kl, ".codex_cevap.md")
        arg = [komut, "exec", "--skip-git-repo-check", "-s", "read-only", "-o", cikti]
        if model and model != "varsayılan": arg += ["-m", model]
        for r in resimler: arg += ["-i", r]
        istem += "\n\nYalnızca notun Markdown metnini yaz; dosya oluşturma, komut çalıştırma."
        arg.append("-")
    ortam = {k: v for k, v in os.environ.items() if not (k.startswith("CLAUDE") or k == "ANTHROPIC_BASE_URL")}
    for deneme in range(5):  # bağlantı kopması gibi geçici hatalarda bekleyip yeniden dene (limit hatasında denemez)
        r = subprocess.run(arg, input=istem, capture_output=True, text=True, encoding="utf-8", cwd=kl, timeout=3600, env=ortam)
        c = (r.stderr or "") + (r.stdout or "")
        if not r.returncode or "limit" in c.lower() or not any(k in c for k in ("ECONNRESET", "Connection", "timed out", "ETIMEDOUT", "overloaded", "529", "503")):
            break
        print(f"Bağlantı hatası, {60 * (deneme + 1)} sn sonra yeniden denenecek ({deneme + 1}/4)…", flush=True)
        time.sleep(60 * (deneme + 1))
    if r.returncode:
        cikis = r.stderr or r.stdout
        hata = " ".join(l for l in cikis.splitlines() if "rror" in l)[-400:] or cikis[-300:]
        raise RuntimeError(f"{CEVRIMICI[saglayici]['ad']} çalışmadı (giriş yapıldı mı?): {hata}")
    if saglayici == "codex_cli":
        y = open(cikti, encoding="utf-8").read(); os.remove(cikti); return y.strip()
    return r.stdout.strip()


# ---------- girdi ----------
VIDEO = (".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".wmv")
NOT_KLASORU = os.environ.get("NOT_KLASORU") or None  # videoların notu nereye yazılsın (kayit_web: zip klasörü, eşitlemeye girsin); None: videonun yanı
VIDEO_KARE_SN = 10  # videodan kaç saniyede bir kare alınır (benzerleri kare_sec eler)


def video_ac(yol, durum=yazdir):
    """Ekran kaydı videosunu kayıt zip'i düzenine çevirir: <ad>-diger.wav, kareler/SS-DD-ss.jpg, kayit_log.json.
    Başlangıç saati dosya adından (ör. '2026-12-21 10-02-49.mp4', OBS/Zoom adları), yoksa dosya tarihinden alınır."""
    ad = os.path.splitext(os.path.basename(yol))[0]
    kok = tempfile.mkdtemp(prefix="not_"); klasor = os.path.join(kok, ad); os.makedirs(os.path.join(klasor, "kareler"))
    sn = ki.sure(yol)
    m = re.search(r"(\d{4})-?(\d\d)-?(\d\d)[ _T-]+(\d\d)[-.:h]?(\d\d)[-.:m]?(\d\d)?", ad)
    try: bas = datetime.datetime(*[int(x or 0) for x in m.groups()])
    except Exception:
        bas = None
        try:  # videonun gömülü oluşturma zamanı (Teams/telefon kayıtları; UTC)
            ct = subprocess.run([ki.FFPROBE, "-v", "error", "-show_entries", "format_tags=creation_time", "-of", "csv=p=0", yol],
                                capture_output=True, text=True).stdout.strip()
            if ct: bas = datetime.datetime.fromisoformat(ct.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
        except Exception: pass
        bas = bas or datetime.datetime.fromtimestamp(os.path.getmtime(yol) - sn)
    durum("Videodan ses çıkarılıyor…", 1)
    subprocess.run([ki.FFMPEG, "-nostdin", "-loglevel", "error", "-y", "-i", yol, "-vn", "-ac", "1", "-ar", "16000",
                    os.path.join(klasor, ad + "-diger.wav")], check=True)
    durum("Videodan ekran kareleri çıkarılıyor…", 3)
    gec = os.path.join(kok, "_kare"); os.makedirs(gec)
    subprocess.run([ki.FFMPEG, "-nostdin", "-loglevel", "error", "-y", "-skip_frame", "nokey", "-i", yol, "-vf",
                    f"fps=1/{VIDEO_KARE_SN},scale='min(2400,iw)':-2", "-q:v", "3", os.path.join(gec, "%05d.jpg")], check=False)
    for f in sorted(glob.glob(os.path.join(gec, "*.jpg"))):
        t = bas + datetime.timedelta(seconds=(int(os.path.basename(f)[:5]) - 1) * VIDEO_KARE_SN)
        shutil.move(f, os.path.join(klasor, "kareler", f"{t:%H-%M-%S}.jpg"))
    shutil.rmtree(gec, ignore_errors=True)
    with open(os.path.join(klasor, "kayit_log.json"), "w", encoding="utf-8") as f:
        json.dump({"ad": ad, "baslangic": bas.isoformat(timespec="seconds"),
                   "bitis": (bas + datetime.timedelta(seconds=sn)).isoformat(timespec="seconds"),
                   "kayit_sn": round(sn), "konu": None, "kaynak": "video", "dosyalar": {}}, f, ensure_ascii=False)
    return klasor, ad


def bol(yol):
    """'<zip>::<alt klasör>' biçimi: çok kayıtlı zip'te tek kayıt."""
    return yol.split("::", 1) if "::" in yol else (yol, None)


def kayit_klasorleri(zip_yol):
    """Zip içindeki kayıt klasörleri (wav ya da kayit_log.json içerenler), göreli yollar."""
    with zipfile.ZipFile(zip_yol) as z:
        return sorted({os.path.dirname(x) for x in z.namelist() if x.endswith((".wav", "kayit_log.json"))})


def eski_gecicileri_sil(gun=1):
    """Yarıda kalan işlerden kalan geçici not_* klasörlerini siler (arayüz açılışında, iş yokken)."""
    for d in glob.glob(os.path.join(tempfile.gettempdir(), "not_*")):
        try:
            if os.path.isdir(d) and time.time() - os.path.getmtime(d) > gun * 86400: shutil.rmtree(d, ignore_errors=True)
        except OSError: pass


def not_klasoru(yol):
    yol, alt = bol(yol)
    if alt: return os.path.join(os.path.dirname(os.path.abspath(yol)), os.path.basename(alt.rstrip("/")) + "_not")
    ad = os.path.splitext(os.path.basename(yol.rstrip("/\\")))[0]
    if NOT_KLASORU and yol.lower().endswith(VIDEO): return os.path.join(NOT_KLASORU, ad + "_not")
    return os.path.join(os.path.dirname(os.path.abspath(yol.rstrip("/\\"))), ad + "_not")


def ac(yol, durum=yazdir):
    """Zip'i geçici klasöre açar; kaydın klasörünü (wav/txt/kareler'in olduğu yer) ve adını döndürür. Video da olabilir."""
    yol, alt = bol(yol)
    if os.path.isfile(yol) and yol.lower().endswith(VIDEO):
        return video_ac(yol, durum)
    if os.path.isdir(yol):
        kok = yol
    else:
        kok = tempfile.mkdtemp(prefix="not_")
        with zipfile.ZipFile(yol) as z:
            z.extractall(kok)
    if alt:
        return os.path.join(kok, alt), os.path.basename(alt.rstrip("/"))
    adaylar = [os.path.dirname(f) for f in glob.glob(os.path.join(kok, "**", "*.wav"), recursive=True)
               + glob.glob(os.path.join(kok, "**", "kayit_log.json"), recursive=True)
               + glob.glob(os.path.join(kok, "**", "*.txt"), recursive=True)]
    klasor = adaylar[0] if adaylar else kok
    ad = os.path.splitext(os.path.basename(yol.rstrip("/\\")))[0]
    return klasor, ad


def transkript(klasor, ad, whisper_model, durum):
    """'[SS:DD:ss] Konuşan: metin' satırları. Zip'te yoksa sesler burada yazıya dökülür ve klasöre kaydedilir."""
    hazir = [f for f in glob.glob(os.path.join(klasor, "*.txt")) if not os.path.basename(f).startswith("kayit_")
             and open(f, encoding="utf-8", errors="ignore").read().strip()]  # boş transkript hazır sayılmaz
    if hazir:
        return open(hazir[0], encoding="utf-8").read()
    for f in glob.glob(os.path.join(klasor, "*.txt")):  # boş eski transkript: Whisper'dan önce kaldır (üzerine yazılamayabilir)
        if not os.path.basename(f).startswith("kayit_") and os.path.getsize(f) == 0:
            try: os.remove(f)
            except OSError: pass
    log = {}
    if os.path.exists(os.path.join(klasor, "kayit_log.json")):
        log = json.load(open(os.path.join(klasor, "kayit_log.json"), encoding="utf-8"))
    try:
        bas = datetime.datetime.fromisoformat(log["baslangic"])
    except Exception:
        bas = datetime.datetime.strptime(ad[:19], "%Y-%m-%d %H-%M-%S") if re.match(r"\d{4}-\d\d-\d\d \d\d-\d\d-\d\d", ad) else datetime.datetime(2000, 1, 1)
    tum = []
    sesler = sorted(glob.glob(os.path.join(klasor, "*.wav")))
    for n, ses in enumerate(sesler):
        etiket = "Ben" if ses.endswith("-ben.wav") else "Diğerleri"
        msj = f"Yazıya dökülüyor: {etiket} ({whisper_model})"
        durum(msj, int(DOKUM_PAYI * n / len(sesler)))
        seg, _ = ki.dok(ses, whisper_model, None,
                        lambda o, n=n, msj=msj: durum(f"{msj} – bu kanal %{int(o * 100)}", int(DOKUM_PAYI * (n + o) / len(sesler))))
        kayma = log.get("dosyalar", {}).get("ben" if etiket == "Ben" else "diger", {}).get("baslama_gecikmesi_sn", 0)
        tum += [(a + kayma, etiket, t) for a, _, t in seg]
    if not tum and sesler and glob.glob(os.path.join(klasor, "kareler", "*.jpg")):  # sessiz ama ekran kaydı var: kare notu
        tum = [(0, "Bilgi", "Kayıtta konuşma yok (ses sessiz). Not yalnızca ekran karelerinden çıkarılacak; "
                            "ekranda görüleni anlat, konuşma ya da karar uydurma.")]
    if not tum:
        raise RuntimeError("Kayıtta konuşma bulunamadı (ses kanalları sessiz)." if sesler else "Zip'te transkript ya da ses dosyası bulunamadı.")
    tum.sort()
    metin = "".join(f"[{(bas + datetime.timedelta(seconds=a)):%H:%M:%S}] {e}: {t}\n" for a, e, t in tum)
    for hedef in (os.path.join(klasor, ad + ".txt"), os.path.join(klasor, ad + "-whisper.txt"),
                  os.path.join(tempfile.gettempdir(), ad + "-whisper.txt")):  # eski dosya kilitli/izinsizse başka ada yaz
        try:
            with open(hedef, "w", encoding="utf-8") as f: f.write(metin)
            break
        except OSError: continue
    return metin


def temizle(metin):
    """Whisper'ın tekrar döngülerini ve art arda aynı satırları atar."""
    out, onceki = [], None
    for s in metin.splitlines():
        s = s.strip()
        if not s: continue
        govde = re.sub(r"^\[[\d:]+\]\s*", "", s)
        govde = re.sub(r"^(Ben|Diğerleri):\s*", "", govde)
        kelimeler = govde.lower().split()
        if len(kelimeler) >= 12 and len(set(kelimeler)) <= len(kelimeler) / 6: continue   # "bir de bir de bir de…"
        if govde.lower() == onceki: continue
        if len(kelimeler) <= 2 and len(govde) < 12 and onceki is not None and govde.lower() in onceki: continue
        onceki = govde.lower()
        out.append(s)
    return out


def parcala(satirlar, boyut=PARCA_KARAKTER):
    parcalar, p, n = [], [], 0
    for s in satirlar:
        if n + len(s) > boyut and p:
            parcalar.append("\n".join(p)); p, n = [], 0
        p.append(s); n += len(s) + 1
    if p: parcalar.append("\n".join(p))
    return parcalar


def kare_sec(klasor, en_fazla=KARE_SAYISI, esik=0.12):
    """Ekranın belirgin değiştiği kareleri seçer (dosya boyutu farkıyla kaba tespit), sonra eşit aralıkla seyreltir."""
    kareler = [f for f in sorted(glob.glob(os.path.join(klasor, "kareler", "*.jpg"))) if os.path.getsize(f) > 2048]  # boş/yarım kareler hariç
    if not kareler: return []
    secilen, onceki = [], None
    for f in kareler:
        b = os.path.getsize(f)
        if onceki is None or abs(b - onceki) / max(onceki, 1) > esik:
            secilen.append(f)
        onceki = b
    if len(secilen) > en_fazla:
        adim = len(secilen) / en_fazla
        secilen = [secilen[int(i * adim)] for i in range(en_fazla)]
    return secilen


def kucult(kare, hedef):
    """Görüntü modeline gönderilecek kopyayı 1280 px'e indirir (ffmpeg yoksa olduğu gibi kopyalar)."""
    try:
        subprocess.run([ki.FFMPEG, "-nostdin", "-loglevel", "error", "-y", "-i", kare, "-vf", "scale='min(1280,iw)':-2",
                        "-q:v", "4", hedef], check=True, capture_output=True)
    except Exception:
        shutil.copy(kare, hedef)
    return hedef


# ---------- istemler ----------
SISTEM = ("Sen titiz bir toplantı notu yazarısın. Yalnızca verilen metindeki bilgileri kullanırsın; metinde olmayan "
          "hiçbir şeyi uydurmazsın. Emin olmadığın yerde '(belirsiz)' yazarsın. Her zaman Türkçe yazarsın.")

PARCA_ISTEM = """Aşağıda bir toplantının otomatik yazıya dökülmüş transkriptinin {i}/{n}. bölümü var.
Satırlar "[saat] Konuşan: metin" biçiminde; "Ben" kaydı alan kişi, "Diğerleri" toplantıdaki diğer kişiler.
Yazıya dökmede yanlış duyulmuş kelimeler olabilir; bağlamdan doğrusunu çıkar.{terim}

Bu bölüm için kısa ve madde madde şunları yaz:
- KONULAR: konuşulan her konu için bir başlık ve 1-3 maddelik açıklama; satırlarda saat varsa başlangıç saatini [SS:DD] olarak ekle, yoksa saat yazma
- KARARLAR: açıkça verilen kararlar
- AKSİYONLAR: kim / ne / ne zamana kadar (bilinmiyorsa "belirsiz")
- AÇIK SORULAR: toplantıda gerçekten sorulup cevabı bekleyen konular (en fazla 5, kendi sorularını ekleme)
Bölümde o başlığa giren bir şey yoksa "yok" yaz.

TRANSKRİPT:
{metin}"""

BIRLESTIR_ISTEM = """Aşağıda aynı toplantının sırayla alınmış bölüm notları var{kare_notu}.
Bunları tekrarları atarak tek ve düzenli bir toplantı notunda birleştir. Çıktı Markdown olsun ve tam olarak şu yapıda:

# <Toplantının konusunu anlatan kısa başlık>

## Kısa özet
<3-5 cümle>

## Konuşulan konular
### <Konu başlığı> [SS:DD]
- <madde>

## Alınan kararlar
1. <karar>

## Aksiyon maddeleri
| Kim | Ne | Ne zamana kadar |
|---|---|---|

## Açık sorular / takip edilecekler
- <madde>

Kurallar: notlarda olmayan bir şey ekleme; isim yalnızca notlarda geçiyorsa yaz; saat bilinmiyorsa başlığa saat yazma; teslim tarihi söylenmediyse "belirsiz" yaz; açık sorular en fazla 8 madde ve tekrarsız olsun; boş bölüm kalırsa "Yok." yaz.

BÖLÜM NOTLARI:
{notlar}{kareler}"""

KARE_ISTEM = ("Bu, bir toplantıda ekranda paylaşılan görüntü. 2-3 cümleyle Türkçe anlat: ne tür bir ekran "
              "(sunum, doküman, tablo, yazılım arayüzü…), başlığı ve okunabilen önemli isim, rakam ve terimler. "
              "Okuyamadığın yeri uydurma.")


# ---------- Word ----------
def _jfif(yol):
    """python-docx JFIF/Exif başlığı olmayan JPEG'i (ör. ffmpeg'in 'Lavc' yorumuyla başlayanlar) tanımaz: başlık ekle."""
    import io
    b = open(yol, "rb").read()
    if b[:2] == b"\xff\xd8" and b[2:4] not in (b"\xff\xe0", b"\xff\xe1"):
        b = b[:2] + b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + b[2:]
    return io.BytesIO(b)


def md_docx(md, docx, kok):
    """Basit Markdown -> Word: başlıklar, maddeler, numaralı liste, tablo, resim, **kalın**."""
    try:
        from docx import Document
        from docx.shared import Inches
    except ImportError:
        return False
    d = Document()
    satirlar, i = md.splitlines(), 0

    def yazi(p, metin):
        for j, parca in enumerate(re.split(r"\*\*", metin)):
            p.add_run(parca).bold = j % 2 == 1

    while i < len(satirlar):
        s = satirlar[i].rstrip()
        m = re.match(r"^(#{1,4})\s+(.*)", s)
        if m:
            d.add_heading(m.group(2), level=len(m.group(1)) - 1 or 0)
        elif s.startswith("|"):
            tablo = []
            while i < len(satirlar) and satirlar[i].startswith("|"):
                if not re.match(r"^\|[\s:|-]+\|$", satirlar[i].strip()):
                    tablo.append([h.strip() for h in satirlar[i].strip().strip("|").split("|")])
                i += 1
            if tablo:
                t = d.add_table(rows=len(tablo), cols=max(len(r) for r in tablo)); t.style = "Table Grid"
                for r, satir in enumerate(tablo):
                    for c, h in enumerate(satir):
                        t.cell(r, c).text = h.replace("**", "")
                        if r == 0:
                            for run in t.cell(r, c).paragraphs[0].runs: run.bold = True
            continue
        elif (m := re.match(r"^!\[[^\]]*\]\(([^)]+)\)", s)):
            yol = os.path.join(kok, m.group(1))
            try:
                if os.path.exists(yol): d.add_picture(_jfif(yol), width=Inches(6.2))
            except Exception:  # bozuk ya da yarım kalmış kare: Word'ü bozmasın
                d.add_paragraph(f"(görüntü eklenemedi: {os.path.basename(yol)})")
        elif (m := re.match(r"^\s*[-*]\s+(.*)", s)):
            yazi(d.add_paragraph(style="List Bullet"), m.group(1))
        elif (m := re.match(r"^\s*\d+[.)]\s+(.*)", s)):
            yazi(d.add_paragraph(style="List Number"), m.group(1))
        elif s:
            yazi(d.add_paragraph(), s)
        i += 1
    d.save(docx)
    return True


# ---------- ana akış ----------
def _yaz(yol, klasor, ad, icerik, ara, kare_satir, kaynak_adi, hedef):
    """md + docx + transkript kopyası; geçici klasörü temizler."""
    md = os.path.join(hedef, ad + ".md")
    with open(md, "w", encoding="utf-8") as f: f.write(icerik + "\n")
    if ara:
        with open(os.path.join(hedef, ad + "-bolum-notlari.md"), "w", encoding="utf-8") as f: f.write(ara + "\n")
    tx = [f for f in glob.glob(os.path.join(klasor, "*.txt")) if not os.path.basename(f).startswith("kayit_")]
    if tx: shutil.copy(max(tx, key=os.path.getsize), os.path.join(hedef, ad + "-transkript.txt"))  # boş eski .txt değil, dökülen
    word = md_docx(icerik, os.path.join(hedef, ad + ".docx"), hedef)
    meta = {"ad": ad}  # yerleştirme betikleri için: konu ve saat aralığı
    try:
        log = json.load(open(os.path.join(klasor, "kayit_log.json"), encoding="utf-8"))
        meta.update({x: log.get(x) for x in ("konu", "baslangic", "bitis")})
    except Exception:
        pass
    with open(os.path.join(hedef, "meta.json"), "w", encoding="utf-8") as f: json.dump(meta, f, ensure_ascii=False, indent=1)
    if klasor.startswith(tempfile.gettempdir()):
        ust = klasor
        while os.path.dirname(ust).startswith(tempfile.gettempdir()) and not os.path.basename(ust).startswith("not_"):
            ust = os.path.dirname(ust)
        if os.path.basename(ust).startswith("not_"): shutil.rmtree(ust, ignore_errors=True)
    return md, word


def kareleri_dagit(md):
    """Sondaki '## Ekran kareleri' bölümündeki kareleri, saati en yakın (öncesindeki) konu başlığının altına taşır.
    Başlıklarda [SS:DD] zaman damgası yoksa not olduğu gibi kalır."""
    m = re.search(r"\n## Ekran kareleri\n(.*?)(?=\n---\n|\n## |\Z)", md, re.S)
    if not m: return md
    bloklar = re.findall(r"\*\*\[(\d\d:\d\d(?::\d\d)?)\]\*\*([^\n]*)\n+(!\[[^\]]*\]\([^)]+\))", m.group(1))
    satirlar = md[:m.start()].split("\n")
    basliklar = [(i, re.search(r"\[(\d\d):(\d\d)(?::\d\d)?\]", x)) for i, x in enumerate(satirlar) if x.startswith("### ")]
    basliklar = [(i, int(z.group(1)) * 60 + int(z.group(2))) for i, z in basliklar if z]
    if not bloklar or not basliklar: return md
    ekle = {}
    for saat, aciklama, resim in bloklar:
        dk = int(saat[:2]) * 60 + int(saat[3:5])
        onceki = [b for b in basliklar if b[1] <= dk]
        i = max(onceki, key=lambda b: (b[1], b[0]))[0] if onceki else min(basliklar, key=lambda b: b[1])[0]
        ekle.setdefault(i, []).append(f"\n*Ekran [{saat}]*{aciklama}\n\n{resim}")
    # her başlığın bölümü bir sonraki başlıkta (### ya da ##) biter; kareleri bölüm sonuna koy
    for i in sorted(ekle, reverse=True):
        j = next((k for k in range(i + 1, len(satirlar)) if satirlar[k].startswith(("## ", "### "))), len(satirlar))
        while j > i + 1 and not satirlar[j - 1].strip(): j -= 1
        satirlar[j:j] = "\n".join(ekle[i]).split("\n")
    return "\n".join(satirlar) + md[m.end():]


def _son_ek(icerik, kare_satir, model, yer, yol):
    ek = [f"\n\n---\n*Bu not {datetime.datetime.now():%d.%m.%Y %H:%M} tarihinde {yer} `{model}` modeliyle "
          f"otomatik çıkarıldı; transkriptteki hatalar nota geçmiş olabilir. Kaynak: `{os.path.basename(yol)}`.*"]
    if kare_satir:
        ek.insert(0, "\n\n## Ekran kareleri\n" + "\n".join(
            f"\n**[{s}]** {a}\n\n![{s}](kareler/{f})" if a else f"\n**[{s}]**\n\n![{s}](kareler/{f})" for s, f, a in kare_satir))
    return kareleri_dagit(icerik + "".join(ek))


def _cikar_cevrimici(yol, saglayici, model, anahtar, whisper_model, durum, t0):
    bilgi = CEVRIMICI[saglayici]
    anahtar = anahtar or (os.environ.get(bilgi["ortam"]) if bilgi["ortam"] else None)
    anahtar = None if saglayici.endswith("_cli") else anahtar
    if not anahtar and saglayici == "openai":
        raise RuntimeError(f"{bilgi['ad']} için API anahtarı gerekli (arayüzden gir ya da {bilgi['ortam']} ortam değişkeni).")
    durum("Zip açılıyor…", 0)
    klasor, ad = ac(yol, durum)
    hedef = not_klasoru(yol)
    onbellek = os.path.join(hedef, ".whisper_onbellek.txt")  # not aşaması hata verirse döküm baştan yapılmasın
    if not transkript_var(klasor) and os.path.exists(onbellek) and os.path.getsize(onbellek):
        shutil.copy2(onbellek, os.path.join(klasor, ad + ".txt")); durum("Önceki döküm kullanılıyor…", DOKUM_PAYI)
    ham = transkript(klasor, ad, whisper_model or next(iter(ki.MODELLER)), durum)
    try:
        os.makedirs(hedef, exist_ok=True)
        with open(onbellek, "w", encoding="utf-8") as f: f.write(ham)
    except OSError: pass
    metin = "\n".join(temizle(ham))
    os.makedirs(os.path.join(hedef, "kareler"), exist_ok=True)
    kare_satir, resimler = [], []
    # Claude Code / Codex kareleri kendisi okur ve abonelikten düşer: daha çok kare, daha hassas değişim eşiği
    for kare in (kare_sec(klasor, 40, 0.08) if saglayici.endswith("_cli") else kare_sec(klasor)):
        kopya = kucult(kare, os.path.join(hedef, "kareler", os.path.basename(kare)))
        resimler.append(kopya)
        kare_satir.append((os.path.basename(kare)[:-4].replace("-", ":"), os.path.basename(kopya), ""))
    terim = ki.terimler()
    terim = f"\nDoğru yazılışı bilinen terimler (yalnızca yazım için; buradaki kişi adlarını konuşmacı ya da sorumlu olarak atama): {terim}" if terim else ""
    kare_notu = (" ve toplantı sırasında ekranda paylaşılan görüntülerden seçilmiş kareler (sırasıyla saatleri: "
                 + ", ".join(s for s, _, _ in kare_satir) + ")") if resimler else ""
    durum(f"Not çıkarılıyor: {bilgi['ad']} ({model}), transkript ve {len(resimler)} ekran karesi gönderildi, cevap bekleniyor…", 40)
    icerik = sor_cevrimici(saglayici, model, anahtar, SISTEM, TEK_ISTEM.format(kare_notu=kare_notu, terim=terim, metin=metin), resimler)
    icerik = re.sub(r"^```(?:markdown)?\s*|\s*```$", "", icerik.strip())
    icerik = _son_ek(icerik, kare_satir, model, bilgi["ad"] + " servisinde", yol)
    md, word = _yaz(yol, klasor, ad, icerik, None, kare_satir, None, hedef)
    sure = round((time.time() - t0) / 60, 1)
    return md, f"Not hazır: {hedef} ({bilgi['ad']}, {len(resimler)} kare, {sure} dk)" + ("" if word else " · Word için: pip install python-docx")


def transkript_var(klasor):
    return any(not os.path.basename(f).startswith("kayit_") and open(f, encoding="utf-8", errors="ignore").read().strip()
               for f in glob.glob(os.path.join(klasor, "*.txt")))


def cikar(yol, model=None, url=VARS_URL, kareleri_oku=False, whisper_model=None, durum=yazdir,
          saglayici="yerel", anahtar=None):
    """Notu üretir; (md yolu, mesaj) döndürür.
    saglayici: 'yerel' (bu bilgisayardaki model; url doluysa o sunucu) | 'claude' | 'openai' (çevrimiçi, API anahtarı gerekir)."""
    t0 = time.time()
    if saglayici in CEVRIMICI:
        return _cikar_cevrimici(yol, saglayici, model or CEVRIMICI[saglayici]["model"], anahtar, whisper_model, durum, t0)
    model = model or VARS_MODEL
    if url and not modeller(url):
        raise RuntimeError(f"Dil modeli sunucusuna ulaşılamadı ya da sunucuda model yok ({url}).")
    if not url and model not in LLM_MODELLER:
        raise RuntimeError(f"Bilinmeyen model: {model}. Seçenekler: {', '.join(LLM_MODELLER)}")
    gorsel = model if kareleri_oku and (url or (LLM_MODELLER[model][3] and MLX)) else None
    durum("Zip açılıyor…", 0)
    klasor, ad = ac(yol, durum)
    taban = 0 if transkript_var(klasor) else DOKUM_PAYI
    metin = transkript(klasor, ad, whisper_model or next(iter(ki.MODELLER)), durum)
    satirlar = temizle(metin)
    parcalar = parcala(satirlar)
    terim = ki.terimler()
    terim = f"\nDoğru yazılışı bilinen terimler (yalnızca yazım için; buradaki kişi adlarını konuşmacı ya da sorumlu olarak atama): {terim}" if terim else ""

    notlar = []
    for i, p in enumerate(parcalar, 1):
        durum(f"Not çıkarılıyor: bölüm {i}/{len(parcalar)} ({model})", taban + int((85 - taban) * (i - 1) / len(parcalar)))
        notlar.append(f"### Bölüm {i}\n" + sor(url, model, SISTEM, PARCA_ISTEM.format(i=i, n=len(parcalar), terim=terim, metin=p), durum=durum))

    hedef = not_klasoru(yol)
    os.makedirs(os.path.join(hedef, "kareler"), exist_ok=True)
    secilen, kare_satir = kare_sec(klasor), []
    for j, kare in enumerate(secilen, 1):
        kopya = kucult(kare, os.path.join(hedef, "kareler", os.path.basename(kare)))
        aciklama = ""
        if gorsel:
            durum(f"Ekran kareleri okunuyor: {j}/{len(secilen)} ({gorsel})", 85 + int(7 * (j - 1) / len(secilen)))
            try: aciklama = sor(url, gorsel, SISTEM, KARE_ISTEM, kopya, durum)
            except Exception as e: aciklama = f"(okunamadı: {str(e).splitlines()[0][:120]})"
        kare_satir.append((os.path.basename(kare)[:-4].replace("-", ":"), os.path.basename(kopya), aciklama))

    kare_notu = ", ardından o sırada ekranda görünenlerin açıklamaları" if gorsel and kare_satir else ""
    kare_metin = ("\n\nEKRAN KARELERİ:\n" + "\n".join(f"- [{s}] {a}" for s, _, a in kare_satir)) if kare_notu else ""
    durum(f"Bölüm notları birleştiriliyor ({model})", 92)
    istem = BIRLESTIR_ISTEM.format(kare_notu=kare_notu, notlar="\n\n".join(notlar), kareler=kare_metin)
    icerik = ""
    for deneme in range(2):  # küçük modeller bazen notu yazmak yerine yorum yapar: biçimi denetle
        icerik = re.sub(r"^```(?:markdown)?\s*|\s*```$", "", sor(url, model, SISTEM, istem, durum=durum).strip())
        if icerik.lstrip().startswith("#") and "konuşulan konular" in icerik.lower().replace("İ", "i"): break
        durum(f"Birleştirme beklenen biçimde değil, yeniden deneniyor ({model})", 96)
        istem = ("GÖREV: Aşağıdaki bölüm notlarından TEK bir toplantı notu yaz. Notları değerlendirme, övme ya da "
                 "yorumlama; yalnızca istenen Markdown notu yaz ve ilk satır '# ' ile başlasın.\n\n" + istem)
    else:
        icerik = ("# Toplantı notu (bölüm bölüm)\n\n## Kısa özet\n(Model notları birleştiremedi; bölüm notları aşağıda.)\n\n"
                  "## Konuşulan konular\n\n" + "\n\n".join(notlar))

    icerik = _son_ek(icerik, kare_satir, model, "bu bilgisayarda", yol)
    md, word = _yaz(yol, klasor, ad, icerik, "\n\n".join(notlar), kare_satir, None, hedef)
    sure = round((time.time() - t0) / 60, 1)
    return md, (f"Not hazır: {hedef} ({len(parcalar)} bölüm, {len(kare_satir)} kare, {sure} dk)"
                + ("" if word else " · Word için: pip install python-docx"))


if __name__ == "__main__":
    a = argparse.ArgumentParser(description="Kayıt zip'inden bu bilgisayardaki dil modeliyle toplantı notu çıkarır.")
    a.add_argument("zip", nargs="?", help="kayıt zip'i ya da açılmış klasörü")
    a.add_argument("--model", default=None, help=f"yerleşik model ({', '.join(LLM_MODELLER)}; varsayılan {VARS_MODEL}) ya da sunucudaki model adı")
    a.add_argument("--kareleri-oku", action="store_true", help="ekran karelerini görüntü okuyabilen modelle anlat")
    a.add_argument("--url", default=VARS_URL, help="OpenAI uyumlu sunucu (ör. Ollama http://127.0.0.1:11434); boş = yerleşik model")
    a.add_argument("--whisper", default=None, help="transkript yoksa kullanılacak Whisper modeli")
    a.add_argument("--liste", action="store_true", help="modelleri listele")
    a.add_argument("--servis", choices=["yerel", *CEVRIMICI], default="claude_cli" if shutil.which("claude") else "yerel", help="claude_cli (varsayılan, kuruluysa), codex_cli (terminal aracı, abonelik); claude, openai (API); yerel")
    g = a.parse_args()
    if g.liste or not g.zip:
        for m in modeller(g.url): print(f"{m['ad']:14} {'indirildi' if m['hazir'] else '         '}  {m['aciklama']}")
        sys.exit()
    print(cikar(g.zip, g.model, g.url, g.kareleri_oku, g.whisper, saglayici=g.servis)[1])
