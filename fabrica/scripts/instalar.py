#!/usr/bin/env python3
"""Instala la fábrica en un proyecto: copia las piezas y escribe la configuración.

Solo biblioteca estándar (Python 3.11 o más). No toca GitHub ni la red: eso lo hacen los pasos
del comando /fabrica:instalar. No sobrescribe nada que ya exista salvo con --forzar.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
PLANTILLA = PLUGIN / "plantilla"
RECETAS = PLUGIN / "recetas"

# Las reglas del propio sistema: cambiarlas siempre pide la etiqueta de la persona.
RUTAS_DEL_SISTEMA = [
    ".fabrica/",
    "fabrica.toml",
    "01-TOOLS/fabrica/",
    "01-TOOLS/ci/",
    ".claude/",
    ".github/",
    "CLAUDE.md",
    ".gitleaks.toml",
    "02-DOCS/wiki/sdd/constitution.md",
]
IGNORAR = [".fabrica/", ".worktrees/"]
CHECKS = ["estilo", "tipos", "pruebas", "secretos", "rutas-sensibles"]


class Fallo(Exception):
    """Un problema que se cuenta en llano."""


def recetas() -> dict[str, dict]:
    found = {}
    for folder in sorted(RECETAS.iterdir()):
        file = folder / "receta.toml"
        if file.is_file():
            found[folder.name] = tomllib.loads(file.read_text("utf-8"))
    return found


def q(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def lista(items: list[str]) -> str:
    return "[\n" + "".join(f"  {q(item)},\n" for item in items) + "]"


def fabrica_toml(receta: dict, etiqueta: str, extra: list[str]) -> str:
    checks = receta["comprobaciones"]
    sensibles = list(dict.fromkeys([*extra, *RUTAS_DEL_SISTEMA]))
    return f"""# Configuración de la fábrica (herramienta 01-TOOLS/fabrica/fabrica.py y comando /turno).
# Todo lo propio de este proyecto vive aquí.

# Las comprobaciones de cada entrega. Las lanza el programador mientras trabaja y el portero en
# cada entrega. `rapidos` mientras se programa; `bateria` una vez, al final.
[comprobaciones]
estilo = {q(checks["estilo"])}
tipos = {q(checks["tipos"])}
rapidos = {q(checks["rapidos"])}
bateria = {q(checks["bateria"])}

# Lo delicado: una entrega que toca estas rutas no se fusiona sin que TÚ pongas la etiqueta.
# Con `/` al final es una carpeta; sin ella, un fichero exacto.
# Añade aquí lo que no quieras que cambie sin tu permiso (por ejemplo "pagos/").
[aprobacion]
etiqueta = {q(etiqueta)}
rutas_sensibles = {lista(sensibles)}
check_de_etiqueta = "rutas-sensibles"
# Los nombres de los trabajos de .github/workflows/ci.yml y rutas-sensibles.yml.
checks_obligatorios = {json.dumps(CHECKS)}

# Una entrega que toca estas rutas "tiene pantallas" (se apunta en el estado).
[pantallas]
rutas = {json.dumps(receta.get("pantallas", []))}

[topes]
# 0 = sin tope de entregas por turno. Los parones los marca el director con una orden PARAR.
entregas_por_turno = 0
# Minutos sin órdenes antes de cerrar el turno (1440 = un día; 0 = nunca).
minutos_sin_ordenes = 1440
minutos_maximos_esperando = 1440
pausa_tras_pantallas = false

# Opcional: un comando que pone al día tu entorno local tras cada fusión. Quita las almohadillas
# y escribe el tuyo si lo necesitas.
# [actualizar]
# comando = "./arrancar.sh"
# minutos_maximos = 20
"""


def ci_yml(name: str) -> str:
    comun = RECETAS / "_comun"
    return (
        (comun / "cabecera.yml").read_text("utf-8")
        + (RECETAS / name / "jobs.yml").read_text("utf-8")
        + (comun / "secretos.yml").read_text("utf-8")
    )


GITLEAKS = """# Escaneo de claves del check `secretos`. Lista corta y por valor.
[extend]
useDefault = true

# Añade aquí las claves ficticias de tus pruebas, una por línea, para que no salten:
# [[allowlists]]
# description = "Claves ficticias de las pruebas"
# regexes = ['''clave-de-prueba''']
"""


def raiz_git(destino: Path) -> Path:
    try:
        out = subprocess.run(
            ["git", "-C", str(destino), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as error:
        raise Fallo(
            f"{destino} no es un proyecto con git. Entra en la carpeta de tu proyecto "
            "(o crea uno con `git init`) y vuelve a lanzar la instalación."
        ) from error
    root = Path(out).resolve()
    if root != destino.resolve():
        raise Fallo(f"Lanza la instalación desde la carpeta principal del proyecto: {root}")
    return root


def escribir(path: Path, text: str, forzar: bool, hechos: list[str], saltados: list[str], base: Path) -> None:
    rel = str(path.relative_to(base))
    if path.exists() and not forzar:
        saltados.append(rel)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, "utf-8")
    hechos.append(rel)


def instalar(destino: Path, receta_name: str, etiqueta: str, extra: list[str], forzar: bool) -> dict:
    todas = recetas()
    if receta_name not in todas:
        raise Fallo(f"No conozco la receta {receta_name!r}. Las que hay: {', '.join(todas)}.")
    root = raiz_git(destino)
    hechos: list[str] = []
    saltados: list[str] = []

    for source in sorted(PLANTILLA.rglob("*")):
        if not source.is_file():
            continue
        target = root / source.relative_to(PLANTILLA)
        if target.exists() and not forzar:
            saltados.append(str(target.relative_to(root)))
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        hechos.append(str(target.relative_to(root)))

    escribir(root / "fabrica.toml", fabrica_toml(todas[receta_name], etiqueta, extra), forzar, hechos, saltados, root)
    escribir(root / ".github/workflows/ci.yml", ci_yml(receta_name), forzar, hechos, saltados, root)
    escribir(root / ".gitleaks.toml", GITLEAKS, False, hechos, saltados, root)

    ignore = root / ".gitignore"
    lines = ignore.read_text("utf-8").splitlines() if ignore.exists() else []
    missing = [entry for entry in IGNORAR if entry not in lines]
    if missing:
        block = ["", "# La fábrica: buzón, estado y carpetas de trabajo (solo en este ordenador)", *missing]
        ignore.write_text("\n".join([*lines, *block]).lstrip("\n") + "\n", "utf-8")
        hechos.append(".gitignore")

    for folder in ("buzon", "respuestas", "conversaciones"):
        (root / ".fabrica" / folder).mkdir(parents=True, exist_ok=True)

    return {"proyecto": str(root), "receta": receta_name, "etiqueta": etiqueta,
            "escritos": hechos, "ya_estaban": saltados}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destino", type=Path, default=Path.cwd())
    parser.add_argument("--receta", help="python-uv, node u otra")
    parser.add_argument("--etiqueta", default="aprobado")
    parser.add_argument("--sensible", action="append", default=[],
                        help="ruta extra que pide tu etiqueta (se puede repetir)")
    parser.add_argument("--forzar", action="store_true", help="sobrescribe lo que ya exista")
    parser.add_argument("--recetas", action="store_true", help="lista las recetas y termina")
    args = parser.parse_args(argv)
    if args.recetas:
        for name, data in recetas().items():
            estado = "probada" if data.get("probada") else "sin probar todavía"
            print(f"{name}: {data['nombre']} ({estado}). {data['para']}")
        return 0
    if not args.receta:
        parser.error("falta --receta")
    try:
        result = instalar(args.destino, args.receta, args.etiqueta, args.sensible, args.forzar)
    except Fallo as error:
        print(f"No he podido instalar: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
