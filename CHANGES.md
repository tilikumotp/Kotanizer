# Kotanizer — Change Log

## 2026-12-14 — Herkese açık yayın + repo yenileme

* **Yayın:** Repo public'e açıldı; v1.0.0 release'ine `Kotanizer-Setup.exe` ve
  taşınabilir zip yüklendi (SHA-256 değerleri release notlarıyla doğrulandı).
* **CI:** `.github/workflows/ci.yml` — Windows'ta backend testleri (Python 3.11),
  Ubuntu'da frontend lint/test/build; push ve PR'larda otomatik koşuyor.
* **Geliştirme:** `backend/requirements-dev.txt` (pytest dahil) eklendi;
  `CONTRIBUTING.md`, `SECURITY.md`, PR şablonu ve özellik isteği şablonu açıldı.
* **README:** CI rozeti, WebView2 gereksinimi, Python sürüm seçimi notu;
  ekran görüntüsü tablosuna Kitaplık ve Belge Dönüştürücü eklendi.
* **Ekran görüntüleri:** `packaging/capture_screenshots.py` ile gerçek arayüzden
  yeniden çekildi (1600×900, analiz edilmiş Türkçe korpus, nötr dosya yolları).
* **Sürüm eşitleme:** frontend `package.json` sürümü `1.0.0` yapıldı.

## 2026-11-19 — GitHub sürümü: güvenlik sertleştirmesi ve ürün sayfası

* **Güvenlik:** `TrustedHostMiddleware` yalnızca `127.0.0.1`, `localhost` ve
  `testserver` ana bilgisayar adlarını kabul eder (DNS rebinding koruması).
  `/api/open-file` artık belge, görsel ve `.html` uzantılarıyla sınırlı;
  `os.startfile` üzerinden rastgele çalıştırılabilir dosya açılamaz. İkisi için
  regresyon testi eklendi.
* **Dokümantasyon dürüstlüğü:** Tek seferlik Türkçe OCR modeli indirmesi
  belgelendi; PCA ve `min_cluster_size=3` gerçek değerleriyle yazıldı; Pandoc'un
  yalnızca HTML çıktısında ve isteğe bağlı olduğu netleştirildi.
* **README:** Ürün sayfası olarak yeniden yazıldı (karanlık/açık banner, rozetler,
  ekran görüntüleri, indirme tablosu, gizlilik, derleme, yapılandırma, proje
  düzeni, bilinen sınırlar). Türkçe ana sayfa `README.md`, İngilizce sürüm
  `README.en.md`; iki dosya karşılıklı dil bağlantısı taşır. Algoritma ve API
  ayrıntıları `docs/ARCHITECTURE.md` dosyasına taşındı.
* **Marka görselleri:** `packaging/generate_brand_assets.py` uygulama ikonunun
  geometrisinden banner, logo ve sosyal önizleme üretir.
* **Test rehberi:** `docs/TESTING.md` — kurulum, denenecek akışlar, log konumu ve
  kopya klasörde geri alma testi.
* **Paketleme:** Kurulumcu ve taşınabilir arşiv artık tek derlemeden üretiliyor;
  `build_package.py` arayüzü her zaman yeniden derliyor ve iki dosyanın SHA-256
  değerini birlikte yazdırıyor. Sürüm `0.1.0` → `1.0.0`, kurulumcudaki proje
  adresi doğru repo'ya çevrildi.

## 2026-11-12 — Otomatik düzenleyici: ders-serisi kümeler ve isimlandırma düzeltmesi

Gerçek bir AÖF (Anadolu Üniversitesi Açıköğretim) klasöründe otomatik düzenleme
anlamsız klasör adları üretti ("açıklayabilme", "özelliklerini", "gen muh",
"Anadolu Üniversitesi Açıköğretim Sistemi") ve farklı derslerin ünite dosyalarını
tek klasörde birleştirdi. Kök nedenler ve düzeltmeler (`backend/app/intelligence/clusterer.py`):

### Kök nedenler

* **PDF üst veri başlığı zehirlenmesi:** AÖF ders kitabı PDF'lerinin metadata
  başlıklarına öğrenme hedefi cümleleri sızmış ("...açıklayabilme 2"), kimisi de
  "gen_muh_01" gibi dosya içi etiketler ya da "Anadolu Üniversitesi Açıköğretim
  Sistemi" kapak metni taşıyordu. `_phrase_name` başlıklardaki ortak fraseyi
  seçince bu çöp değerler klasör adı oldu; "gen muh" ise `gen_muh_01`
  başlığındaki "gen" + "muh" kısaltmasından geldi (`NAMING_STOP_WORDS` içindeki
  "genel", doğru "genel muhasebe" fraseyi elerken bu kısaltmayı koruyordu).
* **Homojen AÖF sözcüğünde embedding yetersizliği:** Aynı kitap serisinin
  üniteleri statik Model2Vec vektörlerinde ayrışamadı (silhouette 0.207–0.242);
  16 ünite dosyasının 13'ü tek kümeye düştü.

### Düzeltmeler

* **Dosya adı serisi gruplama:** `_series_key` / `_prefix_series_groups` — "BT
  1.Ünite … BT 4.Ünite" gibi ortak dosya adı önekli dosyalar (≥3 üye) gömme
  vektörlerinden bağımsız olarak ders serisi kümelerine ayrılır; ad
  `_display_from`/`_display_case` ile kullanıcının kendi yazımından üretilir
  ("İşletme İlkeleri", "BT"). Hem serbest mod (`_cluster_free`) hem de dağınık
  artıklar (seeded mod) bu yolu kullanır; birleşim-bul (union-find) önek uyumu
  ile "Genel muhasebe çıkmış 2023" gibi dosyalar da doğru ders grubuna katılır.
* **Öğrenme hedefi süzgeci:** `_objective_word` ("açıklayabilme/bilmek/…
  abilir/… ebilir") frase ve TF-IDF adaylarında klasör adı olmaktan çıkar.
* **Kurum kalıp metni:** "universite/universitesi/acikogretim/fakulte/…"
  `NAMING_STOP_WORDS`'e eklendi; hem frase hem TF-IDF adayları hem de dosya adı
  serisi anahtarları bu noktalarda kesilir.
* **Ünite/girdi sözcükleri:** `_PHRASE_SKIP` genişletildi (unitesi, unit,
  chapter, lecture, bolumu, notlar, yedek, draft, odev, sinav, cikmis, …).
* **Dosya adı önceliği:** `_phrase_name` artık dosya adı kökünden gelen
  gramaları PDF metadata başlığı gramalarına üstünlük verir (≥2 belge gerekir,
  +2 boyut bonusu); kullanıcının kendi adlandırması kazanır.
* "series" işareti `cluster()` çıktısından temizlenir (StrictModel uyumu);
  gerekçe metinleri ("Dosya adları aynı seriyi gösterdiği için…") buna göre
  üretilir.

### Doğrulama

* 4 yeni regresyon testi (`backend/tests/test_analysis.py`): serisiz-anahtar ve
  hedef-sözü yardımcıları, AÖF serbest-küme senaryosu (4 ders kümesi + temiz
  adlar + yasak adların yokluğu) ve kullanıcı "çıkmış sorular" klasörünü koruyan
  seeded mod. Tam takım: 61/61 yeşil.
* Gerçek AOU verisiyle (52 belge, paketlenmiş Model2Vec) yeniden koşu:
  `çıkmış sorular` korundu + "Genel Muhasebe", "İşletme İlkeleri", "İktisat",
  "BT" ders kümeleri; geçmiş kök neden davranışı ("açıklayabilme", "gen muh")
  tekrarlanmıyor.

## 2026-11-11 — Türkçe OCR, Kitaplık araması ve görsel (figure) desteği

Bu sürüm onaylı araştırma maddeleri **1.1**, **1.2** ve **1.3**'ü uygular. Değişiklikten önce kaynak ağacının yedeği alındı.

### ⚠️ Tek seferlik önbellek sıfırlaması

Önbellek şeması sürümü `CACHE_VERSION` 4 → 5 yükseltildi (Türkçe OCR motoru + `FigureNode`
şeması + FTS5 dizini). Uygulama ilk açılışta `documents_cache` tablosunu bir kez boşaltır;
tüm belgeler ilk taramada yeniden ayrıştırılır. OCR sayfa önbelleği (`<DATA_DIR>\ocr_cache`)
bu sıfırlamadan etkilenmez.

### 1.1 Türkçe OCR (rapidocr v3)

* **Yeni motor seçimi** (`backend/app/parsers/ocr_engine.py`): `rapidocr` v3 paketi
  (`RapidOCR(params={...})`) tercih edilir; tanıma dili `Rec.lang_type` ile ayarlanır ve
  Türkçe için PP-OCRv6 *medium* tanıma modeli kullanılır. Eski `rapidocr_onnxruntime`
  1.2.x motoru, paket eksikse veya `ocr_engine=legacy` seçilmişse yedek olarak kalır
  (yalnız ch/en; Türkçe desteklemez). Açıkça `ocr_engine=rapidocr` seçildiyse sessiz
  kalınmaz: motor kurulamıyorsa OCR devre dışı kalır ve uyarı yazılır.
* **Yerel-ilk kural:** v3 wheel'i varsayılan CH/EN modellerini içerir (indirim yok);
  Türkçe rotanın modeli ilk kullanımda ModelScope'tan bir kez indirilir (PP-OCRv6
  medium ≈ 73 MB, diskte paket klasöründe önbelleklenir).
  `KOTANIZER_OCR_ALLOW_DOWNLOAD=0` bu indirmeyi engeller; uygulama mevcut offline
  motora düşer. İndirme yalnızca kullanıcı açtığı bir belgeyi OCR etmeye çalıştığında,
  uygulama açılışında asla otomatik olmaz.
* **Ön işleme:** gri tonlama (luminance) + %1/%99 yüzdelikli otokontrast; sonuç 3 kanal
  olarak yeniden istiflenir (her RapidOCR paketi RGB ızgara kabul eder).
* **Boş sayfa atlama:** mürekkep oranı < %0.4 (255 eşiğinde koyu piksel) olan sayfalar
  OCR'ya gönderilmez.
* **Sayfa başına OCR önbelleği:** `<DATA_DIR>\ocr_cache` altında sayfa başına JSON;
  anahtar = `v1:{lang}:{engine}:{dpi}` işaretçisi + sayfa piksellerinin SHA-256'sı.
  Aynı PDF'i yeniden taramak (sık çalışma kitabı derleme döngüsü) artık model
  çalıştırmaz.
* Doğrulama: venv içinde canlı smoke test — "İstanbul Üniversitesi" ve
  "Doğrusal regresyon çözümlemesi" metinleri doğru okundu; model bir kez indirildi.

### 1.2 Kitaplık: SQLite FTS5 tam metin araması

* `documents_fts` sanal tablosu (FTS5, `unicode61 remove_diacritics 1` tokenleyici);
  hem dizin hem sorgu Türkçe katlamayla (`İ→i`, `I→ı`, birleştiren nokta işareti
  U+0307 silinir) normalize edilir. **Not:** vurgular bu katlama nedeniyle dizin
  metninde sadeleşir (`Istanbul` → `istanbul` gibi); anlık görüntü (snippet) metni
  bu katlanmış biçimi gösterir.
* **Yeni sekme:** Kenar çubuğunda **Kitaplık** (Belge Dönüştürücü ile İşlem Geçmişi
  arasında). Boş sorguda kalıcı önbellekteki tüm belgeler listelenir; sorgu
  girildiğinde tam metin + anlamsal hibrit arama yapılır.
* **Arama kipleri:** `Hibrit` (BM25 + kosinüs, RRF k=60 ile birleşik; FTS ağırlığı
  1.0, yoğun ağırlık 0.8), `Tam Metin`, `Anlam` (yoğun vektör kosinüsü, yalnız
  güncel önbellek imzasıyla eşleşen gömmeler üzerinden). Eşleşmeler `<mark>`
  olarak vurgulanır — snippet `\x01/\x02` ayırıcılarından React metin düğümleriyle
  üretilir, içerik asla HTML olarak DOM'a akmaz (`dangerouslySetInnerHTML` yok).
* **Uçlar:** `GET /api/search?q&mode&limit`, `GET /api/library`,
  `POST /api/library/reindex` (FTS projeksiyonunu belge önbelleğinden yeniden
  kurar; FTS öncesi önbellek dosyalarını da onarır).
* FTS5 mevcut değilse (egzotik SQLite derlemeleri) arama LIKE yedeğine düşer ve
  Kitaplık durumu bunu raporlar. Ctrl+K Spotlight'ı oturum içi taramaya yönelik
  kalır; Kitaplık kalıcı `documents_cache` karşılığıdır.

### 1.3 Görseller (FigureNode)

* AST'ye `figures` alanı eklendi: `FigureNode(id, page, width_px, height_px,
  section, caption)`; AST'de yalnızca meta veri taşınır, piksel baytları
  `documents_cache`'i şişirmesin diye saklanmaz.
* **PDF & PPTX** ayrıştırıcıları sayfa/slayt görsellerini toplar; **DOCX**
  görselleri Dönüştürücü motorunda kalır (dönüşüm ve çalışma kitabı derlemesi
  sırasında işlenir).
* Ortak filtreler (`figure_utils.FigureCollector`): minimum kenar
  (`figures_min_side`, varsayılan 96 px), sayfa alanının %90'ından fazlasını
  kaplayan tam sayfa arka planlar (tarama sayfaları), ≥4 sayfalık belgelerde sayfa
  başına tekrar eden damgalar/logolar (pay > %40) ve belge başına üretkenlik sınırı
  (`figures_max_per_doc`, varsayılan 100; en büyük alanlara öncelik verilir).
* **Davranış değişikliği:** dönüştürme/derleme sırasında filtrelerden geçemeyen
  küçük görseller (ör. <96 px ikonlar) artık çıktıya eklenmez; eski davranış
  `KOTANIZER_FIGURES_MIN_SIDE=16` gibi düşük bir değerle geri alınabilir.

### Yeni ortam değişkenleri

| Değişken | Varsayılan | Anlamı |
| --- | --- | --- |
| `KOTANIZER_OCR_LANG` | `tr` | RapidOCR tanıma dili |
| `KOTANIZER_OCR_PREPROCESS` | `true` | Gri tonlama + otokontrast ön işleme |
| `KOTANIZER_OCR_BLANK_SKIP` | `true` | Neredeyse boş sayfaları OCR'nin dışında tut |
| `KOTANIZER_OCR_ENGINE` | `auto` | `auto` \| `rapidocr` (v3) \| `legacy` |
| `KOTANIZER_OCR_ALLOW_DOWNLOAD` | `true` | v3 Türkçe modelinin tek seferlik indirmesine izin ver |
| `KOTANIZER_FIGURES_MIN_SIDE` | `96` | Bundan küçük kenarlı görseller düşürülür |
| `KOTANIZER_FIGURES_MAX_PER_DOC` | `100` | Belge başına tutulan en fazla görsel |
| `KOTANIZER_FIGURES_REPEAT_RATIO` | `0.4` | Sayfa başına tekrar eden damga eşiği |

### Testler

* Backend: **57 test** geçti (50 önceki + 3 yeni API + 4 yeni çekirdek test:
  figure filtreleri, ön işleme/boş sayfa, OCR sayfa önbelleği, PDF görsel
  çıkarımı). Ayrıca görsel koruma testi, yeni 96 px filtreyle uyumlu 128×96 px
  örnek görsel kullanacak şekilde güncellendi.
* Frontend: `npm run lint`, `npm run test` (7/7), `npm run build` — hepsi geçti.

### Bağımlılıklar

* `requirements.txt`: `rapidocr>=3.10,<4` eklendi (mevcut
  `rapidocr-onnxruntime>=1.2,<2` yedek olarak korundu).

### Paketleme (gömülü Türkçe OCR modeli)

* **`Kotanizer-Setup.exe` artık Türkçe tanıma modelini içerir** (`PP-OCRv6_rec_medium.onnx`
  ≈ 73 MB; detection/cls ve varsayılan CH/EN tanıma modelleriyle birlikte ~104 MB
  model verisi). Kurulan uygulama hiçbir koşulda OCR için indirme yapmaz — kurulum
  dizini yazmaya kapalı olsa bile Türkçe OCR çalışır.
* `Kotanizer.spec`: `rapidocr` (v3) + `omegaconf`/`colorlog`/`shapely`/`pyclipper`
  paket verileri `collect_all` ile toplanır; medium model için çift kayıt
  önleyen açık bir `datas` girişi vardır.
* `ocr_engine.py` paketlenmiş modeli algılar: `PP-OCRv6_rec_medium.onnx`
  pakette mevcutsa `needs_download=False` kabul edilir; böylece
  `KOTANIZER_OCR_ALLOW_DOWNLOAD=0` olsa bile gömülü modelle Türkçe OCR çalışır.
* Doğrulama: donmuş (PyInstaller) uygulama izole `DATA_DIR` ile başlatıldı;
  metinsiz "taranmış" test PDF'i üzerinden `/api/scan` çağrıldı, Türkçe metin
  OCR ile çıkarıldı ve log'da indirme girişimi görünmedi.

## 2026-11-11 - Erisilebilirlik duzeltmeleri (Lighthouse/axe denetiminden)

Tasarim/kullanilabilirlik denetimi (Lighthouse 12, axe-core 4.14, npm audit, UIA
agaci incelemesi) sonucunda bulunan iki [serious] WCAG bulgusu duzeltildi:

* `Sidebar.tsx`: tema hizli dugmesinden uyuismayan `aria-label="Temayi degistir"`
  kaldirildi; erisilebilir ad artik gorunen metinle ("Karanlik Mod"/"Acik Mod")
  birebir ayni (WCAG 2.5.3 Label in Name).
* `styles.css`: `.kitap-status` acik tema fallback rengi `#64748b` -> `#475569`
  (acik zeminlerde ~4.4:1 -> ~7.6:1; WCAG 1.4.3 kontrast).

Dogrulama: frontend lint + 7/7 test + production build yesil; taze build
servis edilip 6 durumda (organizer/converter/library/library_search/history/
spotlight) axe denetimi yeniden kosuldu -> 0 ihlal. Not: kurulum paketindeki
frontend hala eski bundle; bir sonraki installer derlemesine dahil olur.
