# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
import sys
from PyInstaller.utils.hooks import collect_all

spec_dir = Path(SPECPATH).resolve()
repo_root = spec_dir.parent
backend_dir = repo_root / "backend"
frontend_dist = repo_root / "frontend" / "dist"

sys.path.insert(0, str(backend_dir))

datas = [
    (str(frontend_dist), "frontend/dist"),
]
# Multilingual Model2Vec (int8, 128-d) ships with the installer so semantic clustering works offline.
model2vec_dir = backend_dir / "models" / "model2vec"
if (model2vec_dir / "model.safetensors").is_file():
    datas.append((str(model2vec_dir), "models/model2vec"))
binaries = []
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespans",
    "uvicorn.lifespans.on",
    "uvicorn.lifespans.off",
    "anyio._backends._asyncio",
    "engineio.async_drivers.asgi",
    "clr",
    "pythonnet",
    "webview.platforms.winforms",
    "rapidocr",
    "rapidocr_onnxruntime",
    "omegaconf",
    "colorlog",
    "shapely",
    "pyclipper",
    "onnxruntime",
    "sklearn.utils._typedefs",
    "scipy.special.cython_special",
    "scipy.spatial.transform._rotation_groups",
    "fitz",
    "pymupdf",
    "docx",
    "pptx",
    "markdown_it",
    "unittest",
    "unittest.mock",
]

# Automatically harvest data files and submodules for heavy libraries
for pkg in ["zeyrek", "rapidocr", "rapidocr_onnxruntime", "omegaconf", "colorlog", "shapely", "pyclipper", "webview", "uvicorn"]:
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
        datas.extend(pkg_datas)
        binaries.extend(pkg_binaries)
        hiddenimports.extend(pkg_hidden)
    except Exception as exc:
        print(f"Warning: collect_all({pkg}) error: {exc}")

# The Turkish (PP-OCRv6 medium) recognition model is embedded so a packaged app
# never downloads at runtime: the install dir may not be writable and the
# local-first rule says OCR must work offline. collect_all("rapidocr") already
# ships the whole models dir when it is present; add an explicit entry only as
# a safety net if the harvest missed it.
try:
    import rapidocr

    _tr_model = Path(rapidocr.__file__).parent / "models" / "PP-OCRv6_rec_medium.onnx"
    if _tr_model.is_file() and not any(str(src).endswith("PP-OCRv6_rec_medium.onnx") for src, _dest in datas):
        datas.append((str(_tr_model), "rapidocr/models"))
        print(f"[+] Turkish OCR model embedded: {_tr_model}")
    elif not _tr_model.is_file():
        print("Warning: PP-OCRv6_rec_medium.onnx not found in the venv; Turkish OCR would download on first use.")
except Exception as exc:
    print(f"Warning: Turkish OCR model embedding skipped: {exc}")

hiddenimports = sorted(set(hiddenimports))

block_cipher = None

a = Analysis(
    [str(backend_dir / "run_desktop.py")],
    pathex=[str(backend_dir)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter.test", "pytest", "umap", "pynndescent", "numba", "llvmlite"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Kotanizer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(spec_dir / "assets" / "app_icon.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Kotanizer",
)
