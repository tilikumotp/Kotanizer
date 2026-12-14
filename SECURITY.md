# Güvenlik Politikası

## Desteklenen sürümler

| Sürüm | Destek |
| --- | --- |
| 1.0.x | ✅ Güvenlik düzeltmeleri alır |
| < 1.0.0 | ❌ Desteklenmez |

## Açık bildirimi

Lütfen güvenlik açıklarını **herkese açık issue açmadan** bildirin:

- GitHub'da repo sayfasındaki **Security → Report a vulnerability** akışını kullanın, veya
- Repo sahibine GitHub üzerinden özel mesaj gönderin.

Bildiriminize mümkünse şu bilgileri ekleyin: etkilenen sürüm, sorun adımları,
varsayılan etki ve varsa kanıt (loglar, ekran görüntüsü). Kişisel dosya yollarını
paylaşmadan önce temizleyin; belgelerinizi asla eklemeyin.

Hedefimiz ilk yanıtı **7 gün** içinde vermek ve doğrulanmış sorunlar için
düzeltmeyi makul sürede yayınlamaktır.

## Tasarım gereği güvenlik duruşu

- Servis yalnızca **loopback** (`127.0.0.1`) dinler; `TrustedHostMiddleware`
  yabancı `Host` başlıklarını reddeder (DNS rebinding koruması).
- Belgeler, gömme vektörleri ve sorgular cihazı **terk etmez**; telemetri yoktur.
  Tek ağ erişimi, Türkçe OCR modelinin (varsa) ilk kullanımda tek seferlik
  indirilmesidir; `OCR_ALLOW_DOWNLOAD=0` ile kapatılabilir.
- `/api/open-file` yalnızca belge/görsel/`.html` açar; yerel API keyfi
  çalıştırılabilir başlatamaz.
- Dosya taşımaları kuru çalıştırma planından geçer, SHA-256 ile doğrulanır ve
  geri alınabilir batch'ler olarak kaydedilir.
- Kurulumcu **kod imzalı değildir**; bütünlüğü sürüm notlarındaki SHA-256 ile
  doğrulayın. SmartScreen uyarısı bu yüzden beklenir.
