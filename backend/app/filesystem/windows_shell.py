"""Windows Explorer context-menu registry file generation."""

from __future__ import annotations

import os
from pathlib import Path


def _reg_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def generate_context_menu_reg(output_path: Path, python_executable: Path, entry_script: Path) -> Path:
    """Write an importable .reg file that adds a Kotanizer action for files and folders."""
    if os.name != "nt":
        raise OSError("Windows Explorer context-menu registration is only available on Windows")
    python = _reg_escape(str(python_executable.resolve()))
    script = _reg_escape(str(entry_script.resolve()))
    command = f'\\"{python}\\" \\"{script}\\" --context-path \\"%1\\"'
    content = (
        "Windows Registry Editor Version 5.00\r\n\r\n"
        "[HKEY_CURRENT_USER\\Software\\Classes\\*\\shell\\Kotanizer]\r\n"
        '@="Kotanizer ile düzenle"\r\n'
        '"Icon"="shell32.dll,1"\r\n\r\n'
        "[HKEY_CURRENT_USER\\Software\\Classes\\*\\shell\\Kotanizer\\command]\r\n"
        f'@="{command}"\r\n\r\n'
        "[HKEY_CURRENT_USER\\Software\\Classes\\Directory\\shell\\Kotanizer]\r\n"
        '@="Kotanizer ile düzenle"\r\n\r\n'
        "[HKEY_CURRENT_USER\\Software\\Classes\\Directory\\shell\\Kotanizer\\command]\r\n"
        f'@="{command}"\r\n'
    )
    output_path = output_path.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-16")
    return output_path
