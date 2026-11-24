# Kotanizer test rehberi

Bu sürüm arkadaş testi için hazırlandı. Amaç, gerçek belgelerle nerede takıldığını
görmek. Aşağıdaki adımlar 20-30 dakikada tamamlanır.

## 1. Kurulum

1. GitHub'da **Releases → v1.0.0** sayfasını aç.
2. `Kotanizer-Setup.exe` dosyasını indir (kurulum istemiyorsan
   `Kotanizer-Windows-x64.zip` arşivini açıp `Kotanizer.exe` dosyasını çalıştır).
3. Windows "Windows protected your PC" uyarısı verirse **More info → Run anyway**
   seç. Kurulumcu imzasız; bu uyarı beklenen bir durum.
4. Dosya bütünlüğünü kontrol etmek istersen release notlarındaki SHA-256
   değeriyle karşılaştır:

   ```powershell
   Get-FileHash .\Kotanizer-Setup.exe -Algorithm SHA256
   ```

## 2. İlk açılış

Uygulama açıldığında **Akıllı Düzenleyici** sekmesi gelir. Bir klasör seçip
**Klasörü Tara** düğmesine bas. Tarama ilerlemesi üstte görünür; büyük
klasörlerde birkaç dakika sürebilir.

## 3. Neyi denemelisin

Aşağıdakileri sırayla dene ve takıldığın yeri not et:

- [ ] 10-30 belgelik bir ders klasörünü tara. PDF, DOCX, PPTX, Markdown ve TXT
      karışık olsun.
- [ ] Analiz sonucundaki konu gruplarını ve önerilen sırayı incele. Klasör
      adlarını değiştir, bir belgeyi başka gruba taşı, bir dosyayı sabitle.
- [ ] **Belge Dönüştürücü** sekmesinde bir PDF'i DOCX'e, bir DOCX'i PDF'e çevir.
- [ ] Sıralı belgelerden bir çalışma kitabı derle (DOCX veya PDF).
- [ ] Kitaplık aramasında aynı sorguyu **Tam metin**, **Anlamsal** ve **Hibrit**
      modlarında karşılaştır. Türkçe karakterli sorgular dene (`içerik`, `İ`).
- [ ] **Önemli:** Düzenleme planını yalnızca **kopya bir klasörde** uygula.
      Planı onayladıktan sonra **İşlem Geçmişi** sekmesinden geri al ve
      dosyaların eski yerine döndüğünü doğrula.

## 4. Geri alma testi (kopya klasörde)

1. Test klasörünün bir yedeğini al (ör. `DersNotlari-test`).
2. Tara → analiz et → planı incele → uygula.
3. **İşlem Geçmişi → Geri Al** ile batch'i geri al.
4. Dosya sayısının ve adlarının değişmediğini kontrol et.

`_Arsiv_Kopyalar` klasörüne taşınan yinelenen dosyalar da geri alma ile eski
yerine döner. Geri alma başarısız olursa batch `recovery_required` durumunda
kalır ve arayüzde görünür.

## 5. Log'lar nerede

```
%LOCALAPPDATA%\Kotanizer\logs\kotanizer.log
%LOCALAPPDATA%\Kotanizer\logs\console.log
```

PowerShell'de son satırları görmek için:

```powershell
Get-Content "$env:LOCALAPPDATA\Kotanizer\logs\kotanizer.log" -Tail 100
```

Log'lar tam dosya yollarını içerir. Hata bildirirken paylaşmadan önce
istemiyorsan kişisel yolları sil.

## 6. Hata bildirimi

**Issues → New issue → Bug report** şablonunu kullan. Şunları ekle:

- Ne yaptığın ve ne beklediğin
- Windows sürümü ve Kotanizer sürümü
- İlgili log satırları (yolları temizleyerek)
- Mümkünse ekran görüntüsü

## 7. Sorun giderme

**Kurulumda SmartScreen uyarısı.** Beklenen durum; *More info → Run anyway*.

**Pencere açılmıyor veya boş geliyor.** Uygulama arayüzü için Microsoft Edge
WebView2 çalışma zamanını kullanır. Windows 10/11'de genellikle kuruludur; değilse
[WebView2 Evergreen Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)
kurup tekrar dene.

**Antivirüs dosyayı karantinaya aldı.** PyInstaller ile paketlenmiş imzasız
çalıştırılabilir dosyalar zaman zaman yanlış pozitif verir. Dosyayı istisnalara
ekle ve indirdiğin SHA-256'yı sürüm notlarıyla karşılaştır.

**İkinci kez açınca hiçbir şey olmuyor.** Uygulama tek örnek çalışır; görev
çubuğunda açık bir pencere olup olmadığına bak.

**Tarama çok yavaş.** Taranmış PDF'ler OCR gerektirir. `OCR_MAX_PAGES` değerini
düşürerek veya OCR'ı kapatarak hızlandırabilirsin.

## 8. Bilinen sınırlar

- Uygulama yalnızca Windows'ta çalışır.
- Kurulumcu imzasız olduğu için SmartScreen uyarır.
- OCR varsayılan olarak taranmış bir PDF'in ilk 15 sayfasını okur
  (`OCR_MAX_PAGES`).
- Konu gruplama ve sıralama öneri niteliğindedir; uygulamadan önce planı gözden
  geçir.
- Tarama, analiz ve kuru çalıştırma planı 464 belgelik gerçek bir klasörde
  doğrulandı. Büyük bir batch'in uygulanması ve geri alınması testlerle
  kapsanıyor ancak aynı korpusta uçtan uca denenmedi — bu yüzden kopya klasörde
  test et.
