#!/usr/bin/env python3
"""Revisa que todo lo que la fábrica necesita está en su sitio, y dice en llano qué falta.

Solo biblioteca estándar. No cambia nada: solo mira. Sale con 0 si no falta nada imprescindible.
Con --antes revisa solo el ordenador (lo que hace falta antes de instalar).
"""

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

OK, AVISO, FALTA = "BIEN", "AVISO", "FALTA"


def run(*args: str, cwd: Path | None = None) -> tuple[int, str]:
    try:
        done = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""
    return done.returncode, (done.stdout or "").strip()


class Informe:
    def __init__(self) -> None:
        self.lineas: list[tuple[str, str, str]] = []

    def add(self, estado: str, que: str, arreglo: str = "") -> None:
        self.lineas.append((estado, que, arreglo))

    def faltan(self) -> int:
        return sum(1 for estado, _, _ in self.lineas if estado == FALTA)

    def pintar(self) -> None:
        for estado, que, arreglo in self.lineas:
            print(f"[{estado}] {que}")
            if arreglo and estado != OK:
                print(f"        Cómo arreglarlo: {arreglo}")
        print()
        if self.faltan():
            print(f"Faltan {self.faltan()} cosas imprescindibles. Arréglalas y vuelve a comprobar.")
        else:
            print("Todo lo imprescindible está en su sitio.")


def ordenador(inf: Informe) -> None:
    if sys.version_info >= (3, 11):
        inf.add(OK, f"Python {sys.version_info.major}.{sys.version_info.minor}")
    else:
        inf.add(FALTA, f"Python es demasiado antiguo ({sys.version_info.major}.{sys.version_info.minor}); hace falta 3.11 o más.",
                "En Mac, escribe en la terminal: brew install python. Si no tienes brew, instálalo desde https://brew.sh")
    for tool, why, fix in (
        ("git", "git (guarda las versiones del código)", "En Mac, escribe en la terminal: xcode-select --install"),
        ("gh", "gh (habla con GitHub por ti)", "En Mac: brew install gh. Después: gh auth login"),
        ("node", "Node (lo necesita la base de programación)", "En Mac: brew install node"),
    ):
        if shutil.which(tool):
            inf.add(OK, why)
        else:
            inf.add(FALTA, f"No encuentro {why}.", fix)
    if shutil.which("gh"):
        code, _ = run("gh", "auth", "status")
        if code == 0:
            inf.add(OK, "Has entrado en GitHub desde este ordenador")
        else:
            inf.add(FALTA, "No has entrado en GitHub desde este ordenador.",
                    "Escribe en la terminal: gh auth login, y sigue los pasos.")


def proyecto(inf: Informe, root: Path) -> None:
    code, top = run("git", "rev-parse", "--show-toplevel", cwd=root)
    if code != 0:
        inf.add(FALTA, "Esta carpeta no es un proyecto con git.", "Entra en la carpeta de tu proyecto.")
        return
    root = Path(top)
    piezas = ["fabrica.toml", "01-TOOLS/fabrica/fabrica.py", "01-TOOLS/ci/sensitive_paths.py",
              ".claude/commands/turno.md", ".claude/commands/siguiente.md",
              ".github/workflows/ci.yml", ".github/workflows/rutas-sensibles.yml"]
    missing = [p for p in piezas if not (root / p).is_file()]
    if missing:
        inf.add(FALTA, "Faltan piezas de la fábrica: " + ", ".join(missing),
                "Escribe /fabrica:instalar en Claude Code, dentro del proyecto.")
        return
    inf.add(OK, "Las piezas de la fábrica están instaladas")
    try:
        plugin = Path(__file__).resolve().parent.parent / ".claude-plugin/plugin.json"
        nueva = json.loads(plugin.read_text("utf-8"))["version"]
        manifiesto = root / "01-TOOLS/fabrica/piezas.json"
        puesta = json.loads(manifiesto.read_text("utf-8"))["version"] if manifiesto.is_file() else "antigua"
        if puesta != nueva:
            inf.add(AVISO, f"Hay una versión distinta de la fábrica ({nueva}); la de este proyecto es {puesta}.",
                    "Escribe /fabrica:actualizar en Claude Code, sin un turno abierto.")
    except (OSError, ValueError, KeyError, TypeError):
        inf.add(AVISO, "No sé qué versión de la fábrica tiene este proyecto.",
                "Escribe /fabrica:actualizar en Claude Code, sin un turno abierto.")

    etiqueta = ""
    try:
        spec = importlib.util.spec_from_file_location("fabrica_tool", root / "01-TOOLS/fabrica/fabrica.py")
        assert spec and spec.loader
        tool = importlib.util.module_from_spec(spec)
        sys.modules["fabrica_tool"] = tool
        spec.loader.exec_module(tool)
        config = tool.load_config(root / "fabrica.toml")
        etiqueta = config.etiqueta
        pendientes = [n for n in ("estilo", "tipos", "rapidos", "bateria") if "PENDIENTE" in getattr(config, n)]
        if pendientes:
            inf.add(FALTA, "En fabrica.toml faltan por escribir estas comprobaciones: " + ", ".join(pendientes),
                    "Pídele a Claude Code: «rellena las comprobaciones de fabrica.toml para este proyecto».")
        else:
            inf.add(OK, "La configuración (fabrica.toml) se lee bien")
    except Exception as error:  # noqa: BLE001
        inf.add(FALTA, f"La configuración (fabrica.toml) no se puede leer: {error}",
                "Pídele a Claude Code que la corrija, o vuelve a instalar con /fabrica:instalar.")

    code, ignored = run("git", "check-ignore", ".fabrica/buzon/x", cwd=root)
    if code == 0:
        inf.add(OK, "El buzón no se sube a GitHub (git lo ignora)")
    else:
        inf.add(FALTA, "El buzón se subiría a GitHub.", "Añade una línea con .fabrica/ al fichero .gitignore.")

    if (root / ".fabrica/buzon").is_dir():
        inf.add(OK, "El buzón de este ordenador está preparado")
    else:
        inf.add(FALTA, "Falta el buzón en este ordenador (no viaja por GitHub).",
                "Escribe /fabrica:unirse en Claude Code: lo prepara él solo.")

    if (root / ".rsc.json").is_file():
        inf.add(OK, "La base de programación está instalada")
    else:
        inf.add(FALTA, "No encuentro la base de programación (la que sabe programar paso a paso).",
                "Escribe /fabrica:instalar en Claude Code: lo instala él solo.")

    if not shutil.which("gh"):
        return
    code, out = run("gh", "repo", "view", "--json", "nameWithOwner,visibility", cwd=root)
    if code != 0:
        inf.add(FALTA, "El proyecto todavía no está en GitHub.",
                "Escribe en la terminal, dentro del proyecto: gh repo create --private --source . --push")
        return
    repo = json.loads(out)
    name, privado = repo["nameWithOwner"], repo["visibility"].upper() == "PRIVATE"
    inf.add(OK, f"El proyecto está en GitHub: {name} ({'privado' if privado else 'PÚBLICO'})")

    code, out = run("gh", "variable", "get", "CI_RUNNER", cwd=root)
    en_github = code == 0 and out.strip() == "github"
    if en_github:
        inf.add(OK, "El portero corre en las máquinas de GitHub (gasta minutos de tu cuenta)")
    else:
        if not privado:
            inf.add(FALTA, "PELIGRO: el portero está puesto en tu ordenador y el proyecto es público. "
                    "Cualquiera podría ejecutar código en tu ordenador.",
                    "Escribe en la terminal: gh variable set CI_RUNNER --body github   (o haz privado el proyecto)")
        code, out = run("gh", "api", f"repos/{name}/actions/runners", "--jq",
                        '[.runners[] | select(any(.labels[]; .name == "fabrica"))] | map(.status) | join(",")', cwd=root)
        if code == 0 and "online" in out:
            encendidos = out.split(",").count("online")
            inf.add(OK, "Hay un portero encendido" if encendidos == 1 else f"Hay {encendidos} porteros encendidos")
        elif code == 0 and out:
            inf.add(AVISO, "Hay portero, pero está apagado.",
                    "Enciende el ordenador donde lo instalaste, o escribe /fabrica:portero.")
        elif code != 0:
            inf.add(AVISO, "No puedo ver los porteros: solo los ve quien administra el proyecto.",
                    "Si las entregas no se comprueban, pregunta a la persona dueña si hay alguno encendido.")
        else:
            inf.add(FALTA, "No hay portero: nadie comprobaría las entregas.",
                    "Escribe /fabrica:portero en Claude Code para instalarlo en este ordenador.")

    if etiqueta:
        code, out = run("gh", "label", "list", "--search", etiqueta, "--json", "name", "--jq", ".[].name", cwd=root)
        if code == 0 and etiqueta in out.splitlines():
            inf.add(OK, f"La etiqueta de aprobación «{etiqueta}» existe en GitHub")
        else:
            inf.add(FALTA, f"Falta la etiqueta de aprobación «{etiqueta}» en GitHub.",
                    f"Escribe en la terminal: gh label create {etiqueta} --description \"Aprobado por la persona responsable\"")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--antes", action="store_true", help="revisa solo el ordenador")
    parser.add_argument("--proyecto", type=Path, default=Path.cwd())
    args = parser.parse_args()
    inf = Informe()
    ordenador(inf)
    if not args.antes:
        proyecto(inf, args.proyecto)
    inf.pintar()
    return 1 if inf.faltan() else 0


if __name__ == "__main__":
    sys.exit(main())
