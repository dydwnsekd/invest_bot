"""Credential-free developer connection to the pinned official API search MCP."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tomllib


ROOT = Path(__file__).resolve().parents[1]
REVISION = "0d32fcd5e65024376da94860cf3f8f11456afebc"
SOURCE_FILES = (
    "server.py", "data2.csv", "src/utils/api_searcher.py", "src/prompts/prompt.py",
    "pyproject.toml", "uv.lock", "README.md",
)
SEARCH_TOOLS = (
    "search_auth_api", "search_domestic_stock_api", "search_domestic_bond_api",
    "search_domestic_futureoption_api", "search_overseas_stock_api",
    "search_overseas_futureoption_api", "search_elw_api", "search_etfetn_api", "read_source_code",
)
BOOTSTRAP = "import runpy,sys;n=runpy.run_path(sys.argv[1]);sys.exit(n['serve_process'](sys.argv[2]))"


class SetupError(RuntimeError):
    """A safe diagnostic that never includes raw subprocess output."""


def runtime_path(root: Path) -> Path:
    runtime = root / ".tmp/kis-api-search"
    if not runtime.resolve().is_relative_to(root.resolve()):
        raise SetupError("개발 도구 경로가 프로젝트 밖을 가리킵니다.")
    return runtime


def child_environment(runtime: Path) -> dict[str, str]:
    # A fresh environment, rather than a blacklist of known credential names.
    return {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "HOME": str(runtime / "home"),
        "TMPDIR": str(runtime / "tmp"),
        "XDG_CACHE_HOME": str(runtime / "cache"),
        "UV_CACHE_DIR": str(runtime / "cache/uv"),
        "UV_NO_CONFIG": "1",
        "UV_PYTHON_DOWNLOADS": "never",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "PYTHONUTF8": "1",
    }


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare_source(root: Path, checkout: Path) -> Path:
    runtime = runtime_path(root)
    for folder in (runtime, runtime / "home", runtime / "tmp", runtime / "cache"):
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Read only explicitly selected Git objects. Working files and .env are never copied.
    files = {}
    try:
        for name in SOURCE_FILES:
            result = subprocess.run(
                ["git", "-C", str(checkout), "show", f"{REVISION}:{name}"],
                env=child_environment(runtime), check=True, capture_output=True, timeout=20,
            )
            files[name] = result.stdout
    except (OSError, subprocess.SubprocessError):
        raise SetupError("검토 버전의 공식 저장소를 읽지 못했습니다. checkout 경로를 확인하세요.") from None
    manifest = {"revision": REVISION, "sha256": {}}
    for name, content in files.items():
        target = runtime / "source" / name
        if not target.resolve().is_relative_to(runtime.resolve()):
            raise SetupError("소스 경로가 개발 도구 폴더 밖을 가리킵니다.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        manifest["sha256"][name] = hashlib.sha256(content).hexdigest()
    (runtime / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return runtime


def validate_source(root: Path) -> Path:
    runtime = runtime_path(root)
    try:
        manifest = json.loads((runtime / "manifest.json").read_text())
        if manifest["revision"] != REVISION or set(manifest["sha256"]) != set(SOURCE_FILES):
            raise ValueError
        for name in SOURCE_FILES:
            path = runtime / "source" / name
            if not path.resolve().is_relative_to(runtime.resolve()) or file_digest(path) != manifest["sha256"][name]:
                raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise SetupError("공식 검색 소스를 setup 명령으로 다시 준비하세요.") from None
    return runtime


def install_dependencies(root: Path) -> None:
    runtime = validate_source(root)
    uv = shutil.which("uv")
    if not uv:
        raise SetupError("별도 개발 환경을 준비하려면 uv가 필요합니다.")
    try:
        subprocess.run(
            [uv, "sync", "--frozen", "--no-dev", "--project", str(runtime / "source"), "--python", sys.executable],
            env=child_environment(runtime), check=True, capture_output=True, timeout=300,
        )
    except (OSError, subprocess.SubprocessError):
        raise SetupError("검색 도구 의존성 설치에 실패했습니다. 네트워크와 uv 실행 가능 여부를 확인하세요.") from None


def server_command(root: Path) -> tuple[list[str], dict[str, str], Path]:
    runtime = validate_source(root)
    python = runtime / "source/.venv/bin/python"
    if not python.is_file():
        raise SetupError("검색 도구의 별도 환경이 없습니다. setup 명령을 실행하세요.")
    command = [str(python), "-I", "-B", "-c", BOOTSTRAP, str(Path(__file__).resolve()), str(runtime / "source")]
    return command, child_environment(runtime), runtime / "source"


def normalize_source_result(result: dict) -> dict:
    """Adapt upstream resource lists to its declared string output schema."""
    results = {}
    for name, value in result.get("results", {}).items():
        item = dict(value)
        content = item.get("content", "")
        if isinstance(content, list):
            content = "\n".join(part.content for part in content)
        if not isinstance(content, str):
            raise SetupError("공식 예제 응답 형식을 확인할 수 없습니다.")
        if item.get("status") != "success" or not content or content.startswith("❌"):
            item.update(status="error", content="", message="공식 예제를 가져오지 못했습니다.")
        else:
            item["content"] = content
        results[name] = item
    successes = sum(item["status"] == "success" for item in results.values())
    status = "success" if results and successes == len(results) else "partial_success" if successes else "error"
    return {"status": status, "message": f"공식 예제 {successes}/{len(results)}건 수신", "results": results}


def serve_process(source_dir: str) -> int:
    try:
        sys.path.insert(0, source_dir)
        namespace = runpy.run_path(str(Path(source_dir) / "server.py"))
        from fastmcp import Context
        from fastmcp.tools import Tool

        server = namespace["mcp"]

        async def serve():
            original = await server.get_tool("read_source_code")

            async def read_source_code(url_main: str, url_chk: str | None = None, ctx=None) -> dict:
                return normalize_source_result(await original.fn(url_main=url_main, url_chk=url_chk, ctx=ctx))

            read_source_code.__annotations__["ctx"] = Context
            server.remove_tool("read_source_code")
            server.add_tool(Tool.from_function(
                read_source_code, name="read_source_code", description=original.description,
                output_schema=original.output_schema,
            ))
            await server.run_stdio_async(show_banner=False)

        asyncio.run(serve())
    except Exception:
        print("공식 검색 서버를 시작하지 못했습니다. setup 상태를 확인하세요.", file=sys.stderr)
        return 1
    return 0


def configure_codex(root: Path) -> Path:
    target = root / ".codex/config.toml"
    if target.is_symlink() or not target.resolve().is_relative_to(root.resolve()):
        raise SetupError("프로젝트 MCP 설정 경로를 확인하세요.")
    before = target.read_text() if target.exists() else ""
    if "kis-api-search" in tomllib.loads(before).get("mcp_servers", {}):
        raise SetupError("kis-api-search 설정이 이미 있습니다. 기존 설정을 보존했습니다.")
    # Only this server is added; no model, approval, or credential settings are changed.
    entry = (
        '\n[mcp_servers.kis-api-search]\n'
        f'command = {json.dumps(sys.executable)}\n'
        f'args = {json.dumps(["-I", "-B", str(root / "scripts/kis_api_search.py"), "serve"])}\n'
        'env_vars = []\n'
        'startup_timeout_sec = 30\n'
        'tool_timeout_sec = 40\n'
        f'enabled_tools = {json.dumps(list(SEARCH_TOOLS))}\n'
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(before + entry)
    target.chmod(0o600)
    return target


async def probe(root: Path, fetch: bool) -> None:
    # These imports are only available in the dedicated development environment.
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    command, env, cwd = server_command(root)
    params = StdioServerParameters(command=command[0], args=command[1:], env=env, cwd=str(cwd))
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = await session.list_tools()
            if {tool.name for tool in tools.tools} != set(SEARCH_TOOLS):
                raise SetupError("공식 검색 도구 목록이 검토 버전과 다릅니다.")
            for tool, function in (
                ("search_domestic_stock_api", "inquire_balance"),
                ("search_domestic_stock_api", "inquire_daily_ccld"),
                ("search_overseas_stock_api", "price_detail"),
            ):
                result = await session.call_tool(tool, {"function_name": function})
                payload = json.loads(result.content[0].text)
                if result.isError or payload.get("status") != "success" or not any(
                    row.get("function_name") == function for row in payload.get("results", [])
                ):
                    raise SetupError("공식 API 검색 점검에 실패했습니다.")
            invalid = await session.call_tool("read_source_code", {"url_main": "invalid-public-example-url"})
            if json.loads(invalid.content[0].text).get("status") != "error":
                raise SetupError("잘못된 예제 URL 거절을 확인하지 못했습니다.")
            if fetch:
                url = "https://github.com/koreainvestment/open-trading-api/blob/main/examples_llm/domestic_stock/inquire_balance/inquire_balance.py"
                result = await session.call_tool("read_source_code", {"url_main": url})
                # Upstream can wrap a resource error in status=success; check the source itself.
                if result.isError or "def inquire_balance(" not in json.dumps(
                    json.loads(result.content[0].text), ensure_ascii=False
                ):
                    raise SetupError("공식 예제를 가져오지 못했습니다. 검색 기능과 네트워크 상태를 구분해 확인하세요.")
    print(f"MCP 연결·도구 {len(SEARCH_TOOLS)}개·검색 3건·잘못된 URL 거절 확인" + ("·공식 예제 수신 확인" if fetch else ""))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("setup", "serve", "check", "configure-codex", "_probe"))
    parser.add_argument("--source", type=Path, default=ROOT.parent / "koreainvestment-mcp")
    parser.add_argument("--fetch", action="store_true", help="check에서 공개 GitHub 예제 가져오기도 확인")
    args = parser.parse_args(argv)
    try:
        if args.action == "setup":
            prepare_source(ROOT, args.source)
            install_dependencies(ROOT)
            print("고정 버전의 공식 검색 도구와 별도 환경을 준비했습니다.")
        elif args.action == "configure-codex":
            server_command(ROOT)
            configure_codex(ROOT)
            print("프로젝트의 로컬 MCP 설정을 추가했습니다. 키·토큰은 설정하지 않습니다.")
        elif args.action == "serve":
            command, env, cwd = server_command(ROOT)
            os.chdir(cwd)
            os.execve(command[0], command, env)
        elif args.action == "check":
            runtime = validate_source(ROOT)
            python = server_command(ROOT)[0][0]
            completed = subprocess.run(
                [python, "-I", "-B", str(Path(__file__).resolve()), "_probe", *(["--fetch"] if args.fetch else [])],
                env=child_environment(runtime), cwd=ROOT, capture_output=True, text=True, timeout=90,
            )
            if completed.returncode:
                raise SetupError("MCP 연결 점검에 실패했습니다. setup 상태와 네트워크 사용 여부를 확인하세요.")
            print(completed.stdout.strip())
        else:
            awaitable = probe(ROOT, args.fetch)
            asyncio.run(awaitable)
    except SetupError as error:
        print(str(error), file=sys.stderr)
        return 1
    except Exception:
        print("검색 도구 처리에 실패했습니다. 원본 오류·환경값은 출력하지 않습니다.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
