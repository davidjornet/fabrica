"""El instalador, las recetas, la puerta de rutas sensibles y el espejo de conversaciones."""

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proyecto import PLUGIN, instalado  # noqa: E402

RECETAS = ("python-uv", "node", "otra")


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module", params=RECETAS)
def proyecto(request: pytest.FixtureRequest) -> Path:
    return instalado(request.param, "--sensible", "pagos/")


def tool(root: Path) -> ModuleType:
    return load(root / "01-TOOLS/fabrica/fabrica.py", "fabrica_instalada")


def door(root: Path) -> ModuleType:
    return load(root / "01-TOOLS/ci/sensitive_paths.py", "puerta_instalada")


def test_the_installed_config_loads_with_the_tool(proyecto: Path) -> None:
    config = tool(proyecto).load_config(proyecto / "fabrica.toml")
    assert config.etiqueta == "aprobado"
    assert config.check_de_etiqueta == "rutas-sensibles"
    assert config.entregas_por_turno == 0
    assert config.minutos_sin_ordenes == 1440
    assert config.pausa_tras_pantallas is False
    assert config.actualizar_comando == ""


def test_the_system_rules_and_the_extra_folder_are_sensitive(proyecto: Path) -> None:
    config = tool(proyecto).load_config(proyecto / "fabrica.toml")
    for route in ("pagos/", ".fabrica/", "fabrica.toml", "01-TOOLS/fabrica/", "01-TOOLS/ci/",
                  ".claude/", ".github/", "CLAUDE.md", ".gitleaks.toml"):
        assert route in config.rutas_sensibles


def test_every_required_check_is_a_job_that_exists(proyecto: Path) -> None:
    config = tool(proyecto).load_config(proyecto / "fabrica.toml")
    names: set[str] = set()
    for name in ("ci.yml", "rutas-sensibles.yml"):
        workflow = yaml.safe_load((proyecto / ".github/workflows" / name).read_text("utf-8"))
        names |= {job["name"] for job in workflow["jobs"].values()}
    # `retirar-firma` solo corre cuando una PR cambia: no puede ser obligatoria.
    assert set(config.checks_obligatorios) == names - {"retirar-firma"}


def test_ci_jobs_pick_their_machine_and_the_door_stays_on_github(proyecto: Path) -> None:
    ci = yaml.safe_load((proyecto / ".github/workflows/ci.yml").read_text("utf-8"))
    for job in ci["jobs"].values():
        assert "vars.CI_RUNNER == 'github'" in job["runs-on"]
        assert '"self-hosted","fabrica"' in job["runs-on"]
    gate = yaml.safe_load((proyecto / ".github/workflows/rutas-sensibles.yml").read_text("utf-8"))
    assert gate["jobs"]["rutas-sensibles"]["runs-on"] == "ubuntu-24.04"
    assert ci["permissions"] == {"contents": "read"}


def test_the_tool_and_the_door_agree_on_every_path(proyecto: Path) -> None:
    fabrica = tool(proyecto)
    gate = door(proyecto)
    config = fabrica.load_config(proyecto / "fabrica.toml")
    rules = gate.load_rules(proyecto / "fabrica.toml")
    assert set(rules.paths) == set(config.rutas_sensibles)
    assert rules.label == config.etiqueta
    for path in ("pagos/x.py", "Pagos/x.py", "fabrica.toml", "fabrica.toml.bak", "fabrica.toml/x",
                 ".fabrica/buzon/O-0001.md", ".fabricax/x", "01-TOOLS/fabrica/fabrica.py",
                 "01-TOOLS/ci-extra/x.py", ".github/workflows/ci.yml", "CLAUDE.md", "claude.md",
                 "src/app.py", "./.claude/commands/turno.md", "README.md"):
        assert gate.is_sensitive(path, rules.paths) == any(
            fabrica.path_matches(fabrica.norm_path(path), entry) for entry in config.rutas_sensibles
        ), path


def test_the_mailbox_is_ignored_by_git_and_exists(proyecto: Path) -> None:
    done = subprocess.run(["git", "check-ignore", ".fabrica/buzon/O-0001.md"], cwd=proyecto,
                          capture_output=True, check=False)
    assert done.returncode == 0
    assert (proyecto / ".fabrica/buzon").is_dir()


def test_installing_twice_overwrites_nothing(proyecto: Path) -> None:
    (proyecto / "fabrica.toml").write_text((proyecto / "fabrica.toml").read_text("utf-8") + "# mio\n", "utf-8")
    done = subprocess.run([sys.executable, str(PLUGIN / "scripts/instalar.py"), "--destino", str(proyecto),
                           "--receta", "node"], capture_output=True, text=True, check=True)
    result = json.loads(done.stdout)
    assert "fabrica.toml" in result["ya_estaban"]
    assert (proyecto / "fabrica.toml").read_text("utf-8").endswith("# mio\n")
    assert (proyecto / ".gitignore").read_text("utf-8").count(".fabrica/") == 1


def test_it_refuses_a_folder_that_is_not_a_git_project(tmp_path: Path) -> None:
    done = subprocess.run([sys.executable, str(PLUGIN / "scripts/instalar.py"), "--destino", str(tmp_path),
                           "--receta", "node"], capture_output=True, text=True, check=False)
    assert done.returncode == 1
    assert "no es un proyecto con git" in done.stderr


@pytest.mark.parametrize("receta", ("python-uv", "node"))
def test_the_recipe_commands_are_the_ones_ci_runs(receta: str) -> None:
    root = instalado(receta)
    config = tool(root).load_config(root / "fabrica.toml")
    workflow = (root / ".github/workflows/ci.yml").read_text("utf-8")
    assert f"- run: {config.estilo}" in workflow
    assert f"- run: {config.tipos}" in workflow


def test_the_open_recipe_marks_what_is_left_to_write() -> None:
    root = instalado("otra")
    config = tool(root).load_config(root / "fabrica.toml")
    assert all("PENDIENTE" in c for c in (config.estilo, config.tipos, config.rapidos, config.bateria))


# --- la puerta -------------------------------------------------------------------------------------


def gate_run(root: Path, tmp_path: Path, files: list[str], labels: list[str]) -> subprocess.CompletedProcess[str]:
    pr = tmp_path / "pr.json"
    listing = tmp_path / "files.json"
    pr.write_text(json.dumps({"labels": [{"name": n} for n in labels], "changed_files": len(files)}))
    listing.write_text(json.dumps([[{"filename": f} for f in files]]))
    return subprocess.run([sys.executable, "01-TOOLS/ci/sensitive_paths.py", str(pr), str(listing)],
                          cwd=root, capture_output=True, text=True, check=False)


def test_the_door_lets_ordinary_changes_through(proyecto: Path, tmp_path: Path) -> None:
    assert gate_run(proyecto, tmp_path, ["src/app.py"], []).returncode == 0


def test_the_door_stops_a_sensitive_change_without_the_label(proyecto: Path, tmp_path: Path) -> None:
    done = gate_run(proyecto, tmp_path, ["src/app.py", "pagos/cobro.py"], ["otra"])
    assert done.returncode == 1
    assert "pagos/cobro.py" in done.stdout


def test_the_door_opens_with_the_label(proyecto: Path, tmp_path: Path) -> None:
    assert gate_run(proyecto, tmp_path, ["fabrica.toml"], ["aprobado"]).returncode == 0


def test_the_door_stays_closed_without_a_readable_config(tmp_path: Path) -> None:
    root = instalado("node")
    (root / "fabrica.toml").write_text("esto no es toml [", "utf-8")
    assert gate_run(root, tmp_path, ["README.md"], ["aprobado"]).returncode == 1
    (root / "fabrica.toml").unlink()
    assert gate_run(root, tmp_path, ["README.md"], ["aprobado"]).returncode == 1


def test_the_door_fails_when_the_file_list_is_incomplete(proyecto: Path, tmp_path: Path) -> None:
    gate = door(proyecto)
    rules = gate.load_rules(proyecto / "fabrica.toml")
    assert not gate.evaluate([{"filename": "a"}], [], expected=2, rules=rules).passed


def test_a_moved_file_counts_at_both_ends(proyecto: Path) -> None:
    gate = door(proyecto)
    rules = gate.load_rules(proyecto / "fabrica.toml")
    files = [{"filename": "src/x.py", "previous_filename": "pagos/x.py"}]
    assert not gate.evaluate(files, [], expected=1, rules=rules).passed


# --- el espejo y los manifiestos -------------------------------------------------------------------


def mirror(root: Path, transcript: Path) -> None:
    subprocess.run([sys.executable, str(PLUGIN / "scripts/espejo.py")], cwd=root, check=True,
                   input=json.dumps({"transcript_path": str(transcript), "session_id": "s-1/../x"}),
                   text=True, env={"CLAUDE_PROJECT_DIR": str(root), "PATH": "/usr/bin:/bin"})


def test_the_mirror_copies_the_conversation_only_where_the_factory_lives(tmp_path: Path) -> None:
    transcript = tmp_path / "t.jsonl"
    transcript.write_text(json.dumps({"message": {"role": "assistant", "content": [{"type": "text", "text": "hecho"}]}}) + "\n")
    root = instalado("node")
    mirror(root, transcript)
    assert "hecho" in (root / ".fabrica/conversaciones/s-1x.md").read_text("utf-8")
    other = tmp_path / "otro"
    other.mkdir()
    mirror(other, transcript)
    assert not (other / ".fabrica").exists()


def test_the_manifests_are_valid_json_and_point_at_the_plugin() -> None:
    root = PLUGIN.parent
    market = json.loads((root / ".claude-plugin/marketplace.json").read_text("utf-8"))
    plugin = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text("utf-8"))
    hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text("utf-8"))
    assert market["plugins"][0]["name"] == plugin["name"] == "fabrica"
    assert (root / market["plugins"][0]["source"]).resolve() == PLUGIN
    assert set(hooks["hooks"]) == {"Stop", "SessionEnd"}
    for name in ("instalar", "comprobar", "portero", "actualizar", "invitar", "unirse"):
        assert (PLUGIN / "commands" / f"{name}.md").read_text("utf-8").startswith("---\n")


def test_the_mirror_only_adds_what_is_new_and_never_half_a_line(tmp_path: Path) -> None:
    def line(text: str) -> str:
        return json.dumps({"message": {"role": "assistant", "content": text}}) + "\n"

    transcript = tmp_path / "t.jsonl"
    root = instalado("node")
    copy = root / ".fabrica/conversaciones/s-1x.md"
    transcript.write_text(line("uno"))
    mirror(root, transcript)
    transcript.write_text(line("uno") + line("dos") + line("tres")[:20])
    mirror(root, transcript)
    mirror(root, transcript)
    assert [copy.read_text("utf-8").count(w) for w in ("uno", "dos", "tres")] == [1, 1, 0]
    transcript.write_text(line("uno") + line("dos") + line("tres"))
    mirror(root, transcript)
    assert [copy.read_text("utf-8").count(w) for w in ("uno", "dos", "tres")] == [1, 1, 1]
    transcript.write_text(line("otra"))
    mirror(root, transcript)
    assert "uno" not in copy.read_text("utf-8")
    assert "otra" in copy.read_text("utf-8")


def test_the_mirror_cleans_old_copies_and_nothing_else(tmp_path: Path) -> None:
    transcript = tmp_path / "t.jsonl"
    transcript.write_text("{}\n")
    root = instalado("node")
    folder = root / ".fabrica/conversaciones"
    old = time.time() - 30 * 86400
    for name in ("vieja.md", "vieja.pos", "notas.txt", "bruta.jsonl", "nueva.md"):
        (folder / name).write_text("x")
        if name != "nueva.md":
            os.utime(folder / name, (old, old))
    mirror(root, transcript)
    assert {p.name for p in folder.iterdir()} == {"notas.txt", "nueva.md", "s-1x.md", "s-1x.pos"}


# --- la firma y las órdenes ------------------------------------------------------------------------


def test_the_signature_is_withdrawn_when_the_pr_changes(proyecto: Path) -> None:
    gate = yaml.safe_load((proyecto / ".github/workflows/rutas-sensibles.yml").read_text("utf-8"))
    withdraw, door_job = gate["jobs"]["retirar-firma"], gate["jobs"]["rutas-sensibles"]
    for change in ("synchronize", "reopened", "changes.base"):
        assert change in withdraw["if"]
    assert withdraw["permissions"] == {"contents": "read", "pull-requests": "write"}
    assert gate["permissions"] == {"contents": "read", "pull-requests": "read"}
    # Otro evento no puede cancelar la retirada, y la puerta la espera y cierra si falla.
    assert "concurrency" not in gate
    assert "concurrency" not in withdraw
    assert door_job["needs"] == "retirar-firma"
    assert "always()" in door_job["if"]
    assert "exit 1" in door_job["steps"][0]["run"]
    done = subprocess.run([sys.executable, "01-TOOLS/ci/sensitive_paths.py", "--etiqueta"],
                          cwd=proyecto, capture_output=True, text=True, check=True)
    assert done.stdout == "aprobado\n"


def test_no_command_takes_orders_from_github_comments(proyecto: Path) -> None:
    for name in ("siguiente", "maraton", "turno"):
        text = (proyecto / f".claude/commands/{name}.md").read_text("utf-8")
        assert "gh pr list" not in text
        assert "comments" not in text
    assert "nunca es una orden" in (proyecto / ".claude/commands/siguiente.md").read_text("utf-8")


def test_every_machine_the_gatekeeper_supports_can_scan_for_keys(proyecto: Path) -> None:
    ci = (proyecto / ".github/workflows/ci.yml").read_text("utf-8")
    for machine in ("Linux-X64", "Linux-ARM64", "macOS-ARM64", "macOS-X64"):
        assert f"{machine})" in ci


# --- actualizar ------------------------------------------------------------------------------------


def update(root: Path) -> dict:
    done = subprocess.run([sys.executable, str(PLUGIN / "scripts/instalar.py"), "--destino", str(root),
                           "--actualizar"], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


MANIFEST = "01-TOOLS/fabrica/piezas.json"


def pretend_older(root: Path, rel: str, text: str = "version vieja\n") -> None:
    """Deja una pieza como si la hubiera instalado una versión anterior, sin retocar."""
    installer = load(PLUGIN / "scripts/instalar.py", "instalador")
    (root / rel).write_text(text, "utf-8")
    data = json.loads((root / MANIFEST).read_text("utf-8"))
    data["piezas"][rel] = installer.huella(text)
    (root / MANIFEST).write_text(json.dumps(data), "utf-8")


def test_a_fresh_install_is_already_up_to_date() -> None:
    root = instalado("node")
    result = update(root)
    assert result["actualizadas"] == result["nuevas"] == result["retocadas_sin_tocar"] == []
    assert result["receta"] == "node"


def test_updating_replaces_untouched_pieces_and_keeps_what_the_project_changed() -> None:
    root = instalado("node", "--sensible", "pagos/")
    tool_path, door_path = "01-TOOLS/fabrica/fabrica.py", "01-TOOLS/ci/sensitive_paths.py"
    latest = (root / tool_path).read_text("utf-8")
    pretend_older(root, tool_path)
    pretend_older(root, ".github/workflows/ci.yml")
    (root / door_path).write_text("retocada por el proyecto\n", "utf-8")
    (root / "02-DOCS/wiki/factory/pendientes.md").write_text("P1 una duda\n", "utf-8")
    config = (root / "fabrica.toml").read_text("utf-8").replace("npm run lint", "mi lint")
    (root / "fabrica.toml").write_text(config, "utf-8")
    result = update(root)
    assert set(result["actualizadas"]) == {tool_path, ".github/workflows/ci.yml"}
    assert (root / tool_path).read_text("utf-8") == latest
    assert result["retocadas_sin_tocar"] == [door_path]
    assert (root / door_path).read_text("utf-8") == "retocada por el proyecto\n"
    assert "sensitive" in (root / ".fabrica/actualizacion" / door_path).read_text("utf-8").lower()
    assert (root / "fabrica.toml").read_text("utf-8") == config
    assert (root / "02-DOCS/wiki/factory/pendientes.md").read_text("utf-8") == "P1 una duda\n"


def test_an_install_from_before_the_manifest_is_recognised_by_its_fingerprints() -> None:
    """0.2.2 no dejaba manifiesto: se reconoce por las huellas y no se toma por retocada."""
    prints = json.loads((PLUGIN / "scripts/huellas.json").read_text("utf-8"))
    assert set(prints["ci"]) == set(RECETAS)
    root = instalado("python-uv")
    (root / MANIFEST).unlink()
    result = update(root)
    assert result["version_anterior"] is None
    assert result["version"] == json.loads((root / MANIFEST).read_text("utf-8"))["version"]


def test_updating_where_there_is_no_factory_says_so(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    done = subprocess.run([sys.executable, str(PLUGIN / "scripts/instalar.py"), "--destino", str(tmp_path),
                           "--actualizar"], capture_output=True, text=True, check=False)
    assert done.returncode == 1
    assert "/fabrica:instalar" in done.stderr


def test_forcing_an_install_never_loses_the_configuration() -> None:
    root = instalado("node")
    kept = {rel: f"# mio {rel}\n" for rel in ("fabrica.toml", ".github/workflows/ci.yml", ".gitleaks.toml",
                                              "02-DOCS/wiki/factory/pendientes.md")}
    for rel, text in kept.items():
        (root / rel).write_text(text, "utf-8")
    (root / "01-TOOLS/fabrica/fabrica.py").write_text("rota", "utf-8")
    subprocess.run([sys.executable, str(PLUGIN / "scripts/instalar.py"), "--destino", str(root),
                    "--receta", "node", "--forzar"], capture_output=True, check=True)
    for rel, text in kept.items():
        assert (root / rel).read_text("utf-8") == text
    assert (root / "01-TOOLS/fabrica/fabrica.py").read_text("utf-8") != "rota"


def compared(*files: tuple[str, str, str | None]) -> dict:
    return {"files": [{"filename": n, "status": "modified", "sha": s, **({"patch": p} if p else {})}
                      for n, s, p in files]}


def test_the_signature_survives_only_a_clean_update_with_main(proyecto: Path) -> None:
    same = door(proyecto).same_delivery
    mix = {"parents": [{"sha": "antes"}, {"sha": "main"}]}
    old = compared(("a.py", "1", "@@ x"), ("b.png", "2", None))
    assert same(old, old, mix, "antes")
    # main tocó otra parte del mismo fichero: cambia el fichero, no lo que hace la PR
    assert same(old, compared(("a.py", "9", "@@ x"), ("b.png", "2", None)), mix, "antes")
    assert not same(old, compared(("a.py", "9", "@@ y"), ("b.png", "2", None)), mix, "antes")
    assert not same(old, compared(("a.py", "1", "@@ x"), ("b.png", "3", None)), mix, "antes")
    assert not same(old, compared(("a.py", "1", "@@ x")), mix, "antes")
    assert not same(old, old, {"parents": [{"sha": "antes"}]}, "antes")
    assert not same(old, old, mix, "otro")
    many = compared(*((f"f{i}", "1", "p") for i in range(300)))
    assert not same(many, many, mix, "antes")


def labeled(who: str, at: str, label: str = "aprobado") -> dict:
    return {"event": "labeled", "label": {"name": label}, "actor": {"login": who}, "created_at": at}


@pytest.mark.parametrize(
    ("events", "opens"),
    [
        ([labeled("Duena", "2026-01-01T10:00:00Z")], True),
        ([labeled("otra", "2026-01-01T10:00:00Z")], False),
        # vale la última: si la otra la vuelve a poner después, ya no es la de la dueña
        ([labeled("duena", "2026-01-01T10:00:00Z"), labeled("otra", "2026-01-01T11:00:00Z")], False),
        ([labeled("otra", "2026-01-01T10:00:00Z"), labeled("duena", "2026-01-01T11:00:00Z")], True),
        ([labeled("duena", "2026-01-01T10:00:00Z", "otra-etiqueta")], False),
        ([], False),
    ],
)
def test_only_the_listed_people_can_sign(tmp_path: Path, events: list[dict], opens: bool) -> None:
    root = instalado("node")
    config = root / "fabrica.toml"
    text = config.read_text("utf-8")
    assert "personas = []" in text
    config.write_text(text.replace("personas = []", 'personas = ["duena"]'), "utf-8")
    pages = tmp_path / "eventos.json"
    pages.write_text(json.dumps([events[:1], events[1:]]))
    gate_run(root, tmp_path, ["fabrica.toml"], ["aprobado"])  # deja los JSON de la PR
    done = subprocess.run([sys.executable, "01-TOOLS/ci/sensitive_paths.py", str(tmp_path / "pr.json"),
                           str(tmp_path / "files.json"), "--eventos", str(pages)],
                          cwd=root, capture_output=True, text=True, check=False)
    assert (done.returncode == 0) is opens, done.stdout


def test_joining_only_prepares_the_mailbox(tmp_path: Path) -> None:
    root = instalado("node")
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@a", "commit", "-qm", "x"], cwd=root, check=True)
    other = tmp_path / "otra"
    subprocess.run(["git", "clone", "-q", str(root), str(other)], check=True)
    assert not (other / ".fabrica").exists()
    subprocess.run([sys.executable, str(PLUGIN / "scripts/instalar.py"), "--destino", str(other), "--carpetas"],
                   capture_output=True, check=True)
    assert (other / ".fabrica/buzon").is_dir()
    status = subprocess.run(["git", "status", "--porcelain"], cwd=other, capture_output=True, text=True, check=True)
    assert status.stdout == ""


# --- el portero ------------------------------------------------------------------------------------

FAKE_GH = """#!/usr/bin/env bash
echo "gh $*" >> "$REGISTRO"
case "$*" in
  *nameWithOwner*) echo duena/nave ;;
  *visibility*) echo "${VISIBILIDAD:-PRIVATE}" ;;
  *registration-token*|*remove-token*) [ -n "${ADMIN:-}" ] && echo CODIGO-1 || exit 1 ;;
  *actions/runners\\?*) echo "${PORTEROS:-}" ;;
esac
"""


def gatekeeper(tmp_path: Path, *args: str, **env: str) -> tuple[subprocess.CompletedProcess[str], str]:
    bin_dir, home, log = tmp_path / "bin", tmp_path / "home", tmp_path / "registro"
    folder = home / "actions-runner-nave"
    for path in (bin_dir, folder):
        path.mkdir(parents=True, exist_ok=True)
    log.touch()
    for path, text in ((bin_dir / "gh", FAKE_GH), (folder / "svc.sh", "#!/bin/sh\n"),
                       (folder / "config.sh", "#!/bin/sh\n")):
        path.write_text(text)
        path.chmod(0o755)
    done = subprocess.run(["bash", str(PLUGIN / "scripts/portero.sh"), *args], capture_output=True, text=True,
                          check=False, env={"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(home),
                                            "REGISTRO": str(log), **env})
    return done, log.read_text()


def test_only_the_owner_of_a_private_project_gives_codes(tmp_path: Path) -> None:
    done, _ = gatekeeper(tmp_path, "codigo", ADMIN="1")
    assert done.returncode == 0
    assert "CODIGO-1" in done.stdout
    done, _ = gatekeeper(tmp_path, "codigo")
    assert done.returncode == 1
    assert "dueña" in done.stdout
    done, _ = gatekeeper(tmp_path, "codigo", ADMIN="1", VISIBILIDAD="PUBLIC")
    assert done.returncode == 1
    assert "CODIGO-1" not in done.stdout


def test_removing_one_gatekeeper_leaves_the_checks_to_the_other(tmp_path: Path) -> None:
    done, log = gatekeeper(tmp_path, "quitar", ADMIN="1", PORTEROS="fabrica-otro online")
    assert done.returncode == 0, done.stderr
    assert "variable set" not in log
    for left in ("", "fabrica-otro offline"):
        done, log = gatekeeper(tmp_path, "quitar", ADMIN="1", PORTEROS=left)
        assert done.returncode == 0, done.stderr
        assert "variable set CI_RUNNER --body github" in log


def test_two_computers_with_the_same_name_do_not_evict_each_other() -> None:
    script = (PLUGIN / "scripts/portero.sh").read_text("utf-8")
    assert "--replace" not in script
    assert "/dev/urandom" in script
