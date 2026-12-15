"""Lệnh dev cho Windows, macOS, Linux. Makefile gọi file này. Chỉ dùng thư viện chuẩn."""

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
sys.path.insert(0, str(BACKEND))

from core.config import BACKEND_PORT, CASES, FRONTEND_PORT, HOST, venv_python  # noqa: E402


def call(command: list, cwd: Path) -> int:
    print(f"\n$ {' '.join(map(str, command))}", flush=True)
    return subprocess.run([str(c) for c in command], cwd=cwd).returncode


def check(command: list, cwd: Path) -> None:
    if code := call(command, cwd):
        sys.exit(code)


def python_of(owner: Path) -> Path:
    python = venv_python(owner)
    if not python.exists():
        sys.exit(f"Chưa có {python.relative_to(ROOT)}. Chạy make setup hoặc make setup-case N=...")
    return python


def npm() -> str:
    return shutil.which("npm") or sys.exit("Chưa cài Node.js 22")


# --- setup ---


def setup_venv(owner: Path) -> None:
    if sys.version_info[:2] != (3, 11):
        sys.exit(f"Cần Python 3.11, đang là {sys.version.split()[0]}. Dùng make PYTHON=...")
    python = venv_python(owner)
    if not python.exists():
        check([sys.executable, "-m", "venv", owner / ".venv"], ROOT)
    pip = [python, "-m", "pip", "install", "--disable-pip-version-check", "-q"]
    check([*pip, "-r", owner / "requirements.txt"], ROOT)


def setup_backend() -> None:
    setup_venv(BACKEND)


def setup_frontend() -> None:
    check([npm(), "ci"], FRONTEND)


def setup() -> None:
    npm()  # báo thiếu Node trước khi mất công cài Python
    setup_backend()
    for case in CASES.values():
        setup_venv(case.dir)
    setup_frontend()


# --- run ---


def case_service(n: int) -> tuple[str, int, list, Path]:
    case = CASES[n]
    command = [python_of(case.dir), "-m", "core.worker"]
    command += ["--case-dir", case.dir, "--port", case.port]
    return f"case {n}", case.port, command, BACKEND


def backend_service() -> tuple[str, int, list, Path]:
    command = [python_of(BACKEND), "-m", "uvicorn", "--factory", "api.main:create_app"]
    return "backend", BACKEND_PORT, [*command, "--host", HOST, "--port", BACKEND_PORT], BACKEND


def frontend_service() -> tuple[str, int, list, Path]:
    vite = FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite.exists():
        sys.exit("Chưa cài frontend. Chạy make setup")
    return "frontend", FRONTEND_PORT, [shutil.which("node"), vite], FRONTEND


def port_in_use(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, port)) == 0


def stop(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":  # python trong venv là launcher, phải dừng cả tiến trình con
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()


def serve(services: list[tuple[str, int, list, Path]]) -> None:
    """Chạy nhiều service. Một service chết thì báo và để các service còn lại chạy tiếp."""
    if busy := [f"{name}: cổng {port}" for name, port, _, _ in services if port_in_use(port)]:
        sys.exit("Cổng đang có chương trình khác dùng. " + "; ".join(busy))
    # SIGTERM (CI, docker stop) dọn dẹp giống Ctrl+C
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    env = os.environ | {"BACKEND_PORT": str(BACKEND_PORT), "FRONTEND_PORT": str(FRONTEND_PORT)}
    running = {}
    try:
        for name, port, command, cwd in services:
            running[name] = subprocess.Popen([str(c) for c in command], cwd=cwd, env=env)
            print(f"{name:9} http://{HOST}:{port}", flush=True)
        while running:
            for name, process in list(running.items()):
                if process.poll() is not None:
                    print(f"!! {name} đã dừng (mã {process.returncode})", flush=True)
                    del running[name]
            time.sleep(0.5)
        sys.exit(1)
    except KeyboardInterrupt:
        pass
    finally:
        for process in running.values():
            stop(process)


# --- test, lint ---


def report(results: dict[str, int]) -> None:
    print("\n" + "\n".join(f"{'OK ' if c == 0 else 'LỖI'} {name}" for name, c in results.items()))
    sys.exit(any(results.values()))


def test_case(n: int) -> int:
    case = CASES[n]
    paths = [f"cases/{case.dir_name}/tests", "tests/contract"]
    return call([python_of(case.dir), "-m", "pytest", "-q", *paths, "--case", n], BACKEND)


def test_platform() -> int:
    return call([python_of(BACKEND), "-m", "pytest", "-q", "tests/platform"], BACKEND)


def test_e2e() -> int:
    return call([python_of(BACKEND), "-m", "pytest", "-q", "tests/e2e"], BACKEND)


def test() -> None:
    results = {"nền tảng": test_platform()}
    results |= {f"case {n}": test_case(n) for n in CASES}
    results["end-to-end"] = test_e2e()
    report(results)


def lint_backend() -> int:
    ruff = [python_of(BACKEND), "-m", "ruff"]
    config = ["--config", BACKEND / "pyproject.toml", BACKEND, ROOT / "scripts"]
    return call([*ruff, "check", *config], ROOT) | call([*ruff, "format", "--check", *config], ROOT)


def lint_frontend() -> int:
    return call([npm(), "run", "lint"], FRONTEND)


def format_code() -> int:
    ruff = [python_of(BACKEND), "-m", "ruff"]
    config = ["--config", BACKEND / "pyproject.toml", BACKEND, ROOT / "scripts"]
    formatted = call([*ruff, "format", *config], ROOT)
    return formatted | call([*ruff, "check", "--fix", *config], ROOT)


def gen_api() -> None:
    check([python_of(BACKEND), "-m", "api.openapi"], BACKEND)
    check([npm(), "run", "gen:api"], FRONTEND)


def run_eval(n: int) -> None:
    check([python_of(CASES[n].dir), "-m", "eval.run", "--case", n], BACKEND)


COMMANDS = {
    "setup": setup,
    "setup-backend": setup_backend,
    "setup-frontend": setup_frontend,
    "run": lambda: serve([*map(case_service, CASES), backend_service(), frontend_service()]),
    "run-backend": lambda: serve([backend_service()]),
    "run-frontend": lambda: serve([frontend_service()]),
    "test": test,
    "test-platform": lambda: sys.exit(test_platform()),
    "test-e2e": lambda: sys.exit(test_e2e()),
    "lint": lambda: report({"backend": lint_backend(), "frontend": lint_frontend()}),
    "lint-backend": lambda: sys.exit(lint_backend()),
    "format": lambda: sys.exit(format_code()),
    "gen-api": gen_api,
}
CASE_COMMANDS = {
    "setup-case": lambda n: setup_venv(CASES[n].dir),
    "run-case": lambda n: serve([case_service(n)]),
    "test-case": lambda n: sys.exit(test_case(n)),
    "eval": run_eval,
}


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=[*COMMANDS, *CASE_COMMANDS])
    parser.add_argument("case", nargs="?", help="1, 2 hoặc 3")
    args = parser.parse_args()
    if args.command in COMMANDS:
        COMMANDS[args.command]()
    elif args.case in {str(n) for n in CASES}:
        CASE_COMMANDS[args.command](int(args.case))
    else:
        sys.exit(f"Thiếu hoặc sai số case. Ví dụ: make {args.command} N=1")


if __name__ == "__main__":
    main()
