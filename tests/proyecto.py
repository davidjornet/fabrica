"""Un proyecto de prueba con la fábrica recién instalada (receta python-uv), para los tests."""

import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "fabrica"


def instalado(receta: str = "python-uv", *extra: str) -> Path:
    root = Path(tempfile.mkdtemp(prefix="fabrica-test-")).resolve()
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    subprocess.run(
        [sys.executable, str(PLUGIN / "scripts" / "instalar.py"), "--destino", str(root),
         "--receta", receta, *extra],
        check=True, capture_output=True,
    )
    return root
