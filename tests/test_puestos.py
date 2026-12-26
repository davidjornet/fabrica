"""Varios programadores a la vez: puestos, reservas, zonas, entrada de una en una y al día."""

import io
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_fabrica import VALID_TOML, Box, approve, fabrica, git, step, wait, write_config  # noqa: E402

ZONES = VALID_TOML + '\n[zonas]\nbase-de-datos = ["migraciones/"]\n'


@pytest.fixture
def box(tmp_path: Path) -> Box:
    box = Box(tmp_path)
    write_config(box.root, ZONES)
    git(box.root, "init", "-q", "-b", "main")
    return box


def order_for(box: Box, post: str, number: int, text: str) -> None:
    folder = box.root / ".fabrica/puestos" / post / "buzon"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"O-{number:04d}.md").write_text(text, "utf-8")


# --- puestos ---------------------------------------------------------------------------------------


def test_each_post_has_its_own_mailbox_state_and_answers(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("--puesto", "2", "estado", "--abrir")
    box.order(1, "SIGUIENTE uno")
    order_for(box, "2", 1, "SIGUIENTE dos")
    assert step(box)["orden"]["slug"] == "uno"
    second = json.loads(box.run("--puesto", "2", "siguiente-paso")[1])
    assert second["orden"]["slug"] == "dos"
    box.run("--puesto", "2", "responder", "O-0001", stdin="hecho")
    assert step(box)["accion"] == "atender"  # la respuesta del 2 no contesta la del 1
    assert "puesto 2" in (box.root / ".fabrica/puestos/2/estado.md").read_text("utf-8")
    box.run("--puesto", "2", "estado", "--cerrar", "Orden PARAR")
    assert box.turno["abierto"] is True


@pytest.mark.parametrize("bad", ["../x", "", "Dos", "a/b", "-x", "."])
def test_a_post_name_can_never_leave_its_folder(box: Box, bad: str) -> None:
    assert box.run(f"--puesto={bad}", "pendientes")[0] == 2


def test_a_symlinked_post_is_refused(box: Box, tmp_path: Path) -> None:
    (box.root / ".fabrica/puestos").mkdir(parents=True)
    (box.root / ".fabrica/puestos/2").symlink_to(tmp_path)
    assert box.run("--puesto", "2", "pendientes")[0] == 2


def test_orders_of_another_post_tracked_by_git_are_not_orders(box: Box) -> None:
    order_for(box, "2", 1, "PARAR")
    box.git.tracked = frozenset({".fabrica/puestos/2/buzon/O-0001.md"})
    assert json.loads(box.run("--puesto", "2", "pendientes")[1])[0]["valida"] is False


def test_two_windows_cannot_share_a_post_but_a_dead_one_leaves_it_free(box: Box) -> None:
    box.session, box.alive = "10 lunes", {"10 lunes", "20 lunes"}
    assert box.run("estado", "--abrir")[0] == 0
    assert box.run("estado", "--abrir")[0] == 0  # la misma ventana puede repetirlo
    box.session = "20 lunes"
    for extra in ((), ("--nuevo",)):
        code, _, err = box.run("estado", "--abrir", *extra)
        assert code == fabrica.EXIT_BUSY
        assert "otra ventana" in err
    assert box.run("--puesto", "2", "estado", "--abrir")[0] == 0
    box.alive.remove("10 lunes")
    code, out, _ = box.run("estado", "--abrir")
    assert code == 0
    assert "ya estaba abierto" in out
    assert box.turno["sesion"] == "20 lunes"


def test_a_process_mark_is_alive_only_while_it_is_the_same_process() -> None:
    child = subprocess.Popen(["sleep", "30"])  # noqa: S603, S607
    mark = fabrica.process_mark(child.pid)
    assert mark
    assert fabrica.mark_is_alive(mark)
    assert not fabrica.mark_is_alive(f"{child.pid} otra fecha")
    child.kill()
    child.wait()
    assert not fabrica.mark_is_alive(mark)


# --- reservas --------------------------------------------------------------------------------------


def test_only_one_post_gets_a_brief(box: Box) -> None:
    assert box.run("reservar", "panel")[0] == 0
    assert box.run("reservar", "panel")[0] == 0  # repetirlo no molesta
    code, out, _ = box.run("--puesto", "2", "reservar", "panel")
    assert code == fabrica.EXIT_BUSY
    assert "puesto 1" in out
    assert box.run("--puesto", "2", "soltar", "panel")[0] == fabrica.EXIT_BUSY
    assert box.run("soltar", "panel")[0] == 0
    assert box.run("--puesto", "2", "reservar", "panel")[0] == 0


def test_a_zone_is_taken_whole_or_not_at_all(box: Box) -> None:
    assert box.run("reservar", "uno", "--zona", "base-de-datos")[0] == 0
    code, out, _ = box.run("--puesto", "2", "reservar", "dos", "--zona", "base-de-datos")
    assert code == fabrica.EXIT_BUSY
    assert "base-de-datos" in out
    rows = json.loads(box.run("reservas")[1])
    assert [(r["tipo"], r["nombre"], r["mia"]) for r in rows] == [
        ("encargo", "uno", True),
        ("zona", "base-de-datos", True),
    ]
    box.run("soltar", "uno")
    assert json.loads(box.run("reservas")[1]) == []


def test_a_zone_can_be_added_halfway(box: Box) -> None:
    box.run("reservar", "uno")
    assert box.run("reservar", "uno", "--zona", "base-de-datos")[0] == 0
    assert len(json.loads(box.run("reservas")[1])) == 2


def test_failing_to_add_a_zone_keeps_the_brief_already_held(box: Box) -> None:
    box.run("--puesto", "2", "reservar", "dos", "--zona", "base-de-datos")
    box.run("reservar", "uno")
    assert box.run("reservar", "uno", "--zona", "base-de-datos")[0] == fabrica.EXIT_BUSY
    assert any(r["nombre"] == "uno" and r["mia"] for r in json.loads(box.run("reservas")[1]))


def test_an_unknown_zone_or_no_connection_is_told_apart(box: Box) -> None:
    assert box.run("reservar", "uno", "--zona", "nada")[0] == 2
    box.reservas.broken = True
    assert box.run("reservar", "uno")[0] == 1


def test_an_abandoned_reservation_can_be_forced_free(box: Box) -> None:
    box.run("--puesto", "2", "reservar", "x")
    assert box.run("soltar", "x", "--forzar")[0] == 0
    assert box.run("reservar", "x")[0] == 0


def test_bad_zones_in_the_config_are_a_plain_error(tmp_path: Path) -> None:
    for bad in ("[zonas]\nx = []", "[zonas]\nx = 3", '[zonas]\n"X Y" = ["a/"]', "zonas = 1"):
        text = bad + "\n" + VALID_TOML if bad.startswith("zonas") else VALID_TOML + "\n" + bad
        with pytest.raises(fabrica.FabricaError, match="zonas"):
            fabrica.load_config(write_config(tmp_path, text))
    assert fabrica.load_config(write_config(tmp_path)).zonas == ()


# --- entrada en main -------------------------------------------------------------------------------


def test_merging_frees_the_brief_and_its_zone(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("reservar", "uno", "--zona", "base-de-datos")
    box.gh.add(5, files=("migraciones/70.py",), branch="feat/uno")
    approve(box, 5)
    code, _, err = box.run("fusionar", "5")
    assert code == 0, err
    assert box.gh.merged == [(5, "sha5")]
    assert box.reservas.refs == {}


def test_a_pr_closed_outside_also_frees_its_brief(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("reservar", "uno")
    box.gh.add(5, branch="feat/uno", state="CLOSED")
    box.run("estado", "--vigilar", "5:revision")
    step(box)
    assert box.reservas.refs == {}


def test_a_pr_that_touches_a_zone_held_by_another_does_not_enter(box: Box) -> None:
    box.run("estado", "--abrir")
    box.run("--puesto", "2", "reservar", "dos", "--zona", "base-de-datos")
    box.gh.add(5, files=("migraciones/70.py",), branch="feat/uno")
    approve(box, 5)
    code, _, err = box.run("fusionar", "5")
    assert code == 1
    assert "base-de-datos" in err
    assert box.gh.merged == []
    assert "base-de-datos" in box.estado_md  # el director se entera
    assert fabrica.REF_ENTRADA not in box.reservas.refs


def test_a_pr_behind_main_is_updated_checked_again_and_then_enters(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5)
    approve(box, 5)
    box.gh.main_moves = 1
    code, _, err = box.run("fusionar", "5")
    assert code == 4
    assert "al día" in err
    assert (box.gh.updates, box.gh.merged) == ([5], [])
    box.run("responder", "O-0001", stdin="x")
    box.run("estado", "--vigilar", "5:aprobada")
    assert step(box) | {"accion": "fusionar", "pr": 5} == step(box)
    assert box.run("fusionar", "5")[0] == 0
    assert box.gh.merged == [(5, "sha5+main")]


def test_updating_a_sensitive_pr_does_not_ask_for_the_signature_again(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, files=("caja/x.py",), labels=("visto-bueno",), gate_at="2026-11-25T14:00:00Z")
    approve(box, 5)
    box.gh.main_moves = 2
    assert box.run("fusionar", "5")[0] == 4
    assert box.gh.prs[5].committed_at > "2026-11-25T11:00:00Z"  # type: ignore[attr-defined]
    assert box.run("fusionar", "5")[0] == 0


def test_a_real_change_after_the_update_still_voids_the_approval(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5)
    approve(box, 5)
    box.gh.main_moves = 1
    box.run("fusionar", "5")
    box.gh.add(5, head="cambio-a-escondidas")
    assert box.run("fusionar", "5")[0] == 1
    assert box.gh.merged == []


def test_when_it_cannot_be_updated_the_director_is_told(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5)
    approve(box, 5)
    box.gh.main_moves, box.gh.update_error = 1, "merge conflict between base and head"
    assert box.run("fusionar", "5")[0] == 1
    assert "conflict" in box.estado_md


def test_prs_enter_one_at_a_time_and_a_stuck_entry_expires(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5)
    approve(box, 5)
    box.reservas.poner(
        fabrica.REF_ENTRADA, {"desde": fabrica.stamp(box.now), "encargo": "otro", "vez": "z"}
    )
    assert box.run("fusionar", "5")[0] == 4
    assert box.gh.merged == []
    box.advance(minutes=11)
    assert box.run("fusionar", "5")[0] == 0


def test_the_update_through_gh_accepts_only_a_clean_mix_with_main() -> None:
    def gh(parents: str, ahead: str = "0") -> Any:
        heads = iter(["viejo", "viejo", "nuevo"])

        def runner(args: list[str]) -> str:
            path = args[1] if args[1] != "-X" else args[3]
            if "update-branch" in path:
                assert "expected_head_sha=viejo" in args
                return "{}"
            if "/compare/" in path:
                return ahead
            return parents if "/commits/" in path else next(heads)

        return fabrica.GhCli(runner, sleep=lambda _: None)

    assert gh("viejo principal").update_branch(5, "viejo") == "nuevo"
    for parents, ahead in (("viejo", "0"), ("otro principal", "0"), ("viejo ajeno", "3")):
        with pytest.raises(fabrica.FabricaError, match="ha cambiado"):
            gh(parents, ahead).update_branch(5, "viejo")


# --- las reservas, con git de verdad ---------------------------------------------------------------


def clones(tmp_path: Path, count: int) -> list[Path]:
    origin = tmp_path / "origen.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    found = []
    for index in range(count):
        path = tmp_path / f"persona{index}"
        git(tmp_path, "clone", "-q", str(origin), str(path))
        found.append(path)
    git(found[0], "commit", "-q", "--allow-empty", "-m", "uno")
    git(found[0], "push", "-q", "origin", "main")
    return found


def test_two_computers_racing_for_the_same_brief_only_one_wins(tmp_path: Path) -> None:
    books = [fabrica.GitReservas(path) for path in clones(tmp_path, 5)]
    ref = fabrica.REF_ENTREGA + "panel"
    won: list[bool] = []
    gate = threading.Barrier(len(books))

    def go(index: int) -> None:
        gate.wait()
        won.append(books[index].poner(ref, {"quien": f"persona {index}"}))

    threads = [threading.Thread(target=go, args=(i,)) for i in range(len(books))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(won) == [False] * 4 + [True]
    (seen,) = books[0].lista()
    assert seen.datos["quien"].startswith("persona")
    assert books[3].quitar(seen)
    assert not books[2].quitar(seen)
    assert books[1].lista() == []


def test_an_old_reservation_cannot_remove_a_new_one(tmp_path: Path) -> None:
    one, two = (fabrica.GitReservas(path) for path in clones(tmp_path, 2))
    ref = fabrica.REF_ZONA + "bd"
    one.poner(ref, {"quien": "a"})
    (old,) = one.lista()
    one.quitar(old)
    two.poner(ref, {"quien": "b"})
    assert not one.quitar(old)
    assert one.lista()[0].datos == {"quien": "b"}


def test_reservations_are_not_branches_and_a_plain_clone_does_not_bring_them(tmp_path: Path) -> None:
    one, two = clones(tmp_path, 2)
    fabrica.GitReservas(one).poner(fabrica.REF_ENTREGA + "x", {"quien": "a"})
    git(two, "fetch", "-q")
    refs = subprocess.run(["git", "for-each-ref"], cwd=two, capture_output=True, text=True)  # noqa: S603, S607
    assert "fabrica" not in refs.stdout


def test_no_connection_is_an_error_not_a_free_brief(tmp_path: Path) -> None:
    (one,) = clones(tmp_path, 1)
    (tmp_path / "origen.git").rename(tmp_path / "desconectado")
    with pytest.raises(fabrica.FabricaError):
        fabrica.GitReservas(one).poner(fabrica.REF_ENTREGA + "x", {})


# --- pruebas por turnos y carpeta principal ----------------------------------------------------------


def test_the_check_runs_the_configured_command_where_you_are(box: Box) -> None:
    assert box.run("comprobar", "rapidos")[0] == 0
    assert box.checks_run == [("test --fast", box.root)]
    box.check_code = 7
    assert box.run("comprobar", "bateria")[0] == 1


def test_two_full_batteries_never_run_at_once(box: Box) -> None:
    running, most = 0, 0
    guard = threading.Lock()

    def slow(command: str, cwd: Path) -> int:
        nonlocal running, most
        with guard:
            running += 1
            most = max(most, running)
        time.sleep(0.1)
        with guard:
            running -= 1
        return 0

    outs = [io.StringIO() for _ in range(3)]

    def go(out: io.StringIO, post: str) -> None:
        env = fabrica.Env(git=box.git, github=box.gh, cwd=box.root, out=out, run_check=slow,
                          machine_dir=box.root / "ordenador")
        assert fabrica.main(["--puesto", post, "comprobar", "bateria"], env) == 0

    threads = [threading.Thread(target=go, args=(o, str(i + 1))) for i, o in enumerate(outs)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most == 1
    assert any("Otro puesto" in out.getvalue() for out in outs)


def test_syncing_keeps_unsaved_work_in_the_main_folder(tmp_path: Path) -> None:
    one, two = clones(tmp_path, 2)
    git(two, "pull", "-q", "origin", "main")
    (two / "nota.md").write_text("a", "utf-8")
    git(two, "add", "nota.md")
    git(one, "commit", "-q", "--allow-empty", "-m", "dos")
    git(one, "push", "-q", "origin", "main")
    assert "sin guardar" in fabrica.GitCli().update_main(two)
    assert "al día" in fabrica.GitCli().update_main(two, dirty_ok=True)
    assert (two / "nota.md").read_text("utf-8") == "a"


def test_an_order_for_one_post_does_not_wake_the_other(box: Box) -> None:
    box.run("estado", "--abrir")
    order_for(box, "2", 1, "TAREA")
    assert wait(box)[0] == fabrica.WAKE_TIMEOUT


# --- quién puede firmar ----------------------------------------------------------------------------


@pytest.mark.parametrize(("who", "enters"), [("Duena", True), ("otra", False), ("", False)])
def test_the_tool_only_accepts_the_signature_of_the_listed_people(
    box: Box, who: str, enters: bool
) -> None:
    text = ZONES.replace('etiqueta = "visto-bueno"', 'etiqueta = "visto-bueno"\npersonas = ["duena"]')
    write_config(box.root, text)
    box.run("estado", "--abrir")
    box.gh.add(5, files=("caja/x.py",), labels=("visto-bueno",))
    box.gh.prs[5] = fabrica.replace(
        box.gh.prs[5], label_authors=(("2026-11-25T11:00:00Z", who),) if who else ()
    )
    approve(box, 5)
    code, _, err = box.run("fusionar", "5")
    assert code == (0 if enters else 3), err
    if not enters:
        assert "no está en la lista" in err


def test_without_a_list_any_signature_is_valid_as_before(box: Box) -> None:
    box.run("estado", "--abrir")
    box.gh.add(5, files=("caja/x.py",), labels=("visto-bueno",))
    approve(box, 5)
    assert box.run("fusionar", "5")[0] == 0
