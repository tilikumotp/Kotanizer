"""Automated build script for Kotanizer:
1. Builds frontend dist
2. Runs PyInstaller with Kotanizer.spec
3. Compiles Inno Setup installer into Kotanizer-Setup.exe
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

REPO_ROOT = Path(__file__).resolve().parent.parent
PACKAGING_DIR = REPO_ROOT / "packaging"
OUTPUT_DIR = PACKAGING_DIR / "output"
FRONTEND_DIR = REPO_ROOT / "frontend"
FRONTEND_DIST = FRONTEND_DIR / "dist"
PYTHON_EXE = sys.executable

INNO_COMPILER_CANDIDATES = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    Path("C:/Program Files (x86)/Inno Setup 6/ISCC.exe"),
    Path("C:/Program Files/Inno Setup 6/ISCC.exe"),
]


def find_iscc() -> Path | None:
    for candidate in INNO_COMPILER_CANDIDATES:
        if candidate.is_file():
            return candidate
    which = shutil.which("iscc")
    return Path(which) if which else None


def sha256_of_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_step(title: str, command: list[str | Path], cwd: Path) -> None:
    print(f"\n========================================================")
    print(f"[*] {title}...")
    print(f"[*] Command: {' '.join(str(c) for c in command)}")
    print(f"========================================================")
    t0 = time.perf_counter()
    res = subprocess.run(command, cwd=str(cwd), check=False)
    elapsed = time.perf_counter() - t0
    if res.returncode != 0:
        print(f"[!] FAILED: {title} (exit code {res.returncode}) after {elapsed:.1f}s", file=sys.stderr)
        sys.exit(res.returncode)
    print(f"[+] Completed: {title} in {elapsed:.1f}s")


def build_portable_zip(dist_dir: Path) -> Path:
    """Archive the same PyInstaller output the installer uses."""
    zip_base = OUTPUT_DIR / "Kotanizer-Windows-x64"
    zip_path = zip_base.with_suffix(".zip")
    zip_path.unlink(missing_ok=True)
    archive = shutil.make_archive(str(zip_base), "zip", root_dir=str(dist_dir))
    print(f"[+] Portable archive ready: {archive}")
    return Path(archive)


def main() -> None:
    t_start = time.perf_counter()
    print("=" * 60)
    print("  Kotanizer - Automated Windows Package Builder")
    print("=" * 60)

    # 1. Frontend Build — always rebuild so a release never ships stale assets.
    run_step("Building Frontend Assets", ["npm.cmd", "run", "build"], FRONTEND_DIR)

    # 2. PyInstaller Build
    spec_file = PACKAGING_DIR / "Kotanizer.spec"
    dist_dir = PACKAGING_DIR / "dist"
    work_dir = PACKAGING_DIR / "build"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    pyinstaller_cmd = [
        PYTHON_EXE,
        "-m",
        "PyInstaller",
        "-y",
        str(spec_file),
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir),
    ]
    run_step("Packaging Desktop App with PyInstaller", pyinstaller_cmd, PACKAGING_DIR)

    target_exe = dist_dir / "Kotanizer" / "Kotanizer.exe"
    if not target_exe.is_file():
        print(f"[!] Target binary not found at {target_exe}", file=sys.stderr)
        sys.exit(1)

    print(f"[+] Kotanizer executable built at {target_exe}")

    # 3. Portable archive from the same build
    zip_path = build_portable_zip(dist_dir)

    # 4. Inno Setup Compiler
    iscc_path = find_iscc()
    if iscc_path:
        iss_file = PACKAGING_DIR / "installer.iss"
        run_step("Compiling Inno Setup Installer (.exe)", [str(iscc_path), str(iss_file)], PACKAGING_DIR)

        setup_exe = OUTPUT_DIR / "Kotanizer-Setup.exe"
        if setup_exe.is_file():
            total_elapsed = time.perf_counter() - t_start
            print("\n" + "=" * 60)
            print("  SUCCESS! Kotanizer paketleri hazır")
            print("=" * 60)
            for artifact in (setup_exe, zip_path):
                size_mb = artifact.stat().st_size / (1024 * 1024)
                print(f" {artifact.name:<32} {size_mb:>8.2f} MB")
                print(f"   SHA-256: {sha256_of_file(artifact)}")
            print(f" Toplam Süre     : {total_elapsed:.1f} saniye")
            print("=" * 60)
            print("Kullanıcılar kurulum dosyasına çift tıklayarak veya arşivi açarak çalıştırabilir.")
        else:
            print(f"[!] Installer executable not found at {setup_exe}")
    else:
        print("[!] ISCC.exe not found. Portable directory is ready at:", dist_dir / "Kotanizer")


if __name__ == "__main__":
    main()
