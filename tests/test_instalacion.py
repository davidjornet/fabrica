"""El instalador, las recetas, la puerta de rutas sensibles y el espejo de conversaciones."""

import importlib.util
import json
import subprocess
import sys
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
    assert set(config.checks_obligatorios) == names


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
    for name in ("instalar", "comprobar", "portero"):
        assert (PLUGIN / "commands" / f"{name}.md").read_text("utf-8").startswith("---\n")
