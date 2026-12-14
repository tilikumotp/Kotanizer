# Katkı Rehberi

Kotanizer'a katkılarınızı bekleriz — hata bildirimi, iyileştirme önerisi veya kod.

## Geliştirme ortamı

Gereksinimler: 64-bit **Python 3.11+** ve **Node.js 20.19+ veya 22.12+**.

```powershell
git clone https://github.com/tilikumotp/Kotanizer.git
cd Kotanizer
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
cd frontend
npm install
npm run build
cd ..
.\.venv\Scripts\python.exe backend\run_desktop.py --browser
```

> `py -3.11` yerine yüklü başka bir 3.11+ sürümünü kullanabilirsiniz
> (örn. `py -3.12`, `py -3.13` veya `python -m venv .venv`).

Geliştirme döngüsü: bir terminalde backend'i (`backend` klasöründen
`python run_desktop.py --browser`), diğerinde frontend'i
(`frontend` klasöründen `npm run dev`) çalıştırın. Vite, API ve WebSocket
isteklerini `127.0.0.1:8765`'e yönlendirir.

## Testler

```powershell
# Backend (pytest)
.\.venv\Scripts\python.exe -m pytest backend\tests -q

# Frontend (ESLint + Vitest + üretim derlemesi)
cd frontend
npm run lint
npm test
npm run build
```

Push ve pull request'lerde GitHub Actions (`.github/workflows/ci.yml`) aynı
kontrolleri Windows (backend) ve Ubuntu (frontend) üzerinde koşar. Yeşil CI
olmadan merge edilmez.

## Pull request gönderirken

- Değişikliğin neyi, neden yaptığını açıklayın; mümkünse küçük ve odaklı PR'lar açın.
- Testleri ekleyin/güncelleyin; yukarıdaki kontrollerin hepsi yerelde yeşil olsun.
- Arayüz değişikliği yaptıysanız **ekran görüntüsü** ekleyin (1600×900 önerilir).
  README görsellerini `packaging\capture_screenshots.py` ile yeniden üretebilirsiniz.
- Commit'ler için kısa, anlamlı mesajlar kullanın (`fix:`, `docs:`, `feat:` gibi önekler serbest).

## Kod düzeni

- **Backend:** FastAPI + Pydantic v2 `StrictModel` kalıbı, `app/` altında
  `parsers / intelligence / filesystem / converters / database` katmanları.
  Mimari için [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- **Frontend:** React 18 + Vite + TypeScript; API istemcisi `src/services/api.ts`.
- Windows'a özgü davranışlar (pywebview, Word COM, `ctypes` çağrıları) yalnızca
  köprü noktalarında tutulur; çekirdek mantık platformdan bağımsız kalır.

## Bildirimler

Hatalar için **Issues → Bug report**, özellik fikirleri için **Issues → Feature
request** şablonunu kullanın. Güvenlik açığı şüpheniz varsa
[SECURITY.md](SECURITY.md) dosyasına bakın.
