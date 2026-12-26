"""La puerta de rutas sensibles: una PR que toca una ruta sensible necesita la etiqueta de aprobación.

Solo usa la biblioteca estándar (Python 3.11 o más): corre en GitHub sin instalar nada ni tocar el
código de la PR. La lista de rutas y el nombre de la etiqueta salen de `fabrica.toml`, sección
[aprobacion], leído de la rama principal: una PR no puede encoger la lista que se le aplica.
"""

import argparse
import json
import sys
import tomllib
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CONFIG_NAME = "fabrica.toml"


@dataclass(frozen=True)
class Result:
    passed: bool
    message: str


@dataclass(frozen=True)
class Rules:
    paths: tuple[str, ...]
    label: str
    people: tuple[str, ...] = ()  # vacío = vale la etiqueta de cualquiera


class RulesError(Exception):
    """La configuración no se puede leer: la puerta se queda cerrada."""


def load_rules(path: Path) -> Rules:
    try:
        data = tomllib.loads(path.read_text("utf-8"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise RulesError(f"No puedo leer {CONFIG_NAME}: {error}") from error
    section = data.get("aprobacion")
    if not isinstance(section, dict):
        raise RulesError(f"En {CONFIG_NAME} falta la sección [aprobacion].")
    paths = section.get("rutas_sensibles")
    label = section.get("etiqueta")
    if (
        not isinstance(paths, list)
        or not paths
        or not all(isinstance(item, str) and item.strip() for item in paths)
    ):
        raise RulesError(f"En {CONFIG_NAME}, `rutas_sensibles` debe ser una lista con rutas.")
    if not isinstance(label, str) or not label.strip():
        raise RulesError(f"En {CONFIG_NAME} falta `etiqueta` en [aprobacion].")
    people = section.get("personas", [])
    if not isinstance(people, list) or not all(isinstance(item, str) for item in people):
        raise RulesError(f"En {CONFIG_NAME}, `personas` en [aprobacion] debe ser una lista.")
    return Rules(tuple(paths), label, tuple(name.lower() for name in people))


def last_signer(events: Iterable[Mapping[str, Any]], label: str) -> str:
    """Quién puso la etiqueta por última vez, en minúsculas. Vacío si no consta."""
    signed = [
        event
        for event in events
        if event.get("event") == "labeled" and (event.get("label") or {}).get("name") == label
    ]
    if not signed:
        return ""
    last = max(signed, key=lambda event: str(event.get("created_at") or ""))
    return str((last.get("actor") or {}).get("login") or "").lower()


def touched_paths(files: Iterable[Mapping[str, str]]) -> set[str]:
    """Un fichero movido toca su ruta de origen y la de destino."""
    paths: set[str] = set()
    for file in files:
        paths.add(file["filename"])
        if "previous_filename" in file:
            paths.add(file["previous_filename"])
    return paths


COMPARE_LIMIT = 300  # GitHub no da más ficheros en una comparación: con tantos, no se sabe


def same_delivery(
    before: Mapping[str, Any], after: Mapping[str, Any], commit: Mapping[str, Any], before_sha: str
) -> bool:
    """¿El cambio es solo una mezcla con la rama principal que deja la PR tal como estaba?

    Compara lo que la PR cambia respecto a la rama principal antes y después. Ante la duda, no.
    """
    parents = [parent["sha"] for parent in commit["parents"]]
    if len(parents) != 2 or parents[0] != before_sha:
        return False
    old, new = before["files"], after["files"]
    if len(old) != len(new) or len(old) >= COMPARE_LIMIT:
        return False
    by_name = {file["filename"]: file for file in old}
    for file in new:
        was = by_name.get(file["filename"])
        if was is None or any(
            was.get(key) != file.get(key) for key in ("status", "previous_filename")
        ):
            return False
        same_text = bool(file.get("patch")) and file["patch"] == was.get("patch")
        if file["sha"] != was["sha"] and not same_text:
            return False
    return True


def is_sensitive(path: str, entries: Sequence[str]) -> bool:
    """Sin distinguir mayúsculas (macOS no las distingue). `fabrica.toml.bak` no cuenta.

    Con `/` al final es una carpeta; sin ella, un fichero exacto (o una carpeta con ese nombre).
    """
    text = path.lower()
    while text.startswith(("./", "/")):
        text = text[2:] if text.startswith("./") else text[1:]
    for entry in entries:
        entry = entry.lower()
        if entry.endswith("/"):
            if text.startswith(entry):
                return True
        elif text == entry or text.startswith(entry + "/"):
            return True
    return False


def evaluate(
    files: Sequence[Mapping[str, str]],
    labels: Collection[str],
    *,
    expected: int,
    rules: Rules,
    signer: str = "",
) -> Result:
    if len(files) != expected:
        return Result(
            False,
            f"La lista de ficheros está incompleta: {len(files)} de {expected}. "
            "No se puede comprobar esta PR; hay que revisarla a mano.",
        )
    sensitive = sorted(p for p in touched_paths(files) if is_sensitive(p, rules.paths))
    if not sensitive:
        return Result(True, "La PR no toca rutas sensibles.")
    if rules.label in labels and rules.people and signer not in rules.people:
        return Result(
            False,
            f"La etiqueta {rules.label} la puso {signer or 'alguien que no consta'!r}, que no está "
            f"en `personas` de {CONFIG_NAME}. Tiene que quitarla y ponerla quien sí está.",
        )
    if rules.label in labels:
        return Result(True, f"Toca rutas sensibles y lleva la etiqueta {rules.label}.")
    listed = "\n".join(f"  - {path!r}" for path in sensitive)
    return Result(
        False,
        f"La PR toca rutas sensibles sin la etiqueta {rules.label}:\n{listed}\n"
        f"Si la persona responsable la aprueba, debe poner la etiqueta {rules.label}.",
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr", type=Path, nargs="?", help="JSON de la API: la PR")
    parser.add_argument("files", type=Path, nargs="?", help="JSON de la API: ficheros, por páginas")
    parser.add_argument(
        "--eventos", type=Path, help="JSON de la API: eventos de la PR, por páginas"
    )
    parser.add_argument(
        "--etiqueta", action="store_true", help="solo escribe el nombre de la etiqueta"
    )
    parser.add_argument("--config", type=Path, default=Path(CONFIG_NAME))
    parser.add_argument(
        "--misma-entrega",
        nargs=4,
        metavar=("ANTES", "DESPUES", "COMMIT", "SHA_ANTES"),
        help="sale con 0 si la PR solo se ha puesto al día y su contenido no ha cambiado",
    )
    args = parser.parse_args(argv)
    if args.misma_entrega:
        *names, before_sha = args.misma_entrega
        try:
            data = [json.loads(Path(name).read_text("utf-8")) for name in names]
            same = same_delivery(data[0], data[1], data[2], before_sha)
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"No puedo comparar la PR con la de antes: {error}")
            return 1
        return 0 if same else 1

    try:
        rules = load_rules(args.config)
    except RulesError as error:
        print(f"{error}\nSin configuración legible, la puerta se queda cerrada.")
        return 1
    if args.etiqueta:
        print(rules.label)
        return 0
    if args.pr is None or args.files is None:
        parser.error("faltan los JSON de la PR y de sus ficheros")

    pr = json.loads(args.pr.read_text("utf-8"))
    pages = json.loads(args.files.read_text("utf-8"))
    files = [file for page in pages for file in page]
    labels = {label["name"] for label in pr["labels"]}

    signer = ""
    if args.eventos:
        events = [event for page in json.loads(args.eventos.read_text("utf-8")) for event in page]
        signer = last_signer(events, rules.label)

    result = evaluate(files, labels, expected=pr["changed_files"], rules=rules, signer=signer)
    print(result.message)
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
