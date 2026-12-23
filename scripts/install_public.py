"""Windows bootstrap for an isolated, local-only public installation."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".runtime/public"
INSTALLED = STATE / "installation.json"
PS = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
PY = [sys.executable, "-u"]


def run(args, label, extra=None):
    print(f"\n== {label} ==", flush=True)
    result = subprocess.run(args, env={**os.environ, **(extra or {})}, cwd=ROOT)
    if result.returncode:
        raise SystemExit(f"{label} failed ({result.returncode}). Check the messages above.")


def py(name, *args, extra=None):
    run(PY + ["scripts/" + name + ".py", *args], name, extra)


def live(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def prerequisites():
    for name in ("node.exe", "npm.cmd", "mvn.cmd", "java.exe", "redis-server.exe"):
        if name == "java.exe" and (Path(os.getenv("JAVA_HOME", "")) / "bin/java.exe").is_file():
            continue
        if not shutil.which(name):
            raise SystemExit(f"{name} missing. See README.md for prerequisites, or use -RestoreOnly.")
    from public_database import executable
    executable()


def main():
    os.chdir(ROOT)
    p = argparse.ArgumentParser()
    for name in ("skip-models", "restore-only", "versions", "online", "check-only", "restart-agent"):
        p.add_argument("--" + name, action="store_true")
    p.add_argument("--local", type=Path)
    p.add_argument("--port-offset", type=int, default=0)
    args = p.parse_args()
    if sys.version_info[:2] != (3, 11) or sys.maxsize <= 2**32 or sys.prefix == sys.base_prefix:
        raise SystemExit("Use Python 3.11 x64 inside a new venv.")
    if not str(ROOT).isascii() or " " in str(ROOT) or any(x in str(ROOT) for x in "&!%()"):
        raise SystemExit("Extract into a short ASCII path without spaces, e.g. D:\\FinSight.")
    if not INSTALLED.exists() and ((ROOT / ".env").exists() or (ROOT / "data/chroma_public").exists()):
        if (ROOT / ".env").exists() or not (STATE / "owned").exists():
            raise SystemExit("This directory contains another installation. Use a clean checkout.")
    secret = {k: os.environ.pop(k) for k in ("LLM_API_KEY", "DASHSCOPE_API_KEY") if k in os.environ}
    for key in ("PADDLEOCR_API_TOKEN", "PYTHONPATH", "CHROMA_DB_PATH"):
        os.environ.pop(key, None)
    os.environ["ANONYMIZED_TELEMETRY"] = "False"
    if args.port_offset:
        if not 1 <= args.port_offset <= 30000:
            raise SystemExit("Port offset out of range.")
        os.environ["FINSIGHT_PORT_OFFSET"] = str(args.port_offset)
    if not args.check_only:
        STATE.mkdir(parents=True, exist_ok=True)
        (STATE / "owned").touch()
        lock = sha256((ROOT / "requirements.lock.txt").read_bytes()).hexdigest()
        mark = ROOT / ".venv/public-lock"
        if not mark.exists() or mark.read_text() != lock:
            run(PY + ["-m", "pip", "install", "--retries", "4", "--timeout", "120",
                      "-r", "requirements.lock.txt"], "Python dependencies")
            run(PY + ["-m", "pip", "check"], "Verify Python dependencies")
            mark.write_text(lock)
        if not args.restore_only:
            prerequisites()
            py("public_database", "--config")
        config = json.loads(INSTALLED.read_bytes()) if INSTALLED.exists() else {}
        if args.port_offset and config and config["ports"]["API_PORT"] != 28129 + args.port_offset:
            raise SystemExit("This directory already uses a different set of ports.")
        local = ["--local", str(args.local)] if args.local else []
        ready = STATE / "inputs.ok"
        if not ready.exists():
            if config and live(config["ports"]["API_PORT"]):
                raise SystemExit("Do not write the embedded index while the Python server is running.")
            py("public_assets", "data", *local)
            py("public_assets", "reports", *local)
            py("public_pages")
            py("public_index")
            py("public_audit")
            py("replay_retrieval")
            ready.write_text("v1")
        if not args.skip_models:
            if not (STATE / "bert-recheck.json").exists() or not all(
                (ROOT / "results/bert" / str(seed) / "model.safetensors").is_file()
                for seed in (42, 2026, 3407)
            ) or len(json.loads((STATE / "bert-recheck.json").read_bytes())) != 3:
                py("public_assets", "bert", *local)
                py("verify_public_bert")
        if args.restore_only:
            print("Local inputs, PDF audit and retrieval replay are ready in .runtime/public.")
            return
        if not (ROOT / ".local_runtime/native/package-readiness.json").exists():
            py("prepare-native-packages")
        if not (STATE / "build.ok").exists() or not (ROOT / "frontend/node_modules/vite/bin/vite.js").is_file() or not (
                ROOT / "backend-java/target/finsight-api-3.1.0.jar").is_file():
            run([shutil.which("npm.cmd"), "--prefix", "frontend", "ci", "--no-audit", "--no-fund"], "Vue dependencies")
            run([shutil.which("mvn.cmd"), "-B", "-ntp", "-f", "backend-java/pom.xml", "package"], "Spring Boot")
            (STATE / "build.ok").write_text("v1")
        py("public_database")
        if args.restart_agent:
            run(PS + ["scripts/stop-public-agent.ps1"], "Restart only this installation's agent")
        run(PS + ["scripts/start-course.ps1"], "Local services", secret)
        if not (STATE / "ledger.ok").exists():
            py("public_database")  # add reader grants for tables migrated by Spring
            run(PY + ["-m", "experiments.ledger"], "Load public experiment records")
            (STATE / "ledger.ok").write_text("v1")
    elif not INSTALLED.is_file():
        raise SystemExit("Run the full installation first.")
    cfg = json.loads(INSTALLED.read_bytes())
    py("public_verify", *(["--versions"] if args.versions else []), *(["--online"] if args.online else []))
    if args.online:
        py("course_smoke")
    print("Open http://127.0.0.1:{}/experiments".format(cfg["ports"]["COURSE_UI_PORT"]))
    print("Login: see ADMIN_USERNAME and ADMIN_PASSWORD in the local .env. Never upload it.")


if __name__ == "__main__":
    main()
