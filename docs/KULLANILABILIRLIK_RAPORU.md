# Kotanizer Kullanılabilirlik İncelemesi

**Tarih:** 3 Kasım 2026  
**Kapsam:** Ön yüzün ana gezinmesi, klasör seçimi, boş durumlar, düğme etiketleri ve kodda görülebilen tarama/düzenleme/dönüştürme akışları. Ürün masaüstü için tasarlandığından mobil uyumluluk kapsam dışıdır.

## Kısa değerlendirme

- **Masaüstü arayüzü:** 7/10
- **Genel:** Temel akış anlaşılır ve dosya güvenliği iyi düşünülmüş. İlk incelemede bazı eylem adları ve hata/işlem bildirimleri iyileştirme gerektiriyordu.

Bu puanlar kullanılabilirlik sezgisel değerlendirmesidir; kullanıcı testi veya performans ölçümü değildir.

## Nasıl kontrol edildi?

- Vite üzerinde çalışan arayüz tarayıcıda açıldı.
- Akıllı Düzenleyici, Belge Dönüştürücü ve İşlem Geçmişi gezinti düğmeleri denendi.
- Klasör seçici açıldı; boş durum ve hata görünümü incelendi.
- Tarama, analiz, önizleme, dönüştürme ve dosya açma düğmelerinin bağlı oldukları akışlar kaynak kodundan kontrol edildi.

**Sınır:** İlk inceleme sırasında API/backend çalışmadığından tarayıcı istekleri `502 Bad Gateway` ile sonuçlandı. 18 Kasım 2026'da gerçek bir klasörle yapılan koşuda tarama, analiz ve kuru çalıştırma planı doğrulandı: 464 belgelik bir klasör tarandı, 369 belge 35 kümeye ayrıldı, mevcut-klasör (seeded) modunda 18 klasör korundu ve `/api/transactions/plan` 200 döndü; tarama sırasında silinen dosyalar işlem durdurmadan atlandı. Plan **uygulanmadı** (`/api/transactions/execute` çağrılmadı); dosya taşıma yürütmesi ve geri alma hâlâ uçtan uca doğrulanmadı.

## İyi çalışan taraflar

- İlk ekranda çalışma klasörü seçimi ve desteklenen dosya türleri görünür.
- Taramadan sonra analiz için ayrı ve belirgin bir eylem sunuluyor.
- Dosya işlemi öncesinde mevcut ve önerilen düzen gösteriliyor; kullanıcı dosya bazında işlem dışı bırakabiliyor.
- Dosyaların önizleme onayına kadar değiştirilmediği açıkça belirtiliyor; geçmişte geri alma seçeneği var.
- Dönüştürücüde seçili belge sayısı, işlem durumu ve çıktı dosyasını açma/klasörde gösterme eylemleri bulunuyor.
- Birçok düğme açık metin taşıyor; simge ağırlıklı kontrollerde `aria-label` kullanımı da mevcut.
- Arama ve klasör seçme pencerelerinde boş durum mesajları var.

## Bulgular ve öneriler

| Öncelik | Bulgu | Kullanıcı etkisi | Öneri |
|---|---|---|---|
| **Yüksek — düzeltildi** | Ana önizleme eyleminde “kuru çalıştırma” jargonu kullanılıyordu. | İşlemin etkisini anlamayı zorlaştırıyordu. | Düğme “Düzenleme Önizlemesini Gör” olarak adlandırıldı; güvenlik açıklaması önizlemede korunuyor. |
| **Orta — düzeltildi** | Belge hızlı önizlemesindeki “Dosyayı Aç” ve “Klasörde Göster” hataları kullanıcıya bildirilmiyordu. | Dosya açılamazsa eylem başarısızlığı görünür olmayabilirdi. | Bu eylemler artık dönüştürücüde kullanılan ortak hata bildirimi callback’ini kullanıyor. |
| **Orta — düzeltildi** | Tarama/analiz ilerlemesi ekran okuyucu için canlı durum olarak işaretlenmemişti ve geçerli dosya görünmüyordu. | Uzun işlemde ilerleme değişiklikleri kaçırılabilirdi. | İlerleme alanına `role="status"`, `aria-live="polite"` eklendi; sayaç yanında geçerli dosyanın adı gösteriliyor. |
| **Düşük — düzeltildi** | Tema değiştirme düğmesi hem kenar çubuğunda hem üst çubukta bulunuyordu. | Aynı eylem için yinelenen kontrol vardı. | Üst çubuktaki tekrar kaldırıldı; kenar çubuğu ve Alt+T kısayolu korundu. |

## Öncelikli iş sırası

1. Dönüştürme → önizleme → uygula → geri al akışını gerçek belgelerle uçtan uca doğrulayın (tarama ve analiz 18 Kasım 2026'da doğrulandı).
