# Toplantı kaydı (Windows, Mac, Linux)

Toplantının sesini (mikrofon ve hoparlör ayrı ayrı) ve aralıklarla ekran görüntüsünü kaydeder. Kayıt bitince
isteğe bağlı olarak yazıya döker ve hepsini tek bir zip'e koyar. Arayüz tarayıcıda açılır: http://127.0.0.1:8765

| Sistem | Ses | Ekran kareleri | Yazıya döküm |
|---|---|---|---|
| Windows | WASAPI (hoparlör loopback, ek sürücü gerekmez) | ffmpeg gdigrab, ekran seçilebilir | faster-whisper: NVIDIA kart varsa GPU, yoksa CPU |
| Mac (Apple Silicon) | ffmpeg avfoundation, sistem sesi için BlackHole 2ch | screencapture | mlx-whisper (Apple GPU) |
| Linux | PulseAudio/PipeWire (hoparlör için "Monitor of …") | ffmpeg x11grab (X11) | faster-whisper: NVIDIA kart varsa GPU, yoksa CPU |

Linux desteği test edilmedi.

## Hızlı başlangıç

### 1. Kodu indir
```bash
git clone <repo-adresi> toplanti-kayit
```
git yoksa GitHub sayfasında **Code → Download ZIP** ile indirip aç.

### 2. Çalıştır
| Sistem | Ne yapılır |
|---|---|
| Windows | `baslat_windows.bat` dosyasına çift tıkla |
| Mac | `baslat_mac.command` dosyasına çift tıkla (ilk seferde sağ tık → Aç) |
| Linux | Terminalde `./baslat_linux.sh` |

İlk çalıştırmada başlatıcı:
1. Klasörde bir Python ortamı (`.venv`) kurar ve gerekli paketleri yükler. Bu birkaç dakika sürer ve yalnızca ilk seferde olur.
2. NVIDIA kart bulursa (`nvidia-smi`) CUDA kütüphanelerini de kurar. Yazıya döküm o zaman ekran kartında yapılır; bu, CPU'dan birkaç kat hızlıdır.
3. Arayüzü tarayıcıda açar.

Başlatıcının penceresi açık kaldığı sürece uygulama çalışır.

### 3. Önkoşullar
- **Python 3.11 veya üstü.**
  - Windows: [python.org](https://www.python.org/downloads/). Kurarken **Add to PATH** kutusunu işaretle.
  - Mac: `brew install python`.
  - Linux: `sudo apt install python3-venv`.
- **ffmpeg.**
  - Windows: `winget install Gyan.FFmpeg`.
  - Mac: `brew install ffmpeg`.
  - Linux: `sudo apt install ffmpeg`.
  - Windows'ta ffmpeg yoksa ses yine kaydedilir, ekran kareleri alınmaz.
- **Mac'te sistem sesi için:** BlackHole 2ch ve onu içeren bir **Multi-Output Device** gerekir. Zoom ya da Teams'in hoparlörü bu cihaz olmalı.
  - İlk kayıtta macOS mikrofon izni ister; ekran kaydı seçildiyse ekran kaydı izni de ister. İzni Terminal'e ver.
- **NVIDIA GPU:** Güncel NVIDIA sürücüsü yeterli. CUDA Toolkit kurmaya gerek yok; gerekli kütüphaneleri başlatıcı pip ile kurar.

## Modeller
Varsayılan model **large-v3**; en doğru sonucu verir. Arayüzden large-v3-turbo, medium ve small da seçilebilir.

- Seçilen model bilgisayarda yoksa **ilk yazıya dökümde bir kez otomatik indirilir**. Boyutları: large-v3 yaklaşık 3 GB, turbo 1,6 GB, medium 1,5 GB, small 0,5 GB. Sonraki kullanımlarda internet gerekmez.
- **Windows ve Linux:**
  - Modeller `modeller/<ad>/` klasörüne iner.
  - Taşınabilir paketin içindeysen paketin `modeller/` klasörü kullanılır (`ToplantiKaydi\modeller`).
  - İnternet yoksa ya da indirme engelliyse, model klasörünü başka bir bilgisayardan aynı yere kopyalaman yeterli. Örneğin `modeller/large-v3/model.bin` dosyası ve yanındaki json dosyaları.
- **Mac:** mlx modelleri Hugging Face önbelleğine (`~/.cache/huggingface`) iner.

## Kurulumsuz Windows paketi (internetsiz ya da kısıtlı bilgisayarlar)
Python, ffmpeg ve modeller dahil, kurulum gerektirmeyen bir klasör düzeni de kullanılabilir (`ToplantiKaydi\`):

```
ToplantiKaydi\
  python\      taşınabilir Python ve paketleri
  ffmpeg\
  modeller\    large-v3, large-v3-turbo, medium, small
  uygulama\    bu repo
  Baslat.bat
```

Paketin içindeki `uygulama\` klasörü bu repodur. Paket büyük olduğu için repoya konmadı; Python'un "embeddable" sürümü, ffmpeg ve modeller elle bu düzende bir araya getirilir.

- **Çalıştırmak için:** `Baslat.bat`. Ya da `uygulama\baslat_windows.bat`; bu dosya paketin Python'unu ve ffmpeg'ini kendisi bulur.
- **Kodu güncellemek için:**
  ```bash
  cd ToplantiKaydi\uygulama
  git pull
  ```

## Arayüzde seçilenler
- **Mikrofon (ben)** ve **hoparlör / sistem sesi (diğerleri)**: çubuklar sesi canlı gösterir. Yazıya döküm kayıt sırasında yapılmaz.
- **Ekran görüntüsü**: hangi ekran ve kaç saniyede bir. Kareler `kareler/SS-DD-ss.jpg` (saat) adıyla kaydedilir.
- **Kayıt bitince**:
  - *Zip hazırla*: `<Zip klasörü>/YYYY-MM-DD HH-MM-SS.zip` oluşur. İçinde şunlar var:
    - `-diger.wav` ve `-ben.wav` ses dosyaları
    - `kareler/`
    - `kayit_log.json`
    - Yazıya döküm burada yapıldıysa `.txt` (`[SS:DD:ss] Ben/Diğerleri: …`) ve `.srt`
  - *Kuyruk klasörüne bırak* (Mac): sesler tek `.mkv` olarak bir klasöre konur; o klasörü izleyen kendi betiğin işleyebilir.
  - *Kayıt sonrası komutu çalıştır* (Mac): uygulama klasöründeki `sonra_komut.txt` (ya da `TOPLANTI_SONRASI_KOMUT` ortam değişkeni) içindeki komut çalıştırılır; `{dosya}` kayıt dosyasının yoluyla değiştirilir. Örnek: `python not_cikar.py {dosya}`. Bu dosya kişiye özel olduğu için repoya girmez.
- **Yazıya döküm**: *Sonra* (zip'e yalnızca ses ve kareler girer) ya da *Bu bilgisayarda* (kayıt bitince).
- **Terim listesi (isteğe bağlı):** Uygulamanın yanına ya da bir üst klasöre konan `terimler.txt`, Whisper'a ipucu olarak verilir. Ürün ve kişi adları gibi yanlış duyulan terimler için kullanılır. Kişiye özel olduğu için repoya girmez.

## Kayıttan toplantı notuna
Arayüzün **Notlar** sekmesinde zip klasöründeki kayıtlar listelenir; bir ya da birkaç kayıt seçilir ve notu kimin çıkaracağı belirlenir. İlerleme yüzde olarak görünür. Kayıt sekmesinde "Kayıt bitince notu da çıkar" seçilirse not kayıttan hemen sonra çıkarılır. Not, zip'in yanındaki `<ad>_not/` klasörüne yazılır:
- `<ad>.md` ve `<ad>.docx`: özet, konuşulan konular (saatli), kararlar, aksiyon tablosu, açık sorular, ekran kareleri
- `<ad>-transkript.txt`, `kareler/` (ekranın belirgin değiştiği en fazla 8 kare)

Varsayılan akış: sesler bu bilgisayarda Whisper `large-v3` ile yazıya dökülür, not Claude Code ile çıkarılır (`claude` kurulu değilse yerleşik modele düşer). Seçimler arayüzde değiştirilebilir ve `ayarlar.json`'da saklanır. Zip'te transkript yoksa sesler önce Whisper ile yazıya dökülür. Komut satırından da çalışır:
```bash
python not_cikar.py "<kayıt>.zip" --model gemma3-4b --kareleri-oku
python not_cikar.py "<kayıt>.zip" --servis claude
python not_cikar.py --liste
```

| Seçenek | Ne olur | İnternet |
|---|---|---|
| **Bu bilgisayar** | Yerleşik dil modeli. Mac'te mlx-lm (Apple GPU), Windows ve Linux'ta llama.cpp (NVIDIA kart varsa GPU, yoksa CPU). Transkript parçalara bölünür, her parçanın notu alınıp birleştirilir. | Yalnızca ilk kullanımda model ve paket inerken |
| **Yerel sunucu** | Ollama, LM Studio ya da OpenAI uyumlu başka bir sunucu; adresi ve modeli sen verirsin. | Hayır |
| **Claude** / **ChatGPT** (API) | Transkriptin tamamı ve seçilen ekran kareleri tek istekte servise gönderilir. Veri bilgisayardan çıkar. | Evet, API anahtarı gerekir (kullanım başına ücret) |
| **Claude Code** (varsayılan, kuruluysa) / **Codex** (abonelik) | Bilgisayarda kurulu ve giriş yapılmış `claude` ya da `codex` komutu çalıştırılır; transkript ve kareler ona verilir. API anahtarı gerekmez, abonelik kotasından düşer. | Evet |

### Yerleşik modeller
| Model | Boyut | Not |
|---|---|---|
| `gemma3-4b` | ~3,3 GB | 8 GB RAM'e uygun; Mac'te ekran karelerini de okur (12 GB altı bellekte varsayılan) |
| `qwen2.5-3b` | ~2,0 GB | en hızlı, en zayıf |
| `qwen2.5-7b` | ~4,7 GB | dengeli; 16 GB RAM önerilir (12 GB ve üstünde varsayılan) |
| `gemma3-12b` | ~8,1 GB | daha iyi Türkçe; 16 GB+ RAM |
| `qwen2.5-14b` | ~9,0 GB | en iyi yerel sonuç; 24 GB+ RAM ya da NVIDIA kart |

- Seçilen model yoksa **ilk kullanımda bir kez** Hugging Face'ten iner; gerekli paket (`mlx-lm`, `mlx-vlm` ya da `llama-cpp-python`) de o an pip ile kurulur. Sonraki kullanımlar çevrimdışıdır.
- Windows ve Linux'ta GGUF dosyaları `modeller/llm/` klasörüne iner (taşınabilir pakette `ToplantiKaydi\modeller\llm`). İnternetsiz bilgisayara bu klasör kopyalanabilir. Mac'te modeller `~/.cache/huggingface` altındadır.
- Yerel modeller özet çıkarmada idare eder ama isim ve terim düzeltmede, kimin ne dediğini anlamada büyük çevrimiçi modellerin gerisinde kalır. `terimler.txt` burada da ipucu olarak kullanılır.

### Çevrimiçi servisler
- **Claude:** `ANTHROPIC_API_KEY` ortam değişkeni, `ant auth login` ile açılmış oturum ya da arayüze girilen anahtar. Modeller: `claude-opus-5-5` (varsayılan), `claude-sonnet-5-5`, `claude-haiku-5-5`, `claude-fable-5-2`.
- **ChatGPT:** `OPENAI_API_KEY` ya da arayüze girilen anahtar. Modeller: `gpt-5` (varsayılan), `gpt-5-mini`, `gpt-4.1`.
- Listede olmayan bir model adı da arayüze elle yazılabilir.
- Arayüze girilen anahtar yalnızca bu bilgisayardaki `ayarlar.json` dosyasına yazılır (repoya girmez).
- Gizli bilgi içeren toplantıları dışarıdaki bir servise göndermeden önce kurumunun kurallarını kontrol et; emin değilsen **Bu bilgisayar** seçeneğini kullan.

### Terminal araçları (abonelik)
- **Claude Code:** `claude` kurulu olmalı ve `claude auth login` ile giriş yapılmış olmalı. Model: `opus` (varsayılan), `sonnet`, `haiku`.
- **Codex:** `npm i -g @openai/codex` ve `codex login` (ChatGPT hesabı). Model: Codex'te seçili olan (`~/.codex/config.toml`); başka bir ad elle yazılabilir.
- Araç ekran karelerini kendisi açıp okur (en fazla 40 kare; diğer seçeneklerde 8). Ses doğrudan verilmez; önce Whisper ile yazıya dökülür.

### Modellerin karşılaştırması
Aynı kayıtla ölçüldü: 1,5 saatlik Türkçe teknik toplantı, ~100 bin karakter (~30 bin token) saatli transkript, 3 ekran karesi. Bilgisayar: Apple M1, 8 GB RAM. Puan, aynı kayıttan elle düzenlenmiş bir notla karşılaştırılarak verildi (10 üzerinden; kapsam, doğruluk, yapı).

| Model | Nerede | Bağlam (kullanılan / en fazla) | Süre | Puan | Gözlem |
|---|---|---|---|---|---|
| Claude Code `opus` | abonelik | tüm transkript tek seferde / 1M token | ~1 dk | **9** | Konuların hepsi, doğru terimler, ekran karelerindeki metin nota işlenmiş; emin olmadığı yerde "(belirsiz)" diyor. |
| Codex (varsayılan model) | abonelik | tüm transkript tek seferde / model sınırı | ~1,5 dk | **8,5** | Konuların hepsi, çok ayrıntılı ve temkinli; Claude'a göre uzun ve tekrarlı, isimleri vermekten kaçınıyor. |
| `qwen2.5-7b` | bu bilgisayar | ~9 bin karakterlik 11 parça / 32K token | ~20 dk | **3,5** | Ana konuları yakalıyor ama yüzeysel; sorumlulara rastgele isim atıyor, terimleri bozuyor. |
| `gemma3-4b` | bu bilgisayar | ~9 bin karakterlik 11 parça / 128K token | ~18 dk | **2,5** | Ekran karelerini kabaca okuyor; notun yalnızca ilk bölümleri dolu, listelerde tekrar döngüsü. |
| `qwen2.5-3b` | bu bilgisayar | ~9 bin karakterlik 11 parça / 32K token | ~9 dk | **1** | Kullanılamaz: transkripti tekrar ediyor, özet yok. |

Aynı kayıt şirket Windows dizüstüsünde (yalnızca CPU, GPU yok, taşınabilir paket) de çalıştırıldı:

| Model | Süre | Not uzunluğu | Puan | Gözlem |
|---|---|---|---|---|
| Claude Code `opus` | ~2 dk | ~20 bin karakter | **9** | Mac'teki sonuçla aynı kalitede; 17 konu başlığı, ekran karesindeki belge maddelenmiş. |
| `qwen2.5-7b` (llama.cpp, CPU) | ~57 dk | ~3,2 bin karakter | **4** | Ana konu (1G/10G case, uplink, VDS, import) yakalanmış, açık sorular listesi işe yarar; terimler bozuk ("teknik teyze"), sorumlular uydurma. |
| `gemma3-4b` (llama.cpp, CPU) | ~58 dk | ~2,8 bin karakter | **2** | Tarih yanlış (2023), ana konu (1G/10G) yok, toplantıda olmayan kişilere aksiyon atanmış, "HGX" gibi uydurma terimler. |

GPU'suz Windows'ta yerel modeller bir saate yakın sürüyor ve Claude'un notunun yedide biri kadar kısa bir taslak çıkarıyor; bu bilgisayarlarda da Claude Code önerilir.

Süreler model indirme süresi hariçtir. `gemma3-12b` ve `qwen2.5-14b` 8 GB belleğe sığmadığı için ölçülmedi; 16 GB+ bellekte yerel sonucun belirgin iyileşmesi beklenir.

Yerel modeller küçük bağlamla (bellek sınırı yüzünden) parça parça çalışır; parçalar arası bağlantıyı kaçırır ve kimin ne dediğini karıştırır. Önerilen kullanım:
- **Veri dışarı çıkmamalıysa:** yerel model kaba bir taslak çıkarır, notu sonradan elle (ya da güvenilir bir ortamda) düzenle.
- **Kaliteli not gerekiyorsa:** Claude Code ya da Codex seçeneği; abonelikle ek ücret yok.

### Ekran kaydı videolarından not
Notlar sekmesindeki **Video klasörü** alanına ekran kayıtlarının klasörünü yaz (ör. OBS, Zoom, Teams kayıtları: mp4, mkv, mov, avi, webm, wmv). Videolar kayıt listesinde 🎬 ile görünür; tek tek ya da "başka bir zip, video ya da klasör" alanına klasör yazılarak hepsi birden sıraya alınır.
- Videodan ses (16 kHz) ve 10 saniyede bir ekran karesi çıkarılır; benzer kareler elenir. Ses Whisper ile yazıya dökülür, not seçilen servisle çıkarılır.
- Başlangıç saati dosya adından okunur (`2026-12-21 10-02-49.mp4`, `2026-12-21_10-02-49`, `20261221 100249` gibi); yoksa dosya tarihinden hesaplanır.
- Not videonun yanına değil **zip klasörüne** `<video adı>_not` olarak yazılır; böylece eşitleme betikleri kayıt notlarıyla aynı yoldan taşır.

### Notu arşive otomatik yerleştirme
- Kayıt sekmesindeki **Konu** alanı (isteğe bağlı) `kayit_log.json`'a, not çıkınca da `<kayıt>_not/meta.json`'a yazılır (konu, başlangıç, bitiş).
- `ayarlar.json`'a `"not_sonra_komut": "<komut>"` eklenirse her not bittiğinde bu komut not klasörünün yoluyla çalıştırılır. Notu kendi klasör düzenine taşıyan, Word/özet üreten ya da başka bir yere eşitleyen bir betik bağlamak için kullanılır.

## Günlük (karşılaştırma için)
Her kaydın bilgileri zip içindeki `kayit_log.json` dosyasına ve `kayit_gunlugu.jsonl` dosyasına yazılır:
- bilgisayar, işlemci ve bellek
- seçilen cihazlar
- kayıt ve ses süreleri, başlama gecikmesi, kare sayısı
- motor ve model (`faster-whisper (NVIDIA GPU float16)` / `(CPU int8)` / `mlx_whisper`)
- model yükleme ve yazıya döküm süreleri
- `hiz_kati`: ses süresinin döküm süresine oranı; 1'den büyükse döküm gerçek zamandan hızlıdır
- zip boyutu

## Dosyalar
| Dosya | Ne yapar |
|---|---|
| `baslat_windows.bat`, `baslat_mac.command`, `baslat_linux.sh` | Başlatıcılar (ilk seferde ortamı kurar) |
| `kayit_web.py` + `kayit_web.html` | Tarayıcı arayüzü ve sunucu |
| `kayit_islem.py` | Ekran kareleri, yazıya döküm, model indirme, zip ve günlük |
| `kiyas.py` | aynı kayıttan farklı modellerle not çıkarıp süre ve çıktıyı karşılaştırır |
| `not_cikar.py` | Zip'ten toplantı notu: yerleşik model, yerel sunucu ya da Claude / ChatGPT |
| `kayit_arayuz.py` | Ses kaydedicileri (ortak kod) ve eski Tk penceresi (kullanma) |
| `kayit_windows.py` | Windows'ta komut satırından kayıt: `python kayit_windows.py --liste` |
| `requirements-*.txt` | Sisteme göre Python paketleri; `requirements-gpu.txt` NVIDIA içindir |
