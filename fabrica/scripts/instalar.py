#!/usr/bin/env python3
"""Instala la fábrica en un proyecto: copia las piezas y escribe la configuración.

Solo biblioteca estándar (Python 3.11 o más). No toca GitHub ni la red: eso lo hacen los pasos
de los comandos /fabrica:instalar y /fabrica:actualizar. No sobrescribe nada que ya exista salvo
con --forzar (nunca lo que es del proyecto) o con --actualizar (solo lo que nadie ha retocado).
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
PLANTILLA = PLUGIN / "plantilla"
RECETAS = PLUGIN / "recetas"
# Lo instalado y su huella: así una actualización sabe qué piezas ha retocado el proyecto.
MANIFIESTO = "01-TOOLS/fabrica/piezas.json"
# Huellas de las piezas de las versiones anteriores a que existiera el manifiesto.
HUELLAS = PLUGIN / "scripts" / "huellas.json"
CI = ".github/workflows/ci.yml"
# Son del proyecto desde que se instalan: ni --forzar ni --actualizar las pisan.
DEL_PROYECTO = ("fabrica.toml", ".gitleaks.toml", CI, "02-DOCS/wiki/factory/pendientes.md")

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
# Usuarios de GitHub cuya firma vale. Vacía = la de cualquiera que pueda poner la etiqueta.
personas = []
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

# Lo que solo puede cambiar un pedido a la vez, aunque haya varios programadores: el nombre que
# quieras y sus rutas. Quita las almohadillas si el proyecto tiene base de datos.
# [zonas]
# base-de-datos = ["migrations/"]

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


def huella(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def version() -> str:
    data = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text("utf-8"))
    return str(data["version"])


def piezas(receta_name: str | None) -> dict[str, str]:
    """Las piezas del plugin, por su ruta en el proyecto (sin la configuración)."""
    found = {
        source.relative_to(PLANTILLA).as_posix(): source.read_text("utf-8")
        for source in sorted(PLANTILLA.rglob("*"))
        if source.is_file() and "__pycache__" not in source.parts
    }
    if receta_name is not None:
        found[CI] = ci_yml(receta_name)
    return found


def guardar_manifiesto(root: Path, receta_name: str | None, huellas: dict[str, str]) -> None:
    path = root / MANIFIESTO
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"version": version(), "receta": receta_name, "piezas": dict(sorted(huellas.items()))}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8")


def leer_manifiesto(root: Path) -> dict:
    path = root / MANIFIESTO
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text("utf-8"))
        if not isinstance(data, dict) or not isinstance(data["piezas"], dict):
            raise TypeError("no tiene el formato esperado")
    except (json.JSONDecodeError, UnicodeDecodeError, KeyError, TypeError) as error:
        raise Fallo(f"No puedo leer {MANIFIESTO}: {error}") from error
    return data


def actualizar(destino: Path) -> dict:
    """Pone al día las piezas que nadie ha retocado; las retocadas las deja y las cuenta.

    La versión nueva de cada pieza retocada queda en `.fabrica/actualizacion/` (que git ignora)
    para poder juntar las dos a mano.
    """
    root = raiz_git(destino)
    if not (root / "fabrica.toml").is_file():
        raise Fallo("Aquí no hay una fábrica instalada. Usa /fabrica:instalar.")
    manifiesto = leer_manifiesto(root)
    antiguas = json.loads(HUELLAS.read_text("utf-8"))
    receta_name = manifiesto.get("receta")
    ci = root / CI
    if receta_name is None and ci.is_file():
        actual = huella(ci.read_text("utf-8"))
        receta_name = next((r for r, h in antiguas["ci"].items() if actual in h), None)
    if receta_name is not None and receta_name not in recetas():
        raise Fallo(f"El proyecto usa la receta {receta_name!r}, que ya no existe.")

    actualizadas: list[str] = []
    nuevas: list[str] = []
    retocadas: list[str] = []
    al_dia = 0
    pendiente = root / ".fabrica" / "actualizacion"
    shutil.rmtree(pendiente, ignore_errors=True)
    finales: dict[str, str] = {}
    for rel, text in piezas(receta_name).items():
        target = root / rel
        finales[rel] = huella(text)
        if target.is_symlink():
            raise Fallo(f"{rel} es un enlace simbólico; no lo sigo.")
        if not target.exists():
            escribir(target, text, False, nuevas, [], root)
            continue
        actual = huella(target.read_text("utf-8"))
        conocidas = {manifiesto.get("piezas", {}).get(rel)}
        conocidas |= set(antiguas["piezas"].get(rel, []))
        if rel == CI:
            conocidas |= set(antiguas["ci"].get(receta_name, []))
        if actual == finales[rel]:
            al_dia += 1
        elif rel == "02-DOCS/wiki/factory/pendientes.md":
            al_dia += 1  # las dudas apuntadas son del proyecto
        elif actual in conocidas:
            escribir(target, text, True, actualizadas, [], root)
        else:
            copia = pendiente / rel
            copia.parent.mkdir(parents=True, exist_ok=True)
            copia.write_text(text, "utf-8")
            retocadas.append(rel)
    if receta_name is None:
        retocadas.append(CI)  # sin saber la receta no hay versión nueva que ofrecer
    guardar_manifiesto(root, receta_name, finales)
    return {"proyecto": str(root), "version_anterior": manifiesto.get("version"),
            "version": version(), "receta": receta_name, "actualizadas": actualizadas,
            "nuevas": nuevas, "ya_al_dia": al_dia, "retocadas_sin_tocar": retocadas,
            "versiones_nuevas_en": str(pendiente) if pendiente.is_dir() else None}


def carpetas(destino: Path) -> dict:
    """Las carpetas del buzón, que no viajan por GitHub: hacen falta en cada ordenador."""
    root = raiz_git(destino)
    if not (root / "fabrica.toml").is_file():
        raise Fallo("Aquí no hay una fábrica instalada. Usa /fabrica:instalar.")
    for folder in ("buzon", "respuestas", "conversaciones"):
        (root / ".fabrica" / folder).mkdir(parents=True, exist_ok=True)
    return {"proyecto": str(root), "buzon": str(root / ".fabrica" / "buzon")}


def instalar(destino: Path, receta_name: str, etiqueta: str, extra: list[str], forzar: bool) -> dict:
    todas = recetas()
    if receta_name not in todas:
        raise Fallo(f"No conozco la receta {receta_name!r}. Las que hay: {', '.join(todas)}.")
    root = raiz_git(destino)
    hechos: list[str] = []
    saltados: list[str] = []

    anterior = leer_manifiesto(root)
    huellas = dict(anterior.get("piezas", {}))
    for rel, text in piezas(receta_name).items():
        antes = len(hechos)
        escribir(root / rel, text, forzar and rel not in DEL_PROYECTO, hechos, saltados, root)
        if len(hechos) > antes:
            huellas[rel] = huella(text)
    escribir(root / "fabrica.toml", fabrica_toml(todas[receta_name], etiqueta, extra), False, hechos, saltados, root)
    escribir(root / ".gitleaks.toml", GITLEAKS, False, hechos, saltados, root)
    # Si el control de calidad ya estaba, su receta es la que era, no la que se pide ahora.
    receta_real = anterior.get("receta") if CI in saltados else receta_name
    guardar_manifiesto(root, receta_real, huellas)

    ignore = root / ".gitignore"
    lines = ignore.read_text("utf-8").splitlines() if ignore.exists() else []
    missing = [entry for entry in IGNORAR if entry not in lines]
    if missing:
        block = ["", "# La fábrica: buzón, estado y carpetas de trabajo (solo en este ordenador)", *missing]
        ignore.write_text("\n".join([*lines, *block]).lstrip("\n") + "\n", "utf-8")
        hechos.append(".gitignore")

    carpetas(root)
    return {"proyecto": str(root), "receta": receta_name, "etiqueta": etiqueta,
            "escritos": hechos, "ya_estaban": saltados}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destino", type=Path, default=Path.cwd())
    parser.add_argument("--receta", help="python-uv, node u otra")
    parser.add_argument("--etiqueta", default="aprobado")
    parser.add_argument("--sensible", action="append", default=[],
                        help="ruta extra que pide tu etiqueta (se puede repetir)")
    parser.add_argument("--forzar", action="store_true", help="vuelve a poner las piezas del sistema; respeta la configuración")
    parser.add_argument("--actualizar", action="store_true",
                        help="pone al día una fábrica ya instalada, sin tocar lo retocado")
    parser.add_argument("--carpetas", action="store_true",
                        help="prepara el buzón en este ordenador, en una fábrica que ya existe")
    parser.add_argument("--recetas", action="store_true", help="lista las recetas y termina")
    args = parser.parse_args(argv)
    if args.recetas:
        for name, data in recetas().items():
            estado = "probada" if data.get("probada") else "sin probar todavía"
            print(f"{name}: {data['nombre']} ({estado}). {data['para']}")
        return 0
    if not (args.receta or args.actualizar or args.carpetas):
        parser.error("falta --receta")
    try:
        if args.carpetas:
            result = carpetas(args.destino)
        elif args.actualizar:
            result = actualizar(args.destino)
        else:
            result = instalar(args.destino, args.receta, args.etiqueta, args.sensible, args.forzar)
    except Fallo as error:
        print(f"No he podido terminar: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
