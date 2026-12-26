"""Herramienta del turno: buzón de órdenes en ficheros, estado y fusión con puertas.

Solo biblioteca estándar (Python 3.11 o más). No depende del proyecto donde se usa: todo lo
propio de cada proyecto sale de `fabrica.toml`. La herramienta no escribe nunca en `buzon/`.
"""

import argparse
import fcntl
import json
import os
import re
import shlex
import signal
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
import unicodedata
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager, suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, TextIO, TypeVar

MAIN_BRANCH = "main"
CONFIG_NAME = "fabrica.toml"
BASE_DIR = ".fabrica"
FIRST_POST = "1"
POST = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}\Z")


class FabricaError(Exception):
    """Un fallo que se cuenta en llano y no necesita traza."""


class PostBusy(FabricaError):
    """El puesto o el encargo ya lo tiene otro programador."""


# --- configuración -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Config:
    estilo: str
    tipos: str
    rapidos: str
    bateria: str
    etiqueta: str
    rutas_sensibles: tuple[str, ...]
    check_de_etiqueta: str
    checks_obligatorios: tuple[str, ...]
    rutas_pantallas: tuple[str, ...]
    entregas_por_turno: int
    minutos_sin_ordenes: int
    pausa_tras_pantallas: bool
    minutos_maximos_esperando: int = 1440
    # Paso opcional tras cada fusión (sección [actualizar]): vacío = no hay nada que actualizar.
    actualizar_comando: str = ""
    actualizar_minutos: int = 20
    actualizar_lineas: str = ""
    actualizar_rutas_que_paran: tuple[str, ...] = ()
    # Lo que solo puede cambiar una entrega a la vez (sección [zonas]): nombre y rutas.
    zonas: tuple[tuple[str, tuple[str, ...]], ...] = ()
    # Usuarios de GitHub cuya etiqueta vale. Vacío = la de cualquiera que pueda ponerla.
    personas: tuple[str, ...] = ()


def _section(data: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    section = data.get(name)
    if not isinstance(section, dict):
        raise FabricaError(f"En {CONFIG_NAME} falta la sección [{name}].")
    return section


def _text(section: Mapping[str, Any], name: str, key: str) -> str:
    value = section.get(key)
    if not isinstance(value, str) or not value.strip():
        raise FabricaError(f"En {CONFIG_NAME} falta `{key}` en [{name}], o no es un texto.")
    return value


def _texts(
    section: Mapping[str, Any],
    name: str,
    key: str,
    *,
    required: bool = False,
    why: str = "sin rutas sensibles no hay nada que proteger.",
) -> tuple[str, ...]:
    value = section.get(key)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise FabricaError(f"En {CONFIG_NAME}, `{key}` en [{name}] debe ser una lista de textos.")
    if required and not value:
        raise FabricaError(
            f"En {CONFIG_NAME}, `{key}` en [{name}] no puede estar vacía: {why}"
        )
    return tuple(value)


def _positive(section: Mapping[str, Any], name: str, key: str) -> int:
    value = section.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise FabricaError(f"En {CONFIG_NAME}, `{key}` en [{name}] debe ser un número mayor que 0.")
    return value


def _non_negative(section: Mapping[str, Any], name: str, key: str, zero: str) -> int:
    value = section.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise FabricaError(
            f"En {CONFIG_NAME}, `{key}` en [{name}] debe ser un número entero, 0 o mayor "
            f"(0 = {zero})."
        )
    return value


def _update_section(data: Mapping[str, Any]) -> tuple[str, int, str, tuple[str, ...]]:
    section = data.get("actualizar")
    if section is None:
        return "", 20, "", ()
    if not isinstance(section, dict):
        raise FabricaError(f"En {CONFIG_NAME}, [actualizar] debe ser una sección.")
    command = _text(section, "actualizar", "comando")
    if not shlex.split(command):
        raise FabricaError(f"En {CONFIG_NAME}, `comando` en [actualizar] está vacío.")
    minutes = (
        _positive(section, "actualizar", "minutos_maximos") if "minutos_maximos" in section else 20
    )
    lines = ""
    if "lineas_utiles" in section:
        lines = _text(section, "actualizar", "lineas_utiles")
        try:
            re.compile(lines)
        except re.error as error:
            raise FabricaError(
                f"En {CONFIG_NAME}, `lineas_utiles` en [actualizar] no es una expresión válida: "
                f"{error}"
            ) from error
    stops = _texts(section, "actualizar", "rutas_que_paran") if "rutas_que_paran" in section else ()
    return command, minutes, lines, stops


def _zones_section(data: Mapping[str, Any]) -> tuple[tuple[str, tuple[str, ...]], ...]:
    section = data.get("zonas")
    if section is None:
        return ()
    if not isinstance(section, dict):
        raise FabricaError(f"En {CONFIG_NAME}, [zonas] debe ser una sección.")
    zones = []
    for name in section:
        if not SLUG.match(name):
            raise FabricaError(
                f"En {CONFIG_NAME}, el nombre {name!r} de [zonas] no vale: "
                "minúsculas, cifras y guiones."
            )
        zones.append((name, _texts(section, "zonas", name, required=True, why="sin rutas no hay zona.")))
    return tuple(zones)


def load_config(path: Path) -> Config:
    if not path.is_file():
        raise FabricaError(f"No encuentro {CONFIG_NAME} en {path.parent}.")
    try:
        data = tomllib.loads(path.read_text("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise FabricaError(f"No puedo leer {CONFIG_NAME}: {error}") from error
    checks = _section(data, "comprobaciones")
    approval = _section(data, "aprobacion")
    screens = _section(data, "pantallas")
    limits = _section(data, "topes")
    pause = limits.get("pausa_tras_pantallas")
    if not isinstance(pause, bool):
        raise FabricaError(
            f"En {CONFIG_NAME}, `pausa_tras_pantallas` en [topes] debe ser true o false."
        )
    required = _texts(approval, "aprobacion", "checks_obligatorios")
    label_check = _text(approval, "aprobacion", "check_de_etiqueta")
    if label_check not in required:
        raise FabricaError(
            f"En {CONFIG_NAME}, `check_de_etiqueta` ({label_check!r}) en [aprobacion] "
            "debe ser uno de `checks_obligatorios`."
        )
    update_command, update_minutes, update_lines, update_stops = _update_section(data)
    return Config(
        estilo=_text(checks, "comprobaciones", "estilo"),
        tipos=_text(checks, "comprobaciones", "tipos"),
        rapidos=_text(checks, "comprobaciones", "rapidos"),
        bateria=_text(checks, "comprobaciones", "bateria"),
        etiqueta=_text(approval, "aprobacion", "etiqueta"),
        rutas_sensibles=_texts(approval, "aprobacion", "rutas_sensibles", required=True),
        check_de_etiqueta=label_check,
        checks_obligatorios=required,
        rutas_pantallas=_texts(screens, "pantallas", "rutas"),
        entregas_por_turno=_non_negative(limits, "topes", "entregas_por_turno", "sin tope"),
        minutos_sin_ordenes=_non_negative(limits, "topes", "minutos_sin_ordenes", "sin límite"),
        pausa_tras_pantallas=pause,
        minutos_maximos_esperando=(
            _positive(limits, "topes", "minutos_maximos_esperando")
            if "minutos_maximos_esperando" in limits
            else 1440
        ),
        actualizar_comando=update_command,
        actualizar_minutos=update_minutes,
        actualizar_lineas=update_lines,
        actualizar_rutas_que_paran=update_stops,
        zonas=_zones_section(data),
        personas=(
            tuple(name.lower() for name in _texts(approval, "aprobacion", "personas"))
            if "personas" in approval
            else ()
        ),
    )


def find_config(main_root: Path, cwd: Path) -> Path:
    """La del repo principal manda; la de la carpeta de trabajo solo si el principal no tiene."""
    main_config = main_root / CONFIG_NAME
    return main_config if main_config.is_file() else cwd / CONFIG_NAME


# --- puertos ------------------------------------------------------------------------------------


class Git(Protocol):
    def main_root(self, cwd: Path) -> Path: ...

    def update_main(self, root: Path, *, dirty_ok: bool = False) -> str:
        """Pone la rama principal al día, sin tocar nada si no es seguro. Devuelve qué hizo.

        Con `dirty_ok` sigue aunque haya cambios sin guardar: git no pisa ninguno.
        """
        ...

    def tracked_buzon(self, root: Path) -> frozenset[str]:
        """Ficheros de `.fabrica/` que git sigue (no debería haber ninguno)."""
        ...


@dataclass(frozen=True)
class FileChange:
    path: str
    previous: str | None


@dataclass(frozen=True)
class CheckState:
    name: str
    status: str  # "ok", "pending", "fail", "cancelled" o "skipped"
    completed_at: str | None = None  # cuándo terminó; GitHub no lo da para todos los checks


@dataclass(frozen=True)
class PrInfo:
    number: int
    state: str  # OPEN, MERGED o CLOSED
    draft: bool
    labels: tuple[str, ...]
    files: tuple[FileChange, ...]
    expected_files: int
    checks: tuple[CheckState, ...]
    head_sha: str
    base: str = "main"
    mergeable: str = "MERGEABLE"
    committed_at: str | None = None
    label_events: tuple[tuple[str, str], ...] = ()
    branch: str = ""
    label_authors: tuple[tuple[str, str], ...] = ()  # cuándo y quién, por etiqueta puesta


class GitHub(Protocol):
    def view(self, number: int) -> PrInfo: ...

    def merge_squash(self, number: int, head_sha: str) -> None: ...

    def behind(self, head_sha: str) -> int:
        """Cuántos cambios de la rama principal le faltan a ese commit."""
        ...

    def update_branch(self, number: int, head_sha: str) -> str:
        """Mete la rama principal en la de la PR y devuelve el commit nuevo."""
        ...


@dataclass(frozen=True)
class Reserva:
    ref: str
    sha: str
    datos: Mapping[str, str]


class Reservas(Protocol):
    """Apuntes compartidos por todos los puestos, también a distancia. Poner uno es atómico."""

    def poner(self, ref: str, datos: Mapping[str, str]) -> bool:
        """Lo pone solo si no existe. `False` = ya lo tenía alguien."""
        ...

    def lista(self) -> list[Reserva]: ...

    def quitar(self, reserva: Reserva) -> bool:
        """Lo quita solo si sigue siendo el mismo apunte."""
        ...


@dataclass(frozen=True)
class UpdateOutcome:
    code: int | None  # None: el comando no llegó a terminar
    output: str
    why: str | None = None  # por qué no terminó (no se pudo lanzar, pasó el tiempo)


UpdateRunner = Callable[[list[str], Path, float], UpdateOutcome]


def run_update(argv: list[str], cwd: Path, timeout: float) -> UpdateOutcome:
    """Lanza el comando sin shell, en su propio grupo de procesos y con tiempo límite.

    Pasado el tiempo se mata el grupo entero (también los hijos). La salida la filtra quien llama.
    """
    try:
        proc = subprocess.Popen(  # noqa: S603
            argv,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            shell=False,
            start_new_session=True,
        )
    except OSError:
        return UpdateOutcome(None, "", "no se pudo lanzar el comando")
    try:
        output, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
        proc.communicate()
        return UpdateOutcome(None, "", f"pasó el tiempo máximo ({timeout / 60:g} minutos)")
    return UpdateOutcome(proc.returncode, output or "")


def run_check(command: str, cwd: Path) -> int:
    """Una comprobación de `fabrica.toml`, tal como está escrita, con su salida a la vista."""
    return subprocess.run(command, cwd=cwd, shell=True, check=False).returncode  # noqa: S602


class GitCli:
    def main_root(self, cwd: Path) -> Path:
        try:
            done = subprocess.run(  # noqa: S603
                ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],  # noqa: S607
                cwd=cwd,
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError as error:
            raise FabricaError(f"No puedo ejecutar git: {error}") from error
        if done.returncode != 0 or not done.stdout.strip():
            raise FabricaError(f"{cwd} no está dentro de un repositorio git.")
        return Path(done.stdout.strip()).resolve().parent

    def _git(self, root: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603
            ["git", "-C", str(root), *args],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
        )

    def update_main(self, root: Path, *, dirty_ok: bool = False) -> str:
        branch = self._git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        if branch != MAIN_BRANCH:
            return (
                f"La carpeta principal está en {branch or 'una rama desconocida'}, no la actualizo."
            )
        dirty = self._git(root, "status", "--porcelain", "--untracked-files=no").stdout.strip()
        if dirty and not dirty_ok:
            return "La carpeta principal tiene cambios sin guardar; no la actualizo."
        fetched = self._git(root, "fetch", "origin", MAIN_BRANCH)
        if fetched.returncode != 0:
            return f"No pude consultar origin: {fetched.stderr.strip()}"
        incoming = self._git(
            root, "ls-tree", "-r", "--name-only", f"origin/{MAIN_BRANCH}", "--", BASE_DIR
        ).stdout.strip()
        if incoming:
            return (
                f"ATENCIÓN: {MAIN_BRANCH} en origin trae ficheros de {BASE_DIR}/ en git; "
                "no actualizo. Una orden nunca debe viajar por git."
            )
        pulled = self._git(root, "pull", "--ff-only", "origin", MAIN_BRANCH)
        if pulled.returncode != 0:
            return f"No pude actualizar {MAIN_BRANCH}: {pulled.stderr.strip()}"
        return f"{MAIN_BRANCH} al día."

    def tracked_buzon(self, root: Path) -> frozenset[str]:
        done = self._git(root, "ls-files", "-z", "--", BASE_DIR)
        if done.returncode != 0:
            raise FabricaError(
                f"No puedo saber qué sigue git en {BASE_DIR}/: {done.stderr.strip()}"
            )
        return frozenset(name for name in done.stdout.split("\0") if name)


GhRunner = Callable[[list[str]], str]
UPDATE_TRIES = 20
UPDATE_PAUSE = 3.0


def _run_gh(args: list[str]) -> str:
    try:
        done = subprocess.run(  # noqa: S603
            ["gh", *args],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise FabricaError(f"No puedo ejecutar gh: {error}") from error
    if done.returncode != 0:
        raise FabricaError(f"GitHub (gh {' '.join(args[:2])}) falló: {done.stderr.strip()}")
    return done.stdout


def _check_status(item: Mapping[str, Any]) -> str:
    if item.get("__typename") == "StatusContext":
        state = str(item.get("state", "")).upper()
        if state == "SUCCESS":
            return "ok"
        return "pending" if state in ("PENDING", "EXPECTED") else "fail"
    if str(item.get("status", "")).upper() != "COMPLETED":
        return "pending"
    conclusion = str(item.get("conclusion", "")).upper()
    if conclusion == "SUCCESS":
        return "ok"
    if conclusion == "CANCELLED":
        return "cancelled"
    return "skipped" if conclusion in ("NEUTRAL", "SKIPPED") else "fail"


def parse_pr(
    number: int,
    view_json: str,
    files_lines: str,
    events_lines: str = "",
    committed_at: str | None = None,
) -> PrInfo:
    try:
        view = json.loads(view_json)
        files = tuple(
            FileChange(str(item["filename"]), item.get("previous_filename") or None)
            for item in (json.loads(line) for line in files_lines.splitlines() if line.strip())
        )
        labeled = [
            item
            for item in (json.loads(line) for line in events_lines.splitlines() if line.strip())
            if item.get("label") and item.get("at")
        ]
        return PrInfo(
            number=number,
            state=str(view["state"]).upper(),
            draft=bool(view["isDraft"]),
            labels=tuple(str(label["name"]) for label in view["labels"]),
            files=files,
            expected_files=int(view["changedFiles"]),
            checks=tuple(
                CheckState(
                    str(item.get("name") or item.get("context")),
                    _check_status(item),
                    str(item["completedAt"]) if item.get("completedAt") else None,
                )
                for item in view["statusCheckRollup"]
            ),
            head_sha=str(view["headRefOid"]),
            branch=str(view.get("headRefName") or ""),
            base=str(view["baseRefName"]),
            mergeable=str(view["mergeable"]).upper(),
            committed_at=committed_at,
            label_events=tuple((str(item["label"]), str(item["at"])) for item in labeled),
            label_authors=tuple((str(item["at"]), str(item.get("by") or "")) for item in labeled),
        )
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        raise FabricaError(f"GitHub devolvió algo que no entiendo para la PR #{number}.") from error


class GhCli:
    def __init__(
        self, runner: GhRunner = _run_gh, sleep: Callable[[float], None] = time.sleep
    ) -> None:
        self._run = runner
        self._sleep = sleep

    def _compare(self, head_sha: str, key: str) -> int:
        path = f"repos/{{owner}}/{{repo}}/compare/{MAIN_BRANCH}...{head_sha}"
        text = self._run(["api", path, "--jq", f".{key}"]).strip()
        if not text.isdigit():
            raise FabricaError("GitHub no dice si la PR está al día con la rama principal.")
        return int(text)

    def behind(self, head_sha: str) -> int:
        return self._compare(head_sha, "behind_by")

    def update_branch(self, number: int, head_sha: str) -> str:
        """GitHub hace la mezcla. Solo se acepta si el resultado es esa mezcla y nada más."""
        pull = f"repos/{{owner}}/{{repo}}/pulls/{number}"
        self._run(
            ["api", "-X", "PUT", f"{pull}/update-branch", "-f", f"expected_head_sha={head_sha}"]
        )
        new = head_sha
        for _ in range(UPDATE_TRIES):
            new = self._run(["api", pull, "--jq", ".head.sha"]).strip()
            if new != head_sha:
                break
            self._sleep(UPDATE_PAUSE)
        else:
            raise FabricaError(f"GitHub no ha puesto al día la PR #{number} a tiempo.")
        parents = self._run(
            [
                "api",
                f"repos/{{owner}}/{{repo}}/commits/{new}",
                "--jq",
                '[.parents[].sha] | join(" ")',
            ]
        ).split()
        if len(parents) != 2 or parents[0] != head_sha or self._compare(parents[1], "ahead_by"):
            raise FabricaError(
                f"La PR #{number} ha cambiado mientras se ponía al día; hace falta otro APROBAR."
            )
        return new

    def view(self, number: int) -> PrInfo:
        fields = (
            "state,isDraft,headRefOid,changedFiles,labels,statusCheckRollup,"
            "baseRefName,headRefName,mergeable"
        )
        view = self._run(["pr", "view", str(number), "--json", fields])
        # La fecha se pide para el último commit exacto: la lista de commits de una PR que da
        # GitHub se corta en 100, y con más el «último» sería uno viejo.
        try:
            head = str(json.loads(view)["headRefOid"])
        except (json.JSONDecodeError, KeyError, TypeError) as error:
            raise FabricaError(
                f"GitHub devolvió algo que no entiendo para la PR #{number}."
            ) from error
        committed = self._run(
            ["api", f"repos/{{owner}}/{{repo}}/commits/{head}", "--jq", ".commit.committer.date"]
        ).strip()
        files = self._run(
            [
                "api",
                f"repos/{{owner}}/{{repo}}/pulls/{number}/files",
                "--paginate",
                "--jq",
                ".[] | {filename, previous_filename}",
            ]
        )
        events = self._run(
            [
                "api",
                f"repos/{{owner}}/{{repo}}/issues/{number}/events",
                "--paginate",
                "--jq",
                '.[] | select(.event == "labeled") | {label: .label.name, at: .created_at, by: .actor.login}',
            ]
        )
        return parse_pr(number, view, files, events, committed or None)

    def merge_squash(self, number: int, head_sha: str) -> None:
        self._run(["pr", "merge", str(number), "--squash", "--match-head-commit", head_sha])


# --- reservas ------------------------------------------------------------------------------------

RESERVAS_REF = "refs/fabrica/"
REF_ENTREGA = RESERVAS_REF + "reservas/"
REF_ZONA = RESERVAS_REF + "zonas/"
REF_ENTRADA = RESERVAS_REF + "entrada"


class GitReservas:
    """Cada apunte es una referencia en `origin`, fuera de las ramas, con sus datos en el mensaje.

    `git push` con `--force-with-lease` vacío solo crea la referencia si no existe: aunque dos
    puestos lo intenten a la vez, solo uno la pone. No lleva código ni órdenes.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def _git(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
        who = {
            "GIT_AUTHOR_NAME": "fabrica",
            "GIT_AUTHOR_EMAIL": "fabrica@localhost",
            "GIT_COMMITTER_NAME": "fabrica",
            "GIT_COMMITTER_EMAIL": "fabrica@localhost",
            "GIT_TERMINAL_PROMPT": "0",
            "LC_ALL": "C",
        }
        try:
            return subprocess.run(  # noqa: S603
                ["git", "-C", str(self.root), *args],  # noqa: S607
                input=stdin,
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
                env={**os.environ, **who},
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise FabricaError(f"No puedo hablar con origin para las reservas: {error}") from error

    def _ok(self, *args: str, stdin: str = "") -> str:
        done = self._git(*args, stdin=stdin)
        if done.returncode != 0:
            raise FabricaError(f"Las reservas en origin fallaron: {clean_line(done.stderr)}")
        return done.stdout.strip()

    def _remote(self, pattern: str) -> dict[str, str]:
        lines = self._ok("ls-remote", "origin", pattern).splitlines()
        return {ref: sha for sha, ref in (line.split("\t", 1) for line in lines)}

    def poner(self, ref: str, datos: Mapping[str, str]) -> bool:
        tree = self._ok("mktree")
        message = json.dumps(dict(datos), ensure_ascii=False)
        sha = self._ok("-c", "commit.gpgsign=false", "commit-tree", tree, stdin=message)
        # Sin los hooks del proyecto: no se sube código, solo un apunte vacío.
        push = self._git(
            "push", "--no-verify", "--quiet", f"--force-with-lease={ref}:", "origin", f"{sha}:{ref}"
        )
        if push.returncode == 0:
            return True
        if ref in self._remote(ref):
            return False
        raise FabricaError(f"No pude apuntar la reserva en origin: {clean_line(push.stderr)}")

    def lista(self) -> list[Reserva]:
        found = []
        for ref, sha in sorted(self._remote(RESERVAS_REF + "*").items()):
            if self._git("cat-file", "-e", f"{sha}^{{commit}}").returncode != 0:
                fetched = self._git("fetch", "--quiet", "--no-tags", "--depth=1", "origin", ref)
                if fetched.returncode != 0:
                    continue  # la acaban de quitar
            text = self._git("log", "-1", "--format=%B", sha).stdout
            try:
                data = json.loads(text)
                datos = {str(k): str(v) for k, v in data.items()}
            except (json.JSONDecodeError, AttributeError):
                datos = {}
            found.append(Reserva(ref, sha, datos))
        return found

    def quitar(self, reserva: Reserva) -> bool:
        lease = f"--force-with-lease={reserva.ref}:{reserva.sha}"
        push = self._git("push", "--no-verify", "--quiet", lease, "origin", f":{reserva.ref}")
        return push.returncode == 0


# --- quién tiene el puesto -----------------------------------------------------------------------


def _ps(pid: int, field_name: str) -> str:
    try:
        done = subprocess.run(  # noqa: S603
            ["ps", "-o", f"{field_name}=", "-p", str(pid)],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "LC_ALL": "C"},
        )
    except OSError:
        return ""
    return " ".join(done.stdout.split())


def process_mark(pid: int) -> str | None:
    """Un proceso concreto: su número y cuándo arrancó (los números se reutilizan)."""
    started = _ps(pid, "lstart")
    return f"{pid} {started}" if started else None


def session_mark() -> str | None:
    """La ventana del programador: el proceso `claude` del que cuelga esta herramienta."""
    pid = os.getppid()
    for _ in range(12):
        if pid <= 1:
            return None
        if _ps(pid, "comm").rsplit("/", 1)[-1] == "claude":
            return process_mark(pid)
        parent = _ps(pid, "ppid")
        if not parent.isdigit():
            return None
        pid = int(parent)
    return None


def mark_is_alive(mark: str) -> bool:
    pid = mark.split(" ", 1)[0]
    return pid.isdigit() and process_mark(int(pid)) == mark


# --- sitios y entorno ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Store:
    """Los ficheros del turno de un puesto, siempre en la carpeta principal del repo.

    El puesto 1 vive en `.fabrica/`, como siempre; los demás, en `.fabrica/puestos/<puesto>/`.
    """

    root: Path
    puesto: str = "1"
    tracked: frozenset[str] = frozenset()
    clock: Callable[[], datetime] | None = None
    settle: float = 0.0

    @property
    def common(self) -> Path:
        """Lo que comparten todos los puestos de esta carpeta."""
        return self.root / BASE_DIR

    @property
    def base(self) -> Path:
        if self.puesto == FIRST_POST:
            return self.common
        return self.common / "puestos" / self.puesto

    def tracked_name(self, name: str) -> str:
        return (self.buzon / name).relative_to(self.root).as_posix()

    @property
    def lock_file(self) -> Path:
        return self.base / "turno.lock"

    def check(self) -> None:
        """Nada de `.fabrica/` puede ser un enlace simbólico: no se sigue, se rechaza."""
        for path in (
            self.common,
            self.common / "puestos",
            self.base,
            self.buzon,
            self.respuestas,
            self.estado_md,
            self.turno_json,
            self.lock_file,
        ):
            if path.is_symlink():
                raise FabricaError(
                    f"{path} es un enlace simbólico. No sigo enlaces dentro de {BASE_DIR}/; "
                    "debe ser un fichero o carpeta normal."
                )

    @property
    def buzon(self) -> Path:
        return self.base / "buzon"

    @property
    def respuestas(self) -> Path:
        return self.base / "respuestas"

    @property
    def estado_md(self) -> Path:
        return self.base / "estado.md"

    @property
    def turno_json(self) -> Path:
        return self.base / "turno.json"


@dataclass
class Env:
    git: Git
    github: GitHub = field(default_factory=GhCli)
    cwd: Path = field(default_factory=Path.cwd)
    stdin: TextIO = field(default_factory=lambda: sys.stdin)
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    sleep: Callable[[float], None] = field(default=time.sleep)
    settle_seconds: float = 2.0
    out: TextIO = field(default_factory=lambda: sys.stdout)
    err: TextIO = field(default_factory=lambda: sys.stderr)
    update: UpdateRunner = field(default=run_update)
    reservas: Reservas | None = None  # por defecto, las de `origin`
    session: Callable[[], str | None] = field(default=session_mark)
    alive: Callable[[str], bool] = field(default=mark_is_alive)
    machine_dir: Path = field(default_factory=lambda: Path.home() / ".cache" / "fabrica")
    run_check: Callable[[str, Path], int] = field(default=run_check)


# --- órdenes -------------------------------------------------------------------------------------

ORDER_NAME = re.compile(r"^(O-([0-9]{4,18}))\.md\Z")
PR_ARG = re.compile(r"^#([1-9][0-9]{0,8})\Z")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*\Z")
MAX_ORDER_BYTES = 64 * 1024
VERBS_WITH_PR = ("APROBAR", "CAMBIOS")
VERBS_WITHOUT_ARGS = ("TAREA", "ESPERAR", "PARAR")


@dataclass(frozen=True)
class Order:
    id: str
    number: int
    valid: bool
    verb: str | None = None
    pr: int | None = None
    slug: str | None = None
    reason: str | None = None
    body: str = ""

    def as_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "verbo": self.verb,
            "pr": self.pr,
            "slug": self.slug,
            "valida": self.valid,
            "motivo": self.reason,
            "texto": self.body,
        }


def _invalid(order_id: str, reason: str) -> Order:
    return Order(order_id, int(order_id[2:]), False, reason=reason)


def parse_order(order_id: str, text: str) -> Order:
    first, _, rest = text.lstrip("﻿").partition("\n")
    body = rest.strip()
    parts = first.split()
    if not parts:
        return _invalid(order_id, "La primera línea está vacía: debe empezar por el verbo.")
    verb = parts[0].upper()
    args = parts[1:]
    number = int(order_id[2:])
    if verb in VERBS_WITH_PR:
        if len(args) != 1 or not (match := PR_ARG.match(args[0])):
            return _invalid(
                order_id, f"{verb} necesita el número de la PR, por ejemplo {verb} #12."
            )
        return Order(order_id, number, True, verb=verb, pr=int(match.group(1)), body=body)
    if verb == "SIGUIENTE":
        if len(args) > 1 or (args and not SLUG.match(args[0])):
            return _invalid(
                order_id, "SIGUIENTE admite solo un slug: minúsculas, cifras y guiones."
            )
        return Order(order_id, number, True, verb=verb, slug=args[0] if args else None, body=body)
    if verb in VERBS_WITHOUT_ARGS:
        if args:
            return _invalid(order_id, f"{verb} va solo en la primera línea; el resto, debajo.")
        return Order(order_id, number, True, verb=verb, body=body)
    return _invalid(
        order_id,
        f"No conozco el verbo {parts[0]!r}. "
        "Valen APROBAR, CAMBIOS, SIGUIENTE, TAREA, ESPERAR y PARAR.",
    )


def _read_order_file(path: Path) -> str | None:
    """Texto de un fichero normal, sin seguir enlaces. None si no es un fichero normal."""
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            return None
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as handle:
        data = handle.read(MAX_ORDER_BYTES + 1)
    if len(data) > MAX_ORDER_BYTES:
        raise ValueError("pesa más de 64 KB")
    return data.decode("utf-8")


def read_order(path: Path, store: Store) -> Order:
    match = ORDER_NAME.match(path.name)
    if match is None:
        raise FabricaError(f"{path.name} no es un nombre de orden.")
    order_id = match.group(1)
    if store.tracked_name(path.name) in store.tracked:
        return _invalid(
            order_id, "El fichero está bajo control de git: una orden nunca vive en git."
        )
    if path.is_symlink():
        return _invalid(order_id, "La orden es un enlace simbólico y no se sigue.")
    try:
        text = _read_order_file(path)
    except (ValueError, UnicodeDecodeError) as error:
        return _invalid(order_id, f"No se puede leer la orden como texto: {error}.")
    if text is None:
        return _invalid(order_id, "La orden no es un fichero normal.")
    return parse_order(order_id, text)


def _still_being_written(store: Store, path: Path) -> bool:
    """Un fichero normal tocado hace menos de `settle` segundos puede estar a medio escribir."""
    if store.clock is None or store.settle <= 0:
        return False
    try:
        info = path.lstat()
    except OSError:
        return False
    if not stat.S_ISREG(info.st_mode):
        return False
    return store.clock().timestamp() - info.st_mtime < store.settle


def read_orders(store: Store) -> list[Order]:
    """Todas las órdenes del buzón, en orden de número."""
    if store.buzon.is_symlink():
        raise FabricaError("El buzón es un enlace simbólico y no lo leo. Debe ser una carpeta.")
    if not store.buzon.is_dir():
        return []
    paths = [
        Path(entry.path)
        for entry in os.scandir(store.buzon)
        if ORDER_NAME.match(entry.name) and not _still_being_written(store, Path(entry.path))
    ]
    orders = [read_order(path, store) for path in paths]
    return sorted(orders, key=lambda order: (order.number, order.id))


def answered(store: Store, order_id: str) -> bool:
    """Cuenta solo un fichero normal: un enlace o una carpeta no son una respuesta."""
    try:
        return stat.S_ISREG((store.respuestas / f"{order_id}.md").lstat().st_mode)
    except OSError:
        return False


def pending_orders(store: Store) -> list[Order]:
    return [order for order in read_orders(store) if not answered(store, order.id)]


# --- ficheros atómicos y turno ------------------------------------------------------------------

ORDER_ID = re.compile(r"^O-[0-9]{4,18}\Z")
WATCH_REASONS = ("revision", "aprobada", "etiqueta", "cambios")
# Los motivos de vigilancia que esperan a GitHub o a quien pone la etiqueta, no al director.
WAITING_REASONS = ("aprobada", "etiqueta")
# Lo que `check_merge` dice cuando una PR solo espera: la etiqueta o las comprobaciones.
WAITING_CODES = frozenset({"etiqueta", "pendiente"})
TURNO_KEYS = (
    "abierto",
    "desde",
    "haciendo",
    "entregas",
    "pausa",
    "vigiladas",
    "ultima_orden",
    "cierre",
)
RECOVER = (
    "Para empezar de cero: `estado --abrir --nuevo` "
    "(se pierde el estado del turno, no el buzón ni las respuestas)."
)
MAX_NOTICES = 10
T = TypeVar("T")


def write_atomic(path: Path, text: str) -> None:
    """Escribe en un temporal de la misma carpeta y lo renombra: nadie lee un fichero a medias."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def clean_line(text: str, limit: int = 200) -> str:
    """Una sola línea, sin caracteres de control y con tope: texto libre que acaba en estado.md."""
    flat = "".join(" " if unicodedata.category(char).startswith("C") else char for char in text)
    flat = " ".join(flat.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_turno(moment: datetime) -> dict[str, Any]:
    return {
        "abierto": True,
        "desde": stamp(moment),
        "haciendo": None,
        "entregas": [],
        "pausa": {"activa": False, "motivo": None},
        "vigiladas": [],
        "ultima_orden": None,
        "cierre": None,
        "aprobaciones": {},
        "avisos": [],
        "fusionadas": [],
        "sesion": None,
    }


def _valid_turno(data: Any) -> bool:
    if not isinstance(data, dict) or not all(key in data for key in TURNO_KEYS):
        return False
    pause = data["pausa"]
    watched = data["vigiladas"]
    return (
        isinstance(data["abierto"], bool)
        and isinstance(data["entregas"], list)
        and all(isinstance(e, dict) and "slug" in e and "pr" in e for e in data["entregas"])
        and isinstance(pause, dict)
        and "activa" in pause
        and isinstance(watched, list)
        and all(isinstance(w, dict) and isinstance(w.get("pr"), int) for w in watched)
        and (data["cierre"] is None or isinstance(data["cierre"], dict))
    )


def load_turno(store: Store) -> dict[str, Any] | None:
    if not store.turno_json.is_file():
        return None
    try:
        data = json.loads(store.turno_json.read_text("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise FabricaError(f"No puedo leer {store.turno_json}: {error}. {RECOVER}") from error
    if not _valid_turno(data):
        raise FabricaError(f"{store.turno_json} no tiene el formato esperado. {RECOVER}")
    data.setdefault("aprobaciones", {})
    data.setdefault("avisos", [])
    data.setdefault("fusionadas", [])
    data.setdefault("sesion", None)
    return data  # type: ignore[no-any-return]


def add_notice(turno: dict[str, Any], text: str) -> None:
    notice = clean_line(text)
    if notice in turno["avisos"]:
        return
    turno["avisos"] = [*turno["avisos"], notice][-MAX_NOTICES:]


def render_estado(
    turno: dict[str, Any] | None, config: Config | None, puesto: str = FIRST_POST
) -> str:
    title = "# Estado del turno" if puesto == FIRST_POST else f"# Estado del turno (puesto {puesto})"
    lines = [title, ""]
    if turno is None:
        return "\n".join([*lines, "No hay ningún turno abierto.", ""])
    if turno["abierto"]:
        lines.append(f"Turno abierto desde {turno['desde']}.")
    else:
        cierre = turno["cierre"] or {}
        lines.append(f"Turno cerrado ({cierre.get('cuando')}). Motivo: {cierre.get('motivo')}.")
        lines.append(f"Se abrió el {turno['desde']}.")
    lines.append(f"Ahora: {turno['haciendo'] or 'nada en concreto'}.")
    pause = turno["pausa"]
    if pause["activa"]:
        lines.append(f"En pausa: {pause['motivo']}. Solo una orden la levanta.")
    lines.append("")
    groups = (
        ("revision", "Esperan la revisión del director"),
        ("aprobada", "Aprobadas, esperan las comprobaciones en verde"),
        ("etiqueta", "Esperan la etiqueta de aprobación"),
        ("cambios", "Con cambios pedidos"),
    )
    for reason, title in groups:
        lines.append(f"## {title}")
        prs = [f"- #{w['pr']}" for w in turno["vigiladas"] if w["motivo"] == reason]
        lines.extend(prs or ["- Ninguna."])
        lines.append("")
    if turno["avisos"]:
        lines.append("## Avisos")
        lines.extend(f"- {notice}" for notice in turno["avisos"])
        lines.append("")
    total = ""
    if config:
        total = f" de {config.entregas_por_turno}" if config.entregas_por_turno else " (sin tope)"
    lines.append(f"Entregas del turno: {len(turno['entregas'])}{total}.")
    for delivery in turno["entregas"]:
        pr = f"PR #{delivery['pr']}" if delivery["pr"] else "sin PR"
        screens = ", con pantallas" if delivery["pantallas"] else ""
        lines.append(f"- {delivery['slug']} ({pr}{screens})")
    merged = turno.get("fusionadas", [])
    if merged:
        lines.append("Fusionadas en el turno: " + ", ".join(f"#{pr}" for pr in merged) + ".")
    lines.append(f"Última orden atendida: {turno['ultima_orden'] or 'ninguna'}.")
    lines.append("")
    return "\n".join(lines)


def save_turno(store: Store, turno: dict[str, Any], config: Config | None) -> None:
    write_atomic(store.turno_json, json.dumps(turno, ensure_ascii=False, indent=2) + "\n")
    write_atomic(store.estado_md, render_estado(turno, config, store.puesto))


@contextmanager
def file_lock(path: Path, on_wait: Callable[[], None] | None = None) -> Iterator[None]:
    """Un cerrojo del sistema: se suelta solo si el proceso muere."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if on_wait:
                on_wait()
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def locked(store: Store) -> AbstractContextManager[None]:
    """Cerrojo de `turno.lock`: quien lee, cambia y guarda el turno no deja que otro se cuele."""
    return file_lock(store.lock_file)


def main_folder_lock(store: Store) -> AbstractContextManager[None]:
    """La carpeta principal la comparten todos los puestos: solo uno la toca a la vez."""
    return file_lock(store.common / "principal.lock")


def try_config(env: Env, store: Store) -> Config | None:
    try:
        return load_config(find_config(store.root, env.cwd))
    except FabricaError:
        return None


def need_config(env: Env, store: Store) -> Config:
    return load_config(find_config(store.root, env.cwd))


def edit_turno(  # noqa: UP047 (Python 3.11: sin sintaxis de parámetros de tipo)
    env: Env,
    store: Store,
    mutate: Callable[[dict[str, Any] | None], tuple[dict[str, Any] | None, T]],
    *,
    ignore_current: bool = False,
) -> T:
    """Lee el turno fresco bajo cerrojo, lo cambia y lo guarda. `None` = no guardar nada."""
    config = try_config(env, store)
    with locked(store):
        current = None if ignore_current else load_turno(store)
        new, result = mutate(current)
        if new is not None:
            save_turno(store, new, config)
    return result


def unwatch(turno: dict[str, Any], number: int, reasons: Sequence[str] = WATCH_REASONS) -> None:
    turno["vigiladas"] = [
        w for w in turno["vigiladas"] if not (w["pr"] == number and w["motivo"] in reasons)
    ]


def drop_watch(env: Env, store: Store, number: int, why: str) -> None:
    """Una PR que no se puede fusionar deja de vigilarse y queda dicho por qué."""

    def mutate(turno: dict[str, Any] | None) -> tuple[dict[str, Any] | None, None]:
        if turno is None:
            return None, None
        unwatch(turno, number, ("aprobada", "etiqueta"))
        add_notice(turno, f"PR #{number}: no se pudo fusionar: {why}")
        return turno, None

    edit_turno(env, store, mutate)


# --- subcomandos ---------------------------------------------------------------------------------


def _dump(env: Env, data: Any) -> None:
    env.out.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def cmd_pendientes(env: Env, store: Store, args: argparse.Namespace) -> int:
    _dump(env, [order.as_json() for order in pending_orders(store)])
    return 0


def cmd_responder(env: Env, store: Store, args: argparse.Namespace) -> int:
    order_id: str = args.orden
    if not ORDER_ID.match(order_id):
        raise FabricaError(f"{order_id!r} no es un número de orden. Usa O-0001, O-0002…")
    if not os.path.lexists(store.buzon / f"{order_id}.md"):
        env.err.write(f"La orden {order_id} no existe en el buzón.\n")
        return 1
    text = env.stdin.read().strip()
    if not text:
        env.err.write("La respuesta está vacía: cuenta qué hiciste y con qué resultado.\n")
        return 1
    store.respuestas.mkdir(parents=True, exist_ok=True)
    final = store.respuestas / f"{order_id}.md"
    fd, tmp_name = tempfile.mkstemp(dir=store.respuestas, prefix=f".{order_id}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
        try:
            os.link(tmp_name, final)  # falla si ya existe: nunca se pisa una respuesta
        except FileExistsError:
            if not answered(store, order_id):
                raise FabricaError(
                    f"En respuestas/ hay algo con el nombre {order_id}.md que no es un fichero "
                    "normal (¿un enlace?). No lo piso: revísalo a mano."
                ) from None
            env.err.write(f"La orden {order_id} ya tiene respuesta; no la piso.\n")
            return 1
    finally:
        Path(tmp_name).unlink(missing_ok=True)

    def mutate(turno: dict[str, Any] | None) -> tuple[dict[str, Any] | None, None]:
        if turno is None:
            return None, None
        turno["ultima_orden"] = order_id
        return turno, None

    edit_turno(env, store, mutate)
    env.out.write(f"Respuesta guardada: {order_id}.\n")
    return 0


def _parse_watch(value: str) -> tuple[int, str]:
    pr, _, reason = value.partition(":")
    if not (pr.isascii() and pr.isdigit()) or int(pr) < 1 or reason not in WATCH_REASONS:
        raise FabricaError(
            f"{value!r} no vale. Usa N:motivo, con motivo {', '.join(WATCH_REASONS)}; "
            "por ejemplo 12:etiqueta."
        )
    return int(pr), reason


def touches_screens(config: Config, pr: PrInfo) -> bool:
    return any(
        path_matches(path, entry) for path in pr_paths(pr) for entry in config.rutas_pantallas
    )


def detect_screens(env: Env, args: argparse.Namespace, config: Config | None) -> bool:
    if args.pantallas != "auto":
        return bool(args.pantallas == "si")
    if config is None:
        return True  # sin configuración legible, lo seguro es suponer pantallas y pausar
    if args.pr is None:
        return False
    try:
        return touches_screens(config, env.github.view(args.pr))
    except FabricaError as error:
        env.err.write(f"{error} Supongo que hay pantallas y pauso el turno.\n")
        return True


def cmd_estado(env: Env, store: Store, args: argparse.Namespace) -> int:
    config = try_config(env, store)
    if args.orden_atendida and not ORDER_ID.match(args.orden_atendida):
        raise FabricaError(f"{args.orden_atendida!r} no es un número de orden (O-0001…).")
    if args.entrega and not SLUG.match(args.entrega):
        raise FabricaError("El slug de la entrega: minúsculas, cifras y guiones.")
    if args.nuevo and not args.abrir:
        raise FabricaError("`--nuevo` solo se usa junto a `--abrir`.")
    watches = [_parse_watch(value) for value in args.vigilar]
    screens = detect_screens(env, args, config) if args.entrega else False
    notes: list[str] = []
    session = env.session() if args.abrir else None

    def mutate(turno: dict[str, Any] | None) -> tuple[dict[str, Any] | None, None]:
        if args.abrir:
            owner = turno["sesion"] if turno is not None and turno["abierto"] else None
            if owner and owner != session and env.alive(owner):
                raise PostBusy(
                    f"El puesto {store.puesto} ya lo tiene otra ventana de programador abierta. "
                    "Usa otro puesto."
                )
            if turno is not None and turno["abierto"] and not args.nuevo:
                notes.append(f"El turno ya estaba abierto desde {turno['desde']}; lo mantengo.")
            else:
                turno = new_turno(env.now())
            turno["sesion"] = session
        elif turno is None:
            raise FabricaError("No hay turno abierto. Ábrelo con `estado --abrir`.")
        elif not turno["abierto"]:
            raise FabricaError("El turno está cerrado. Abre uno nuevo con `estado --abrir`.")
        if args.haciendo is not None:
            turno["haciendo"] = clean_line(args.haciendo)
        for pr, reason in watches:
            turno["vigiladas"] = [w for w in turno["vigiladas"] if w["pr"] != pr]
            turno["vigiladas"].append({"pr": pr, "motivo": reason})
        for pr in args.dejar_de_vigilar:
            turno["vigiladas"] = [w for w in turno["vigiladas"] if w["pr"] != pr]
        if args.entrega:
            known = [
                e
                for e in turno["entregas"]
                if (args.pr is not None and e["pr"] == args.pr)
                or (args.pr is None and e["pr"] is None and e["slug"] == args.entrega)
            ]
            if not known:
                turno["entregas"].append(
                    {"slug": args.entrega, "pr": args.pr, "pantallas": screens}
                )
            if screens and (config is None or config.pausa_tras_pantallas):
                turno["pausa"] = {
                    "activa": True,
                    "motivo": "entrega con pantallas: hay que verlas antes de seguir",
                }
        if args.pausa is not None:
            turno["pausa"] = {"activa": True, "motivo": clean_line(args.pausa)}
        if args.reanudar:
            turno["pausa"] = {"activa": False, "motivo": None}
        if args.orden_atendida:
            turno["ultima_orden"] = args.orden_atendida
        if args.cerrar is not None:
            turno["abierto"] = False
            turno["cierre"] = {"motivo": clean_line(args.cerrar), "cuando": stamp(env.now())}
        return turno, None

    try:
        edit_turno(env, store, mutate, ignore_current=False)
    except FabricaError as error:
        # `--nuevo` es para cuando `turno.json` está roto; un puesto ocupado no lo está.
        if isinstance(error, PostBusy) or not (args.abrir and args.nuevo):
            raise
        edit_turno(env, store, mutate, ignore_current=True)
    for note in notes:
        env.out.write(note + "\n")
    env.out.write(f"Estado al día: {store.estado_md}\n")
    return 0


# --- reservar un encargo o una zona --------------------------------------------------------------

EXIT_BUSY = 5
ENTRY_STALE = 600.0  # segundos: una entrada que dura más se da por abandonada
ENTRY_WAIT = 120.0
ENTRY_PAUSE = 5.0


def reservas_of(env: Env, store: Store) -> Reservas:
    return env.reservas if env.reservas is not None else GitReservas(store.root)


def machine_id(store: Store) -> str:
    """Un número al azar para esta carpeta. No dice nada del ordenador: se ve en GitHub."""
    path = store.common / "maquina"
    with file_lock(store.common / "maquina.lock"):
        if path.is_symlink():
            raise FabricaError(f"{path} es un enlace simbólico y no lo sigo.")
        if path.is_file() and (known := path.read_text("utf-8").strip()):
            return known
        new = uuid.uuid4().hex[:12]
        write_atomic(path, new + "\n")
        return new


def person_name(store: Store) -> str:
    done = subprocess.run(  # noqa: S603
        ["git", "-C", str(store.root), "config", "user.name"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    return clean_line(done.stdout, 60) or "alguien"


def reservation_data(env: Env, store: Store, slug: str) -> dict[str, str]:
    return {
        "encargo": slug,
        "quien": person_name(store),
        "maquina": machine_id(store),
        "puesto": store.puesto,
        "desde": stamp(env.now()),
    }


def is_mine(store: Store, data: Mapping[str, str]) -> bool:
    return data.get("maquina") == machine_id(store) and data.get("puesto") == store.puesto


def told(data: Mapping[str, str]) -> str:
    """Quién tiene una reserva, en llano. Los datos vienen de fuera: se limpian."""
    who = clean_line(data.get("quien", "alguien"), 60)
    post = clean_line(data.get("puesto", "?"), 40)
    since = clean_line(data.get("desde", "?"), 40)
    slug = clean_line(data.get("encargo", "?"), 80)
    return f"{who}, puesto {post}, desde {since}, para «{slug}»"


def find_reservation(items: Sequence[Reserva], ref: str) -> Reserva | None:
    return next((item for item in items if item.ref == ref), None)


def reserve(env: Env, store: Store, slug: str, zones: Sequence[str]) -> str | None:
    """Reserva el encargo y sus zonas, todo o nada. Devuelve por qué no, o `None` si es suyo."""
    book = reservas_of(env, store)
    data = reservation_data(env, store, slug)
    taken: list[str] = []
    why: str | None = None
    wanted = [(REF_ENTREGA + slug, f"El encargo «{slug}»")]
    wanted += [(REF_ZONA + zone, f"La zona «{zone}»") for zone in sorted(set(zones))]
    for ref, what in wanted:
        if book.poner(ref, data):
            taken.append(ref)
            continue
        holder = find_reservation(book.lista(), ref)
        if holder and is_mine(store, holder.datos) and holder.datos.get("encargo") == slug:
            continue
        why = f"{what} ya lo tiene {told(holder.datos)}." if holder else f"{what} está cogido."
        break
    if why:
        for item in book.lista():
            if item.ref in taken and is_mine(store, item.datos):
                book.quitar(item)
    return why


def release(env: Env, store: Store, slug: str) -> int:
    """Suelta el encargo y las zonas que tenía, sea de quien sea. Devuelve cuántos apuntes."""
    book = reservas_of(env, store)
    gone = 0
    for item in book.lista():
        about = item.ref == REF_ENTREGA + slug or (
            item.ref.startswith(REF_ZONA) and item.datos.get("encargo") == slug
        )
        if about and book.quitar(item):
            gone += 1
    return gone


def release_for(env: Env, store: Store, pr: PrInfo) -> str:
    """Al terminar una PR su encargo queda libre. Un fallo aquí se cuenta, pero no para nada."""
    slug = pr.branch.removeprefix("feat/")
    if slug == pr.branch or not SLUG.match(slug):
        return ""
    try:
        release(env, store, slug)
    except FabricaError as error:
        return f" No pude soltar la reserva de «{slug}»: {error}"
    return ""


def cmd_reservar(env: Env, store: Store, args: argparse.Namespace) -> int:
    if not SLUG.match(args.slug):
        raise FabricaError("El slug del encargo: minúsculas, cifras y guiones.")
    known = [name for name, _ in need_config(env, store).zonas]
    for zone in args.zona:
        if zone not in known:
            listed = ", ".join(known) or "ninguna"
            raise FabricaError(f"No conozco la zona {zone!r}. En [zonas] hay: {listed}.")
    try:
        why = reserve(env, store, args.slug, args.zona)
    except FabricaError as error:
        env.err.write(f"{error}\n")
        return 1
    if why:
        env.out.write(f"No es tuyo: {why}\n")
        return EXIT_BUSY
    env.out.write(f"Reservado para el puesto {store.puesto}: {args.slug}.\n")
    return 0


def cmd_soltar(env: Env, store: Store, args: argparse.Namespace) -> int:
    if not SLUG.match(args.slug):
        raise FabricaError("El slug del encargo: minúsculas, cifras y guiones.")
    try:
        items = reservas_of(env, store).lista()
        holder = find_reservation(items, REF_ENTREGA + args.slug)
        if holder and not is_mine(store, holder.datos) and not args.forzar:
            env.err.write(f"No lo suelto: lo tiene {told(holder.datos)}.\n")
            return EXIT_BUSY
        gone = release(env, store, args.slug)
    except FabricaError as error:
        env.err.write(f"{error}\n")
        return 1
    env.out.write(f"Libre: {args.slug}.\n" if gone else f"{args.slug} no estaba reservado.\n")
    return 0


def cmd_reservas(env: Env, store: Store, args: argparse.Namespace) -> int:
    try:
        items = reservas_of(env, store).lista()
    except FabricaError as error:
        env.err.write(f"{error}\n")
        return 1
    rows = []
    for item in items:
        if item.ref.startswith((REF_ENTREGA, REF_ZONA)):
            kind = "encargo" if item.ref.startswith(REF_ENTREGA) else "zona"
            rows.append(
                {
                    "tipo": kind,
                    "nombre": item.ref.rsplit("/", 1)[-1],
                    "mia": is_mine(store, item.datos),
                    "quien": told(item.datos),
                }
            )
    _dump(env, rows)
    return 0


def zone_conflict(env: Env, store: Store, config: Config, pr: PrInfo) -> str | None:
    """Una PR que toca una zona que tiene otro encargo no puede entrar."""
    touched = [
        name
        for name, routes in config.zonas
        if any(path_matches(path, entry) for path in pr_paths(pr) for entry in routes)
    ]
    if not touched:
        return None
    slug = pr.branch.removeprefix("feat/")
    items = reservas_of(env, store).lista()
    for zone in touched:
        holder = find_reservation(items, REF_ZONA + zone)
        if holder and holder.datos.get("encargo") != slug:
            return f"toca la zona «{zone}», que tiene {told(holder.datos)}"
    return None


@contextmanager
def entry_turn(env: Env, store: Store, slug: str) -> Iterator[bool]:
    """De una en una: `True` si es nuestro turno de meter una PR; `False` si hay otra entrando."""
    book = reservas_of(env, store)
    data = reservation_data(env, store, slug or "sin-nombre") | {"vez": uuid.uuid4().hex}
    waited = 0.0
    while not book.poner(REF_ENTRADA, data):
        other = find_reservation(book.lista(), REF_ENTRADA)
        since = _moment(other.datos.get("desde")) if other else None
        if other and (since is None or (env.now() - since).total_seconds() > ENTRY_STALE):
            book.quitar(other)
            continue
        if waited >= ENTRY_WAIT:
            yield False
            return
        env.sleep(ENTRY_PAUSE)
        waited += ENTRY_PAUSE
    try:
        yield True
    finally:
        # Lo que ya entró, entró: si no se puede soltar la vez, caduca sola.
        with suppress(FabricaError):
            mine = find_reservation(book.lista(), REF_ENTRADA)
            if mine and mine.datos.get("vez") == data["vez"]:
                book.quitar(mine)


# --- fusión ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Verdict:
    ok: bool
    code: str
    reason: str
    sensitive: bool


FAILED = ("fail", "cancelled")  # fuera del check de etiqueta, una ejecución cancelada es un rojo
EXIT_FOR = {"ok": 0, "etiqueta": 3, "pendiente": 4}
NON_RETRIABLE = frozenset(
    {"fusionada", "cerrada", "base", "buzon", "conflicto", "incompleta", "etiqueta-roja"}
)


def norm_path(path: str) -> str:
    """Minúsculas y sin `./` ni `/` al principio: así lo ve un disco que no distingue mayúsculas."""
    text = path.lower()
    while text.startswith(("./", "/")):
        text = text[2:] if text.startswith("./") else text[1:]
    return text


def path_matches(path: str, entry: str) -> bool:
    """Con `/` al final, una carpeta; sin ella, un fichero o una carpeta de ese nombre."""
    entry = norm_path(entry)
    path = norm_path(path)
    if entry.endswith("/"):
        return path.startswith(entry)
    return path == entry or path.startswith(entry + "/")


def pr_paths(pr: PrInfo) -> set[str]:
    return {file.path for file in pr.files} | {f.previous for f in pr.files if f.previous}


def is_sensitive(config: Config, pr: PrInfo) -> bool:
    return any(
        path_matches(path, entry) for path in pr_paths(pr) for entry in config.rutas_sensibles
    )


def touches_mailbox(pr: PrInfo) -> bool:
    return any(path_matches(path, BASE_DIR) for path in pr_paths(pr))


def _moment(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def label_moment(config: Config, pr: PrInfo) -> datetime | None:
    """Cuándo se puso por última vez la etiqueta de aprobación (`None` si no consta)."""
    applied = [
        moment
        for name, at in pr.label_events
        if name == config.etiqueta and (moment := _moment(at)) is not None
    ]
    return max(applied) if applied else None


def label_is_fresh(config: Config, pr: PrInfo) -> bool:
    """La etiqueta vale si se puso después del último commit de la PR."""
    applied = label_moment(config, pr)
    committed = _moment(pr.committed_at)
    return applied is not None and committed is not None and applied > committed


def unauthorised_signer(config: Config, pr: PrInfo) -> str | None:
    """Quién puso la etiqueta vigente, si no está en la lista de personas que pueden firmar."""
    if not config.personas:
        return None
    signed = label_moment(config, pr)
    names = {
        who.lower() for at, who in pr.label_authors if signed is not None and _moment(at) == signed
    }
    if names and names <= set(config.personas):
        return None
    return ", ".join(sorted(names - {""})) or "alguien que no consta"


def check_label_gate(config: Config, pr: PrInfo, applied: datetime) -> tuple[str, str] | None:
    """El check que depende de la etiqueta, con la etiqueta ya puesta y fresca.

    `None` solo si hay una ejecución en verde que terminó **después** de la etiqueta y ningún rojo
    posterior a ese verde. Todo lo demás falla cerrado:
    - algo corriendo, o un rojo sin hora de fin: se espera;
    - verdes sin hora o anteriores a la etiqueta, rojos anteriores y ejecuciones canceladas (la
      concurrencia cancela la anterior al ponerse la etiqueta) no prueban nada: se espera;
    - un rojo posterior a la etiqueta y sin un verde posterior a él: fallo.
    """
    name = config.check_de_etiqueta
    runs = [c for c in pr.checks if c.name == name]

    def ends_after_label(run: CheckState) -> datetime | None:
        end = _moment(run.completed_at)
        return end if end is not None and end > applied else None

    green = [end for c in runs if c.status == "ok" and (end := ends_after_label(c))]
    red = [end for c in runs if c.status == "fail" and (end := ends_after_label(c))]
    red_unknown = any(c.status == "fail" and _moment(c.completed_at) is None for c in runs)
    running = any(c.status == "pending" for c in runs)
    if running or red_unknown or not (green or red):
        return (
            "pendiente",
            f"La PR #{pr.number} ya lleva la etiqueta {config.etiqueta}, pero {name} aún no tiene "
            "un resultado en verde posterior a la etiqueta (se está relanzando): espera.",
        )
    if green and (not red or max(green) > max(red)):
        return None
    return (
        "etiqueta-roja",
        f"La PR #{pr.number} lleva la etiqueta {config.etiqueta} y, aun así, {name} terminó "
        "en rojo: hay que mirarlo y pedir otro APROBAR.",
    )


def check_merge(config: Config, pr: PrInfo) -> Verdict:
    sensitive = is_sensitive(config, pr)

    def no(code: str, reason: str) -> Verdict:
        return Verdict(False, code, reason, sensitive)

    n = pr.number
    if pr.state == "MERGED":
        return no("fusionada", f"La PR #{n} ya está fusionada.")
    if pr.state != "OPEN":
        return no("cerrada", f"La PR #{n} está cerrada.")
    if pr.base != MAIN_BRANCH:
        return no("base", f"La PR #{n} no apunta a {MAIN_BRANCH} sino a {pr.base}.")
    if touches_mailbox(pr):
        return no(
            "buzon",
            f"La PR #{n} toca {BASE_DIR}/: ahí viven las órdenes y nunca deben viajar "
            "por git. No la fusiono, con etiqueta o sin ella.",
        )
    if pr.draft:
        return no("borrador", f"La PR #{n} es un borrador.")
    if len(pr.files) != pr.expected_files:
        return no(
            "incompleta",
            f"La lista de ficheros de la PR #{n} está incompleta "
            f"({len(pr.files)} de {pr.expected_files}); no puedo comprobar si es sensible.",
        )
    if pr.mergeable == "CONFLICTING":
        return no("conflicto", f"La PR #{n} tiene conflictos con {MAIN_BRANCH}.")
    if pr.mergeable != "MERGEABLE":
        return no("pendiente", f"GitHub aún no sabe si la PR #{n} se puede fusionar.")
    # En una PR sensible, el check que depende de la etiqueta se tolera hasta la puerta de la
    # etiqueta (abajo): sin etiqueta está en rojo por diseño. Solo ese, solo en una sensible.
    tolerated = config.check_de_etiqueta if sensitive else None
    failing = [c.name for c in pr.checks if c.status in FAILED and c.name != tolerated]
    if failing:
        return no("rojo", f"Fallan comprobaciones de la PR #{n}: {', '.join(failing)}.")
    required = list(config.checks_obligatorios)
    skipped = [
        name
        for name in required
        if any(c.name == name and c.status == "skipped" for c in pr.checks)
    ]
    if skipped:
        return no(
            "rojo",
            f"Comprobaciones obligatorias saltadas en la PR #{n} (no cuentan): "
            f"{', '.join(skipped)}.",
        )
    waiting = [c.name for c in pr.checks if c.status == "pending" and c.name != tolerated]
    missing = [name for name in required if not any(c.name == name for c in pr.checks)]
    if waiting or missing or not pr.checks:
        what = ", ".join([*waiting, *(f"{m} (aún no consta)" for m in missing)]) or "ninguna consta"
        return no("pendiente", f"Las comprobaciones de la PR #{n} no han terminado: {what}.")
    if sensitive:
        if config.etiqueta not in pr.labels:
            return no(
                "etiqueta",
                f"La PR #{n} toca rutas sensibles y no lleva la etiqueta {config.etiqueta}.",
            )
        if not label_is_fresh(config, pr):
            return no(
                "etiqueta",
                f"La etiqueta {config.etiqueta} de la PR #{n} es anterior al último cambio "
                "(o no consta cuándo se puso): hay que ponerla de nuevo.",
            )
        if who := unauthorised_signer(config, pr):
            return no(
                "etiqueta",
                f"La etiqueta {config.etiqueta} de la PR #{n} la puso {who}, que no está en la "
                "lista de personas que pueden firmar: tiene que quitarla y ponerla quien sí está.",
            )
        applied = label_moment(config, pr)
        gate = check_label_gate(config, pr, applied) if applied else None
        if gate is not None:
            return no(*gate)
    return Verdict(True, "ok", f"La PR #{n} se puede fusionar.", sensitive)


def _pr_number(value: str) -> int:
    match = PR_ARG.match(value if value.startswith("#") else f"#{value}")
    if not match:
        raise FabricaError(f"{value!r} no es un número de PR. Usa 12 o #12.")
    return int(match.group(1))


def as_approved(turno: dict[str, Any] | None, pr: PrInfo) -> PrInfo:
    """La PR con la fecha de su último cambio propio.

    Cuando la herramienta la pone al día, GitHub añade una mezcla con la rama principal. Esa mezcla
    no cambia lo que la persona vio, así que no hace vieja su etiqueta.
    """
    record = (turno or {}).get("aprobaciones", {}).get(str(pr.number))
    if record and record["head_sha"] == pr.head_sha and record.get("contenido_de"):
        return replace(pr, committed_at=record["contenido_de"])
    return pr


def cmd_comprobar_fusion(env: Env, store: Store, args: argparse.Namespace) -> int:
    number = _pr_number(args.pr)
    config = need_config(env, store)
    verdict = check_merge(config, as_approved(load_turno(store), env.github.view(number)))
    _dump(
        env,
        {
            "pr": number,
            "ok": verdict.ok,
            "codigo": verdict.code,
            "motivo": verdict.reason,
            "sensible": verdict.sensitive,
        },
    )
    return EXIT_FOR.get(verdict.code, 1)


def current_approval(store: Store, number: int) -> Order | None:
    """El APROBAR vigente: solo vale mientras sea la última orden sobre esa PR (o parada)."""
    last: Order | None = None
    for order in read_orders(store):
        if not order.valid:
            continue
        about_it = order.verb in VERBS_WITH_PR and order.pr == number
        if order.verb in ("PARAR", "ESPERAR") or about_it:
            last = order
    return last if last is not None and last.verb == "APROBAR" else None


def enter(env: Env, store: Store, config: Config, pr: PrInfo) -> int:
    """Mete una PR ya comprobada: de una en una y al día. 0 = dentro; 4 = hay que esperar."""
    number = pr.number
    with entry_turn(env, store, pr.branch.removeprefix("feat/")) as our_turn:
        if not our_turn:
            env.err.write("No fusiono todavía: hay otra PR entrando en este momento.\n")
            return EXIT_FOR["pendiente"]
        if zone := zone_conflict(env, store, config, pr):
            raise FabricaError(f"{zone}.")
        if not env.github.behind(pr.head_sha):
            env.github.merge_squash(number, pr.head_sha)
            return 0
        new = env.github.update_branch(number, pr.head_sha)

    def updated(turno: dict[str, Any] | None) -> tuple[dict[str, Any] | None, None]:
        record = (turno or {}).get("aprobaciones", {}).get(str(number))
        if turno is None or not record or record["head_sha"] != pr.head_sha:
            return None, None
        record["head_sha"] = new
        record["contenido_de"] = pr.committed_at
        return turno, None

    edit_turno(env, store, updated)
    env.err.write(
        f"No fusiono todavía: había entrado otra PR antes. He puesto al día la #{number}; "
        "entra sola cuando sus comprobaciones vuelvan a estar en verde.\n"
    )
    return EXIT_FOR["pendiente"]


def cmd_fusionar(env: Env, store: Store, args: argparse.Namespace) -> int:
    number = _pr_number(args.pr)
    config = need_config(env, store)
    approval = current_approval(store, number)
    if approval is None:
        drop_watch(env, store, number, "ya no hay un APROBAR vigente")
        env.err.write(
            f"No hay una orden APROBAR #{number} vigente en el buzón (la última orden sobre "
            "esa PR debe ser APROBAR); no fusiono.\n"
        )
        return 1
    pr = env.github.view(number)  # se vuelve a mirar ahora, no se fía de una comprobación vieja

    def bind(turno: dict[str, Any] | None) -> tuple[dict[str, Any] | None, bool]:
        if turno is None:
            return None, True
        record = turno["aprobaciones"].get(str(number))
        if record and record["orden"] == approval.id and record["head_sha"] != pr.head_sha:
            unwatch(turno, number, ("aprobada", "etiqueta"))
            add_notice(
                turno,
                f"PR #{number}: no se pudo fusionar: la PR ha cambiado desde el APROBAR; "
                "pide otro.",
            )
            return turno, False
        if not record or record["orden"] != approval.id:
            turno["aprobaciones"][str(number)] = {"orden": approval.id, "head_sha": pr.head_sha}
        return turno, True

    if not edit_turno(env, store, bind):
        env.err.write(
            f"No fusiono: la PR #{number} ha cambiado desde el APROBAR ({approval.id}); "
            "pide otro.\n"
        )
        return 1
    pr = as_approved(load_turno(store), pr)
    verdict = check_merge(config, pr)
    if not verdict.ok:
        if verdict.code in NON_RETRIABLE:
            drop_watch(env, store, number, verdict.reason)
        env.err.write(f"No fusiono: {verdict.reason}\n")
        return EXIT_FOR.get(verdict.code, 1)
    try:
        code = enter(env, store, config, pr)
    except FabricaError as error:
        drop_watch(env, store, number, str(error))
        env.err.write(f"No se pudo fusionar la PR #{number}: {error}\n")
        return 1
    if code:
        return code

    def merged(turno: dict[str, Any] | None) -> tuple[dict[str, Any] | None, None]:
        if turno is None:
            return None, None
        unwatch(turno, number)
        turno["aprobaciones"].pop(str(number), None)
        turno.setdefault("fusionadas", []).append(number)
        return turno, None

    edit_turno(env, store, merged)
    freed = release_for(env, store, pr)
    with main_folder_lock(store):
        note = env.git.update_main(store.root)
    env.out.write(f"PR #{number} fusionada con squash. {note}{freed}\n")
    return 0


# --- actualizar -----------------------------------------------------------------------------------

USEFUL_LINE_LIMIT = 160
USEFUL_LINES_MAX = 10


def stop_match(path: str, entry: str) -> bool:
    """Una entrada con `/` va como en `path_matches`; sin `/`, casa con el nombre de cualquier
    fichero que empiece así, esté donde esté (`Dockerfile` casa con `app/Dockerfile.x`)."""
    if "/" in entry.strip("/") or entry.endswith("/"):
        return path_matches(path, entry)
    return norm_path(path).rsplit("/", 1)[-1].startswith(norm_path(entry))


def merge_stops_update(env: Env, config: Config, pr_arg: str | None) -> str | None:
    """Por qué NO se actualiza sola tras esa fusión, o None si se puede. Falla cerrado."""
    if not config.actualizar_rutas_que_paran:
        return None
    if pr_arg is None:
        return "no me han dicho qué PR se fusionó (`--pr`), así que no puedo ver qué tocó"
    try:
        pr = env.github.view(_pr_number(pr_arg))
    except FabricaError:
        return "no puedo leer los ficheros de esa PR"
    if len(pr.files) != pr.expected_files:
        return "la lista de ficheros de esa PR está incompleta"
    hits = sorted(
        {
            path
            for path in pr_paths(pr)
            if any(stop_match(path, entry) for entry in config.actualizar_rutas_que_paran)
        }
    )
    if not hits:
        return None
    shown = ", ".join(clean_line(path, 80) for path in hits[:10])
    return f"la fusión toca {shown}, que se ejecutan en tu máquina"


def cmd_actualizar(env: Env, store: Store, args: argparse.Namespace) -> int:
    """Corre el comando de [actualizar] en la carpeta principal y cuenta el resultado en llano.

    De la salida del comando solo se enseñan las líneas que casan con `lineas_utiles` (y cortas):
    el resto puede llevar direcciones o claves. Un fallo no para el turno: sale con 1 y se cuenta.
    """
    config = need_config(env, store)
    if not config.actualizar_comando:
        env.out.write("No hay nada que actualizar: [actualizar] no está en la configuración.\n")
        return 0
    why_not = merge_stops_update(env, config, args.pr)
    if why_not is not None:
        env.out.write(
            f"No actualizo sola: {why_not}. Ejecútalo tú: {config.actualizar_comando}. "
            "El turno sigue.\n"
        )
        return 1
    argv = shlex.split(config.actualizar_comando)
    with main_folder_lock(store):
        outcome = env.update(argv, store.root, config.actualizar_minutos * 60.0)
    useful: list[str] = []
    if config.actualizar_lineas:
        pattern = re.compile(config.actualizar_lineas)
        useful = [
            clean_line(line, USEFUL_LINE_LIMIT)
            for line in outcome.output.splitlines()
            if pattern.search(line)
        ][:USEFUL_LINES_MAX]
    if outcome.code == 0:
        env.out.write(f"Actualizado: `{config.actualizar_comando}` terminó bien. Todo al día.\n")
        if useful:
            env.out.writelines(f"- {line}\n" for line in useful)
        else:
            env.out.write("Sin migraciones nuevas a la vista en su salida.\n")
        return 0
    if outcome.code is None:
        reason = outcome.why or "no terminó"
    else:
        reason = f"salió con código {outcome.code}"
    env.out.write(f"NO está al día: `{config.actualizar_comando}` {reason}. El turno sigue.\n")
    env.out.writelines(f"- {line}\n" for line in useful)
    return 1


# --- sincronizar y comprobar -----------------------------------------------------------------------


def cmd_sincronizar(env: Env, store: Store, args: argparse.Namespace) -> int:
    """Pone la carpeta principal al día sin chocar con otro puesto que esté haciendo lo mismo."""
    with main_folder_lock(store):
        note = env.git.update_main(store.root, dirty_ok=True)
    env.out.write(note + "\n")
    return 0 if note.endswith("al día.") else 1


def cmd_comprobar(env: Env, store: Store, args: argparse.Namespace) -> int:
    """Lanza una comprobación en la carpeta actual. La batería, de una en una en el ordenador."""
    command = str(getattr(need_config(env, store), args.cual))
    env.out.write(f"$ {command}\n")
    env.out.flush()
    if args.cual != "bateria":
        return 1 if env.run_check(command, env.cwd) else 0

    def waiting() -> None:
        env.out.write("Otro puesto está pasando su batería: espero a que acabe.\n")
        env.out.flush()

    with file_lock(env.machine_dir / "bateria.lock", waiting):
        return 1 if env.run_check(command, env.cwd) else 0


# --- siguiente paso -------------------------------------------------------------------------------


def watched_infos(env: Env, turno: dict[str, Any]) -> dict[int, PrInfo]:
    """Estado actual de las PRs vigiladas; las que GitHub no responde se saltan esta vuelta."""
    found: dict[int, PrInfo] = {}
    for number in sorted({w["pr"] for w in turno["vigiladas"]}):
        try:
            found[number] = as_approved(turno, env.github.view(number))
        except FabricaError:
            continue
    return found


def merge_candidate(
    store: Store, config: Config, turno: dict[str, Any], infos: Mapping[int, PrInfo]
) -> int | None:
    """Primera PR aprobada y vigilada, con su APROBAR vigente y atado al mismo commit, lista."""
    waiting: list[int] = sorted(
        w["pr"] for w in turno["vigiladas"] if w["motivo"] in WAITING_REASONS
    )
    for number in waiting:
        pr = infos.get(number)
        approval = current_approval(store, number)
        record = turno["aprobaciones"].get(str(number))
        if pr is None or approval is None or not record:
            continue
        if record["orden"] != approval.id or record["head_sha"] != pr.head_sha:
            continue
        if check_merge(config, pr).ok:
            return number
    return None


def reconcile(env: Env, store: Store, infos: Mapping[int, PrInfo]) -> bool:
    """Quita de la vigilancia las PRs fusionadas o cerradas por fuera de la herramienta."""
    gone = {n: pr.state for n, pr in infos.items() if pr.state in ("MERGED", "CLOSED")}
    if not gone:
        return False

    def mutate(current: dict[str, Any] | None) -> tuple[dict[str, Any] | None, None]:
        if current is None:
            return None, None
        for number, state in gone.items():
            if any(w["pr"] == number for w in current["vigiladas"]):
                unwatch(current, number)
                what = (
                    "fusionada fuera de la herramienta"
                    if state == "MERGED"
                    else "cerrada sin fusionar"
                )
                add_notice(current, f"PR #{number}: {what}.")
        return current, None

    edit_turno(env, store, mutate)
    for number in gone:
        release_for(env, store, infos[number])
    return True


def blocked_prs(
    store: Store, config: Config, turno: dict[str, Any], infos: Mapping[int, PrInfo]
) -> dict[int, str]:
    """PRs aprobadas que ya no pueden entrar solas, con el motivo: alguien tiene que actuar.

    Una comprobación en rojo, un conflicto, un borrador o un cambio posterior al APROBAR no se
    arreglan esperando. Las que solo esperan la etiqueta o las comprobaciones no cuentan.
    """
    found: dict[int, str] = {}
    for number in sorted({w["pr"] for w in turno["vigiladas"] if w["motivo"] in WAITING_REASONS}):
        pr = infos.get(number)
        if pr is None or pr.state != "OPEN":
            continue  # lo que no se ve se reintenta; lo cerrado lo recoge `reconcile`
        approval = current_approval(store, number)
        record = turno["aprobaciones"].get(str(number))
        if approval and record and record["orden"] == approval.id:
            if record["head_sha"] != pr.head_sha:
                found[number] = "la PR ha cambiado desde el APROBAR; pide otro."
                continue
        verdict = check_merge(config, pr)
        if not verdict.ok and verdict.code not in WAITING_CODES:
            found[number] = verdict.reason
    return found


def note_blocked(
    env: Env, store: Store, config: Config, turno: dict[str, Any], infos: Mapping[int, PrInfo]
) -> bool:
    """Deja de vigilar cada PR bloqueada y lo apunta en los avisos, que es lo que lee el director."""
    blocked = blocked_prs(store, config, turno, infos)
    for number, why in blocked.items():
        drop_watch(env, store, number, why)
    return bool(blocked)


def close_turno(env: Env, store: Store, reason: str) -> None:
    def mutate(current: dict[str, Any] | None) -> tuple[dict[str, Any] | None, None]:
        if current is None or not current["abierto"]:
            return None, None
        current["abierto"] = False
        current["cierre"] = {"motivo": reason, "cuando": stamp(env.now())}
        return current, None

    edit_turno(env, store, mutate)


def decide_next_step(env: Env, store: Store, config: Config) -> dict[str, Any]:
    turno = load_turno(store)
    if turno is None:
        return {"accion": "nada", "motivo": "No hay ningún turno abierto."}
    if not turno["abierto"]:
        why = (turno["cierre"] or {}).get("motivo")
        return {"accion": "nada", "motivo": f"El turno está cerrado: {why}."}
    deliveries = len(turno["entregas"])
    capped = config.entregas_por_turno > 0 and deliveries >= config.entregas_por_turno
    paused = bool(turno["pausa"]["activa"])
    base: dict[str, Any] = {
        "entregas": deliveries,
        "tope_entregas": config.entregas_por_turno,
        "pausa": paused,
    }
    pending = pending_orders(store)
    if pending:
        order = pending[0]
        blocked = None
        if order.verb == "SIGUIENTE" and capped:
            blocked = f"Se alcanzó el tope de {config.entregas_por_turno} entregas por turno."
        return {
            **base,
            "accion": "atender",
            "motivo": f"Atiende la orden {order.id}.",
            "orden": order.as_json(),
            "bloqueada": blocked,
            "levanta_pausa": paused and order.valid and order.verb != "ESPERAR",
        }
    infos = watched_infos(env, turno)
    if reconcile(env, store, infos) or note_blocked(env, store, config, turno, infos):
        turno = load_turno(store) or turno
    number = merge_candidate(store, config, turno, infos)
    if number is not None:
        return {
            **base,
            "accion": "fusionar",
            "pr": number,
            "motivo": f"La PR #{number} está aprobada y ya cumple la puerta de fusión.",
        }
    if paused:
        why = turno["pausa"]["motivo"]
        return {**base, "accion": "esperar", "motivo": f"En pausa ({why}): espera una orden."}
    if capped:
        if turno["vigiladas"]:
            return {
                **base,
                "accion": "esperar",
                "motivo": "Tope de entregas del turno: espera a que terminen las PRs en curso.",
            }
        reason = f"tope de {config.entregas_por_turno} entregas por turno alcanzado"
        close_turno(env, store, reason)
        return {**base, "accion": "nada", "motivo": f"Turno cerrado: {reason}."}
    return {**base, "accion": "esperar", "motivo": "No hay órdenes pendientes."}


def cmd_siguiente_paso(env: Env, store: Store, args: argparse.Namespace) -> int:
    _dump(env, decide_next_step(env, store, need_config(env, store)))
    return 0


# --- esperar ------------------------------------------------------------------------------------

WAKE_ORDER, WAKE_PR, WAKE_TIMEOUT, WAKE_NO_TURN = 0, 10, 20, 30


def pr_signature(pr: PrInfo) -> tuple[Any, ...]:
    return (
        pr.state,
        pr.draft,
        pr.base,
        pr.mergeable,
        tuple(sorted(pr.labels)),
        tuple(sorted(pr.label_events)),
        tuple((check.name, check.status, check.completed_at) for check in pr.checks),
        pr.head_sha,
    )


def _minutes(minutes: int) -> str:
    return "1 minuto" if minutes == 1 else f"{minutes} minutos"


UNSEEN_ROUNDS = 3  # vueltas seguidas sin poder ver una PR antes de dejar de contarla


def waits_for_github(
    config: Config,
    turno: dict[str, Any],
    infos: Mapping[int, PrInfo],
    unseen: Mapping[int, int] | None = None,
) -> list[int]:
    """PRs aprobadas por el director que solo esperan la etiqueta o las comprobaciones.

    Mientras haya una, el turno no está «sin órdenes»: tiene algo en vuelo.

    Solo cuenta una PR cuyo veredicto es «falta la etiqueta» o «comprobaciones sin terminar».
    No cuentan las que esperan al director (`revision`, `cambios`) ni las que necesitan que alguien
    actúe (cerradas, con conflictos, con una comprobación en rojo, de otra rama).
    Una PR que GitHub no deja ver se cuenta (es un fallo de red, no de la PR) hasta que lleva
    `UNSEEN_ROUNDS` vueltas seguidas sin verse (`unseen`): entonces deja de contar.
    """
    unseen = unseen or {}
    found: list[int] = []
    for number in sorted({w["pr"] for w in turno["vigiladas"] if w["motivo"] in WAITING_REASONS}):
        pr = infos.get(number)
        if pr is None:
            if unseen.get(number, 0) < UNSEEN_ROUNDS:
                found.append(number)
        elif check_merge(config, pr).code in WAITING_CODES:
            found.append(number)
    return found


def note_unseen(env: Env, store: Store, number: int) -> None:
    def mutate(current: dict[str, Any] | None) -> tuple[dict[str, Any] | None, None]:
        if current is None:
            return None, None
        add_notice(
            current,
            f"PR #{number}: GitHub no la devolvió en {UNSEEN_ROUNDS} vueltas seguidas; "
            "dejo de contarla como en espera.",
        )
        return current, None

    edit_turno(env, store, mutate)


def cmd_esperar(env: Env, store: Store, args: argparse.Namespace) -> int:
    config = need_config(env, store)
    limit: float | None
    if args.max_segundos is not None:
        limit = float(args.max_segundos)
        limit_text = f"{args.max_segundos:g} segundos"
    else:
        # 0 = sin límite: nunca se cierra por falta de órdenes.
        limit = config.minutos_sin_ordenes * 60.0 if config.minutos_sin_ordenes else None
        limit_text = _minutes(config.minutos_sin_ordenes)
    started = env.now()
    began = started
    ceiling = config.minutos_maximos_esperando * 60.0
    known: dict[int, tuple[Any, ...]] = {}
    unseen: dict[int, int] = {}
    while True:
        turno = load_turno(store)
        if turno is None or not turno["abierto"]:
            env.out.write("No hay un turno abierto: no espero.\n")
            return WAKE_NO_TURN
        pending = pending_orders(store)
        if pending:
            env.out.write(f"Hay una orden nueva: {pending[0].id}.\n")
            return WAKE_ORDER
        infos = watched_infos(env, turno)
        ready = merge_candidate(store, config, turno, infos)
        if ready is not None:
            env.out.write(f"La PR #{ready} está aprobada y lista para fusionar.\n")
            return WAKE_PR
        blocked = blocked_prs(store, config, turno, infos)
        if blocked:
            env.out.write(f"La PR #{min(blocked)} estaba aprobada y ya no puede entrar sola.\n")
            return WAKE_PR
        for number, pr in infos.items():
            signature = pr_signature(pr)
            if number not in known:
                known[number] = signature
            elif known[number] != signature:
                env.out.write(f"Ha cambiado la PR #{number}.\n")
                return WAKE_PR
        for number in {w["pr"] for w in turno["vigiladas"]}:
            unseen[number] = 0 if number in infos else unseen.get(number, 0) + 1
            if unseen[number] == UNSEEN_ROUNDS:
                note_unseen(env, store, number)
        waiting = waits_for_github(config, turno, infos, unseen)
        if waiting and (env.now() - began).total_seconds() >= ceiling:
            who = ", ".join(f"#{n}" for n in waiting)
            reason = (
                f"{_minutes(config.minutos_maximos_esperando)} esperando la etiqueta o las "
                f"comprobaciones de {who}: tope absoluto de espera"
            )
            close_turno(env, store, reason)
            env.out.write(f"Turno cerrado: {reason}.\n")
            return WAKE_TIMEOUT
        if waiting:
            started = env.now()  # algo en vuelo: el reloj de «sin órdenes» no corre
        elif limit is not None and (env.now() - started).total_seconds() >= limit:
            break
        env.sleep(args.intervalo)
    close_turno(env, store, f"{limit_text} sin órdenes")
    env.out.write(f"Pasaron {limit_text} sin órdenes: cierro el turno.\n")
    return WAKE_TIMEOUT


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fabrica", description=__doc__)
    parser.add_argument(
        "--puesto",
        default=FIRST_POST,
        help="qué programador es, si hay varios en esta carpeta (por defecto, 1)",
    )
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("pendientes", help="órdenes del buzón sin respuesta, validadas (JSON)")
    reply = sub.add_parser("responder", help="guarda la respuesta (por la entrada estándar)")
    reply.add_argument("orden", help="O-0001")
    state = sub.add_parser("estado", help="actualiza turno.json y reescribe estado.md")
    state.add_argument("--abrir", action="store_true")
    state.add_argument("--nuevo", action="store_true", help="con --abrir: empieza de cero")
    state.add_argument("--cerrar", metavar="MOTIVO")
    state.add_argument("--haciendo", metavar="TEXTO")
    state.add_argument("--entrega", metavar="SLUG", help="apunta una entrega hecha")
    state.add_argument("--pr", type=int, help="PR de la entrega")
    state.add_argument("--pantallas", choices=("si", "no", "auto"), default="auto")
    state.add_argument("--vigilar", action="append", default=[], metavar="N:MOTIVO")
    state.add_argument("--dejar-de-vigilar", action="append", default=[], type=int, metavar="N")
    state.add_argument("--pausa", metavar="MOTIVO")
    state.add_argument("--reanudar", action="store_true")
    state.add_argument("--orden-atendida", metavar="O-NNNN")
    check = sub.add_parser("comprobar-fusion", help="dice si una PR se puede fusionar (JSON)")
    check.add_argument("pr", help="12 o #12")
    merge = sub.add_parser("fusionar", help="fusiona con squash una PR con APROBAR en el buzón")
    merge.add_argument("pr", help="12 o #12")
    update = sub.add_parser(
        "actualizar",
        help="tras una fusión: corre el comando de [actualizar] y cuenta el resultado (0 bien, "
        "1 falló o no se corre; un fallo no para el turno)",
    )
    update.add_argument("--pr", help="la PR recién fusionada: 12 o #12")
    book = sub.add_parser(
        "reservar",
        help="apunta un encargo para este puesto (0); 5 si ya lo tiene otro; 1 si no se pudo mirar",
    )
    book.add_argument("slug")
    book.add_argument("--zona", action="append", default=[], help="una zona de [zonas]")
    free = sub.add_parser("soltar", help="deja libre un encargo y sus zonas")
    free.add_argument("slug")
    free.add_argument("--forzar", action="store_true", help="aunque lo tenga otro puesto")
    sub.add_parser("reservas", help="quién tiene qué ahora mismo (JSON)")
    sub.add_parser("sincronizar", help="pone la carpeta principal al día (0) o dice por qué no (1)")
    run = sub.add_parser(
        "comprobar", help="lanza una comprobación de la configuración en la carpeta actual"
    )
    run.add_argument("cual", choices=("estilo", "tipos", "rapidos", "bateria"))
    sub.add_parser("siguiente-paso", help="decide qué toca ahora (JSON)")
    wait = sub.add_parser(
        "esperar",
        help="se bloquea hasta que hay una orden (0), cambia una PR vigilada o hay una lista "
        "para fusionar (10) o pasa el tiempo (20); 30 si no hay turno abierto",
    )
    wait.add_argument("--intervalo", type=float, default=15.0, help="segundos entre vueltas")
    wait.add_argument(
        "--max-segundos", type=float, help="tope de esta llamada (por defecto, el toml)"
    )
    return parser


COMMANDS: dict[str, Callable[[Env, Store, argparse.Namespace], int]] = {
    "pendientes": cmd_pendientes,
    "responder": cmd_responder,
    "estado": cmd_estado,
    "comprobar-fusion": cmd_comprobar_fusion,
    "fusionar": cmd_fusionar,
    "actualizar": cmd_actualizar,
    "reservar": cmd_reservar,
    "soltar": cmd_soltar,
    "reservas": cmd_reservas,
    "sincronizar": cmd_sincronizar,
    "comprobar": cmd_comprobar,
    "siguiente-paso": cmd_siguiente_paso,
    "esperar": cmd_esperar,
}


def main(argv: Sequence[str] | None = None, env: Env | None = None) -> int:
    env = env or Env(git=GitCli())
    args = build_parser().parse_args(argv)
    try:
        if not POST.match(args.puesto):
            raise FabricaError("El puesto: minúsculas, cifras y guiones; por ejemplo 2.")
        root = env.git.main_root(env.cwd)
        store = Store(
            root,
            args.puesto,
            tracked=env.git.tracked_buzon(root),
            clock=env.now,
            settle=env.settle_seconds,
        )
        store.check()
        return COMMANDS[args.comando](env, store, args)
    except PostBusy as error:
        env.err.write(f"{error}\n")
        return EXIT_BUSY
    except FabricaError as error:
        env.err.write(f"{error}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
