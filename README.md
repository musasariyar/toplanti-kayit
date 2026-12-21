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
Zip, toplantı notu çıkarmak için gereken her şeyi içerir: zaman damgalı transkript (`.txt`, `.srt`), konuşulanların hangi kanaldan geldiği (Ben/Diğerleri) ve o anda ekranda ne paylaşıldığını gösteren kareler. Transkripti ve seçtiğin kareleri bir yapay zeka asistanına ya da kullandığın not aracına verip özet, kararlar ve aksiyon listesi çıkarabilirsin. Kareler, sunumdaki isim ve terimlerle transkriptteki yanlış duyulmuş kelimeleri düzeltmeye de yarar.

Gizli bilgi içeren toplantıları dışarıdaki bir servise vermeden önce kurumunun kurallarını kontrol et.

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
| `kayit_arayuz.py` | Ses kaydedicileri (ortak kod) ve eski Tk penceresi (kullanma) |
| `kayit_windows.py` | Windows'ta komut satırından kayıt: `python kayit_windows.py --liste` |
| `requirements-*.txt` | Sisteme göre Python paketleri; `requirements-gpu.txt` NVIDIA içindir |
