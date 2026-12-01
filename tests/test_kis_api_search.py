"""Developer MCP isolation tests; no broker credentials or live servers."""

from __future__ import annotations

import importlib.util
from contextlib import asynccontextmanager
import json
from pathlib import Path
import subprocess
import sys
import tomllib
from types import ModuleType, SimpleNamespace

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/kis_api_search.py"
REAL_RUN = subprocess.run


@pytest.fixture
def helper():
    spec = importlib.util.spec_from_file_location("kis_api_search_helper", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def snapshot(helper, tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    checkout = tmp_path / "upstream"
    checkout.mkdir()
    (checkout / ".env").write_text("PRIVATE_KEY=never-copy-this-value")
    (checkout / "server.py").write_text("raise RuntimeError('uncommitted-code')")
    files = {name: b"# pinned public source\n" for name in helper.SOURCE_FILES}
    files["server.py"] = b"print('pinned-source')\n"
    commands = []

    def git_run(command, **kwargs):
        commands.append((command, kwargs))
        name = command[-1].split(":", 1)[1]
        assert command[:3] == ["git", "-C", str(checkout)]
        assert command[-2] == "show"
        assert command[-1].startswith(helper.REVISION + ":")
        return subprocess.CompletedProcess(command, 0, stdout=files[name], stderr=b"")

    monkeypatch.setattr(helper.subprocess, "run", git_run)
    runtime = helper.prepare_source(root, checkout)
    return root, runtime, commands


def test_child_environment_does_not_inherit_credentials_or_python_injection(helper, tmp_path, monkeypatch):
    private = "synthetic-private-canary-7829"
    for name in ("INVEST_BOT_KIS_MOCK_APP_KEY", "INVEST_BOT_KIS_MOCK_ACCESS_TOKEN", "DATABASE_URL",
                 "DISCORD_WEBHOOK_URL", "UNRELATED_PASSWORD", "HTTP_PROXY", "PYTHONPATH", "UV_INDEX_URL"):
        monkeypatch.setenv(name, private)
    env = helper.child_environment(tmp_path)
    assert private not in json.dumps(env)
    assert env["HOME"] == str(tmp_path / "home")
    assert env["PYTHONNOUSERSITE"] == "1"
    assert "PYTHONPATH" not in env
    assert "PROXY" not in " ".join(env)


def test_snapshot_reads_only_pinned_git_objects_not_working_tree_or_dotenv(helper, tmp_path, monkeypatch):
    root, runtime, commands = snapshot(helper, tmp_path, monkeypatch)
    assert len(commands) == len(helper.SOURCE_FILES)
    assert (runtime / "source/server.py").read_text() == "print('pinned-source')\n"
    assert not (runtime / "source/.env").exists()
    assert not (root / ".env").exists()
    assert helper.validate_source(root) == runtime
    assert all("never-copy-this-value" not in str(call) for call in commands)


def test_modified_snapshot_is_refused_before_server_execution(helper, tmp_path, monkeypatch):
    root, runtime, _ = snapshot(helper, tmp_path, monkeypatch)
    (runtime / "source/server.py").write_text("print('changed')")
    with pytest.raises(helper.SetupError, match="다시 준비"):
        helper.server_command(root)


def test_missing_setup_fails_with_safe_error(helper, tmp_path):
    with pytest.raises(helper.SetupError, match="setup"):
        helper.server_command(tmp_path)


def test_runtime_symlink_outside_project_is_rejected(helper, tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / ".tmp").symlink_to(outside, target_is_directory=True)
    with pytest.raises(helper.SetupError):
        helper.runtime_path(root)


def test_git_failure_does_not_return_captured_output_or_environment(helper, tmp_path, monkeypatch):
    private = "synthetic-private-canary-7829"

    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, args[0], output=private, stderr=private)

    monkeypatch.setattr(helper.subprocess, "run", fail)
    with pytest.raises(helper.SetupError) as error:
        helper.prepare_source(tmp_path, tmp_path / "missing-checkout")
    assert private not in str(error.value)


def test_setup_dependency_failure_is_sanitized(helper, tmp_path, monkeypatch):
    private = "synthetic-private-canary-7829"
    root, runtime, _ = snapshot(helper, tmp_path, monkeypatch)
    monkeypatch.setattr(helper.shutil, "which", lambda _: "/opt/example/uv")

    def fail(command, **kwargs):
        assert kwargs["env"]["HOME"] == str(runtime / "home")
        assert private not in json.dumps(kwargs["env"])
        assert "--frozen" in command and "--no-dev" in command
        raise subprocess.CalledProcessError(1, command, stderr=private)

    monkeypatch.setattr(helper.subprocess, "run", fail)
    with pytest.raises(helper.SetupError) as error:
        helper.install_dependencies(root)
    assert private not in str(error.value)


def test_server_process_receives_isolated_environment_and_cwd(helper, tmp_path, monkeypatch):
    root, runtime, _ = snapshot(helper, tmp_path, monkeypatch)
    python = runtime / "source/.venv/bin/python"
    python.parent.mkdir(parents=True)
    python.symlink_to(sys.executable)
    (runtime / "source/server.py").write_text(
        "import os,json\nprint(json.dumps({'has_key': 'INVEST_BOT_KIS_APP_KEY' in os.environ, 'cwd': os.getcwd()}))\n"
    )
    manifest_path = runtime / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["sha256"]["server.py"] = helper.file_digest(runtime / "source/server.py")
    manifest_path.write_text(json.dumps(manifest))
    monkeypatch.setenv("INVEST_BOT_KIS_APP_KEY", "synthetic-private-canary-7829")
    # A separate Python process proves the launcher boundary, without importing MCP.
    command, env, cwd = helper.server_command(root)
    completed = REAL_RUN(command, env=env, cwd=cwd, capture_output=True, text=True)
    assert json.loads(completed.stdout) == {"has_key": False, "cwd": str(runtime / "source")}
    assert "-I" in command


def test_official_resource_list_is_normalized_to_tool_schema_string(helper):
    result = helper.normalize_source_result({"results": {"main": {
        "status": "success", "content": [SimpleNamespace(content="def example():\n"), SimpleNamespace(content="    pass\n")],
    }}})
    assert result["status"] == "success"
    assert result["results"]["main"]["content"] == "def example():\n\n    pass\n"


def test_official_resource_failure_is_reported_as_error_without_raw_exception(helper):
    result = helper.normalize_source_result({"results": {"main": {
        "status": "success", "content": [SimpleNamespace(content="❌ GitHub 파일 읽기 실패: synthetic-private-canary-7829")],
    }}})
    assert result["status"] == "error"
    assert result["results"]["main"]["status"] == "error"
    assert "synthetic-private-canary" not in json.dumps(result)


def test_source_result_preserves_partial_failure(helper):
    result = helper.normalize_source_result({"results": {
        "main": {"status": "success", "content": "def example(): pass"},
        "check": {"status": "error", "content": ""},
    }})
    assert result["status"] == "partial_success"


def test_codex_config_only_adds_search_server_and_does_not_persist_environment(helper, tmp_path, monkeypatch):
    monkeypatch.setenv("INVEST_BOT_KIS_APP_KEY", "synthetic-private-canary-7829")
    config = tmp_path / ".codex/config.toml"
    config.parent.mkdir()
    before = 'model = "existing-model"\n[mcp_servers.other]\ncommand = "other-tool"\n'
    config.write_text(before)
    helper.configure_codex(tmp_path)
    text = config.read_text()
    assert text.startswith(before)
    assert "synthetic-private-canary" not in text
    value = tomllib.loads(text)["mcp_servers"]["kis-api-search"]
    assert value["env_vars"] == []
    assert set(value["enabled_tools"]) == set(helper.SEARCH_TOOLS)
    assert value["args"][-1] == "serve"
    assert value["args"][:2] == ["-I", "-B"]
    assert config.stat().st_mode & 0o777 == 0o600


def test_existing_search_configuration_is_preserved(helper, tmp_path):
    config = tmp_path / ".codex/config.toml"
    config.parent.mkdir()
    before = '[mcp_servers.kis-api-search]\ncommand = "existing-server"\n'
    config.write_text(before)
    with pytest.raises(helper.SetupError, match="이미"):
        helper.configure_codex(tmp_path)
    assert config.read_text() == before


def test_local_config_and_all_runtime_files_are_git_ignored(tmp_path):
    root = SCRIPT.parents[1]
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text((root / ".gitignore").read_text())
    for relative in (".tmp/kis-api-search/source/.venv/token.json", ".tmp/kis-api-search/manifest.json", ".codex/config.toml"):
        result = subprocess.run(["git", "-c", "core.excludesFile=/dev/null", "check-ignore", "--no-index", "-q", relative], cwd=tmp_path)
        assert result.returncode == 0, relative


@pytest.fixture
def fake_protocol(helper, tmp_path, monkeypatch):
    state = SimpleNamespace(calls=[], tool_names=list(helper.SEARCH_TOOLS), source="def inquire_balance(", status="success")

    @asynccontextmanager
    async def stdio(_):
        yield None, None

    class Session:
        def __init__(self, *args): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def initialize(self): pass
        async def list_tools(self):
            return SimpleNamespace(tools=[SimpleNamespace(name=name) for name in state.tool_names])
        async def call_tool(self, name, arguments):
            state.calls.append((name, arguments))
            if name == "read_source_code":
                payload = {"status": "error"} if arguments["url_main"].startswith("invalid") else {
                    "status": "success", "results": {"main": {"content": state.source}},
                }
            else:
                payload = {"status": state.status, "results": [{"function_name": arguments["function_name"]}]}
            return SimpleNamespace(isError=False, content=[SimpleNamespace(text=json.dumps(payload))])

    mcp = ModuleType("mcp")
    mcp.ClientSession = Session
    mcp.StdioServerParameters = lambda **kwargs: kwargs
    client = ModuleType("mcp.client")
    transport = ModuleType("mcp.client.stdio")
    transport.stdio_client = stdio
    for name, module in (("mcp", mcp), ("mcp.client", client), ("mcp.client.stdio", transport)):
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(helper, "server_command", lambda _: ([sys.executable], {}, tmp_path))
    return state


def test_probe_checks_search_examples_and_rejects_invalid_url(helper, tmp_path, fake_protocol, capsys):
    helper.asyncio.run(helper.probe(tmp_path, fetch=True))
    assert [arguments.get("function_name") for _, arguments in fake_protocol.calls[:3]] == [
        "inquire_balance", "inquire_daily_ccld", "price_detail",
    ]
    assert len(fake_protocol.calls) == 5
    assert "공식 예제 수신 확인" in capsys.readouterr().out


def test_resource_error_wrapped_as_success_is_still_a_failed_check(helper, tmp_path, fake_protocol):
    fake_protocol.source = "GitHub 파일 읽기 실패"
    with pytest.raises(helper.SetupError, match="예제를 가져오지"):
        helper.asyncio.run(helper.probe(tmp_path, fetch=True))


def test_unexpected_tool_catalog_is_refused(helper, tmp_path, fake_protocol):
    fake_protocol.tool_names.append("place_order")
    with pytest.raises(helper.SetupError, match="도구 목록"):
        helper.asyncio.run(helper.probe(tmp_path, fetch=False))
    assert fake_protocol.calls == []


def test_search_error_fails_check_without_echoing_payload(helper, tmp_path, fake_protocol, capsys):
    fake_protocol.status = "synthetic-private-canary-7829"
    assert helper.main(["_probe"]) == 1
    output = capsys.readouterr()
    assert "synthetic-private-canary" not in output.out + output.err
    assert "검색 점검에 실패" in output.err


def test_check_does_not_echo_subprocess_error_output(helper, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(helper, "validate_source", lambda _: tmp_path)
    monkeypatch.setattr(helper, "server_command", lambda _: ([sys.executable], {}, tmp_path))
    monkeypatch.setattr(helper.subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(
        args[0], 1, stdout="synthetic-private-canary-7829", stderr="synthetic-private-canary-7829",
    ))
    assert helper.main(["check"]) == 1
    output = capsys.readouterr()
    assert "synthetic-private-canary" not in output.out + output.err


def test_codex_config_symlink_outside_project_is_refused(helper, tmp_path):
    project = tmp_path / "project"
    outside = tmp_path / "outside"
    project.mkdir()
    outside.mkdir()
    (project / ".codex").symlink_to(outside, target_is_directory=True)
    with pytest.raises(helper.SetupError):
        helper.configure_codex(project)
    assert not (outside / "config.toml").exists()
