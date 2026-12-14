<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/hero-dark.png">
    <img alt="Kotanizer — Windows için yerel öncelikli belge düzenleyici ve dönüştürücü" src="docs/screenshots/hero-light.png" width="100%">
  </picture>
</p>

<p align="center">
  <b>Türkçe</b> · <a href="README.en.md">English</a>
</p>

<p align="center">
  <a href="https://github.com/tilikumotp/Kotanizer/releases"><b>İndir</b></a> ·
  <a href="#ekran-görüntüleri">Ekran Görüntüleri</a> ·
  <a href="#nasıl-çalışır">Nasıl Çalışır</a> ·
  <a href="#kaynaktan-derleme">Kaynaktan Derleme</a> ·
  <a href="docs/ARCHITECTURE.md">Mimari</a>
</p>

<p align="center">
  <img alt="Windows 10 ve 11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0B0F19?style=flat-square&logo=windows11&logoColor=38BDF8">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/React-18-61DAFB?style=flat-square&logo=react&logoColor=0B0F19">
  <img alt="Çevrimdışı çalışır" src="https://img.shields.io/badge/Runs-offline-22C55E?style=flat-square">
  <img alt="MIT lisansı" src="https://img.shields.io/badge/License-MIT-6366F1?style=flat-square">
  <a href="https://github.com/tilikumotp/Kotanizer/actions/workflows/ci.yml"><img alt="CI durumu" src="https://github.com/tilikumotp/Kotanizer/actions/workflows/ci.yml/badge.svg"></a>
</p>

Kotanizer, klasörlerine sığmayan ders malzemesi için bir Windows masaüstü
uygulaması. Bir klasördeki PDF, DOCX, PPTX, Markdown ve metin dosyalarını okur;
konularına göre gruplar, çalışma sırası önerir, yinelenen sürümleri ve eksik
adımları işaretler, formatlar arasında dönüştürür ve sıralı bir seti tek bir
çalışma kitabına derleyebilir.

Her dosya taşıma işlemi önce kuru çalıştırma planı olarak hazırlanır, SHA-256 ile
doğrulanır ve tek bir batch olarak geri alınabilir. Belgeler ve türetilmiş veriler
cihazdan çıkmaz.

## Ekran Görüntüleri

<table>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/polished-main.png" alt="Akıllı Düzenleyici, açık tema">
      <p align="center"><sub><b>Akıllı Düzenleyici</b> — klasörü seç, tara, önerilen grupları incele</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/polished-dark.png" alt="Akıllı Düzenleyici, karanlık tema">
      <p align="center"><sub>Aynı çalışma alanı, karanlık tema</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/polished-library.png" alt="Kitaplık arama sonuçları">
      <p align="center"><sub><b>Kitaplık</b> — tam metin, anlamsal ve hibrit arama</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/polished-convert.png" alt="Belge Dönüştürücü">
      <p align="center"><sub><b>Belge Dönüştürücü</b> — tekil dönüştürme ve çalışma kitabı derleme</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/polished-history.png" alt="Geri alma destekli işlem geçmişi">
      <p align="center"><sub><b>İşlem Geçmişi</b> — uygulanan her batch, tek tıkla geri alınabilir</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/polished-modal-dark.png" alt="Klasör seçici">
      <p align="center"><sub><b>Klasör seçici</b> — sürücüler, hızlı erişim ve klasör içi filtreleme</sub></p>
    </td>
  </tr>
</table>

## İndir

| Dosya | Boyut | Not |
| --- | --- | --- |
| [`Kotanizer-Setup.exe`](https://github.com/tilikumotp/Kotanizer/releases) | 341,8 MB | Kullanıcı bazlı kurulum (Inno Setup) |
| [`Kotanizer-Windows-x64.zip`](https://github.com/tilikumotp/Kotanizer/releases) | 364,3 MB | Taşınabilir; arşivi aç ve `Kotanizer.exe` çalıştır |

Gereksinimler: Windows 10 veya 11, 64-bit ve Microsoft Edge WebView2 çalışma
zamanı (genellikle Windows 10/11 ile kurulu gelir; yoksa Microsoft'tan ücretsiz
kurulabilir). Microsoft Word isteğe bağlıdır ve yalnızca en yüksek sadakatli
DOCX → PDF yolunda kullanılır. Her iki paket de
Model2Vec gömme modelini içerir; anlamsal arama ve kümeleme kutudan çıktığı gibi
çalışır.

> [!WARNING]
> Kurulumcu kod imzalı değil. Windows, ilk çalıştırmada *Windows protected your
> PC* uyarısını gösterir. **More info → Run anyway** seçeneğini kullan ve indirdiğin
> dosyayı [sürüm notlarındaki](docs/RELEASE_NOTES_v1.0.0.md) SHA-256 değeriyle
> karşılaştır.

## Neler yapar

**Akıllı Düzenleyici.** Klasörü alt klasörleriyle tarar, her belgeyi tek bir ortak
AST'ye ayrıştırır, metni yerelde gömer ve korpusu konularına göre kümelendirir.
Klasör adları malzemenin kendi başlıklarından üretilir. Mevcut klasörler sıfırdan
yeniden kurulmak yerine başlangıç noktası olarak korunabilir.

**Çalışma sırası ve eksikler.** Her konu içinde ağırlıklı yönlü bir graf,
belgeleri açık ders numaralandırması, kavram örtüşmesi ve karmaşıklık sinyalleriyle
başlangıçtan ileri seviyeye sıralar. Arayüz, çıkarılan eksikleri ve sıralamanın
arkasındaki kenar ağırlıklarını gösterir.

**Yinelenenler.** Birbirine çok yakın dosyalar gömme benzerliği ve paragraf
düzeyinde örtüşmeyle eşleştirilir; hangi sürümün tutulacağı önerilir.

**Kitaplık.** Kalıcı korpus üzerinde Türkçe harf katlamalı tam metin arama (SQLite
FTS5 BM25), anlamsal arama ve ikisinin hibrit reciprocal-rank birleşimi.

**Dönüştürücü ve derleyici.** Girdi: PDF, DOCX, PPTX, Markdown, TXT. Çıktı: PDF,
DOCX, Markdown, HTML, TXT. Sıralı bir set, Word'de güncellenebilir içindekiler
alanı veya bağlantılı PDF ana hatlarıyla tek bir çalışma kitabına derlenebilir.

**Geri alınabilir dosya işlemleri.** Planlayıcı her yolu seçilen kökün altına
çözer, hash'leri doğrular, çakışmaları reddeder ve incelenebilir bir ağaç döner.
Uygulama, her dosyayı atomik yeniden adlandırmadan hemen önce yeniden doğrular.
Batch'ler SQLite'a kaydedilir ve LIFO sırasıyla geri alınabilir; tek tek taşımalar
uygulanmadan önce işaretten çıkarılabilir.

## Nasıl çalışır

```
klasör seç  →  tara ve ayrıştır  →  göm ve kümelendir  →  incele  →  kuru plan  →  uygula  |  geri al
```

1. **Tara.** Desteklenen belgeler dörder dörder ayrıştırılır. Okunamayan dosyalar
   taramayı durdurmaz; loglanır ve atlanır.
2. **Analiz et.** Vektörler yapı, giriş paragrafları ve gövde metninden üretilir;
   ardından HDBSCAN (küçük setlerde agglomerative kümeleme) ile gruplanır. Ön
   koşul kenarları ve yinelenen çiftler aynı geçişte hesaplanır.
3. **İncele.** Grupları yeniden adlandır, belgeleri sırala, dosyaları yerinde
   sabitle, taşımaları uzantı veya anahtar sözcükle filtrele, hangi yinelenen
   sürümün kalacağını seç.
4. **Uygula veya geri al.** Kuru çalıştırma planı onaylanana kadar dosya
   sistemine hiçbir şey dokunmaz. Her işlem hash ile kontrol edilir ve kaydedilir.

Algoritmalar, parametreleri ve API yüzeyi
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) dosyasında (İngilizce) belgelenmiştir.

## Gizlilik ve güvenlik

* Servis yalnızca loopback'e bağlanır. `TrustedHostMiddleware` yalnızca
  `127.0.0.1` ve `localhost` ana bilgisayar adlarını kabul eder; bu, başka bir
  alan adındaki sayfanın DNS rebinding ile erişmesini kapatır.
* `/api/open-file` yalnızca belge, görsel ve `.html` uzantılarını açar; yerel API
  rastgele çalıştırılabilir dosya başlatmak için kullanılamaz.
* Hiçbir belge, gömme vektörü veya sorgu bir yere yüklenmez; telemetri yoktur.
* Tek ağ erişimi, v3 OCR yolunun ilk kez ihtiyaç duyduğunda Türkçe OCR tanıma
  modelini (~73 MB, ModelScope) bir kez indirmesidir. `OCR_ALLOW_DOWNLOAD=0`
  ayarı bu indirmeyi yasaklar ve OCR'ı tamamen çevrimdışı tutar.

## Kaynaktan derleme

Gereksinimler: 64-bit Python 3.11+ ve Node.js 20.19+ veya 22.12+.

> **Not:** Aşağıdaki `py -3.11` yerine yüklü başka bir 3.11+ sürümünü
> kullanabilirsiniz (örn. `py -3.12`, `py -3.13` veya `python -m venv .venv`).

```powershell
git clone https://github.com/tilikumotp/Kotanizer.git
cd Kotanizer
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend
npm install
npm run build
cd ..
.\.venv\Scripts\python.exe backend\run_desktop.py
```

Başlatıcı FastAPI'yi `127.0.0.1:8765` üzerinde ayağa kaldırır ve derlenmiş React
arayüzünü yerel bir `pywebview` penceresinde açar. Arayüz geliştirmesi için
`backend` içinden `python run_desktop.py`, `frontend` içinden `npm run dev`
çalıştırın; Vite API ve WebSocket isteklerini yönlendirir.
`python run_desktop.py --browser` pywebview yerine sistem tarayıcısını kullanır.
`frontend/dist` içindeki üretim dosyaları FastAPI tarafından sunulur.

Testler `backend/tests` altındadır. Geliştirme bağımlılıkları (pytest dahil) için:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest backend\tests -q
```

Frontend tarafında:

```powershell
cd frontend
npm run lint
npm test
npm run build
cd ..
```

Push ve pull request'lerde aynı kontroller GitHub Actions üzerinde koşar
([CI durumu](https://github.com/tilikumotp/Kotanizer/actions/workflows/ci.yml)).
Katkı kuralları için [CONTRIBUTING.md](CONTRIBUTING.md) dosyasına bakın.

### Kurulumcuyu derle

Paketleme betiği arayüzü derler, `packaging/Kotanizer.spec` ile PyInstaller
çalıştırır, `packaging/output/Kotanizer-Setup.exe` kurulumcusunu ve aynı
derlemeden `packaging/output/Kotanizer-Windows-x64.zip` taşınabilir arşivini
üretir. Betik [Inno Setup 6](https://jrsoftware.org/isinfo.php) gerektirir.

```powershell
.\.venv\Scripts\python.exe packaging\build_package.py
```

README görselleri de aynı yolla üretilir:

```powershell
.\.venv\Scripts\python.exe packaging\generate_icon.py
.\.venv\Scripts\python.exe packaging\generate_brand_assets.py
```

## Yapılandırma

Uygulama yapılandırma olmadan çalışır. Varsayılanları değiştirmek için
`KOTANIZER_` önekli ortam değişkenlerini tanımlayın veya bir `.env` dosyasına
yazın.

<details>
<summary><b>Ortam değişkenleri</b></summary>

| Ad | Varsayılan | Anlamı |
| --- | --- | --- |
| `DATA_DIR` | `%LOCALAPPDATA%\Kotanizer` | Yerel veritabanı ve model dizini |
| `DATABASE_PATH` | `<DATA_DIR>\kotanizer.sqlite3` | SQLite yolunu geçersiz kılar |
| `MODEL_ID` | `intfloat/multilingual-e5-small` | ONNX dışa aktarımıyla eşleşen tokenizer model kimliği |
| `ONNX_MODEL_PATH` | varsa `<DATA_DIR>\models\model.onnx` | Yerel token-gömme ONNX modeli |
| `ENABLE_LLM_TIEBREAKER` | `false` | Yerel, JSON kısıtlı sıralama eşitliği çözümünü açar |
| `OLLAMA_BASE_URL` | tanımsız | Yerel OpenAI uyumlu uç nokta, ör. `http://127.0.0.1:11434/v1` |
| `OLLAMA_MODEL` | `qwen2.5:3b` | Ollama veya llama.cpp tarafından sunulan model |
| `OCR_MAX_PAGES` | `15` | Taranmış PDF OCR sayfa sınırı (`0` OCR'ı kapatır) |
| `OCR_DPI` | `150` | OCR geri dönüşünün raster geçişinde DPI |
| `OCR_LANG` | `tr` | RapidOCR tanıma dili; `tr`, PP-OCRv6 medium yolunu seçer |
| `OCR_PREPROCESS` | `true` | OCR rasterlarından önce gri ton + yüzdelik otomatik kontrast |
| `OCR_BLANK_SKIP` | `true` | Neredeyse boş sayfalarda OCR'ı atlar (mürekkep oranı %0,4 altı) |
| `OCR_ENGINE` | `auto` | `auto`, `rapidocr` (v3 paketi) veya `legacy` (yalnızca ç/en) |
| `OCR_ALLOW_DOWNLOAD` | `true` | Tek seferlik Türkçe OCR modeli indirmesine izin verir |
| `FIGURES_MIN_SIDE` | `96` | Kısa kenarı bunun altında olan görseller çıkarılır |
| `FIGURES_MAX_PER_DOC` | `100` | Belge başına tutulan en fazla görsel (en büyükten başlayarak) |
| `FIGURES_REPEAT_RATIO` | `0.4` | Sayfaların bu oranından fazlasında tekrar eden görseller logo/filigran sayılır |

</details>

ONNX dosyası ve eşleşen tokenizer yerelde bulunduğunda Windows önce
`DmlExecutionProvider` başlatır (DirectML destekli NVIDIA, AMD ve Intel GPU'larla
çalışır), ardından `CPUExecutionProvider`'a düşer. ONNX varlıkları yoksa
deterministik bir hashing vektörleştirici hattı çalışır durumda tutar; bu sözcüksel
bir geri dönüştür, çok dilli nöral gömmelerle eşdeğer değildir ve INFO
seviyesinde bir kez bildirilir. Seçilen sağlayıcı, analiz tamamlandı WebSocket
olayıyla birlikte gönderilir.

## Proje düzeni

```
backend/
  app/
    main.py          FastAPI rotaları, WebSocket ilerlemesi, lifespan
    models/          Belge AST'si ve API şemaları
    parsers/         PDF, DOCX, PPTX, Markdown ve metin ayrıştırıcıları
    intelligence/    Gömmeler, kümeleme, sıralama, eksik ve yinelenen tespiti
    filesystem/      Planlayıcı, işlem yöneticisi, geri alma
    converters/      Format dönüştürücüleri ve çalışma kitabı derleyicisi
    database/        SQLite şeması, repository, FTS5 projeksiyonu
  tests/
  models/model2vec/  Paketlenmiş statik gömme modeli
frontend/
  src/               React arayüzü (Vite)
packaging/           PyInstaller spec, Inno Setup betiği, görsel üreticileri
docs/                Mimari, sürüm notları, ekran görüntüleri, kullanılabilirlik raporu
```

## Dokümantasyon

* [Mimari](docs/ARCHITECTURE.md) — AST, kümeleme, sıralama, işlemler ve yerel API (İngilizce)
* [Sürüm notları v1.0.0](docs/RELEASE_NOTES_v1.0.0.md) — dosyalar, SHA-256 ve SmartScreen notları (İngilizce)
* [Test rehberi](docs/TESTING.md) — kurulum, denenecek akışlar ve log konumu
* [Kullanılabilirlik raporu](docs/KULLANILABILIRLIK_RAPORU.md) — gerçek korpus koşusunun bulguları
* [Değişiklikler](CHANGES.md) — uygulama geçmişi
* [Katkı Rehberi](CONTRIBUTING.md) — geliştirme ortamı, testler ve PR kuralları
* [Güvenlik Politikası](SECURITY.md) — desteklenen sürümler ve açık bildirimi

## Bilinen sınırlar

* Yalnızca Windows: arayüz kabuğu `pywebview`, Word COM ve yerel shell
  entegrasyonu kullanır.
* Kurulumcu imzasız olduğu için SmartScreen ilk çalıştırmada uyarır.
* OCR, varsayılan olarak belge başına en fazla 15 taranmış sayfa okur; taranmış
  kitapların tamamı için `OCR_MAX_PAGES` artırılmalıdır.
* Kümeleme ve sıralama, incelenebilir sezgisel yöntemlerdir; garanti değildir.
  Doğrulanan 464 belgelik korpusta 35 grup üretildi ancak silhouette skorları
  düşük kaldı; etiketli bir değerlendirme seti hâlâ yok.
* Tarama, analiz ve kuru çalıştırma planı gerçek 464 belgelik korpusta doğrulandı.
  Büyük bir batch'in uygulanması ve geri alınması testlerle kapsanıyor ancak aynı
  korpusta uçtan uca denenmedi.

## Lisans

MIT — bkz. [LICENSE](LICENSE).
