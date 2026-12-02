"""Lanza una comprobación de `fabrica.toml` por su nombre (estilo, tipos, rapidos o bateria).

Solo biblioteca estándar (Python 3.11 o más). Lo usa el portero cuando la receta del proyecto no
trae sus propios pasos: así el comando vive en un solo sitio, `fabrica.toml`.
"""

import subprocess
import sys
import tomllib
from pathlib import Path

NAMES = ("estilo", "tipos", "rapidos", "bateria")


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in NAMES:
        print(f"Uso: comprobacion.py <{'|'.join(NAMES)}>")
        return 2
    try:
        data = tomllib.loads(Path("fabrica.toml").read_text("utf-8"))
        command = data["comprobaciones"][argv[0]]
    except (OSError, tomllib.TOMLDecodeError, KeyError, TypeError) as error:
        print(f"No puedo leer la comprobación `{argv[0]}` de fabrica.toml: {error}")
        return 2
    if not isinstance(command, str) or not command.strip():
        print(f"La comprobación `{argv[0]}` de fabrica.toml está vacía.")
        return 2
    print(f"$ {command}", flush=True)
    return subprocess.run(command, shell=True, check=False).returncode  # noqa: S602


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
