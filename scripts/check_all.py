"""One command runs every check: backend tests (pytest) and frontend tests (Node + jsdom).

    python scripts/check_all.py                 # everything
    python scripts/check_all.py --backend-only
    python scripts/check_all.py --frontend-only

Works on Windows and Linux. Exit code 0 only when everything passes.
Set MEDSCRIBE_TEST_PG_URL (as CI does) to also run the PostgreSQL migration drift test.
"""
import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND = os.path.join(ROOT, "backend")
FRONTEND_TESTS = os.path.join(ROOT, "frontend-tests")


def run(title, cmd, cwd, env=None):
    print(f"\n=== {title}\n$ {' '.join(cmd)}   (in {os.path.relpath(cwd, ROOT) or '.'})", flush=True)
    return subprocess.run(cmd, cwd=cwd, env=env).returncode == 0


def backend():
    env = dict(os.environ)
    env.setdefault("ENVIRONMENT", "test")
    env.setdefault("SECRET_KEY", "check-all-secret-key-not-used-anywhere-else-0123456789")
    env.pop("DATABASE_URL", None)  # tests build their own throw-away database; never touch a real one
    py = sys.executable
    ok = run("Backend: plan fixture for the frontend tests", [py, "scripts/dump_plan_fixture.py"], BACKEND, env)
    ok = run("Backend: pytest", [py, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"], BACKEND, env) and ok
    return ok


def frontend():
    node, npm = shutil.which("node"), shutil.which("npm")
    if not node or not npm:
        print("\n=== Frontend: Node.js 20 or newer is required (node and npm must be on PATH).")
        return False
    if not os.path.isdir(os.path.join(FRONTEND_TESTS, "node_modules", "jsdom")):
        lock = os.path.exists(os.path.join(FRONTEND_TESTS, "package-lock.json"))
        if not run("Frontend: install test dependencies", [npm, "ci" if lock else "install", "--no-audit", "--no-fund"], FRONTEND_TESTS):
            return False
    if not run("Frontend: build pages", [node, "scripts/build.js"], os.path.join(ROOT, "frontend")):
        return False
    return run("Frontend: node --test", [node, "--test"], FRONTEND_TESTS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend-only", action="store_true")
    ap.add_argument("--frontend-only", action="store_true")
    a = ap.parse_args()
    results = {}
    if not a.frontend_only:
        results["backend"] = backend()
    if not a.backend_only:
        results["frontend"] = frontend()
    print("\n=== Summary: " + ", ".join(f"{k} {'OK' if v else 'FAILED'}" for k, v in results.items()))
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())