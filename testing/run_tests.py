"""Run Qualtrack verification without writing to the operational data directory."""
import argparse
from contextlib import closing
from datetime import datetime
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


def database_snapshot(destination):
    source = ROOT / "data" / "qualtrack.db"
    if source.is_file():
        destination.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=30)) as original:
            with closing(sqlite3.connect(destination / "qualtrack.db")) as copy:
                original.backup(copy)
        return True
    return False


class Report:
    def __init__(self, directory):
        self.directory = directory
        self.stages = []
        directory.mkdir(parents=True, exist_ok=False)

    def skip(self, name, reason, required=True):
        print(f"[SKIP] {name}: {reason}", flush=True)
        self.stages.append({"name": name, "status": "SKIP", "details": reason, "required": required})

    def run(self, name, command, cwd, env, timeout=180):
        print(f"[RUN] {name}", flush=True)
        started = time.monotonic()
        logfile = self.directory / (name + ".log")
        status = "FAIL"
        exit_code = None
        details = ""
        with logfile.open("wb") as log:
            try:
                result = subprocess.run(command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=timeout)
                exit_code = result.returncode
                status = "PASS" if exit_code == 0 else "FAIL"
            except subprocess.TimeoutExpired:
                details = f"Timed out after {timeout} seconds"
            except OSError as exc:
                details = str(exc)
        elapsed = round(time.monotonic() - started, 2)
        self.stages.append({"name": name, "status": status, "seconds": elapsed, "exit_code": exit_code,
                            "details": details, "log": logfile.name, "required": True})
        print(f"[{status}] {name} ({elapsed}s) {details}", flush=True)
        if status == "FAIL":
            print(logfile.read_text(encoding="utf-8", errors="replace")[-4000:], flush=True)
        return status == "PASS"

    def finish(self):
        failed = any(stage["status"] != "PASS" and stage["required"] for stage in self.stages)
        result = {"status": "INCOMPLETE" if failed and not any(s["status"] == "FAIL" for s in self.stages)
                  else "FAIL" if failed else "PASS", "stages": self.stages}
        (self.directory / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        lines = ["# Qualtrack test report", "", f"Overall result **{result['status']}**", "",
                 "| Stage | Status | Duration | Log / details |", "| --- | --- | --- | --- |"]
        for stage in self.stages:
            detail = f"[{stage['log']}]({stage['log']})" if stage.get("log") else stage.get("details", "")
            lines.append(f"| {stage['name']} | {stage['status']} | {stage.get('seconds', '—')} | {detail} |")
        lines.extend(["", "Live model tests require `--live-ai`. Backend coverage, when available, is in `coverage/`. "
                      "Browser screenshots, traces and downloaded test reports are in `browser/`."])
        (self.directory / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Report: {self.directory / 'summary.md'}", flush=True)
        return 1 if failed else 0


def main():
    # Windows consoles may use a legacy code page while Node emits UTF-8 test output.
    sys.stdout.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-ai", action="store_true", help="Also run local Qwen, embedding and OCR smoke tests (requires available GPU).")
    parser.add_argument("--no-snapshot", action="store_true", help="Use only synthetic data, without reading the existing database.")
    parser.add_argument("--quick", action="store_true", help="Run the backend and frontend checks without browser or load tests.")
    args = parser.parse_args()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    report = Report(ROOT / "test-results" / stamp)
    env = dict(os.environ, PYTHONUTF8="1", PYTHONUNBUFFERED="1", QA_QUALTRACK_TASKS_ENABLED="1",
               SCARF_NO_ANALYTICS="1", UNSTRUCTURED_DISABLE_NOTICE="1")
    python = sys.executable
    with tempfile.TemporaryDirectory(prefix="qualtrack-tests-") as folder:
        temp = Path(folder)
        backend_data = temp / "backend-data"
        backend_data.mkdir()
        if not args.no_snapshot:
            try:
                copied = database_snapshot(backend_data)
                print("Backend tests will use a read-only snapshot of the existing database." if copied
                      else "No existing database found; using an empty test data directory.", flush=True)
            except (sqlite3.Error, OSError) as exc:
                report.skip("database_snapshot", str(exc))
        backend_env = dict(env, QA_DATA_DIR=str(backend_data), COVERAGE_FILE=str(report.directory / ".coverage"))
        if importlib.util.find_spec("coverage"):
            report.run("backend", [python, "-m", "coverage", "run", "--branch", "--source=app", "-m",
                                   "unittest", "discover", "-s", "tests", "-v"], BACKEND, backend_env, 300)
            report.run("backend_coverage", [python, "-m", "coverage", "report", "-m"], BACKEND, backend_env)
            report.run("coverage_html", [python, "-m", "coverage", "html", "-d", str(report.directory / "coverage")],
                       BACKEND, backend_env)
        else:
            report.run("backend", [python, "-m", "unittest", "discover", "-s", "tests", "-v"], BACKEND, backend_env, 300)
            report.skip("backend_coverage", "Install requirements-test.txt to enable coverage.")

        node = shutil.which("node")
        if node and (FRONTEND / "node_modules" / "vite").is_dir():
            frontend_tests = sorted(str(path.relative_to(FRONTEND)) for path in (FRONTEND / "tests").glob("*.test.js"))
            report.run("frontend", [node, "--test", "--experimental-test-coverage", *frontend_tests], FRONTEND, env)
            build = temp / "dist"
            built = report.run("production_build", [node, "node_modules/vite/bin/vite.js", "build", "--outDir", str(build)], FRONTEND, env)
        else:
            report.skip("frontend", "Node or frontend dependencies are missing. Run npm ci in frontend.")
            built = False

        if args.quick:
            report.skip("browser_and_load", "Quick mode requested.", required=False)
        elif not built:
            report.skip("browser_and_load", "A successful production build is required.")
        elif not (FRONTEND / "node_modules" / "playwright" / "package.json").is_file():
            report.skip("browser_and_load", "Run npm ci in frontend to install Playwright.")
        else:
            browser_env = dict(env, QA_DATA_DIR=str(temp / "browser-data"), QUALTRACK_TEST_BUILD=str(build),
                               QUALTRACK_TEST_ARTIFACTS=str(report.directory / "browser"),
                               PYTHONPATH=os.pathsep.join((str(BACKEND), str(BACKEND / "tests"))))
            report.run("browser_and_load", [python, str(ROOT / "testing" / "browser_tests.py")], BACKEND, browser_env, 400)

        if args.live_ai:
            live_env = dict(env, QA_DATA_DIR=str(temp / "live-data"), PYTHONPATH=os.pathsep.join((str(BACKEND), str(BACKEND / "tests"))))
            live_env.setdefault("QA_LLM_BASE_URL", "http://127.0.0.1:8082/v1")
            report.run("live_ai", [python, str(ROOT / "testing" / "live_ai_tests.py")], BACKEND, live_env, 600)
        else:
            report.skip("live_ai", "Requires --live-ai and available model runtime resources.", required=False)
    return report.finish()


if __name__ == "__main__":
    sys.exit(main())
