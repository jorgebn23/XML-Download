"""Abre o explorador de arquivos na pasta de downloads do CNPJ informado.

Uso:
    python abrir_pasta.py                  # abre a pasta raiz de downloads
    python abrir_pasta.py 12345678000195   # abre a pasta do CNPJ
"""
from __future__ import annotations

import os
import platform
import subprocess
import sys
from pathlib import Path

DOWNLOAD_DIR = os.getenv("SEFAZ_DOWNLOAD_DIR", "downloads")


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    system = platform.system()
    if system == "Windows":
        os.startfile(str(path))
    elif system == "Darwin":
        subprocess.run(["open", str(path)], check=False)
    else:
        subprocess.run(["xdg-open", str(path)], check=False)


def main() -> None:
    cnpj = sys.argv[1].strip() if len(sys.argv) > 1 else ""
    cnpj_digits = "".join(c for c in cnpj if c.isdigit())

    if cnpj_digits:
        folder = Path(DOWNLOAD_DIR) / cnpj_digits
    else:
        folder = Path(DOWNLOAD_DIR)

    print(f"Abrindo: {folder.resolve()}")
    open_folder(folder)


if __name__ == "__main__":
    main()
