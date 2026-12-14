r"""Capture fresh README screenshots (1600x900) against a seeded demo corpus.

Seeds a small Turkish document set into a neutral temp folder, starts the app
with an isolated data dir, drives the real UI (folder picker, scan, analyze,
tabs) with Playwright + the installed Chrome, and writes PNGs into
``docs/screenshots``. Absolute paths in the shots point at the neutral temp
folder by design, so no local username leaks into the images.

Setup (once, in any venv):
    pip install playwright

Run:
    .\.venv\Scripts\python.exe packaging\capture_screenshots.py

Environment overrides:
    KOTANIZER_SHOT_DIR   scratch folder for the corpus + data (default: %TEMP%\kotanizer-shots)
    KOTANIZER_CHROME     path to Chrome/Chromium (default: auto-detected)
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _default_shot_dir() -> Path:
    env = os.environ.get("KOTANIZER_SHOT_DIR")
    if env:
        return Path(env)
    # Prefer a neutral root-level folder so no username ends up in the shots.
    candidate = Path(r"C:\Temp\kotanizer-shots")
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        return candidate
    except OSError:
        return Path(tempfile.gettempdir()) / "kotanizer-shots"


SHOT = _default_shot_dir()
OUT = REPO / "docs" / "screenshots"
BASE = "http://127.0.0.1:8765"
CHROME = os.environ.get("KOTANIZER_CHROME") or next(
    (
        p
        for p in (
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            shutil.which("chrome") or "",
            shutil.which("chromium") or "",
        )
        if p and Path(p).is_file()
    ),
    None,
)

DOCS = {
    "Hafta_1_Sayilar.md": "# Hafta 1: Sayılar ve Sayı Sistemleri\n\nSayı sistemi, doğal sayılar ve tam sayılar tanımı ile başlanır. Onluk sayı sisteminin basamak değerleri ve sayıların gösterimi açıklanır.\n\nToplama ve çıkarma işlemlerinin özellikleri, değişme ve birleşme kuralları örneklerle incelenir.\n",
    "Hafta_2_TamSayilar.md": "# Hafta 2: Tam Sayılar\n\nTam sayıların özellikleri, negatif sayılar, sıralama ve mutlak değer kavramları tanımlanır.\n\nSayı doğrusu üzerinde uzaklık ve karşılaştırma problemleri çözülür.\n",
    "Hafta_3_Rasyonel.md": "# Hafta 3: Rasyonel Sayılar ve Kesirler\n\nRasyonel sayılar, kesirlerin türleri, ondalık gösterim ve karşılaştırma yöntemleri ele alınır.\n\nKesirlerle dört işlem ve sadeleştirme kuralları bol örnekle pekiştirilir.\n",
    "Hafta_4_UsluSayilar.md": "# Hafta 4: Üslü Sayılar ve Köklü İfadeler\n\nÜslü sayıların kuralları, üs alma ve kök alma işlemleri, bilimsel gösterim tanıtılır.\n\nKöklü ifadelerde sadeleştirme ve eşlenik kavramları işlenir.\n",
    "Regresyon_Giris.md": "# Doğrusal Regresyon Modelleri\n\nDoğrusal regresyon modeli, en küçük kareler yöntemi ve katsayıların yorumu açıklanır.\n\nArtıkların incelenmesi ve model uyumunun değerlendirilmesi örnek veri setiyle gösterilir.\n",
    "Regresyon_Ileri.md": "# İleri Regresyon Teknikleri\n\nÇok değişkenli regresyon, düzenlileştirme yöntemleri, ridge ve lasso yaklaşımları karşılaştırılır.\n\nÇapraz doğrulama ile model seçimi ve aşırı öğrenmenin önlenmesi ele alınır.\n",
    "Karar_Agaclari.md": "# Karar Ağaçları ile Sınıflandırma\n\nKarar ağaçları sınıflandırma problemi, entropi ve bilgi kazancı ölçütleri tanımlanır.\n\nBudama yöntemleri ve rastgele orman topluluk modellerine giriş yapılır.\n",
    "Lojistik_Regresyon.md": "# Lojistik Regresyon\n\nİkili sınıflandırma için lojistik regresyon, sigmoid fonksiyonu ve olasılık yorumu açıklanır.\n\nKarışıklık matrisi, duyarlılık ve özgüllük ölçütleri hesaplanır.\n",
    "Olasilik_Giris.md": "# Olasılık Kuramına Giriş\n\nOlasılık ve istatistik temel kavramları: örneklem uzayı, olaylar, koşullu olasılık ve Bayes teoremi.\n\nBağımsız olaylar ve toplam olasılık kuralları örneklerle incelenir.\n",
    "Rastgele_Degiskenler.md": "# Rastgele Değişkenler ve Dağılımlar\n\nKesikli ve sürekli rastgele değişkenler, beklenen değer, varyans ve standart sapma tanımlanır.\n\nBinom ve normal dağılım örnekleri ile merkezî limit teoremi açıklanır.\n",
    "Veri_Gorsellestirme.md": "# Veri Görselleştirme\n\nVeri görselleştirmenin temel ilkeleri: grafik türü seçimi, eksen ölçekleri ve etkili sunum.\n\nHistogram, saçılım grafiği ve kutu grafiği yorumlama teknikleri ele alınır.\n",
    "Hipotez_Testleri.md": "# Hipotez Testleri\n\nHipotez testlerinin mantığı, sıfır ve alternatif hipotez, anlamlılık düzeyi ve p-değeri kavramları açıklanır.\n\nt-testi ve güven aralıkları uygulamalı örneklerle gösterilir.\n",
}


def seed(folder: Path) -> None:
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    for name, text in DOCS.items():
        (folder / name).write_text(text, encoding="utf-8")


def api(method: str, path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read().decode())


def server_python() -> str:
    venv_python = REPO / ".venv" / "Scripts" / "python.exe"
    return str(venv_python) if venv_python.is_file() else sys.executable


def main() -> None:
    if CHROME is None:
        raise SystemExit("Chrome/Chromium not found; set KOTANIZER_CHROME to its path.")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise SystemExit("Playwright missing: pip install playwright") from exc

    corpus = SHOT / "corpus"
    corpus_hist = SHOT / "corpus-history"
    data_dir = SHOT / "data"
    SHOT.mkdir(parents=True, exist_ok=True)
    if data_dir.exists():
        shutil.rmtree(data_dir)
    data_dir.mkdir(parents=True)
    seed(corpus)
    seed(corpus_hist)

    env = dict(os.environ, KOTANIZER_DATA_DIR=str(data_dir), PYTHONUNBUFFERED="1")
    proc = subprocess.Popen(
        [server_python(), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8765"],
        cwd=REPO / "backend",
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.time() + 90
        while time.time() < deadline:
            if proc.poll() is not None:
                print(proc.stdout.read())
                raise SystemExit("SERVER DIED")
            try:
                with urllib.request.urlopen(BASE + "/api/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.5)
        print("server up")

        # Seed a completed transaction (for the history screenshot) on the copy corpus.
        scanned = api("POST", "/api/scan", {"root_folder": str(corpus_hist), "recursive": True})
        analysis = api("POST", "/api/analyze", {"root_folder": str(corpus_hist), "recursive": True})
        sha = {d["document"]["file_path"]: d["document"]["sha256_hash"] for d in scanned}
        ops = []
        for c in analysis["clusters"][:1]:
            for p in c["document_paths"]:
                ops.append(
                    {
                        "original_path": p,
                        "new_path": str(corpus_hist / c["folder_name"] / Path(p).name),
                        "op_type": "move",
                        "file_hash": sha[p],
                        "reason": "screenshot seed",
                    }
                )
        plan = api(
            "POST",
            "/api/transactions/plan",
            {"root_folder": str(corpus_hist), "operation_type": "organize", "operations": ops},
        )
        api("POST", "/api/transactions/execute", {"batch_id": plan["batch_id"], "excluded_paths": []})
        print(f"history seeded: batch={plan['batch_id'][:8]} ops={len(ops)}")

        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=CHROME, headless=True)
            page = browser.new_page(viewport={"width": 1600, "height": 900})
            page.goto(BASE, wait_until="networkidle")
            page.wait_for_timeout(800)

            # Folder picker modal (light, then dark). The theme toggle is
            # unreachable under the modal backdrop, so switch themes between shots.
            page.get_by_role("button", name="Klasör Seç").first.click()
            page.get_by_label("Geçerli klasör yolu").wait_for(timeout=10000)
            page.get_by_label("Geçerli klasör yolu").fill(str(SHOT))
            page.get_by_role("button", name="Git", exact=True).click()
            page.wait_for_timeout(1200)
            page.screenshot(path=str(OUT / "polished-modal-light.png"))
            print("shot modal-light")
            page.keyboard.press("Escape")
            page.wait_for_timeout(600)
            if page.get_by_label("Geçerli klasör yolu").is_visible():
                page.get_by_role("button", name="Kapat").click()
                page.wait_for_timeout(500)
            page.get_by_role("button", name="Karanlık Mod").click()
            page.wait_for_timeout(700)
            page.get_by_role("button", name="Klasör Seç").first.click()
            page.get_by_label("Geçerli klasör yolu").wait_for(timeout=10000)
            page.get_by_label("Geçerli klasör yolu").fill(str(SHOT))
            page.get_by_role("button", name="Git", exact=True).click()
            page.wait_for_timeout(1200)
            page.screenshot(path=str(OUT / "polished-modal-dark.png"))
            print("shot modal-dark")
            page.keyboard.press("Escape")
            page.wait_for_timeout(600)
            page.get_by_role("button", name="Açık Mod").click()
            page.wait_for_timeout(500)

            # Scan + analyze through the real UI
            page.fill("input[placeholder*='Klasör yolu girin']", str(corpus))
            page.get_by_role("button", name="Klasörü Tara").click()
            page.get_by_role("button", name="Analizi Başlat").wait_for(timeout=120000)
            page.get_by_role("button", name="Analizi Başlat").click()
            page.wait_for_selector(".org2-hero", timeout=300000)
            page.wait_for_timeout(1500)
            page.screenshot(path=str(OUT / "polished-main.png"))
            print("shot main (light, analyzed)")

            page.get_by_role("button", name="Karanlık Mod").click()
            page.wait_for_timeout(800)
            page.screenshot(path=str(OUT / "polished-dark.png"))
            print("shot main (dark, analyzed)")
            page.get_by_role("button", name="Açık Mod").click()
            page.wait_for_timeout(500)

            page.get_by_role("button", name="Belge Dönüştürücü").click()
            page.wait_for_timeout(1200)
            page.screenshot(path=str(OUT / "polished-convert.png"))
            print("shot converter")

            page.get_by_role("button", name="Kitaplık").click()
            page.fill("input[placeholder*='Kitaplıktaki belgelerde ara']", "regresyon")
            page.keyboard.press("Enter")
            page.wait_for_timeout(2500)
            page.screenshot(path=str(OUT / "polished-library.png"))
            print("shot library")

            page.get_by_role("button", name="İşlem Geçmişi").click()
            page.wait_for_timeout(1800)
            page.screenshot(path=str(OUT / "polished-history.png"))
            print("shot history")

            browser.close()
        print("ALL SCREENSHOTS DONE")
    finally:
        proc.terminate()
        try:
            proc.communicate(timeout=15)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
