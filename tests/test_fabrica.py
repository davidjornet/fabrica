"""La herramienta del turno: órdenes en ficheros, estado y fusión con puertas.

Sin red ni `gh`: los puertos de Git y de GitHub son falsos. Para la carpeta principal desde un
worktree se usa un repo git de verdad en una carpeta temporal.
"""

import importlib.util
import io
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proyecto import instalado  # noqa: E402

REPO = instalado()
SCRIPT = REPO / "01-TOOLS" / "fabrica" / "fabrica.py"


def load_tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fabrica", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["fabrica"] = module
    spec.loader.exec_module(module)
    return module


fabrica = load_tool()

VALID_TOML = """
[comprobaciones]
estilo = "lint ."
tipos = "types ."
rapidos = "test --fast"
bateria = "test"

[aprobacion]
etiqueta = "visto-bueno"
rutas_sensibles = ["secreto/", "caja/", "Fabrica.toml", ".fabrica/"]
check_de_etiqueta = "etq"
checks_obligatorios = ["c0", "etq"]

[pantallas]
rutas = ["ui/"]

[topes]
entregas_por_turno = 2
minutos_sin_ordenes = 1
pausa_tras_pantallas = true
"""


def write_config(root: Path, text: str = VALID_TOML) -> Path:
    path = root / "fabrica.toml"
    path.write_text(text, "utf-8")
    return path


# --- T1: configuración -------------------------------------------------------------------------


def test_the_config_is_read_with_every_key(tmp_path: Path) -> None:
    config = fabrica.load_config(write_config(tmp_path))
    assert config.estilo == "lint ."
    assert config.tipos == "types ."
    assert config.rapidos == "test --fast"
    assert config.bateria == "test"
    assert config.etiqueta == "visto-bueno"
    assert config.rutas_sensibles == ("secreto/", "caja/", "Fabrica.toml", ".fabrica/")
    assert config.checks_obligatorios == ("c0", "etq")
    assert config.check_de_etiqueta == "etq"
    assert config.rutas_pantallas == ("ui/",)
    assert config.entregas_por_turno == 2
    assert config.minutos_sin_ordenes == 1
    assert config.pausa_tras_pantallas is True


def test_a_missing_file_says_so_in_plain_words(tmp_path: Path) -> None:
    with pytest.raises(fabrica.FabricaError, match=r"No encuentro fabrica\.toml"):
        fabrica.load_config(tmp_path / "fabrica.toml")


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ('etiqueta = "visto-bueno"', "", "etiqueta"),
        ('bateria = "test"', "", "bateria"),
        ("entregas_por_turno = 2", "entregas_por_turno = -1", "entregas_por_turno"),
        ("entregas_por_turno = 2", "entregas_por_turno = 1.5", "entregas_por_turno"),
        ("entregas_por_turno = 2", "entregas_por_turno = true", "entregas_por_turno"),
        ("minutos_sin_ordenes = 1", "minutos_sin_ordenes = -5", "minutos_sin_ordenes"),
        ("minutos_sin_ordenes = 1", 'minutos_sin_ordenes = "1"', "minutos_sin_ordenes"),
        ("entregas_por_turno = 2", 'entregas_por_turno = "dos"', "entregas_por_turno"),
        ("minutos_sin_ordenes = 1", "", "minutos_sin_ordenes"),
        ("pausa_tras_pantallas = true", "pausa_tras_pantallas = 1", "pausa_tras_pantallas"),
        (
            'rutas_sensibles = ["secreto/", "caja/", "Fabrica.toml", ".fabrica/"]',
            "rutas_sensibles = 3",
            "rutas_sensibles",
        ),
        (
            'rutas_sensibles = ["secreto/", "caja/", "Fabrica.toml", ".fabrica/"]',
            "rutas_sensibles = []",
            "rutas_sensibles",
        ),
        ('checks_obligatorios = ["c0", "etq"]', "", "checks_obligatorios"),
        ('checks_obligatorios = ["c0", "etq"]', "checks_obligatorios = [1]", "checks_obligatorios"),
        ('check_de_etiqueta = "etq"', "", "check_de_etiqueta"),
        ('check_de_etiqueta = "etq"', "check_de_etiqueta = 7", "check_de_etiqueta"),
        ('check_de_etiqueta = "etq"', 'check_de_etiqueta = ""', "check_de_etiqueta"),
        ('rutas = ["ui/"]', "rutas = [1]", "rutas"),
    ],
)
def test_a_missing_or_wrong_key_names_the_key(
    tmp_path: Path, old: str, new: str, expected: str
) -> None:
    assert old in VALID_TOML
    path = write_config(tmp_path, VALID_TOML.replace(old, new))
    with pytest.raises(fabrica.FabricaError, match=expected):
        fabrica.load_config(path)


def test_the_label_check_must_be_one_of_the_required_checks(tmp_path: Path) -> None:
    text = VALID_TOML.replace('["c0", "etq"]', '["c0"]')
    with pytest.raises(fabrica.FabricaError, match=r"check_de_etiqueta.*checks_obligatorios"):
        fabrica.load_config(write_config(tmp_path, text))


def test_broken_toml_is_a_plain_error(tmp_path: Path) -> None:
    path = write_config(tmp_path, "esto no [es toml")
    with pytest.raises(fabrica.FabricaError, match=r"fabrica\.toml"):
        fabrica.load_config(path)


# --- T1: carpeta principal ---------------------------------------------------------------------


def git(cwd: Path, *args: str) -> None:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=env)  # noqa: S603, S607


@pytest.fixture
def repo_with_worktree(tmp_path: Path) -> tuple[Path, Path]:
    main = (tmp_path / "principal").resolve()
    main.mkdir()
    git(main, "init", "-q", "-b", "main")
    git(main, "commit", "-q", "--allow-empty", "-m", "inicio")
    worktree = (tmp_path / "otro-sitio" / "rama").resolve()
    git(main, "worktree", "add", "-q", "-b", "feat/x", str(worktree))
    return main, worktree


def test_main_root_from_the_main_folder_and_from_a_subfolder(
    repo_with_worktree: tuple[Path, Path],
) -> None:
    main, _ = repo_with_worktree
    sub = main / "a" / "b"
    sub.mkdir(parents=True)
    assert fabrica.GitCli().main_root(main) == main
    assert fabrica.GitCli().main_root(sub) == main


def test_main_root_from_a_worktree_is_the_main_folder(
    repo_with_worktree: tuple[Path, Path],
) -> None:
    main, worktree = repo_with_worktree
    assert fabrica.GitCli().main_root(worktree) == main


def test_outside_a_repo_the_error_is_plain(tmp_path: Path) -> None:
    with pytest.raises(fabrica.FabricaError, match="repositorio"):
        fabrica.GitCli().main_root(tmp_path)


def test_the_config_comes_from_the_main_folder_when_it_has_one(tmp_path: Path) -> None:
    main = tmp_path / "principal"
    work = tmp_path / "rama"
    main.mkdir()
    work.mkdir()
    write_config(main)
    write_config(work, VALID_TOML.replace("visto-bueno", "otra"))
    assert fabrica.find_config(main, work) == main / "fabrica.toml"


def test_the_config_falls_back_to_the_working_folder(tmp_path: Path) -> None:
    main = tmp_path / "principal"
    work = tmp_path / "rama"
    main.mkdir()
    work.mkdir()
    write_config(work)
    assert fabrica.find_config(main, work) == work / "fabrica.toml"


# --- ayudas para ejecutar la herramienta con puertos falsos -------------------------------------


class FakeGit:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.updated = 0
        self.tracked: frozenset[str] = frozenset()

    def main_root(self, cwd: Path) -> Path:
        return self.root

    def tracked_buzon(self, root: Path) -> frozenset[str]:
        return self.tracked

    def update_main(self, root: Path, *, dirty_ok: bool = False) -> str:
        self.updated += 1
        return "main al día"


class FakeReservas:
    """El mismo contrato que `origin`: poner es atómico y quitar exige que sea el mismo apunte."""

    def __init__(self) -> None:
        self.refs: dict[str, tuple[str, dict[str, str]]] = {}
        self.count = 0
        self.broken = False

    def poner(self, ref: str, datos: dict[str, str]) -> bool:
        if self.broken:
            raise fabrica.FabricaError("No hay conexión con origin.")
        if ref in self.refs:
            return False
        self.count += 1
        self.refs[ref] = (f"r{self.count}", dict(datos))
        return True

    def lista(self) -> list[object]:
        if self.broken:
            raise fabrica.FabricaError("No hay conexión con origin.")
        return [fabrica.Reserva(ref, sha, data) for ref, (sha, data) in sorted(self.refs.items())]

    def quitar(self, reserva: Any) -> bool:
        if self.refs.get(reserva.ref, ("", {}))[0] != reserva.sha:
            return False
        del self.refs[reserva.ref]
        return True


class FakeGitHub:
    def __init__(self) -> None:
        self.main_moves = 0  # cuántos cambios de main le faltan a cualquier PR
        self.updates: list[int] = []
        self.update_error: str | None = None
        self.prs: dict[int, object] = {}
        self.merged: list[tuple[int, str]] = []
        self.views = 0

    def add(
        self,
        number: int,
        *,
        files: tuple[str, ...] = ("README.md",),
        renamed_from: str | None = None,
        labels: tuple[str, ...] = (),
        checks: tuple[str, ...] = ("ok",),
        draft: bool = False,
        state: str = "OPEN",
        expected: int | None = None,
        base: str = "main",
        mergeable: str = "MERGEABLE",
        head: str | None = None,
        committed_at: str = "2026-11-25T10:00:00Z",
        labeled_at: str = "2026-11-25T11:00:00Z",
        gate: str | None = "ok",
        gate_at: str | None = None,
        branch: str | None = None,
    ) -> None:
        """`gate` es el estado del check de etiqueta (`etq`); `None` = aún no consta."""
        # Un verde termina después de la etiqueta salvo que el test diga otra cosa.
        default_end = "2026-11-25T12:00:00Z" if gate == "ok" else None
        changes = tuple(fabrica.FileChange(path, None) for path in files)
        if renamed_from:
            changes += (fabrica.FileChange("nuevo/sitio.py", renamed_from),)
        self.prs[number] = fabrica.PrInfo(
            number=number,
            state=state,
            draft=draft,
            labels=labels,
            files=changes,
            expected_files=len(changes) if expected is None else expected,
            checks=(
                *(fabrica.CheckState(f"c{i}", c) for i, c in enumerate(checks)),
                *((fabrica.CheckState("etq", gate, gate_at or default_end),) if gate else ()),
            ),
            head_sha=head or f"sha{number}",
            base=base,
            mergeable=mergeable,
            committed_at=committed_at,
            label_events=tuple((label, labeled_at) for label in labels),
            branch=branch or f"feat/entrega-{number}",
        )

    def view(self, number: int) -> object:
        self.views += 1
        if number not in self.prs:
            raise fabrica.FabricaError(f"GitHub no conoce la PR #{number}.")
        return self.prs[number]

    def merge_squash(self, number: int, head_sha: str) -> None:
        self.merged.append((number, head_sha))

    def behind(self, head_sha: str) -> int:
        return self.main_moves

    def update_branch(self, number: int, head_sha: str) -> str:
        if self.update_error:
            raise fabrica.FabricaError(self.update_error)
        self.updates.append(number)
        self.main_moves = 0
        new = f"{head_sha}+main"
        self.prs[number] = fabrica_replace(
            self.prs[number], head_sha=new, committed_at="2026-11-25T13:00:00Z"
        )
        return new


class Box:
    """Una carpeta principal temporal con su fabrica.toml y la herramienta lista para correr."""

    def __init__(self, tmp_path: Path) -> None:
        self.root = (tmp_path / "principal").resolve()
        self.root.mkdir()
        write_config(self.root)
        self.git = FakeGit(self.root)
        self.gh = FakeGitHub()
        self.reservas = FakeReservas()
        self.session: str | None = None
        self.alive: set[str] = set()
        self.checks_run: list[tuple[str, Path]] = []
        self.check_code = 0
        self.buzon = self.root / ".fabrica" / "buzon"
        self.now = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)
        self.sleeps: list[float] = []
        self.settle: float = 0
        self.on_tick: dict[int, Callable[[], object]] = {}

    def sleep(self, seconds: float) -> None:
        """Un reloj falso: avanza el tiempo y deja que el test haga algo en un instante dado."""
        self.sleeps.append(seconds)
        self.now += timedelta(seconds=seconds)
        action = self.on_tick.pop(len(self.sleeps), None)
        if action:
            action()

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)

    @property
    def turno(self) -> dict[str, object]:
        data: dict[str, object] = json.loads(
            (self.root / ".fabrica" / "turno.json").read_text("utf-8")
        )
        return data

    @property
    def estado_md(self) -> str:
        return (self.root / ".fabrica" / "estado.md").read_text("utf-8")

    def order(self, number: int, text: str, *, width: int = 4) -> Path:
        self.buzon.mkdir(parents=True, exist_ok=True)
        path = self.buzon / f"O-{number:0{width}d}.md"
        path.write_text(text, "utf-8")
        return path

    def run(self, *argv: str, stdin: str = "") -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        env = fabrica.Env(
            git=self.git,
            github=self.gh,
            cwd=self.root,
            stdin=io.StringIO(stdin),
            now=lambda: self.now,
            sleep=self.sleep,
            settle_seconds=self.settle,
            reservas=self.reservas,
            session=lambda: self.session,
            alive=lambda mark: mark in self.alive,
            machine_dir=self.root.parent / "ordenador",
            run_check=lambda command, cwd: self.checks_run.append((command, cwd)) or self.check_code,
            out=out,
            err=err,
        )
        code = fabrica.main(list(argv), env)
        return code, out.getvalue(), err.getvalue()

    def pending(self) -> list[dict[str, object]]:
        code, out, _ = self.run("pendientes")
        assert code == 0
        data: list[dict[str, object]] = json.loads(out)
        return data


@pytest.fixture
def box(tmp_path: Path) -> Box:
    return Box(tmp_path)


# --- T2: órdenes -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("first_line", "verb", "pr", "slug"),
    [
        ("APROBAR #12", "APROBAR", 12, None),
        ("CAMBIOS #3", "CAMBIOS", 3, None),
        ("SIGUIENTE", "SIGUIENTE", None, None),
        ("SIGUIENTE mi-entrega-2", "SIGUIENTE", None, "mi-entrega-2"),
        ("TAREA", "TAREA", None, None),
        ("ESPERAR", "ESPERAR", None, None),
        ("PARAR", "PARAR", None, None),
        ("  aprobar   #7  ", "APROBAR", 7, None),
    ],
)
def test_each_verb_is_recognised(
    first_line: str, verb: str, pr: int | None, slug: str | None
) -> None:
    order = fabrica.parse_order("O-0001", first_line + "\nTexto libre del director.\n")
    assert order.valid, order.reason
    assert (order.verb, order.pr, order.slug) == (verb, pr, slug)
    assert order.body == "Texto libre del director."


@pytest.mark.parametrize(
    "text",
    [
        "",
        "\n\nAPROBAR #1",
        "APROBAR",
        "APROBAR 12",
        "APROBAR #0",
        "APROBAR #-3",
        "APROBAR #1x",
        "APROBAR #12 y #13",
        "APROBAR #12345678901",
        "CAMBIOS",
        "SIGUIENTE Mi_Slug",
        "SIGUIENTE dos palabras",
        "SIGUIENTE -raro",
        "TAREA hazlo ya",
        "ESPERAR #4",
        "BORRAR #1",
        "hola, aprueba la 12",
    ],
)
def test_badly_written_orders_are_invalid_with_a_reason(text: str) -> None:
    order = fabrica.parse_order("O-0001", text)
    assert not order.valid
    assert order.reason


def test_pending_orders_come_in_number_order(box: Box) -> None:
    box.order(10, "PARAR")
    box.order(2, "TAREA")
    box.order(1, "ESPERAR")
    box.order(100000, "TAREA", width=6)
    assert [o["id"] for o in box.pending()] == ["O-0001", "O-0002", "O-0010", "O-100000"]


def test_pending_output_has_the_fields_the_executor_needs(box: Box) -> None:
    box.order(1, "APROBAR #5\nVale, adelante.")
    [item] = box.pending()
    assert item == {
        "id": "O-0001",
        "verbo": "APROBAR",
        "pr": 5,
        "slug": None,
        "valida": True,
        "motivo": None,
        "texto": "Vale, adelante.",
    }


def test_an_invalid_order_is_listed_as_pending_with_its_reason(box: Box) -> None:
    box.order(1, "APROBAR doce")
    [item] = box.pending()
    assert item["valida"] is False
    assert item["id"] == "O-0001"
    assert "PR" in str(item["motivo"])


def test_answered_orders_are_not_pending(box: Box) -> None:
    box.order(1, "TAREA")
    box.order(2, "TAREA")
    (box.root / ".fabrica" / "respuestas").mkdir()
    (box.root / ".fabrica" / "respuestas" / "O-0001.md").write_text("hecho", "utf-8")
    assert [o["id"] for o in box.pending()] == ["O-0002"]


def test_no_mailbox_means_no_orders(box: Box) -> None:
    assert box.pending() == []


def test_files_that_are_not_orders_are_ignored(box: Box) -> None:
    box.order(1, "TAREA")
    for name in ("O-1.md", "o-0001.md", "O-0003.txt", "notas.md", "O-0004.md.bak"):
        (box.buzon / name).write_text("PARAR", "utf-8")
    sub = box.buzon / "sub"
    sub.mkdir()
    (sub / "O-0009.md").write_text("PARAR", "utf-8")
    assert [o["id"] for o in box.pending()] == ["O-0001"]


def test_a_symlink_is_not_followed(box: Box, tmp_path: Path) -> None:
    secret = tmp_path / "fuera.md"
    secret.write_text("PARAR", "utf-8")
    box.buzon.mkdir(parents=True)
    (box.buzon / "O-0001.md").symlink_to(secret)
    [item] = box.pending()
    assert item["valida"] is False
    assert "enlace" in str(item["motivo"])


def test_a_folder_named_like_an_order_is_invalid(box: Box) -> None:
    box.buzon.mkdir(parents=True)
    (box.buzon / "O-0001.md").mkdir()
    [item] = box.pending()
    assert item["valida"] is False


def test_orders_that_are_not_text_or_are_huge_are_invalid(box: Box) -> None:
    box.buzon.mkdir(parents=True)
    (box.buzon / "O-0001.md").write_bytes(b"\xff\xfe\x00APROBAR #1")
    (box.buzon / "O-0002.md").write_text("TAREA\n" + "x" * 200_000, "utf-8")
    assert [o["valida"] for o in box.pending()] == [False, False]


def test_a_mailbox_that_is_a_symlink_is_refused(box: Box, tmp_path: Path) -> None:
    elsewhere = tmp_path / "otro"
    elsewhere.mkdir()
    (elsewhere / "O-0001.md").write_text("PARAR", "utf-8")
    (box.root / ".fabrica").mkdir()
    (box.root / ".fabrica" / "buzon").symlink_to(elsewhere)
    code, _, err = box.run("pendientes")
    assert code == 2
    assert "enlace" in err


def test_orders_are_read_only_from_the_main_folder(repo_with_worktree: tuple[Path, Path]) -> None:
    main, worktree = repo_with_worktree
    write_config(main)
    (worktree / ".fabrica" / "buzon").mkdir(parents=True)
    (worktree / ".fabrica" / "buzon" / "O-0001.md").write_text("PARAR", "utf-8")
    out = io.StringIO()
    env = fabrica.Env(
        git=fabrica.GitCli(), cwd=worktree, out=out, err=io.StringIO(), settle_seconds=0
    )
    assert fabrica.main(["pendientes"], env) == 0
    assert json.loads(out.getvalue()) == []
    (main / ".fabrica" / "buzon").mkdir(parents=True)
    (main / ".fabrica" / "buzon" / "O-0002.md").write_text("TAREA", "utf-8")
    out = io.StringIO()
    env = fabrica.Env(
        git=fabrica.GitCli(), cwd=worktree, out=out, err=io.StringIO(), settle_seconds=0
    )
    assert fabrica.main(["pendientes"], env) == 0
    assert [o["id"] for o in json.loads(out.getvalue())] == ["O-0002"]


# --- T3: responder, turno.json y estado --------------------------------------------------------


def test_responder_writes_the_answer_for_an_existing_order(box: Box) -> None:
    box.order(1, "TAREA")
    code, out, _ = box.run("responder", "O-0001", stdin="Hecho.\nVer PR #4.\n")
    assert code == 0
    assert "O-0001" in out
    answer = box.root / ".fabrica" / "respuestas" / "O-0001.md"
    assert answer.read_text("utf-8") == "Hecho.\nVer PR #4.\n"
    assert box.pending() == []


def test_responder_leaves_no_temporary_files(box: Box) -> None:
    box.order(1, "TAREA")
    box.run("responder", "O-0001", stdin="ok")
    assert [p.name for p in (box.root / ".fabrica" / "respuestas").iterdir()] == ["O-0001.md"]


@pytest.mark.parametrize("bad_id", ["O-1", "../O-0001", "O-0001.md", "o-0001", "O-0001/x", ""])
def test_responder_rejects_badly_formed_ids(box: Box, bad_id: str) -> None:
    box.order(1, "TAREA")
    code, _, err = box.run("responder", bad_id, stdin="ok")
    assert code != 0
    assert err or code == 2
    assert not (box.root / ".fabrica" / "respuestas").exists()


def test_responder_rejects_an_order_that_does_not_exist(box: Box) -> None:
    box.order(1, "TAREA")
    code, _, err = box.run("responder", "O-0002", stdin="ok")
    assert code == 1
    assert "O-0002" in err
    assert not (box.root / ".fabrica" / "respuestas" / "O-0002.md").exists()


def test_responder_never_overwrites_an_answer(box: Box) -> None:
    box.order(1, "TAREA")
    box.run("responder", "O-0001", stdin="primera")
    code, _, err = box.run("responder", "O-0001", stdin="segunda")
    assert code == 1
    assert "ya tiene respuesta" in err
    assert (box.root / ".fabrica" / "respuestas" / "O-0001.md").read_text("utf-8") == "primera\n"


def test_responder_rejects_an_empty_answer(box: Box) -> None:
    box.order(1, "TAREA")
    code, _, err = box.run("responder", "O-0001", stdin="  \n")
    assert code == 1
    assert "vacía" in err


def test_an_invalid_order_can_be_answered(box: Box, tmp_path: Path) -> None:
    box.buzon.mkdir(parents=True)
    (box.buzon / "O-0001.md").symlink_to(tmp_path)
    code, _, _ = box.run("responder", "O-0001", stdin="no entendida: es un enlace")
    assert code == 0
    assert box.pending() == []


def test_estado_without_a_turn_asks_to_open_one(box: Box) -> None:
    code, _, err = box.run("estado", "--haciendo", "algo")
    assert code == 2
    assert "--abrir" in err


def test_opening_a_turn_writes_turno_json_and_estado_md(box: Box) -> None:
    code, _, _ = box.run("estado", "--abrir")
    assert code == 0
    assert box.turno["abierto"] is True
    assert box.turno["desde"] == "2026-11-25T10:00:00Z"
    assert "Turno abierto desde 2026-11-25T10:00:00Z" in box.estado_md


def test_opening_twice_keeps_the_original_start(box: Box) -> None:
    box.run("estado", "--abrir")
    box.advance(minutes=30)
    box.run("estado", "--abrir")
    assert box.turno["desde"] == "2026-11-25T10:00:00Z"


def test_opening_after_closing_starts_a_new_turn(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--entrega", "uno", "--pr", "3")
    box.run("estado", "--cerrar", "PARAR de David")
    box.advance(hours=2)
    box.run("estado", "--abrir")
    assert box.turno["abierto"] is True
    assert box.turno["desde"] == "2026-11-25T12:00:00Z"
    assert box.turno["entregas"] == []
    assert box.turno["cierre"] is None


def test_estado_shows_what_is_being_done(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--haciendo", "Aplicando cambios a la PR #7")
    assert "Aplicando cambios a la PR #7" in box.estado_md


def test_estado_lists_watched_prs_under_their_heading(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run(
        "estado", "--vigilar", "5:revision", "--vigilar", "6:etiqueta", "--vigilar", "7:cambios"
    )
    md = box.estado_md
    review = md.index("## Esperan la revisión del director")
    label = md.index("## Esperan la etiqueta de aprobación")
    changes = md.index("## Con cambios pedidos")
    assert review < md.index("#5") < label < md.index("#6") < changes < md.index("#7")


def test_watching_a_pr_again_replaces_its_reason_and_it_can_be_dropped(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--vigilar", "5:revision")
    box.run("estado", "--vigilar", "5:etiqueta")
    assert box.turno["vigiladas"] == [{"pr": 5, "motivo": "etiqueta"}]
    box.run("estado", "--dejar-de-vigilar", "5")
    assert box.turno["vigiladas"] == []


@pytest.mark.parametrize("bad", ["5", "x:revision", "5:otra", "0:revision", "-1:cambios"])
def test_watch_argument_must_be_pr_and_known_reason(box: Box, bad: str) -> None:
    box.run("estado", "--abrir")
    code, _, err = box.run("estado", f"--vigilar={bad}")
    assert code == 2
    assert err


def test_deliveries_are_counted_and_screens_pause_the_turn(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--entrega", "uno", "--pr", "3", "--pantallas", "no")
    assert box.turno["pausa"] == {"activa": False, "motivo": None}
    box.run("estado", "--entrega", "dos", "--pr", "4", "--pantallas", "si")
    assert box.turno["entregas"] == [
        {"slug": "uno", "pr": 3, "pantallas": False},
        {"slug": "dos", "pr": 4, "pantallas": True},
    ]
    pause = box.turno["pausa"]
    assert isinstance(pause, dict)
    assert pause["activa"] is True
    assert "pantallas" in str(pause["motivo"])
    assert "Entregas del turno: 2 de 2" in box.estado_md
    assert "En pausa" in box.estado_md


def test_ca5_after_a_delivery_with_screens_this_repos_turn_is_not_paused(box: Box) -> None:
    write_config(box.root, (REPO / "fabrica.toml").read_text("utf-8"))
    box.run("estado", "--abrir")
    code, _, _ = box.run("estado", "--entrega", "dos", "--pr", "4", "--pantallas", "si")
    assert code == 0
    assert box.turno["entregas"][-1]["pantallas"] is True  # type: ignore[index]
    assert box.turno["pausa"] == {"activa": False, "motivo": None}
    assert "En pausa" not in box.estado_md


def test_screens_do_not_pause_when_the_config_says_no(box: Box) -> None:
    write_config(
        box.root, VALID_TOML.replace("pausa_tras_pantallas = true", "pausa_tras_pantallas = false")
    )
    box.run("estado", "--abrir")
    box.run("estado", "--entrega", "dos", "--pr", "4", "--pantallas", "si")
    pause = box.turno["pausa"]
    assert isinstance(pause, dict)
    assert pause["activa"] is False


def test_manual_pause_and_resume(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--pausa", "David quiere mirar")
    assert box.turno["pausa"] == {"activa": True, "motivo": "David quiere mirar"}
    box.run("estado", "--reanudar")
    assert box.turno["pausa"] == {"activa": False, "motivo": None}


def test_closing_records_the_reason_and_shows_it(box: Box) -> None:
    box.run("estado", "--abrir")
    box.advance(minutes=5)
    code, _, _ = box.run("estado", "--cerrar", "Orden PARAR")
    assert code == 0
    assert box.turno["abierto"] is False
    assert box.turno["cierre"] == {"motivo": "Orden PARAR", "cuando": "2026-11-25T10:05:00Z"}
    assert "Turno cerrado" in box.estado_md
    assert "Orden PARAR" in box.estado_md


def test_a_closed_turn_refuses_changes(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--cerrar", "fin")
    code, _, err = box.run("estado", "--haciendo", "algo")
    assert code == 2
    assert "cerrado" in err


def test_answering_records_the_last_order_and_refreshes_estado(box: Box) -> None:
    box.run("estado", "--abrir")
    box.order(1, "TAREA")
    box.run("responder", "O-0001", stdin="ok")
    assert box.turno["ultima_orden"] == "O-0001"
    assert "Última orden atendida: O-0001" in box.estado_md


def test_turno_json_survives_being_read_back_by_a_fresh_process(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--vigilar", "9:revision")
    (box.root / ".fabrica" / "estado.md").unlink()
    box.run("estado")
    assert "#9" in box.estado_md


def test_a_corrupt_turno_json_is_a_plain_error(box: Box) -> None:
    box.run("estado", "--abrir")
    (box.root / ".fabrica" / "turno.json").write_text("{no es json", "utf-8")
    code, _, err = box.run("estado")
    assert code == 2
    assert "turno.json" in err


# --- T4: comprobar-fusion y fusionar -----------------------------------------------------------


def verdict(box: Box, number: int) -> tuple[int, dict[str, object]]:
    code, out, _ = box.run("comprobar-fusion", f"#{number}")
    data: dict[str, object] = json.loads(out)
    return code, data


def test_a_green_trivial_pr_can_be_merged(box: Box) -> None:
    box.gh.add(5)
    code, data = verdict(box, 5)
    assert code == 0
    assert data["ok"] is True
    assert data["sensible"] is False


def test_the_number_may_be_given_without_the_hash(box: Box) -> None:
    box.gh.add(5)
    code, _, _ = box.run("comprobar-fusion", "5")
    assert code == 0


@pytest.mark.parametrize("bad", ["x", "0", "-2", "#"])
def test_a_bad_pr_number_is_refused(box: Box, bad: str) -> None:
    code, _, err = box.run("comprobar-fusion", bad)
    assert code == 2
    assert err


def test_a_sensitive_pr_without_the_label_cannot_be_merged(box: Box) -> None:
    box.gh.add(5, files=("README.md", "secreto/clave.txt"))
    code, data = verdict(box, 5)
    assert code == 3
    assert data["ok"] is False
    assert data["sensible"] is True
    assert data["codigo"] == "etiqueta"
    assert "visto-bueno" in str(data["motivo"])


def test_a_sensitive_pr_with_the_label_can_be_merged(box: Box) -> None:
    box.gh.add(5, files=("caja/pagos.txt",), labels=("otra", "visto-bueno"))
    code, data = verdict(box, 5)
    assert code == 0
    assert data["sensible"] is True


def test_a_rename_out_of_a_sensitive_path_counts_as_sensitive(box: Box) -> None:
    box.gh.add(5, files=("README.md",), renamed_from="secreto/viejo.txt")
    code, data = verdict(box, 5)
    assert code == 3
    assert data["sensible"] is True


def test_the_sensitive_check_ignores_case_like_the_door_does(box: Box) -> None:
    box.gh.add(5, files=("Secreto/x.txt",))
    assert verdict(box, 5)[1]["sensible"] is True


def test_a_path_that_only_looks_similar_is_not_sensitive(box: Box) -> None:
    box.gh.add(5, files=("secreto-no/x.txt", "docs/secreto/x.txt"))
    assert verdict(box, 5)[1]["sensible"] is False


def test_pending_checks_block_the_merge(box: Box) -> None:
    box.gh.add(5, checks=("ok", "pending"))
    code, data = verdict(box, 5)
    assert code == 4
    assert data["codigo"] == "pendiente"


def test_failing_checks_block_the_merge(box: Box) -> None:
    box.gh.add(5, checks=("ok", "fail"))
    code, data = verdict(box, 5)
    assert code == 1
    assert data["codigo"] == "rojo"


def test_a_pr_with_no_checks_at_all_is_not_green(box: Box) -> None:
    box.gh.add(5, checks=())
    code, data = verdict(box, 5)
    assert code == 4
    assert data["codigo"] == "pendiente"


def test_a_draft_cannot_be_merged(box: Box) -> None:
    box.gh.add(5, draft=True)
    assert verdict(box, 5)[1]["codigo"] == "borrador"


@pytest.mark.parametrize(("state", "code"), [("MERGED", "fusionada"), ("CLOSED", "cerrada")])
def test_a_merged_or_closed_pr_is_not_open(box: Box, state: str, code: str) -> None:
    box.gh.add(5, state=state)
    assert verdict(box, 5)[1]["codigo"] == code


def test_an_incomplete_file_list_fails_closed(box: Box) -> None:
    box.gh.add(5, files=("README.md",), expected=3000)
    code, data = verdict(box, 5)
    assert code == 1
    assert data["codigo"] == "incompleta"


def test_an_unknown_pr_is_a_plain_error(box: Box) -> None:
    code, _, err = box.run("comprobar-fusion", "#99")
    assert code == 2
    assert "#99" in err


def approve(box: Box, number: int, order: int = 1) -> None:
    box.order(order, f"APROBAR #{number}\nAdelante.")


def test_merge_is_refused_without_an_approve_order_in_the_mailbox(box: Box) -> None:
    box.gh.add(5)
    code, _, err = box.run("fusionar", "#5")
    assert code == 1
    assert "APROBAR #5" in err
    assert box.gh.merged == []


def test_merge_is_refused_when_the_approve_is_for_another_pr(box: Box) -> None:
    box.gh.add(5)
    box.gh.add(6)
    approve(box, 6)
    code, _, _ = box.run("fusionar", "#5")
    assert code == 1
    assert box.gh.merged == []


def test_merge_is_refused_when_the_approve_order_is_malformed(box: Box) -> None:
    box.gh.add(5)
    box.order(1, "APROBAR #5 y la 6")
    code, _, _ = box.run("fusionar", "#5")
    assert code == 1
    assert box.gh.merged == []


def test_a_merge_order_from_a_symlink_does_not_count(box: Box, tmp_path: Path) -> None:
    box.gh.add(5)
    real = tmp_path / "fuera.md"
    real.write_text("APROBAR #5", "utf-8")
    box.buzon.mkdir(parents=True)
    (box.buzon / "O-0001.md").symlink_to(real)
    code, _, _ = box.run("fusionar", "#5")
    assert code == 1
    assert box.gh.merged == []


def test_an_approved_green_pr_is_merged_with_squash_and_main_is_updated(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--vigilar", "5:revision")
    box.gh.add(5)
    approve(box, 5)
    code, out, _ = box.run("fusionar", "#5")
    assert code == 0
    assert "#5" in out
    assert box.gh.merged == [(5, "sha5")]
    assert box.git.updated == 1
    assert box.turno["vigiladas"] == []
    assert box.turno["fusionadas"] == [5]
    assert "Fusionadas en el turno: #5" in box.estado_md


def test_merge_works_without_an_open_turn(box: Box) -> None:
    box.gh.add(5)
    approve(box, 5)
    assert box.run("fusionar", "#5")[0] == 0


def test_a_sensitive_pr_without_the_label_is_not_merged_and_says_why(box: Box) -> None:
    box.gh.add(5, files=("secreto/clave.txt",))
    approve(box, 5)
    code, _, err = box.run("fusionar", "#5")
    assert code == 3
    assert "visto-bueno" in err
    assert box.gh.merged == []
    assert box.git.updated == 0


def test_pending_checks_block_fusionar_with_their_own_code(box: Box) -> None:
    box.gh.add(5, checks=("pending",))
    approve(box, 5)
    code, _, _ = box.run("fusionar", "#5")
    assert code == 4
    assert box.gh.merged == []


def test_fusionar_checks_again_at_the_moment_of_merging(box: Box) -> None:
    box.gh.add(5)
    approve(box, 5)
    assert box.run("comprobar-fusion", "#5")[0] == 0
    box.gh.add(5, files=("caja/x.txt",))  # la PR cambia entre la comprobación y la fusión
    code, _, _ = box.run("fusionar", "#5")
    assert code == 3
    assert box.gh.merged == []


def test_fusionar_passes_the_checked_commit_to_the_merge(box: Box) -> None:
    box.gh.add(5)
    approve(box, 5)
    box.run("fusionar", "#5")
    assert box.gh.merged[0][1] == "sha5"


def test_entrega_detects_screens_from_the_pr_files(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(3, files=("ui/plantilla.html",))
    box.gh.add(4, files=("lib/x.py",))
    box.run("estado", "--entrega", "con", "--pr", "3")
    box.run("estado", "--entrega", "sin", "--pr", "4")
    assert [e["pantallas"] for e in box.turno["entregas"]] == [True, False]  # type: ignore[attr-defined]


def test_entrega_assumes_screens_when_github_cannot_say(box: Box) -> None:
    box.run("estado", "--abrir")
    code, _, err = box.run("estado", "--entrega", "x", "--pr", "77")
    assert code == 0
    assert "pantallas" in err
    assert box.turno["entregas"][0]["pantallas"] is True  # type: ignore[index]


# --- T4: el puerto de GitHub con `gh` -----------------------------------------------------------

VIEW = {
    "state": "OPEN",
    "isDraft": False,
    "headRefOid": "abc123",
    "changedFiles": 2,
    "baseRefName": "main",
    "mergeable": "MERGEABLE",
    "labels": [{"name": "visto-bueno"}],
    "statusCheckRollup": [
        {"__typename": "CheckRun", "name": "a", "status": "COMPLETED", "conclusion": "SUCCESS"},
        {"__typename": "CheckRun", "name": "b", "status": "COMPLETED", "conclusion": "SKIPPED"},
        {"__typename": "CheckRun", "name": "c", "status": "IN_PROGRESS", "conclusion": ""},
        {
            "__typename": "CheckRun",
            "name": "d",
            "status": "COMPLETED",
            "conclusion": "FAILURE",
            "completedAt": "2026-11-25T11:30:00Z",
        },
        {"__typename": "StatusContext", "context": "e", "state": "SUCCESS"},
        {"__typename": "StatusContext", "context": "f", "state": "PENDING"},
        {"__typename": "StatusContext", "context": "g", "state": "ERROR"},
    ],
}


def test_gh_output_is_turned_into_a_pr_with_normalised_checks() -> None:
    files = (
        '{"filename":"a.py","previous_filename":null}\n'
        '{"filename":"b.py","previous_filename":"old/b.py"}\n'
    )
    events = '{"label":"visto-bueno","at":"2026-11-25T11:00:00Z"}\n'
    pr = fabrica.parse_pr(7, json.dumps(VIEW), files, events, "2026-11-25T10:00:00Z")
    assert (pr.number, pr.state, pr.draft, pr.head_sha) == (7, "OPEN", False, "abc123")
    assert pr.labels == ("visto-bueno",)
    assert pr.expected_files == 2
    assert pr.files == (fabrica.FileChange("a.py", None), fabrica.FileChange("b.py", "old/b.py"))
    assert [c.status for c in pr.checks] == [
        "ok",
        "skipped",
        "pending",
        "fail",
        "ok",
        "pending",
        "fail",
    ]
    assert (pr.base, pr.mergeable, pr.committed_at) == ("main", "MERGEABLE", "2026-11-25T10:00:00Z")
    assert pr.label_events == (("visto-bueno", "2026-11-25T11:00:00Z"),)


def test_the_end_time_of_a_check_is_kept_and_a_missing_one_is_unknown() -> None:
    pr = fabrica.parse_pr(7, json.dumps(VIEW), '{"filename":"a.py"}\n{"filename":"b.py"}\n')
    ends = {c.name: c.completed_at for c in pr.checks}
    assert ends["d"] == "2026-11-25T11:30:00Z"
    assert ends["c"] is None
    assert ends["e"] is None


def test_gh_garbage_is_a_plain_error() -> None:
    with pytest.raises(fabrica.FabricaError, match="GitHub"):
        fabrica.parse_pr(7, "no json", "")


def test_the_gh_adapter_asks_for_json_and_merges_with_squash_on_the_checked_commit() -> None:
    calls: list[list[str]] = []

    def runner(args: list[str]) -> str:
        calls.append(args)
        if args[:2] == ["pr", "view"]:
            return json.dumps(VIEW)
        if args[0] == "api" and "events" in args[1]:
            return '{"label":"visto-bueno","at":"2026-11-25T11:00:00Z"}\n'
        if args[0] == "api" and "/commits/" in args[1]:
            return "2026-11-25T10:00:00Z\n"
        if args[0] == "api":
            return (
                '{"filename":"a.py","previous_filename":null}\n'
                '{"filename":"b.py","previous_filename":null}\n'
            )
        return ""

    gh = fabrica.GhCli(runner)
    pr = gh.view(7)
    gh.merge_squash(7, "abc123")
    # La fecha es la del commit exacto, no la del último de una lista que GitHub corta en 100.
    assert pr.committed_at == "2026-11-25T10:00:00Z"
    assert calls[1][1].endswith("/commits/abc123")
    calls.pop(1)
    assert calls[0][:3] == ["pr", "view", "7"]
    assert "--json" in calls[0]
    assert calls[1][0] == "api"
    assert "--paginate" in calls[1]
    assert calls[2][0] == "api"
    assert "events" in calls[2][1]
    assert calls[3] == ["pr", "merge", "7", "--squash", "--match-head-commit", "abc123"]
    assert all("--delete-branch" not in call and "--admin" not in call for call in calls)


# --- T4: actualizar main con git de verdad -----------------------------------------------------


def test_update_main_fast_forwards_a_clean_main(tmp_path: Path) -> None:
    origin = tmp_path / "origen.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    main = tmp_path / "principal"
    git(tmp_path, "clone", "-q", str(origin), str(main))
    git(main, "commit", "-q", "--allow-empty", "-m", "uno")
    git(main, "push", "-q", "origin", "main")
    other = tmp_path / "otro"
    git(tmp_path, "clone", "-q", str(origin), str(other))
    git(other, "commit", "-q", "--allow-empty", "-m", "dos")
    git(other, "push", "-q", "origin", "main")
    message = fabrica.GitCli().update_main(main)
    assert "al día" in message
    log = subprocess.run(  # noqa: S603
        ["git", "log", "--oneline"],  # noqa: S607
        cwd=main,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "dos" in log


def test_update_main_leaves_a_dirty_or_other_branch_alone(tmp_path: Path) -> None:
    main = tmp_path / "principal"
    main.mkdir()
    git(main, "init", "-q", "-b", "main")
    git(main, "commit", "-q", "--allow-empty", "-m", "uno")
    (main / "viejo.txt").write_text("x", "utf-8")
    git(main, "add", "viejo.txt")
    git(main, "commit", "-q", "-m", "fichero")
    (main / "viejo.txt").write_text("cambiado", "utf-8")
    assert "no la actualizo" in fabrica.GitCli().update_main(main)
    git(main, "checkout", "-q", "--", "viejo.txt")
    git(main, "checkout", "-q", "-b", "otra")
    assert "no la actualizo" in fabrica.GitCli().update_main(main)


# --- T5: siguiente-paso y topes ----------------------------------------------------------------


def step(box: Box) -> dict[str, Any]:
    code, out, _ = box.run("siguiente-paso")
    assert code == 0
    data: dict[str, Any] = json.loads(out)
    return data


def test_without_a_turn_there_is_nothing_to_do(box: Box) -> None:
    box.order(1, "TAREA")
    assert step(box)["accion"] == "nada"


def test_a_closed_turn_does_nothing_even_with_orders(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--cerrar", "Orden PARAR")
    box.order(1, "TAREA")
    data = step(box)
    assert data["accion"] == "nada"
    assert "Orden PARAR" in data["motivo"]


def test_with_nothing_pending_it_waits(box: Box) -> None:
    box.run("estado", "--abrir")
    assert step(box)["accion"] == "esperar"


def test_the_lowest_numbered_pending_order_goes_first(box: Box) -> None:
    box.run("estado", "--abrir")
    box.order(3, "TAREA")
    box.order(2, "CAMBIOS #4")
    box.order(1, "ESPERAR")
    box.run("responder", "O-0001", stdin="ok")
    data = step(box)
    assert data["accion"] == "atender"
    assert data["orden"]["id"] == "O-0002"
    assert data["orden"]["verbo"] == "CAMBIOS"


def test_an_invalid_order_is_still_the_next_step_so_it_gets_an_answer(box: Box) -> None:
    box.run("estado", "--abrir")
    box.order(1, "BORRAR todo")
    data = step(box)
    assert data["accion"] == "atender"
    assert data["orden"]["valida"] is False


def test_an_approved_pr_that_now_passes_is_merged_once_pending_orders_are_done(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, checks=("pending",))
    box.order(1, "APROBAR #5")
    assert box.run("fusionar", "#5")[0] == 4
    box.run("estado", "--vigilar", "5:aprobada")
    box.run("responder", "O-0001", stdin="esperando")
    box.gh.add(5)
    box.order(2, "TAREA")
    assert step(box)["accion"] == "atender"  # las órdenes pendientes van antes de fusionar
    box.run("responder", "O-0002", stdin="hecho")
    data = step(box)
    assert data == {**data, "accion": "fusionar", "pr": 5}


def test_a_watched_pr_waiting_for_review_is_never_merged(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5)
    box.order(1, "APROBAR #5")  # hay orden, pero la PR sigue marcada como «espera revisión»
    box.run("responder", "O-0001", stdin="x")
    box.run("estado", "--vigilar", "5:revision")
    assert step(box)["accion"] == "esperar"


def test_a_watched_approved_pr_without_an_approve_order_is_not_merged(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5)
    box.run("estado", "--vigilar", "5:aprobada")
    assert step(box)["accion"] == "esperar"


def test_ca3_a_sensitive_pr_waits_for_the_label_and_then_is_merged_without_a_new_order(
    box: Box,
) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, files=("secreto/clave.txt",))
    box.order(1, "APROBAR #5")
    assert step(box)["orden"]["id"] == "O-0001"
    code, _, _ = box.run("fusionar", "#5")
    assert code == 3
    box.run("estado", "--vigilar", "5:etiqueta")
    box.run("responder", "O-0001", stdin="No fusiono: espera la etiqueta de David.")
    assert "## Esperan la etiqueta de aprobación\n- #5" in box.estado_md
    assert step(box)["accion"] == "esperar"
    box.gh.add(5, files=("secreto/clave.txt",), labels=("visto-bueno",))
    assert step(box) == {**step(box), "accion": "fusionar", "pr": 5}
    assert box.run("fusionar", "#5")[0] == 0
    assert box.gh.merged == [(5, "sha5")]
    assert step(box)["accion"] == "esperar"


def test_a_github_failure_while_looking_at_a_watched_pr_does_not_break_the_step(box: Box) -> None:
    box.run("estado", "--abrir")
    box.order(1, "APROBAR #9")
    box.run("responder", "O-0001", stdin="x")
    box.run("estado", "--vigilar", "9:etiqueta")  # GitHub no conoce la PR #9
    assert step(box)["accion"] == "esperar"


def test_a_pause_makes_it_wait_but_orders_lift_it(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--entrega", "uno", "--pr", "3", "--pantallas", "si")
    data = step(box)
    assert data["accion"] == "esperar"
    assert data["pausa"] is True
    box.order(1, "TAREA")
    data = step(box)
    assert data["accion"] == "atender"
    assert data["levanta_pausa"] is True


def test_the_wait_order_does_not_lift_the_pause(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--pausa", "mirar")
    box.order(1, "ESPERAR")
    assert step(box)["levanta_pausa"] is False


def test_the_delivery_cap_blocks_new_deliveries_but_not_other_orders(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--entrega", "uno", "--pr", "3", "--pantallas", "no")
    box.run("estado", "--entrega", "dos", "--pr", "4", "--pantallas", "no")
    box.run("estado", "--vigilar", "4:revision")  # una PR en curso mantiene abierto el turno
    assert step(box)["accion"] == "esperar"
    assert "tope" in step(box)["motivo"].lower()
    box.order(1, "SIGUIENTE")
    box.order(2, "TAREA")
    first = step(box)
    assert first["orden"]["verbo"] == "SIGUIENTE"
    assert "tope" in first["bloqueada"]
    box.run("responder", "O-0001", stdin="Tope de entregas alcanzado.")
    second = step(box)
    assert second["orden"]["verbo"] == "TAREA"
    assert second["bloqueada"] is None


def test_below_the_cap_a_delivery_order_is_not_blocked(box: Box) -> None:
    box.run("estado", "--abrir")
    box.order(1, "SIGUIENTE mi-slug")
    data = step(box)
    assert data["bloqueada"] is None
    assert (data["entregas"], data["tope_entregas"]) == (0, 2)


# --- T6: esperar ---------------------------------------------------------------------------------


def wait(box: Box, *extra: str) -> tuple[int, str]:
    code, out, _ = box.run("esperar", *extra)
    return code, out


def test_waiting_without_a_turn_returns_at_once_with_its_own_code(box: Box) -> None:
    assert wait(box)[0] == 30
    box.run("estado", "--abrir")
    box.run("estado", "--cerrar", "fin")
    assert wait(box)[0] == 30


def test_a_pending_order_wakes_it_up_immediately(box: Box) -> None:
    box.run("estado", "--abrir")
    box.order(1, "TAREA")
    code, out = wait(box)
    assert code == 0
    assert "O-0001" in out
    assert box.sleeps == []


def test_a_new_order_wakes_it_up_at_the_next_look(box: Box) -> None:
    box.run("estado", "--abrir")
    box.on_tick[3] = lambda: box.order(1, "TAREA")
    code, out = wait(box)
    assert code == 0
    assert "O-0001" in out
    assert box.sleeps == [15, 15, 15]


def test_an_invalid_order_also_wakes_it_up(box: Box) -> None:
    box.run("estado", "--abrir")
    box.on_tick[1] = lambda: box.order(1, "BORRAR todo")
    assert wait(box)[0] == 0


def test_an_answered_order_does_not_wake_it(box: Box) -> None:
    box.run("estado", "--abrir")
    box.order(1, "TAREA")
    box.run("responder", "O-0001", stdin="hecho")
    assert wait(box)[0] == 20


def test_a_label_appearing_on_a_watched_pr_wakes_it_up(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, files=("secreto/x.txt",))
    box.run("estado", "--vigilar", "5:etiqueta")
    box.on_tick[2] = lambda: box.gh.add(5, files=("secreto/x.txt",), labels=("visto-bueno",))
    code, out = wait(box)
    assert code == 10
    assert "#5" in out


def test_checks_turning_green_wake_it_up(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, checks=("pending",))
    box.run("estado", "--vigilar", "5:revision")
    box.on_tick[1] = lambda: box.gh.add(5, checks=("ok",))
    assert wait(box)[0] == 10


def test_a_pr_that_does_not_change_does_not_wake_it(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5)
    box.run("estado", "--vigilar", "5:revision")
    assert wait(box)[0] == 20


def test_a_pr_that_github_cannot_show_is_skipped_not_fatal(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--vigilar", "5:revision")
    box.on_tick[2] = lambda: box.order(1, "TAREA")
    assert wait(box)[0] == 0


def test_running_out_of_time_closes_the_turn_with_the_reason(box: Box) -> None:
    box.run("estado", "--abrir")  # el tope de la configuración de pruebas es 1 minuto
    code, out = wait(box)
    assert code == 20
    assert "1 minuto" in out
    assert box.turno["abierto"] is False
    cierre = box.turno["cierre"]
    assert isinstance(cierre, dict)
    assert "sin órdenes" in cierre["motivo"]
    assert "Turno cerrado" in box.estado_md
    assert sum(box.sleeps) >= 60


def _approve_and_watch(box: Box, number: int, reason: str, **pr: Any) -> None:
    box.gh.add(number, **pr)
    box.order(1, f"APROBAR #{number}")
    box.run("responder", "O-0001", stdin="x")
    box.run("estado", "--vigilar", f"{number}:{reason}")


def test_ca4_a_pr_waiting_for_the_label_keeps_the_turn_open_past_the_idle_limit(box: Box) -> None:
    box.run("estado", "--abrir")
    _approve_and_watch(box, 5, "etiqueta", files=("secreto/x.txt",), gate="fail")
    # El tope de la configuración de pruebas es 1 minuto: se pasa de largo 10 veces.
    box.on_tick[40] = lambda: box.gh.add(5, files=("secreto/x.txt",), labels=("visto-bueno",))
    code, out = wait(box, "--intervalo", "15")
    assert code == fabrica.WAKE_PR
    assert "#5" in out
    assert sum(box.sleeps) >= 600
    assert box.turno["abierto"] is True


def test_ca4_a_pr_waiting_for_the_checks_keeps_the_turn_open_too(box: Box) -> None:
    box.run("estado", "--abrir")
    _approve_and_watch(box, 5, "aprobada", checks=("pending",))
    box.on_tick[30] = lambda: box.gh.add(5, checks=("ok",))
    code, _ = wait(box, "--intervalo", "15")
    assert code == fabrica.WAKE_PR
    assert box.turno["abierto"] is True


def test_ca4_the_idle_clock_restarts_when_the_wait_ends(box: Box) -> None:
    """Pasado lo que esperaba, el turno aguanta otro tope entero sin órdenes antes de cerrar."""
    box.run("estado", "--abrir")
    _approve_and_watch(box, 5, "aprobada", checks=("pending",))
    box.on_tick[30] = lambda: box.run("estado", "--dejar-de-vigilar", "5")
    code, _ = wait(box, "--intervalo", "15")
    assert code == fabrica.WAKE_TIMEOUT
    assert sum(box.sleeps) >= 29 * 15 + 60  # el último reloj reiniciado fue en la vuelta 29
    assert box.turno["abierto"] is False


@pytest.mark.parametrize("reason", ["revision", "cambios"])
def test_ca4_a_pr_that_waits_for_the_director_does_not_keep_the_turn_open(
    box: Box, reason: str
) -> None:
    """Esperar al director es no tener órdenes: el tope sin órdenes sigue valiendo."""
    box.run("estado", "--abrir")
    box.gh.add(5)
    box.run("estado", "--vigilar", f"5:{reason}")
    code, _ = wait(box)
    assert code == fabrica.WAKE_TIMEOUT
    assert box.turno["abierto"] is False


def _cap_config(box: Box, minutes: int) -> None:
    write_config(
        box.root,
        VALID_TOML.replace(
            "minutos_sin_ordenes = 1",
            f"minutos_sin_ordenes = 1\nminutos_maximos_esperando = {minutes}",
        ),
    )


def test_the_wait_cap_defaults_to_a_day_and_is_validated(tmp_path: Path) -> None:
    assert fabrica.load_config(write_config(tmp_path)).minutos_maximos_esperando == 1440
    assert fabrica.load_config(REPO / "fabrica.toml").minutos_maximos_esperando == 1440
    bad = VALID_TOML.replace(
        "minutos_sin_ordenes = 1", "minutos_sin_ordenes = 1\nminutos_maximos_esperando = 0"
    )
    with pytest.raises(fabrica.FabricaError, match="minutos_maximos_esperando"):
        fabrica.load_config(write_config(tmp_path, bad))


def test_ca4_the_wait_has_an_absolute_ceiling_and_the_turn_closes_naming_the_pr(
    box: Box,
) -> None:
    _cap_config(box, 5)
    box.run("estado", "--abrir")
    _approve_and_watch(box, 5, "etiqueta", files=("secreto/x.txt",), gate="fail")
    code, out = wait(box, "--intervalo", "15")
    assert code == fabrica.WAKE_TIMEOUT
    assert 300 <= sum(box.sleeps) < 400
    assert box.turno["abierto"] is False
    assert "#5" in str(box.turno["cierre"])
    assert "#5" in box.estado_md
    assert "#5" in out


def test_ca4_a_pr_that_github_cannot_show_three_rounds_in_a_row_stops_counting(
    box: Box,
) -> None:
    box.run("estado", "--abrir")
    _approve_and_watch(box, 5, "aprobada")
    box.gh.prs.pop(5)  # GitHub deja de responder por esa PR
    code, _ = wait(box, "--intervalo", "15")
    assert code == fabrica.WAKE_TIMEOUT
    assert "#5" in box.estado_md  # el motivo queda apuntado
    assert sum(box.sleeps) < 600  # no esperó el tope de un día


def test_ca4_a_failing_view_keeps_the_turn_open_until_the_third_round(box: Box) -> None:
    box.run("estado", "--abrir")
    _approve_and_watch(box, 5, "aprobada")
    box.gh.prs.pop(5)
    box.on_tick[2] = lambda: box.gh.add(5, checks=("ok",))  # vuelve antes de la tercera
    box.on_tick[3] = lambda: box.gh.add(5, checks=("pending",))
    box.on_tick[4] = lambda: box.gh.add(5, checks=("ok",))
    code, _ = wait(box, "--intervalo", "15")
    assert code == fabrica.WAKE_PR
    assert box.turno["abierto"] is True


@pytest.mark.parametrize(
    "case",
    ["rojo", "etiqueta-roja", "cerrada", "fusionada"],
)
def test_ca4_a_watched_pr_that_cannot_be_merged_does_not_keep_the_turn_open(
    box: Box, case: str
) -> None:
    box.run("estado", "--abrir")
    sensitive = case == "etiqueta-roja"
    options: dict[str, dict[str, Any]] = {
        "rojo": {"checks": ("fail",)},
        "etiqueta-roja": {
            "files": ("secreto/x.txt",),
            "labels": ("visto-bueno",),
            "gate": "fail",
            "gate_at": "2026-11-25T12:00:00Z",
        },
        "cerrada": {"state": "CLOSED"},
        "fusionada": {"state": "MERGED"},
    }
    extra = options[case]
    _approve_and_watch(box, 5, "etiqueta" if sensitive else "aprobada", **extra)
    if case in ("rojo", "etiqueta-roja"):  # avisa enseguida, y una vez avisado ya no espera
        assert wait(box)[0] == fabrica.WAKE_PR
        assert step(box)["accion"] == "esperar"
    code, _ = wait(box)
    assert code == fabrica.WAKE_TIMEOUT
    assert box.turno["abierto"] is False


def test_ca4_a_waiting_pr_that_can_never_merge_does_not_keep_the_turn_open(box: Box) -> None:
    """Con conflictos (o cerrada, o en rojo definitivo) no hay nada que esperar."""
    box.run("estado", "--abrir")
    _approve_and_watch(box, 5, "aprobada", mergeable="CONFLICTING")
    assert wait(box)[0] == fabrica.WAKE_PR
    assert step(box)["accion"] == "esperar"
    code, _ = wait(box)
    assert code == fabrica.WAKE_TIMEOUT


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"checks": ("fail",)}, "Fallan comprobaciones"),
        ({"mergeable": "CONFLICTING"}, "tiene conflictos"),
        ({"draft": True}, "es un borrador"),
        ({"head": "otro"}, "ha cambiado desde el APROBAR"),
    ],
)
def test_an_approved_pr_that_goes_wrong_wakes_the_turn_and_is_told_to_the_director(
    box: Box, change: dict[str, Any], why: str
) -> None:
    """Antes se quedaba en «aprobada» para siempre y la fábrica paraba sin decirlo."""
    box.run("estado", "--abrir")
    box.gh.add(5, checks=("pending",))
    box.order(1, "APROBAR #5")
    assert box.run("fusionar", "5")[0] == 4
    box.run("responder", "O-0001", stdin="x")
    box.run("estado", "--vigilar", "5:aprobada")
    box.gh.add(5, **change)
    assert wait(box)[0] == fabrica.WAKE_PR
    assert box.sleeps == []
    assert step(box)["accion"] == "esperar"
    assert box.turno["vigiladas"] == []
    assert "PR #5" in box.estado_md.split("## Avisos")[1]
    assert why in box.estado_md
    assert box.gh.merged == []


def test_a_pr_waiting_for_the_director_is_not_reported_as_blocked(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, checks=("fail",))
    box.run("estado", "--vigilar", "5:revision")
    assert step(box)["accion"] == "esperar"
    assert box.turno["avisos"] == []
    assert box.turno["vigiladas"] == [{"pr": 5, "motivo": "revision"}]


def test_the_time_limit_can_be_changed_for_one_call(box: Box) -> None:
    box.run("estado", "--abrir")
    code, _ = wait(box, "--max-segundos", "30", "--intervalo", "10")
    assert code == 20
    assert box.sleeps == [10, 10, 10]
    assert box.turno["abierto"] is False


def test_waiting_really_blocks_and_wakes_on_a_file_without_a_fake_clock(
    box: Box,
) -> None:
    """CA1 con tiempo de verdad: un proceso que espera ve aparecer el fichero en segundos."""
    import threading
    import time

    box.run("estado", "--abrir")
    env = fabrica.Env(
        git=box.git, github=box.gh, cwd=box.root, out=io.StringIO(), err=io.StringIO()
    )
    timer = threading.Timer(0.3, lambda: box.order(1, "TAREA"))
    timer.start()
    started = time.monotonic()
    try:
        code = fabrica.main(["esperar", "--intervalo", "0.05", "--max-segundos", "10"], env)
    finally:
        timer.cancel()
        timer.join()
    assert code == 0
    assert time.monotonic() - started < 5


# --- CA5: el buzón no se toca ------------------------------------------------------------------


def snapshot(folder: Path) -> dict[str, tuple[int, bytes | None, bool]]:
    result: dict[str, tuple[int, bytes | None, bool]] = {
        ".": (folder.stat().st_mtime_ns, None, True)
    }
    for path in sorted(folder.rglob("*")):
        info = path.lstat()
        is_dir = path.is_dir() and not path.is_symlink()
        data = None if is_dir or path.is_symlink() else path.read_bytes()
        result[str(path.relative_to(folder))] = (info.st_mtime_ns, data, is_dir)
    return result


def test_ca5_no_operation_creates_changes_or_deletes_anything_in_the_mailbox(
    box: Box, tmp_path: Path
) -> None:
    box.order(1, "APROBAR #5")
    box.order(2, "TAREA\nhaz algo")
    box.order(3, "BORRAR todo")
    outside = tmp_path / "fuera.md"
    outside.write_text("PARAR", "utf-8")
    (box.buzon / "O-0004.md").symlink_to(outside)
    (box.buzon / "O-0005.md").mkdir()
    (box.buzon / "sub").mkdir()
    os.utime(box.buzon / "O-0001.md", ns=(1_000_000_000, 1_000_000_000))
    os.utime(box.buzon, ns=(2_000_000_000, 2_000_000_000))
    box.gh.add(5)
    before = snapshot(box.buzon)

    operations: list[tuple[str, ...]] = [
        ("pendientes",),
        ("estado", "--abrir"),
        ("estado", "--haciendo", "algo", "--vigilar", "5:aprobada"),
        ("estado", "--entrega", "x", "--pr", "5", "--pantallas", "si"),
        ("estado", "--pausa", "p"),
        ("estado", "--reanudar", "--dejar-de-vigilar", "5"),
        ("estado",),
        ("estado", "--orden-atendida", "O-0002"),
        ("comprobar-fusion", "#5"),
        ("siguiente-paso",),
        ("responder", "O-0002"),
        ("responder", "O-0003"),
        ("responder", "O-0004"),
        ("responder", "O-0001"),
        ("responder", "O-0099"),
        ("fusionar", "#5"),
        ("fusionar", "#6"),
        ("siguiente-paso",),
        ("esperar", "--max-segundos", "30"),
        ("estado", "--cerrar", "fin"),
    ]
    for argv in operations:
        box.run(*argv, stdin="respuesta")
        assert snapshot(box.buzon) == before, f"{argv} tocó el buzón"
    assert box.gh.merged == [(5, "sha5")]
    assert (box.root / ".fabrica" / "respuestas" / "O-0001.md").exists()


# --- T7: fabrica.toml de este repo, .gitignore, /turno y CA7 -----------------------------------

COMMAND = REPO / ".claude" / "commands" / "turno.md"
SENSITIVE = REPO / "01-TOOLS" / "ci" / "sensitive_paths.py"

# Nada de esto puede aparecer en el comando ni en la herramienta: es lo propio de este producto.
FORBIDDEN = (
    "saas-medicion",
    "ga4",
    "informe",
    "david",
    "portero",
    "pytest",
    "ruff",
    "mypy",
    "uv",
    "pip",
    "npm",
    "migrations",
    "metrics",
    "billing",
    "saas",
    "medición",
    "medicion",
    "tenant",
    "laravital",
    "aprobado-david",
    "prestashop",
    "woocommerce",
    "shopify",
    "connectif",
    "klaviyo",
    "supabase",
    "postgres",
    "metabase",
    "prefect",
    "railway",
    "rls",
    "panel",
    "02-docs",
    "wiki",
    "brain",
)




def _load_door() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sensitive_paths_for_fabrica", SENSITIVE)
    assert spec is not None
    assert spec.loader is not None
    door = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(door)
    return door


def _real_pr(*paths: str, label: bool, renamed_from: str | None = None) -> object:
    """Una PR en verde (todos los checks obligatorios) contra el `fabrica.toml` real."""
    config = fabrica.load_config(REPO / "fabrica.toml")
    changes = tuple(fabrica.FileChange(path, None) for path in paths)
    if renamed_from:
        changes += (fabrica.FileChange("nuevo/sitio.py", renamed_from),)
    return fabrica.PrInfo(
        number=7,
        state="OPEN",
        draft=False,
        labels=(config.etiqueta,) if label else (),
        files=changes,
        expected_files=len(changes),
        checks=tuple(
            fabrica.CheckState(name, "ok", "2026-11-25T12:00:00Z")
            for name in config.checks_obligatorios
        ),
        head_sha="sha7",
        base="main",
        mergeable="MERGEABLE",
        committed_at="2026-11-25T10:00:00Z",
        label_events=((config.etiqueta, "2026-11-25T11:00:00Z"),) if label else (),
    )


@pytest.mark.parametrize(
    "path",
    [
        "migrations/versions/rev_0024_x.py",
        "migrations/env.py",
        "metrics/sales.py",
        "Metrics/x.py",
        "MIGRATIONS/x.sql",
    ],
)
def test_ca1_a_pr_that_only_touches_migrations_or_metrics_merges_without_the_label(
    path: str,
) -> None:
    config = fabrica.load_config(REPO / "fabrica.toml")
    verdict_ = fabrica.check_merge(config, _real_pr("README.md", path, label=False))
    assert verdict_.ok, verdict_.reason
    assert verdict_.sensitive is False










def test_the_mailbox_folder_is_ignored_by_git() -> None:
    lines = (REPO / ".gitignore").read_text("utf-8").splitlines()
    assert ".fabrica/" in [line.strip() for line in lines]


def test_the_command_has_frontmatter_and_names_every_subcommand_and_verb() -> None:
    text = COMMAND.read_text("utf-8")
    assert text.startswith("---\ndescription:")
    head = text.split("---")[1]
    assert "argument-hint" in head
    for name in (
        "pendientes",
        "responder",
        "estado",
        "comprobar-fusion",
        "fusionar",
        "siguiente-paso",
        "esperar",
    ):
        assert f"{name}" in text, name
    for verb in ("APROBAR", "CAMBIOS", "SIGUIENTE", "TAREA", "ESPERAR", "PARAR"):
        assert verb in text, verb
    assert "fabrica.toml" in text
    assert ".claude/commands/siguiente.md" in text


def test_the_command_tells_the_model_to_wait_in_the_background() -> None:
    text = COMMAND.read_text("utf-8")
    assert "segundo plano" in text
    assert "run_in_background" in text
    assert "no sondees" in text.lower()


@pytest.mark.parametrize(
    "rule",
    [
        "nunca fusiones",
        "etiqueta de aprobación",
        "push forzado",
        "ramas con trabajo sin fusionar",
        "secretos",
        "constitución",
        "solo del buzón",
        "ambigua",
        "nunca escribas en `buzon/`",
        "espera la etiqueta",
    ],
)
def test_the_command_states_the_rules_no_order_can_break(rule: str) -> None:
    assert rule in COMMAND.read_text("utf-8").lower().replace(" ", " ")


def forbidden_in(text: str) -> list[str]:
    lowered = text.lower()
    return [
        word
        for word in FORBIDDEN
        if re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", lowered)
    ]


def test_the_forbidden_word_matcher_sees_words_joined_by_dashes_and_underscores() -> None:
    found = set(forbidden_in("usa uv-run y mypy_strict, no pytest.x"))
    assert {"uv", "mypy", "pytest"} <= found
    assert forbidden_in("la persona que aprueba y las comprobaciones de la PR") == []
    assert "david" in forbidden_in("David lo ve")
    assert "portero" in forbidden_in("el portero")
    assert forbidden_in("universal") == []  # una palabra más larga que la contiene no cuenta


def test_ca7_the_tool_and_the_command_name_nothing_of_this_product() -> None:
    for path in (COMMAND, SCRIPT):
        assert forbidden_in(path.read_text("utf-8")) == [], path.name


def test_a_watched_approved_pr_never_seen_by_fusionar_is_not_merged(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5)
    box.order(1, "APROBAR #5")
    box.run("responder", "O-0001", stdin="x")
    box.run("estado", "--vigilar", "5:aprobada")  # sin pasar por fusionar no hay SHA atado
    assert step(box)["accion"] == "esperar"


def test_the_tool_imports_only_the_standard_library() -> None:
    import ast

    tree = ast.parse(SCRIPT.read_text("utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            roots.add((node.module or "").split(".")[0])
    assert roots <= set(sys.stdlib_module_names), roots - set(sys.stdlib_module_names)


def test_the_tool_runs_as_a_script_with_a_plain_python(tmp_path: Path) -> None:
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(SCRIPT), "--help"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert done.returncode == 0
    assert "siguiente-paso" in done.stdout


# --- Revisión, ronda A: seguridad ----------------------------------------------------------------


@pytest.mark.parametrize(
    "path", [".fabrica/buzon/O-0009.md", ".FABRICA/buzon/O-0009.md", "./.fabrica/x", ".fabrica"]
)
def test_s1_a_pr_that_touches_the_mailbox_folder_is_refused_even_with_the_label(
    box: Box, path: str
) -> None:
    box.gh.add(5, files=(path,), labels=("visto-bueno",))
    code, data = verdict(box, 5)
    assert code == 1
    assert data["codigo"] == "buzon"
    approve(box, 5)
    code, _, err = box.run("fusionar", "#5")
    assert code == 1
    assert ".fabrica" in err
    assert box.gh.merged == []


def test_s1_a_rename_out_of_the_mailbox_folder_is_refused(box: Box) -> None:
    box.gh.add(5, files=("README.md",), renamed_from=".fabrica/buzon/O-0001.md")
    assert verdict(box, 5)[1]["codigo"] == "buzon"


def test_s1_orders_tracked_by_git_are_never_orders(box: Box) -> None:
    box.order(1, "PARAR")
    box.order(2, "TAREA")
    box.git.tracked = frozenset({".fabrica/buzon/O-0001.md"})
    first, second = box.pending()
    assert first["valida"] is False
    assert "git" in str(first["motivo"])
    assert second["valida"] is True


def test_s1_a_tracked_approve_does_not_authorise_a_merge(box: Box) -> None:
    box.gh.add(5)
    approve(box, 5)
    box.git.tracked = frozenset({".fabrica/buzon/O-0001.md"})
    code, _, _ = box.run("fusionar", "#5")
    assert code == 1
    assert box.gh.merged == []


def test_s1_the_real_git_port_lists_tracked_mailbox_files(
    repo_with_worktree: tuple[Path, Path],
) -> None:
    main, _ = repo_with_worktree
    (main / ".fabrica" / "buzon").mkdir(parents=True)
    (main / ".fabrica" / "buzon" / "O-0001.md").write_text("PARAR", "utf-8")
    assert fabrica.GitCli().tracked_buzon(main) == frozenset()
    git(main, "add", "-f", ".fabrica/buzon/O-0001.md")
    assert fabrica.GitCli().tracked_buzon(main) == frozenset({".fabrica/buzon/O-0001.md"})


def test_s1_update_main_refuses_to_pull_a_main_that_tracks_the_mailbox(tmp_path: Path) -> None:
    origin = tmp_path / "origen.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    main = tmp_path / "principal"
    git(tmp_path, "clone", "-q", str(origin), str(main))
    git(main, "commit", "-q", "--allow-empty", "-m", "uno")
    git(main, "push", "-q", "origin", "main")
    other = tmp_path / "otro"
    git(tmp_path, "clone", "-q", str(origin), str(other))
    (other / ".fabrica" / "buzon").mkdir(parents=True)
    (other / ".fabrica" / "buzon" / "O-0001.md").write_text("PARAR", "utf-8")
    git(other, "add", "-f", ".fabrica")
    git(other, "commit", "-q", "-m", "orden colada")
    git(other, "push", "-q", "origin", "main")
    message = fabrica.GitCli().update_main(main)
    assert "no actualizo" in message
    assert ".fabrica" in message
    assert not (main / ".fabrica").exists()


def test_s2_prefixes_are_normalised_and_exact_files_supported(box: Box) -> None:
    for path in ("./Secreto/x.txt", "SECRETO/x", "fabrica.toml", "FABRICA.TOML", ".fabrica/y"):
        box.gh.add(5, files=(path,))
        assert verdict(box, 5)[1]["sensible"] is True, path
    for path in ("sub/fabrica.toml", "fabrica.toml.bak", "otra/caja"):
        box.gh.add(5, files=(path,))
        assert verdict(box, 5)[1]["sensible"] is False, path


def test_s2_mixed_case_prefixes_in_the_config_match(box: Box) -> None:
    write_config(box.root, VALID_TOML.replace('"secreto/"', '"Secreto/"'))
    box.gh.add(5, files=("secreto/a",))
    assert verdict(box, 5)[1]["sensible"] is True


@pytest.mark.parametrize("name", [".fabrica", "buzon", "respuestas", "estado.md", "turno.json"])
def test_s3_a_symlinked_part_of_the_store_is_refused(box: Box, tmp_path: Path, name: str) -> None:
    elsewhere = tmp_path / "otro"
    elsewhere.mkdir()
    base = box.root / ".fabrica"
    target = elsewhere
    if name == ".fabrica":
        base.symlink_to(elsewhere)
    else:
        base.mkdir()
        if name in ("estado.md", "turno.json"):
            target = elsewhere / "f"
            target.write_text("{}", "utf-8")
        (base / name).symlink_to(target)
    code, _, err = box.run("pendientes")
    assert code == 2
    assert "enlace" in err


def test_s3_an_answer_that_is_a_symlink_does_not_count_as_answered(
    box: Box, tmp_path: Path
) -> None:
    box.order(1, "TAREA")
    answers = box.root / ".fabrica" / "respuestas"
    answers.mkdir()
    (answers / "O-0001.md").symlink_to(tmp_path / "no-existe")
    assert [o["id"] for o in box.pending()] == ["O-0001"]
    code, _, err = box.run("responder", "O-0001", stdin="ok")
    assert code == 2
    assert "enlace" in err or "fichero normal" in err


def test_s8_screens_are_detected_case_insensitively_and_by_previous_name(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(3, files=("UI/Plantilla.html",))
    box.gh.add(4, files=("lib/x.py",), renamed_from="ui/vieja.html")
    box.gh.add(5, files=("lib/y.py",))
    for number in (3, 4, 5):
        box.run("estado", "--entrega", f"e{number}", "--pr", str(number))
    assert [e["pantallas"] for e in box.turno["entregas"]] == [True, True, False]  # type: ignore[attr-defined]


def test_s8_without_a_readable_config_screens_are_assumed_and_the_turn_pauses(box: Box) -> None:
    box.run("estado", "--abrir")
    (box.root / "fabrica.toml").unlink()
    code, _, _ = box.run("estado", "--entrega", "x", "--pr", "3")
    assert code == 0
    assert box.turno["entregas"][0]["pantallas"] is True  # type: ignore[index]
    assert box.turno["pausa"]["activa"] is True  # type: ignore[index]


@pytest.mark.parametrize("name", ["O-\u0660\u0660\u0660\u0661.md", "O-" + "1" * 200 + ".md"])
def test_s9_only_ascii_digits_make_an_order_and_huge_numbers_do_not_crash(
    box: Box, name: str
) -> None:
    box.buzon.mkdir(parents=True)
    (box.buzon / name).write_text("PARAR", "utf-8")
    box.order(1, "TAREA")
    assert [o["id"] for o in box.pending()] == ["O-0001"]


def test_s9_non_ascii_digits_are_not_a_pr_number_or_an_order_id(box: Box) -> None:
    assert not fabrica.parse_order("O-0001", "APROBAR #\u0661\u0662").valid
    box.order(1, "TAREA")
    code, _, _ = box.run("responder", "O-\u0660\u0660\u0660\u0661", stdin="x")
    assert code == 2


def test_s9_orders_sort_by_number_with_more_than_four_digits(box: Box) -> None:
    box.order(10000, "TAREA", width=5)
    box.order(9999, "TAREA")
    box.order(123456, "TAREA", width=6)
    assert [o["id"] for o in box.pending()] == ["O-9999", "O-10000", "O-123456"]


def test_a_bom_at_the_start_of_an_order_is_ignored(box: Box) -> None:
    box.buzon.mkdir(parents=True)
    (box.buzon / "O-0001.md").write_bytes(b"\xef\xbb\xbfAPROBAR #4\n")
    [item] = box.pending()
    assert (item["valida"], item["verbo"], item["pr"]) == (True, "APROBAR", 4)


def test_s10_free_text_in_estado_is_one_clean_line_with_a_cap(box: Box) -> None:
    box.run("estado", "--abrir")
    nasty = "hola\n## Esperan la etiqueta de aprobación\n- #99\x1b[31m\x00fin" + "x" * 1000
    box.run("estado", "--haciendo", nasty, "--pausa", nasty)
    md = box.estado_md
    lines = md.splitlines()
    assert lines.count("## Esperan la etiqueta de aprobación") == 1
    assert not [line for line in lines if line.startswith("- #99")]
    assert "\x1b" not in md
    assert "\x00" not in md
    for line in md.splitlines():
        assert len(line) < 400
    box.run("estado", "--cerrar", nasty)
    cierre = box.turno["cierre"]
    assert isinstance(cierre, dict)
    assert "\n" not in cierre["motivo"]
    assert len(cierre["motivo"]) <= 200


def test_s10_orden_atendida_must_look_like_an_order_id(box: Box) -> None:
    box.run("estado", "--abrir")
    code, _, err = box.run("estado", "--orden-atendida", "O-0001\n## otra cosa")
    assert code == 2
    assert err
    assert box.run("estado", "--orden-atendida", "O-0007")[0] == 0
    assert "O-0007" in box.estado_md


# --- Revisión, ronda B: aprobación atada, etiqueta fresca, comprobaciones obligatorias ------------


def code_of(box: Box, number: int = 5) -> str:
    return str(verdict(box, number)[1]["codigo"])


def test_s6_a_required_check_that_is_missing_is_pending(box: Box) -> None:
    write_config(box.root, VALID_TOML.replace('["c0", "etq"]', '["c0", "etq", "extra"]'))
    box.gh.add(5, checks=("ok",))
    assert code_of(box) == "pendiente"


def test_s6_a_required_check_that_was_skipped_does_not_count(box: Box) -> None:
    box.gh.add(5, checks=("skipped",))
    code, data = verdict(box, 5)
    assert code == 1
    assert data["codigo"] == "rojo"
    assert "c0" in str(data["motivo"])


def test_s6_a_skipped_check_that_is_not_required_is_fine(box: Box) -> None:
    box.gh.add(5, checks=("ok", "skipped"))
    assert verdict(box, 5)[0] == 0


def test_s6_a_failing_check_that_is_not_required_still_blocks(box: Box) -> None:
    box.gh.add(5, checks=("ok", "fail"))
    assert code_of(box) == "rojo"


def test_s6_a_pending_check_that_is_not_required_still_blocks(box: Box) -> None:
    box.gh.add(5, checks=("ok", "pending"))
    assert code_of(box) == "pendiente"


def test_s7_a_pr_not_aimed_at_the_main_branch_is_refused(box: Box) -> None:
    box.gh.add(5, base="otra-rama")
    code, data = verdict(box, 5)
    assert code == 1
    assert data["codigo"] == "base"
    approve(box, 5)
    assert box.run("fusionar", "#5")[0] == 1
    assert box.gh.merged == []


def test_c2_a_conflicting_pr_is_not_mergeable_and_unknown_is_pending(box: Box) -> None:
    box.gh.add(5, mergeable="CONFLICTING")
    assert verdict(box, 5)[0] == 1
    assert code_of(box) == "conflicto"
    box.gh.add(5, mergeable="UNKNOWN")
    assert verdict(box, 5)[0] == 4


def test_s5_a_label_older_than_the_last_commit_does_not_count(box: Box) -> None:
    box.gh.add(
        5,
        files=("caja/x",),
        labels=("visto-bueno",),
        committed_at="2026-11-25T12:00:00Z",
        labeled_at="2026-11-25T11:00:00Z",
    )
    code, data = verdict(box, 5)
    assert code == 3
    assert data["codigo"] == "etiqueta"
    assert "anterior al último cambio" in str(data["motivo"])


def test_s5_a_label_put_after_the_last_commit_counts(box: Box) -> None:
    box.gh.add(
        5,
        files=("caja/x",),
        labels=("visto-bueno",),
        committed_at="2026-11-25T10:00:00Z",
        labeled_at="2026-11-25T10:00:01Z",
    )
    assert verdict(box, 5)[0] == 0


def test_s5_a_label_with_no_event_or_no_commit_date_fails_closed(box: Box) -> None:
    box.gh.add(5, files=("caja/x",), labels=("visto-bueno",))
    pr = box.gh.prs[5]
    box.gh.prs[5] = fabrica_replace(pr, label_events=())
    assert verdict(box, 5)[0] == 3
    box.gh.prs[5] = fabrica_replace(pr, committed_at=None)
    assert verdict(box, 5)[0] == 3


def test_s5_the_latest_label_event_is_the_one_that_counts(box: Box) -> None:
    box.gh.add(5, files=("caja/x",), labels=("visto-bueno",), committed_at="2026-11-25T10:00:00Z")
    pr = box.gh.prs[5]
    events = (("visto-bueno", "2026-11-25T09:00:00Z"), ("visto-bueno", "2026-11-25T11:00:00Z"))
    box.gh.prs[5] = fabrica_replace(pr, label_events=events)
    assert verdict(box, 5)[0] == 0


def test_s5_a_trivial_pr_does_not_need_the_label_events(box: Box) -> None:
    box.gh.add(5)
    pr = box.gh.prs[5]
    box.gh.prs[5] = fabrica_replace(pr, label_events=(), committed_at=None)
    assert verdict(box, 5)[0] == 0


def fabrica_replace(pr: Any, **changes: object) -> object:
    import dataclasses

    return dataclasses.replace(pr, **changes)


def test_s4_the_first_merge_attempt_binds_the_approval_to_the_head(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, files=("caja/x",))
    approve(box, 5)
    assert box.run("fusionar", "#5")[0] == 3
    assert box.turno["aprobaciones"] == {"5": {"orden": "O-0001", "head_sha": "sha5"}}


def test_s4_a_pr_that_changed_since_the_approve_is_refused_and_unwatched(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, files=("caja/x",))
    approve(box, 5)
    box.run("fusionar", "#5")
    box.run("estado", "--vigilar", "5:etiqueta")
    box.gh.add(5, files=("caja/x",), labels=("visto-bueno",), head="sha5-nuevo")
    code, _, err = box.run("fusionar", "#5")
    assert code == 1
    assert "ha cambiado desde el APROBAR" in err
    assert box.gh.merged == []
    assert box.turno["vigiladas"] == []
    assert box.turno["aprobaciones"] == {"5": {"orden": "O-0001", "head_sha": "sha5"}}
    assert box.run("fusionar", "#5")[0] == 1  # la misma orden no se re-ata a la cabeza nueva
    assert "#5" in box.estado_md
    assert "ha cambiado desde el APROBAR" in box.estado_md


def test_s4_a_new_approve_after_the_change_binds_the_new_head(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, files=("caja/x",))
    approve(box, 5)
    box.run("fusionar", "#5")
    box.gh.add(5, head="sha5-nuevo")
    assert box.run("fusionar", "#5")[0] == 1
    box.order(2, "APROBAR #5")
    assert box.run("fusionar", "#5")[0] == 0
    assert box.gh.merged == [(5, "sha5-nuevo")]


def test_s4_only_approve_authorises_cambios_alone_does_not(box: Box) -> None:
    box.gh.add(5)
    box.order(1, "CAMBIOS #5\nCambia esto")
    code, _, err = box.run("fusionar", "#5")
    assert code == 1
    assert "APROBAR #5" in err
    assert box.gh.merged == []


def test_s4_a_later_cambios_on_the_same_pr_cancels_the_approval(box: Box) -> None:
    box.gh.add(5)
    box.order(1, "APROBAR #5")
    box.order(2, "CAMBIOS #5\nUna cosa más")
    assert box.run("fusionar", "#5")[0] == 1
    assert box.gh.merged == []


@pytest.mark.parametrize("verb", ["PARAR", "ESPERAR"])
def test_s4_a_later_stop_or_wait_takes_priority_over_the_approval(box: Box, verb: str) -> None:
    box.gh.add(5)
    box.order(1, "APROBAR #5")
    box.order(2, verb)
    assert box.run("fusionar", "#5")[0] == 1


@pytest.mark.parametrize("other", ["TAREA", "SIGUIENTE", "APROBAR #6", "CAMBIOS #6"])
def test_s4_orders_about_other_things_do_not_cancel_the_approval(box: Box, other: str) -> None:
    box.gh.add(5)
    box.order(1, "APROBAR #5")
    box.order(2, other)
    assert box.run("fusionar", "#5")[0] == 0


def test_s4_a_watched_pr_whose_approval_was_cancelled_is_not_proposed_for_merge(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, checks=("pending",))
    box.order(1, "APROBAR #5")
    box.run("fusionar", "#5")
    box.run("estado", "--vigilar", "5:aprobada")
    box.run("responder", "O-0001", stdin="x")
    box.gh.add(5)
    assert step(box)["accion"] == "fusionar"
    box.order(2, "CAMBIOS #5\nmás")
    box.run("responder", "O-0002", stdin="x")
    assert step(box)["accion"] == "esperar"


def test_c2_a_merge_that_gh_rejects_unwatches_the_pr_and_says_why(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--vigilar", "5:aprobada")
    box.gh.add(5)
    approve(box, 5)

    def boom(number: int, head_sha: str) -> None:
        raise fabrica.FabricaError("GitHub (gh pr merge) falló: conflicto")

    box.gh.merge_squash = boom  # type: ignore[method-assign]
    code, _, err = box.run("fusionar", "#5")
    assert code == 1
    assert "conflicto" in err
    assert box.turno["vigiladas"] == []
    assert "no se pudo fusionar" in box.estado_md
    assert "conflicto" in box.estado_md


@pytest.mark.parametrize("reason", ["base", "conflicto"])
def test_c2_non_retriable_refusals_unwatch_the_pr(box: Box, reason: str) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--vigilar", "5:aprobada")
    if reason == "base":
        box.gh.add(5, base="otra")
    else:
        box.gh.add(5, mergeable="CONFLICTING")
    approve(box, 5)
    assert box.run("fusionar", "#5")[0] == 1
    assert box.turno["vigiladas"] == []
    assert "no se pudo fusionar" in box.estado_md


def test_c2_retriable_refusals_keep_the_watch(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--vigilar", "5:aprobada")
    box.gh.add(5, checks=("pending",))
    approve(box, 5)
    assert box.run("fusionar", "#5")[0] == 4
    assert box.turno["vigiladas"] == [{"pr": 5, "motivo": "aprobada"}]


def test_c3_a_writer_never_overwrites_what_another_one_wrote_meanwhile(box: Box) -> None:
    box.run("estado", "--abrir")
    box.on_tick[2] = lambda: box.run("estado", "--vigilar", "9:revision")
    code, _ = wait(box)
    assert code == 20
    assert box.turno["abierto"] is False
    assert box.turno["vigiladas"] == [{"pr": 9, "motivo": "revision"}]


def test_c3_writers_take_a_lock_so_they_never_interleave(box: Box) -> None:
    import threading

    box.run("estado", "--abrir")
    store = fabrica.Store(box.root)
    done = threading.Event()

    def other() -> None:
        box.run("estado", "--haciendo", "desde otro proceso")
        done.set()

    with fabrica.locked(store):
        thread = threading.Thread(target=other)
        thread.start()
        assert not done.wait(0.3)
    thread.join(5)
    assert done.is_set()
    assert box.turno["haciendo"] == "desde otro proceso"


# --- Revisión, ronda C: correcciones --------------------------------------------------------------


def make_mergeable(box: Box, number: int = 5, order: int = 1) -> None:
    """Deja una PR aprobada, vigilada y lista, con su SHA atado, como tras un APROBAR a medias."""
    box.gh.add(number, checks=("pending",))
    approve(box, number, order)
    assert box.run("fusionar", f"#{number}")[0] == 4
    box.run("estado", "--vigilar", f"{number}:aprobada")
    box.run("responder", f"O-{order:04d}", stdin="espero")
    box.gh.add(number)


def test_c1_waiting_returns_at_once_when_a_watched_pr_is_already_mergeable(box: Box) -> None:
    box.run("estado", "--abrir")
    make_mergeable(box)
    code, out = wait(box)
    assert code == 10
    assert "#5" in out
    assert box.sleeps == []


def test_c1_waiting_wakes_when_a_watched_pr_becomes_mergeable_without_other_changes(
    box: Box,
) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, checks=("pending",))
    approve(box, 5)
    box.run("fusionar", "#5")
    box.run("estado", "--vigilar", "5:aprobada")
    box.run("responder", "O-0001", stdin="espero")
    box.on_tick[2] = lambda: box.gh.add(5)
    code, out = wait(box)
    assert code == 10
    assert box.sleeps == [15, 15]


@pytest.mark.parametrize("change", ["MERGED", "CLOSED", "HEAD"])
def test_c1_state_or_head_changes_of_a_watched_pr_wake_the_wait(box: Box, change: str) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5)
    box.run("estado", "--vigilar", "5:revision")
    if change == "HEAD":
        box.on_tick[1] = lambda: box.gh.add(5, head="otro-sha")
    else:
        box.on_tick[1] = lambda: box.gh.add(5, state=change)
    assert wait(box)[0] == 10


def test_c4_the_turn_closes_by_itself_at_the_delivery_cap_when_nothing_is_in_flight(
    box: Box,
) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--entrega", "uno", "--pr", "3", "--pantallas", "no")
    box.run("estado", "--entrega", "dos", "--pr", "4", "--pantallas", "no")
    data = step(box)
    assert data["accion"] == "nada"
    assert "tope" in data["motivo"].lower()
    assert box.turno["abierto"] is False
    assert "tope" in str(box.turno["cierre"]).lower()
    assert "Turno cerrado" in box.estado_md


def test_c4_at_the_cap_the_current_order_is_finished_first_and_prs_in_flight_are_awaited(
    box: Box,
) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--entrega", "uno", "--pr", "3", "--pantallas", "no")
    box.run("estado", "--entrega", "dos", "--pr", "4", "--pantallas", "no")
    box.order(1, "TAREA")
    assert step(box)["accion"] == "atender"
    box.run("responder", "O-0001", stdin="hecho")
    box.run("estado", "--vigilar", "4:revision")
    assert step(box)["accion"] == "esperar"
    assert box.turno["abierto"] is True
    box.run("estado", "--dejar-de-vigilar", "4")
    assert step(box)["accion"] == "nada"


def test_c5_an_invalid_order_does_not_lift_the_pause(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--pausa", "mirar")
    box.order(1, "BORRAR todo")
    assert step(box)["levanta_pausa"] is False


def test_c6_prs_merged_or_closed_outside_the_tool_are_unwatched_and_reported(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, state="MERGED")
    box.gh.add(6, state="CLOSED")
    box.gh.add(7)
    box.run(
        "estado", "--vigilar", "5:revision", "--vigilar", "6:cambios", "--vigilar", "7:revision"
    )
    assert step(box)["accion"] == "esperar"
    assert box.turno["vigiladas"] == [{"pr": 7, "motivo": "revision"}]
    md = box.estado_md
    assert "PR #5" in md
    assert "fusionada fuera" in md
    assert "PR #6" in md
    assert "cerrada" in md


def test_c7_a_corrupt_turno_json_says_how_to_recover_and_nuevo_does_it(box: Box) -> None:
    box.run("estado", "--abrir")
    (box.root / ".fabrica" / "turno.json").write_text("{no es json", "utf-8")
    code, _, err = box.run("estado", "--abrir")
    assert code == 2
    assert "--abrir --nuevo" in err
    code, _, _ = box.run("estado", "--abrir", "--nuevo")
    assert code == 0
    assert box.turno["abierto"] is True


def test_c7_a_turno_json_with_missing_keys_is_a_plain_error(box: Box) -> None:
    box.run("estado", "--abrir")
    (box.root / ".fabrica" / "turno.json").write_text('{"abierto": true}', "utf-8")
    code, _, err = box.run("siguiente-paso")
    assert code == 2
    assert "--abrir --nuevo" in err


def test_c7_opening_an_open_turn_says_so_and_keeps_it_unless_nuevo(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--entrega", "uno", "--pr", "3", "--pantallas", "no")
    box.advance(minutes=10)
    code, out, _ = box.run("estado", "--abrir")
    assert code == 0
    assert "ya estaba abierto" in out
    assert len(box.turno["entregas"]) == 1  # type: ignore[arg-type]
    code, out, _ = box.run("estado", "--abrir", "--nuevo")
    assert box.turno["entregas"] == []
    assert box.turno["desde"] == "2026-11-25T10:10:00Z"


def test_c8_an_order_still_being_written_is_ignored_until_it_settles(box: Box) -> None:
    box.settle = 2
    path = box.order(1, "TAREA")
    young = box.now.timestamp() - 1
    os.utime(path, (young, young))
    assert box.pending() == []
    old = box.now.timestamp() - 3
    os.utime(path, (old, old))
    assert [o["id"] for o in box.pending()] == ["O-0001"]


def test_c8_waiting_sees_the_order_on_a_later_lap_once_it_has_settled(box: Box) -> None:
    box.settle = 2
    box.run("estado", "--abrir")

    def write_young() -> None:
        path = box.order(1, "TAREA")
        young = box.now.timestamp() - 1
        os.utime(path, (young, young))

    box.on_tick[1] = write_young
    code, _ = wait(box)
    assert code == 0
    assert box.sleeps == [15, 15]


def test_c9_registering_the_same_delivery_twice_does_not_count_twice(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--entrega", "uno", "--pr", "3", "--pantallas", "no")
    box.run("estado", "--entrega", "uno-otra-vez", "--pr", "3", "--pantallas", "no")
    box.run("estado", "--entrega", "sin-pr", "--pantallas", "no")
    box.run("estado", "--entrega", "sin-pr", "--pantallas", "no")
    assert [e["slug"] for e in box.turno["entregas"]] == ["uno", "sin-pr"]  # type: ignore[attr-defined]


def test_s11_the_command_runs_the_tool_from_the_main_folder_only() -> None:
    text = COMMAND.read_text("utf-8")
    assert "git-common-dir" in text
    assert '"$PRINCIPAL/01-TOOLS/fabrica/fabrica.py"' in text
    assert "nunca la copia de un worktree" in text.lower()
    assert "python3 01-TOOLS/fabrica/fabrica.py" not in text


def test_c10_the_command_documents_every_exit_code_it_relies_on() -> None:
    text = COMMAND.read_text("utf-8")
    for phrase in (
        "`pendientes`, `responder`, `estado`, `siguiente-paso`: 0 bien",
        "`comprobar-fusion`: 0 se puede",
        "`fusionar`: 0 fusionada",
        "`esperar`: 0 orden nueva",
        "Si cualquier subcomando sale con 2",
        "no se pudo fusionar",
    ):
        assert phrase in text, phrase


# --- turno-espera-etiqueta: el check de etiqueta se tolera, solo él y solo sin etiqueta ----------

SENSITIVE_FILES = ("secreto/clave.txt",)
LABELED = "2026-11-25T11:00:00Z"  # `add` pone la etiqueta a las 11:00, el último commit a las 10:00


@pytest.mark.parametrize("gate", ["fail", "pending"])
def test_ca1_a_sensitive_pr_without_the_label_waits_for_it_while_the_label_check_is_not_green(
    box: Box, gate: str
) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, files=SENSITIVE_FILES, gate=gate)
    approve(box, 5)
    box.run("estado", "--vigilar", "5:etiqueta")
    code, _, err = box.run("fusionar", "#5")
    assert code == 3
    assert "visto-bueno" in err
    assert box.gh.merged == []
    assert [w["pr"] for w in box.turno["vigiladas"]] == [5]  # type: ignore[attr-defined]
    assert box.turno["avisos"] == []
    assert "## Esperan la etiqueta de aprobación\n- #5" in box.estado_md
    assert verdict(box, 5)[1]["codigo"] == "etiqueta"


def test_ca1_a_stale_label_with_the_label_check_red_still_waits_for_a_new_label(
    box: Box,
) -> None:
    box.gh.add(
        5,
        files=SENSITIVE_FILES,
        labels=("visto-bueno",),
        committed_at="2026-11-25T12:00:00Z",
        gate="fail",
    )
    code, data = verdict(box, 5)
    assert code == 3  # CA5: la etiqueta anterior al último commit no vale
    assert data["codigo"] == "etiqueta"
    assert "anterior al último cambio" in str(data["motivo"])


def test_ca2_the_label_appears_and_the_check_turns_green_then_it_merges_without_a_new_order(
    box: Box,
) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, files=SENSITIVE_FILES, gate="fail")
    box.order(1, "APROBAR #5")
    assert box.run("fusionar", "#5")[0] == 3
    box.run("estado", "--vigilar", "5:etiqueta")
    box.run("responder", "O-0001", stdin="Espera la etiqueta.")
    assert step(box)["accion"] == "esperar"
    # La etiqueta llega, pero el portero aún corre: aprobada, espera las comprobaciones.
    box.gh.add(5, files=SENSITIVE_FILES, labels=("visto-bueno",), gate="pending")
    assert step(box)["accion"] == "esperar"
    assert box.run("fusionar", "#5")[0] == 4
    # Pasa a verde: se fusiona sola.
    box.gh.add(5, files=SENSITIVE_FILES, labels=("visto-bueno",), gate="ok")
    assert step(box) == {**step(box), "accion": "fusionar", "pr": 5}
    assert box.run("fusionar", "#5")[0] == 0
    assert box.gh.merged == [(5, "sha5")]


def test_ca2_waiting_wakes_up_when_the_label_check_turns_green(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, files=SENSITIVE_FILES, labels=("visto-bueno",), gate="pending")
    box.order(1, "APROBAR #5")
    box.run("responder", "O-0001", stdin="x")
    box.run("estado", "--vigilar", "5:etiqueta")
    assert box.run("fusionar", "#5")[0] == 4
    box.on_tick[1] = lambda: box.gh.add(5, files=SENSITIVE_FILES, labels=("visto-bueno",))
    code, out, _ = box.run("esperar", "--intervalo", "15", "--max-segundos", "600")
    assert code == fabrica.WAKE_PR
    assert "#5" in out


@pytest.mark.parametrize(
    "gate_at", ["2026-11-25T10:30:00Z", None], ids=["ejecucion-anterior", "sin-hora"]
)
def test_a_label_put_while_the_old_red_run_is_still_listed_is_approved_and_waiting(
    box: Box, gate_at: str | None
) -> None:
    box.gh.add(5, files=SENSITIVE_FILES, labels=("visto-bueno",), gate="fail", gate_at=gate_at)
    code, data = verdict(box, 5)
    assert code == 4
    assert data["codigo"] == "pendiente"
    assert "etq" in str(data["motivo"])


def test_ca3_another_required_check_in_red_is_still_a_failure_on_a_sensitive_pr(box: Box) -> None:
    box.gh.add(5, files=SENSITIVE_FILES, checks=("fail",), gate="fail")
    code, data = verdict(box, 5)
    assert code == 1
    assert data["codigo"] == "rojo"
    assert "c0" in str(data["motivo"])
    assert "etq" not in str(data["motivo"])


def test_ca3_another_check_in_red_is_a_failure_even_with_the_label_and_a_green_label_check(
    box: Box,
) -> None:
    box.gh.add(5, files=SENSITIVE_FILES, labels=("visto-bueno",), checks=("fail",))
    assert verdict(box, 5)[0] == 1


def test_ca3_a_pending_or_skipped_other_check_comes_before_the_label_wait(box: Box) -> None:
    box.gh.add(5, files=SENSITIVE_FILES, checks=("pending",), gate="fail")
    assert code_of(box) == "pendiente"
    box.gh.add(5, files=SENSITIVE_FILES, checks=("skipped",), gate="fail")
    assert code_of(box) == "rojo"


def test_ca3_the_label_check_in_red_on_a_pr_that_is_not_sensitive_is_a_failure(box: Box) -> None:
    box.gh.add(5, gate="fail")
    code, data = verdict(box, 5)
    assert code == 1
    assert data["codigo"] == "rojo"
    assert "etq" in str(data["motivo"])


def test_the_label_check_skipped_is_not_tolerated_even_without_the_label(box: Box) -> None:
    box.gh.add(5, files=SENSITIVE_FILES, gate="skipped")
    assert code_of(box) == "rojo"


def test_the_label_check_missing_is_pending_not_waiting_for_the_label(box: Box) -> None:
    box.gh.add(5, files=SENSITIVE_FILES, gate=None)
    assert code_of(box) == "pendiente"


def test_a_sensitive_pr_never_merges_without_a_fresh_label_whatever_the_label_check_says(
    box: Box,
) -> None:
    for gate in ("ok", "pending", "fail"):
        box.gh.add(5, files=SENSITIVE_FILES, gate=gate)
        assert code_of(box) == "etiqueta", gate
        box.gh.add(5, files=SENSITIVE_FILES, labels=("visto-bueno",), gate=gate)
        pr = box.gh.prs[5]
        box.gh.prs[5] = fabrica_replace(pr, label_events=())
        assert code_of(box) == "etiqueta", gate


def test_ca4_the_label_is_there_and_the_check_ended_red_after_it_so_it_does_not_merge(
    box: Box,
) -> None:
    box.run("estado", "--abrir")
    box.gh.add(
        5,
        files=SENSITIVE_FILES,
        labels=("visto-bueno",),
        gate="fail",
        gate_at="2026-11-25T11:05:00Z",
    )
    approve(box, 5)
    box.run("estado", "--vigilar", "5:aprobada")
    code, _, err = box.run("fusionar", "#5")
    assert code == 1
    assert box.gh.merged == []
    assert "etq" in err
    assert box.turno["vigiladas"] == []
    assert any("etq" in a and "#5" in a for a in box.turno["avisos"])  # type: ignore[attr-defined]
    assert "## Avisos" in box.estado_md
    assert verdict(box, 5)[1]["codigo"] == "etiqueta-roja"


def test_ca4_a_red_that_ended_at_the_same_second_as_the_label_is_not_proof_of_a_new_run(
    box: Box,
) -> None:
    box.gh.add(5, files=SENSITIVE_FILES, labels=("visto-bueno",), gate="fail", gate_at=LABELED)
    assert code_of(box) == "pendiente"


def test_the_old_red_run_listed_next_to_a_new_green_one_does_not_block(box: Box) -> None:
    box.gh.add(5, files=SENSITIVE_FILES, labels=("visto-bueno",), gate="ok")
    pr = box.gh.prs[5]
    old_red = fabrica.CheckState("etq", "fail", "2026-11-25T10:30:00Z")
    box.gh.prs[5] = fabrica_replace(pr, checks=(*pr.checks, old_red))  # type: ignore[attr-defined]
    assert verdict(box, 5)[0] == 0


def test_a_red_run_after_the_label_wins_over_a_green_one(box: Box) -> None:
    box.gh.add(5, files=SENSITIVE_FILES, labels=("visto-bueno",), gate="ok")
    pr = box.gh.prs[5]
    red = fabrica.CheckState("etq", "fail", "2026-11-25T12:30:00Z")
    box.gh.prs[5] = fabrica_replace(pr, checks=(*pr.checks, red))  # type: ignore[attr-defined]
    assert code_of(box) == "etiqueta-roja"


def test_ca4_a_watched_pr_whose_label_check_ends_red_after_the_label_is_noted_at_the_next_step(
    box: Box,
) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, files=SENSITIVE_FILES, gate="fail")
    box.order(1, "APROBAR #5")
    assert box.run("fusionar", "#5")[0] == 3
    box.run("estado", "--vigilar", "5:etiqueta")
    box.run("responder", "O-0001", stdin="Espera la etiqueta.")
    box.gh.add(
        5,
        files=SENSITIVE_FILES,
        labels=("visto-bueno",),
        gate="fail",
        gate_at="2026-11-25T11:05:00Z",
    )
    assert step(box)["accion"] == "esperar"
    assert box.turno["vigiladas"] == []
    assert any("etq" in a and "#5" in a for a in box.turno["avisos"])  # type: ignore[attr-defined]
    assert "## Avisos" in box.estado_md
    assert box.gh.merged == []


def with_gate_runs(box: Box, *runs: tuple[str, str | None]) -> None:
    """PR sensible con la etiqueta a las 11:00 y el check de etiqueta con estas ejecuciones."""
    box.gh.add(5, files=SENSITIVE_FILES, labels=("visto-bueno",), gate=None)
    pr = box.gh.prs[5]
    checks = (*pr.checks, *(fabrica.CheckState("etq", st, at) for st, at in runs))  # type: ignore[attr-defined]
    box.gh.prs[5] = fabrica_replace(pr, checks=checks)


@pytest.mark.parametrize(
    "runs",
    [
        (("fail", "2026-11-25T10:30:00Z"), ("ok", "2026-11-25T09:00:00Z")),
        (("fail", "2026-11-25T10:30:00Z"), ("ok", "2026-11-25T10:59:59Z")),
        (("fail", None), ("ok", None)),
        (("ok", None),),
        (("ok", "2026-11-25T09:00:00Z"),),
        (("ok", LABELED),),
        (("fail", None), ("ok", "2026-11-25T12:00:00Z")),
    ],
)
def test_an_ok_that_is_not_provably_after_the_label_is_not_enough(
    box: Box, runs: tuple[tuple[str, str | None], ...]
) -> None:
    with_gate_runs(box, *runs)
    code, data = verdict(box, 5)
    assert code == 4
    assert data["codigo"] == "pendiente"


def test_an_ok_after_the_label_is_enough_and_a_later_ok_beats_an_earlier_red(box: Box) -> None:
    with_gate_runs(box, ("ok", "2026-11-25T11:00:01Z"))
    assert verdict(box, 5)[0] == 0
    with_gate_runs(box, ("fail", "2026-11-25T11:05:00Z"), ("ok", "2026-11-25T11:10:00Z"))
    assert verdict(box, 5)[0] == 0
    with_gate_runs(box, ("ok", "2026-11-25T11:05:00Z"), ("fail", "2026-11-25T11:10:00Z"))
    assert code_of(box) == "etiqueta-roja"


def test_a_cancelled_label_check_is_never_a_failure_nor_a_pass(box: Box) -> None:
    with_gate_runs(box, ("cancelled", "2026-11-25T11:05:00Z"))
    assert code_of(box) == "pendiente"
    with_gate_runs(box, ("cancelled", "2026-11-25T11:05:00Z"), ("ok", "2026-11-25T11:06:00Z"))
    assert verdict(box, 5)[0] == 0
    with_gate_runs(box, ("cancelled", "2026-11-25T11:05:00Z"), ("ok", "2026-11-25T10:00:00Z"))
    assert code_of(box) == "pendiente"


def test_a_cancelled_other_check_is_still_a_failure(box: Box) -> None:
    box.gh.add(5, checks=("cancelled",))
    assert code_of(box) == "rojo"


def test_gh_cancelled_conclusion_is_its_own_status() -> None:
    view = {
        **VIEW,
        "statusCheckRollup": [
            {
                "__typename": "CheckRun",
                "name": "x",
                "status": "COMPLETED",
                "conclusion": "CANCELLED",
            }
        ],
    }
    pr = fabrica.parse_pr(7, json.dumps(view), '{"filename":"a.py"}\n{"filename":"b.py"}\n')
    assert [c.status for c in pr.checks] == ["cancelled"]


def test_a_label_in_the_same_second_as_the_last_commit_does_not_count(box: Box) -> None:
    box.gh.add(
        5,
        files=SENSITIVE_FILES,
        labels=("visto-bueno",),
        committed_at="2026-11-25T11:00:00Z",
        labeled_at="2026-11-25T11:00:00Z",
    )
    assert code_of(box) == "etiqueta"


def test_a_pending_run_next_to_a_real_red_is_pending(box: Box) -> None:
    with_gate_runs(box, ("fail", "2026-11-25T11:30:00Z"), ("pending", None))
    assert code_of(box) == "pendiente"


def test_an_old_red_next_to_a_real_red_with_nothing_alive_is_a_failure(box: Box) -> None:
    with_gate_runs(box, ("fail", "2026-11-25T10:30:00Z"), ("fail", "2026-11-25T11:30:00Z"))
    assert code_of(box) == "etiqueta-roja"


def test_a_watched_pr_with_another_reason_is_not_dropped_by_the_label_failure_note(
    box: Box,
) -> None:
    box.run("estado", "--abrir")
    box.gh.add(
        5,
        files=SENSITIVE_FILES,
        labels=("visto-bueno",),
        gate="fail",
        gate_at="2026-11-25T11:30:00Z",
    )
    box.run("estado", "--vigilar", "5:revision")
    step(box)
    assert [w["motivo"] for w in box.turno["vigiladas"]] == ["revision"]  # type: ignore[attr-defined]
    assert box.turno["avisos"] == []


def test_waiting_wakes_up_when_an_old_red_becomes_a_new_red(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(
        5,
        files=SENSITIVE_FILES,
        labels=("visto-bueno",),
        gate="fail",
        gate_at="2026-11-25T10:30:00Z",
    )
    box.order(1, "APROBAR #5")
    box.run("responder", "O-0001", stdin="x")
    box.run("estado", "--vigilar", "5:aprobada")
    box.on_tick[1] = lambda: box.gh.add(
        5,
        files=SENSITIVE_FILES,
        labels=("visto-bueno",),
        gate="fail",
        gate_at="2026-11-25T11:30:00Z",
    )
    code, out, _ = box.run("esperar", "--intervalo", "15", "--max-segundos", "600")
    assert code == fabrica.WAKE_PR
    assert "#5" in out


# --- turno-sin-tope: sin tope de entregas, sin cierre por falta de órdenes, beta al día ----------


def _limits(box: Box, *, deliveries: int, idle: int) -> None:
    write_config(
        box.root,
        VALID_TOML.replace("entregas_por_turno = 2", f"entregas_por_turno = {deliveries}").replace(
            "minutos_sin_ordenes = 1", f"minutos_sin_ordenes = {idle}"
        ),
    )


def test_ca1_zero_deliveries_per_turn_is_valid_and_means_no_cap(tmp_path: Path) -> None:
    text = VALID_TOML.replace("entregas_por_turno = 2", "entregas_por_turno = 0")
    assert fabrica.load_config(write_config(tmp_path, text)).entregas_por_turno == 0


def test_ca2_zero_idle_minutes_is_valid_and_means_no_limit(tmp_path: Path) -> None:
    text = VALID_TOML.replace("minutos_sin_ordenes = 1", "minutos_sin_ordenes = 0")
    assert fabrica.load_config(write_config(tmp_path, text)).minutos_sin_ordenes == 0


def test_ca1_without_a_cap_many_deliveries_never_close_the_turn_or_block_siguiente(
    box: Box,
) -> None:
    _limits(box, deliveries=0, idle=1)
    box.run("estado", "--abrir")
    for number in range(1, 9):
        box.run("estado", "--entrega", f"e{number}", "--pr", str(number), "--pantallas", "no")
    assert step(box)["accion"] == "esperar"
    assert box.turno["abierto"] is True
    box.order(1, "SIGUIENTE otro")
    data = step(box)
    assert data["bloqueada"] is None
    assert (data["entregas"], data["tope_entregas"]) == (8, 0)
    assert box.turno["abierto"] is True


def test_ca1_the_state_still_counts_deliveries_without_a_cap(box: Box) -> None:
    _limits(box, deliveries=0, idle=1)
    box.run("estado", "--abrir")
    box.run("estado", "--entrega", "uno", "--pr", "3", "--pantallas", "no")
    box.run("estado", "--entrega", "dos", "--pr", "4", "--pantallas", "no")
    assert "Entregas del turno: 2 (sin tope)." in box.estado_md


def test_ca1_with_a_cap_the_old_behaviour_stays(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("estado", "--entrega", "uno", "--pr", "3", "--pantallas", "no")
    box.run("estado", "--entrega", "dos", "--pr", "4", "--pantallas", "no")
    assert step(box)["accion"] == "nada"
    assert "Entregas del turno: 2 de 2." in box.estado_md


def test_ca2_with_no_idle_limit_an_empty_mailbox_never_closes_the_turn(box: Box) -> None:
    _limits(box, deliveries=0, idle=0)
    box.run("estado", "--abrir")
    three_days = 3 * 24 * 3600
    box.on_tick[three_days // 900] = lambda: box.order(1, "TAREA")
    code, out = wait(box, "--intervalo", "900")
    assert code == fabrica.WAKE_ORDER
    assert sum(box.sleeps) >= three_days
    assert box.turno["abierto"] is True
    assert "cierro" not in out


def test_ca2_with_no_idle_limit_a_pr_change_still_wakes_the_wait(box: Box) -> None:
    _limits(box, deliveries=0, idle=0)
    box.run("estado", "--abrir")
    box.gh.add(5)
    box.run("estado", "--vigilar", "5:revision")
    box.on_tick[50] = lambda: box.gh.add(5, head="otro-sha")
    code, out = wait(box, "--intervalo", "900")
    assert code == fabrica.WAKE_PR
    assert "#5" in out
    assert box.turno["abierto"] is True


def test_ca2_with_no_idle_limit_the_absolute_ceiling_still_closes_when_a_pr_waits(
    box: Box,
) -> None:
    _limits(box, deliveries=0, idle=0)
    box.run("estado", "--abrir")
    _approve_and_watch(box, 5, "etiqueta", files=("secreto/x.txt",), gate="fail")
    code, out = wait(box, "--intervalo", "900")
    assert code == fabrica.WAKE_TIMEOUT
    assert 1440 * 60 <= sum(box.sleeps) < 1440 * 60 + 900
    assert "#5" in out
    assert box.turno["abierto"] is False


def test_ca2_an_explicit_max_seconds_still_bounds_one_call_without_an_idle_limit(
    box: Box,
) -> None:
    _limits(box, deliveries=0, idle=0)
    box.run("estado", "--abrir")
    code, _ = wait(box, "--intervalo", "15", "--max-segundos", "60")
    assert code == fabrica.WAKE_TIMEOUT




# --- turno-sin-tope: el paso de actualizar tras una fusión ----------------------------------------

UPDATE_TOML = (
    VALID_TOML
    + """
[actualizar]
comando = "bin/subir arriba"
minutos_maximos = 7
lineas_utiles = 'Running upgrade|ha fallado|No se encuentra'
"""
)


class FakeUpdate:
    """Sustituye al comando real: nunca se lanza nada de verdad en los tests."""

    def __init__(self, code: int | None = 0, output: str = "", why: str | None = None) -> None:
        self.code, self.output, self.why = code, output, why
        self.calls: list[tuple[list[str], Path, float]] = []

    def __call__(self, argv: list[str], cwd: Path, timeout: float) -> Any:
        self.calls.append((argv, cwd, timeout))
        return fabrica.UpdateOutcome(self.code, self.output, self.why)


def _update(
    box: Box, fake: FakeUpdate, toml: str = UPDATE_TOML, *argv: str
) -> tuple[int, str, str]:
    write_config(box.root, toml)
    out, err = io.StringIO(), io.StringIO()
    env = fabrica.Env(
        git=box.git,
        github=box.gh,
        cwd=box.root,
        now=lambda: box.now,
        sleep=box.sleep,
        out=out,
        err=err,
        update=fake,
    )
    code = fabrica.main(["actualizar", *argv], env)
    return code, out.getvalue(), err.getvalue()


def test_ca4_the_update_runs_exactly_the_configured_command_in_the_main_folder(box: Box) -> None:
    fake = FakeUpdate(0, "ruido\nINFO Running upgrade rev_a -> rev_b, algo\nmás ruido")
    code, out, _ = _update(box, fake)
    assert code == 0
    assert fake.calls == [(["bin/subir", "arriba"], box.root, 7 * 60.0)]
    assert "al día" in out
    assert "Running upgrade rev_a -> rev_b" in out
    assert "ruido" not in out.replace("Running", "")


def test_ca4_a_successful_update_with_no_useful_line_says_so(box: Box) -> None:
    code, out, _ = _update(box, FakeUpdate(0, "nada que ver\n"))
    assert code == 0
    assert "sin migraciones" in out.lower()


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        (FakeUpdate(1, "docker ha fallado (código 1).\nEl token es abc123"), "ha fallado"),
        (FakeUpdate(1, "No se encuentra docker: mira los pasos"), "No se encuentra"),
        (FakeUpdate(None, "", "no se pudo lanzar el comando"), "no se pudo lanzar"),
        (FakeUpdate(None, "", "pasó el tiempo (7 minutos)"), "pasó el tiempo"),
        (FakeUpdate(3, "silencio"), "código 3"),
    ],
)
def test_ca4_a_failed_update_is_reported_in_plain_words_and_exits_one(
    box: Box, outcome: FakeUpdate, expected: str
) -> None:
    code, out, err = _update(box, outcome)
    assert code == 1
    text = out + err
    assert "NO está al día" in text
    assert "El turno sigue" in text
    assert expected in text


def test_ca4_the_update_never_prints_lines_that_are_not_whitelisted(box: Box) -> None:
    secret = "PANEL_SESSION_SECRET=hunter2 postgresql://u:pw@host/db"
    for outcome in (FakeUpdate(1, secret), FakeUpdate(0, secret)):
        _, out, err = _update(box, outcome)
        assert "hunter2" not in out + err
        assert "pw@host" not in out + err


def test_ca4_a_long_useful_line_is_cut(box: Box) -> None:
    _, out, _ = _update(box, FakeUpdate(0, "Running upgrade " + "x" * 5000))
    assert len(out) < 1000


def test_ca4_without_an_update_section_there_is_nothing_to_do(box: Box) -> None:
    fake = FakeUpdate(0, "")
    code, out, _ = _update(box, fake, VALID_TOML)
    assert code == 0
    assert fake.calls == []
    assert "nada que actualizar" in out.lower()


def test_ca4_the_update_does_not_need_an_open_turn_and_does_not_touch_it(box: Box) -> None:
    box.run("estado", "--abrir")
    before = box.turno
    _update(box, FakeUpdate(1, "docker ha fallado (código 1)."))
    assert box.turno == before


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('comando = "bin/subir arriba"', 'comando = ""'),
        ('comando = "bin/subir arriba"', "comando = 3"),
        ("minutos_maximos = 7", "minutos_maximos = 0"),
        ("minutos_maximos = 7", 'minutos_maximos = "7"'),
        ("lineas_utiles = 'Running upgrade|ha fallado|No se encuentra'", "lineas_utiles = '('"),
    ],
)
def test_ca4_a_bad_update_section_names_the_key(tmp_path: Path, old: str, new: str) -> None:
    assert old in UPDATE_TOML
    path = write_config(tmp_path, UPDATE_TOML.replace(old, new))
    with pytest.raises(fabrica.FabricaError, match=r"comando|minutos_maximos|lineas_utiles"):
        fabrica.load_config(path)


def test_ca4_the_real_runner_never_uses_a_shell_and_has_a_timeout() -> None:
    import ast

    tree = ast.parse(SCRIPT.read_text("utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "run_update":
            calls = [n for n in ast.walk(node) if isinstance(n, ast.Call)]
            popen = next(c for c in calls if getattr(c.func, "attr", "") == "Popen")
            keys = {k.arg: k.value for k in popen.keywords}
            assert getattr(keys["shell"], "value", None) is False
            assert getattr(keys["start_new_session"], "value", None) is True
            assert any(getattr(c.func, "attr", "") == "killpg" for c in calls)
            assert any(
                getattr(c.func, "attr", "") == "communicate"
                and any(k.arg == "timeout" for k in c.keywords)
                for c in calls
            )
            return
    raise AssertionError("falta run_update")


def test_ca4_the_real_runner_merges_stderr_into_the_output(tmp_path: Path) -> None:
    code = "import sys; sys.stderr.write('por stderr\\n'); print('por stdout')"
    outcome = fabrica.run_update([sys.executable, "-c", code], tmp_path, 20.0)
    assert outcome.code == 0
    assert "por stderr" in outcome.output
    assert "por stdout" in outcome.output


def test_ca4_the_real_runner_gives_the_child_no_input(tmp_path: Path) -> None:
    code = "import sys; print(repr(sys.stdin.read()))"
    outcome = fabrica.run_update([sys.executable, "-c", code], tmp_path, 20.0)
    assert (outcome.code, outcome.output.strip()) == (0, "''")


def test_ca4_a_timeout_kills_the_whole_process_group(tmp_path: Path) -> None:
    marker = tmp_path / "nieto.pid"
    child = (
        "import subprocess, sys, time\n"
        f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"open({str(marker)!r}, 'w').write(str(p.pid))\n"
        "time.sleep(60)\n"
    )
    outcome = fabrica.run_update([sys.executable, "-c", child], tmp_path, 1.5)
    assert outcome.code is None
    assert "tiempo" in (outcome.why or "")
    pid = int(marker.read_text("utf-8"))
    import time as _time

    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        _time.sleep(0.1)
    os.kill(pid, 9)
    raise AssertionError("el nieto sigue vivo tras el tiempo límite")


def test_ca4_the_default_timeout_is_twenty_minutes_when_the_key_is_omitted(box: Box) -> None:
    toml = UPDATE_TOML.replace("minutos_maximos = 7\n", "")
    fake = FakeUpdate(0, "")
    _update(box, fake, toml)
    assert fake.calls[0][2] == 1200.0


def test_ca4_at_most_ten_useful_lines_are_shown(box: Box) -> None:
    output = "\n".join(f"Running upgrade r{n} -> r{n + 1}" for n in range(50))
    _, out, _ = _update(box, FakeUpdate(0, output))
    assert out.count("Running upgrade") == 10


def test_ca8_each_key_says_what_zero_means(tmp_path: Path) -> None:
    for old, new, phrase in (
        ("entregas_por_turno = 2", "entregas_por_turno = -1", "0 = sin tope"),
        ("minutos_sin_ordenes = 1", "minutos_sin_ordenes = -1", "0 = sin límite"),
    ):
        path = write_config(tmp_path, VALID_TOML.replace(old, new))
        with pytest.raises(fabrica.FabricaError, match=phrase):
            fabrica.load_config(path)


def test_ca4_the_real_runner_reports_a_missing_program_and_a_timeout(tmp_path: Path) -> None:
    missing = fabrica.run_update(["no-existe-nunca-xyz"], tmp_path, 5.0)
    assert missing.code is None
    assert missing.why
    slow = fabrica.run_update([sys.executable, "-c", "import time; time.sleep(5)"], tmp_path, 0.2)
    assert slow.code is None
    assert "tiempo" in (slow.why or "")
    ok = fabrica.run_update([sys.executable, "-c", "print('hola')"], tmp_path, 20.0)
    assert (ok.code, ok.output.strip()) == (0, "hola")






def test_ca5_the_command_runs_the_update_after_an_approval_and_drops_the_cap() -> None:
    text = COMMAND.read_text("utf-8")
    assert "fabrica actualizar" in text
    assert "no para el turno" in text.lower()
    assert "`nada`: el turno está cerrado" in text
    assert "tope de entregas" not in text.lower()
    assert "`actualizar`: 0" in text




# --- turno-sin-tope: la actualización no corre si la fusión toca lo que se ejecuta en la máquina --

GUARDED_TOML = UPDATE_TOML.replace(
    "lineas_utiles =",
    'rutas_que_paran = ["01-TOOLS/beta/", "docker-compose", "Dockerfile", "pyproject.toml", '
    '"uv.lock"]\nlineas_utiles =',
)


@pytest.mark.parametrize(
    "path",
    [
        "01-TOOLS/beta/beta.py",
        "01-TOOLS/beta/docker-compose.yml",
        "docker-compose.yml",
        "docker-compose.override.yaml",
        "panel/docker-compose.yml",
        "Dockerfile",
        "Dockerfile.panel",
        "panel/Dockerfile",
        "pyproject.toml",
        "uv.lock",
        "./PyProject.toml",
        "01-TOOLS/Beta/x.sh",
    ],
)
def test_ca9_a_merge_touching_a_stop_path_does_not_run_the_update(box: Box, path: str) -> None:
    box.gh.add(7, files=("README.md", path), state="MERGED")
    fake = FakeUpdate(0, "")
    code, out, err = _update(box, fake, GUARDED_TOML, "--pr", "7")
    assert code == 1
    assert fake.calls == []
    text = out + err
    assert "No actualizo" in text
    assert "se ejecutan" in text
    assert "Ejecútalo tú: bin/subir arriba" in text
    assert "El turno sigue" in text


def test_ca9_a_renamed_file_from_a_stop_path_also_stops_it(box: Box) -> None:
    box.gh.add(7, files=("README.md",), renamed_from="01-TOOLS/beta/beta.py", state="MERGED")
    fake = FakeUpdate(0, "")
    code, _, _ = _update(box, fake, GUARDED_TOML, "--pr", "7")
    assert (code, fake.calls) == (1, [])


@pytest.mark.parametrize(
    "path",
    [
        "migrations/versions/rev_0028.py",
        "panel/web/app.py",
        "metrics/a1.py",
        "docs/notas-dockerfile.md",
    ],
)
def test_ca9_a_merge_touching_only_other_paths_runs_the_update(box: Box, path: str) -> None:
    box.gh.add(7, files=("README.md", path), state="MERGED")
    fake = FakeUpdate(0, "Running upgrade a -> b")
    code, out, _ = _update(box, fake, GUARDED_TOML, "--pr", "7")
    assert code == 0
    assert len(fake.calls) == 1
    assert "Running upgrade a -> b" in out


def test_ca9_an_unreadable_file_list_fails_closed(box: Box) -> None:
    fake = FakeUpdate(0, "")
    code, out, err = _update(box, fake, GUARDED_TOML, "--pr", "99")  # GitHub no la conoce
    assert (code, fake.calls) == (1, [])
    assert "No actualizo" in out + err


def test_ca9_an_incomplete_file_list_fails_closed(box: Box) -> None:
    box.gh.add(7, files=("README.md",), expected=3, state="MERGED")
    fake = FakeUpdate(0, "")
    code, _, _ = _update(box, fake, GUARDED_TOML, "--pr", "7")
    assert (code, fake.calls) == (1, [])


def test_ca9_with_stop_paths_configured_a_missing_pr_number_fails_closed(box: Box) -> None:
    fake = FakeUpdate(0, "")
    code, _, _ = _update(box, fake, GUARDED_TOML)
    assert (code, fake.calls) == (1, [])


def test_ca9_without_stop_paths_the_pr_is_not_needed(box: Box) -> None:
    fake = FakeUpdate(0, "")
    code, _, _ = _update(box, fake)
    assert (code, len(fake.calls)) == (0, 1)


def test_ca9_a_bad_stop_path_list_names_the_key(tmp_path: Path) -> None:
    bad = UPDATE_TOML.replace("lineas_utiles =", "rutas_que_paran = 3\nlineas_utiles =")
    with pytest.raises(fabrica.FabricaError, match="rutas_que_paran"):
        fabrica.load_config(write_config(tmp_path, bad))


