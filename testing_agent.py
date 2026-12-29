"""BUG-001 regression runner. Run with --ai for Planner -> Explorer -> Tester."""
import argparse
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT.parent / "BugLab-AI" / "backend"
TEST_NAME = "test_synaptrix_bug001.py"

# Fixed, reviewable Pytest template. No generated Python or shell instructions are run.
TESTS = '''"""BUG-001. Email case must not affect authentication (REQ-AUTH-004)."""
import pytest
from app.seed import SAMPLE_PASSWORD
from tests.conftest import VALID_PASSWORD

def login(client, email, password):
    return client.post("/api/auth/login", json={"email": email, "password": password})

def check_login(response, expected_email):
    assert response.status_code == 200, f"expected 200, got {response.status_code}"
    assert response.json()["access_token"]
    assert response.json()["user"]["email"].casefold() == expected_email.casefold()

def test_control(client, seeded):
    email = "alex.morgan@buglab.test"
    check_login(login(client, email, SAMPLE_PASSWORD), email)

def test_bad_password(client, seeded):
    response = login(client, "alex.morgan@buglab.test", "Wrong!Passw0rd")
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"

@pytest.mark.parametrize("email", ["Maria.Lopez@buglab.test", "maria.lopez@buglab.test"],
                         ids=["original", "lowercase"])
def test_seeded_case(client, seeded, email):
    check_login(login(client, email, SAMPLE_PASSWORD), email)

@pytest.mark.parametrize("email", ["New.User@example.com", "new.user@example.com"],
                         ids=["original", "lowercase"])
def test_registered_case(client, register_user, email):
    created = register_user(email="New.User@example.com")
    assert created.status_code == 201
    response = login(client, email, VALID_PASSWORD)
    check_login(response, email)
    assert response.json()["user"]["id"] == created.json()["id"]
'''


def run_suite(python, folder, target, label):
    report = folder / (label + ".xml")
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "HOME", "USERPROFILE",
        "LOCALAPPDATA", "LANG", "APPDATA", "COMSPEC"}}
    env.update(DATABASE_URL="sqlite://", JWT_SECRET_KEY=secrets.token_hex(32),
               AUTO_SEED="false", BCRYPT_ROUNDS="4", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    result = subprocess.run([str(python), "-I", "-m", "pytest", target,
                             "--tb=short", "--junitxml", report.name],
                            cwd=folder, env=env, capture_output=True, timeout=180,
                            text=True, errors="replace")
    if result.returncode not in (0, 1) or not report.exists():
        raise RuntimeError((result.stdout + result.stderr)[-1400:])
    rows = list(ET.parse(report).iter("testcase"))
    passed = sum(len(r.findall("failure") + r.findall("error") + r.findall("skipped")) == 0
                 for r in rows)
    print(f"{label}: {passed}/{len(rows)} passed", flush=True)
    for row in rows:
        for item in row:
            if item.tag in ("failure", "error", "skipped"):
                print(" ", row.get("name"), item.tag, item.get("message", "")[:110])
    if not rows or any(r.find("error") is not None or r.find("skipped") is not None for r in rows):
        raise RuntimeError("Incomplete test run. Inspect setup before diagnosing BUG-001.")
    return rows


def test_backend(backend):
    backend = Path(backend).resolve()
    python = backend / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        raise FileNotFoundError(f"Missing backend interpreter: {python}. Set up BugLab backend/.venv first.")
    with tempfile.TemporaryDirectory(prefix="synaptrix_") as work:
        folder = Path(work)
        for part in ("app", "tests"):
            for src in (backend / part).rglob("*.py"):
                if not src.resolve().is_relative_to(backend):
                    raise ValueError("Unexpected source path")
                dest = folder / src.relative_to(backend)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
        shutil.copyfile(backend / "pytest.ini", folder / "pytest.ini")
        baseline = run_suite(python, folder, "tests", "Baseline")
        if any(row.find("failure") is not None for row in baseline):
            raise RuntimeError("Baseline failed. Fix setup or inspect existing failures first.")
        target = folder / "tests" / TEST_NAME
        with target.open("x", encoding="utf-8") as out:
            out.write(TESTS)
        rows = run_suite(python, folder, "tests/" + TEST_NAME, "Regression")
        expected = {f"test_{kind}_case[{variant}]" for kind in ("seeded", "registered")
                    for variant in ("original", "lowercase")}
        if {r.get("name") for r in rows} != expected | {"test_control", "test_bad_password"}:
            raise RuntimeError("Unexpected test collection.")
        failures = {r.get("name"): r.find("failure").get("message", "")
                    for r in rows if r.find("failure") is not None}
        if not failures:
            print("GREEN: All six checks passed. BUG-001 was not reproduced.")
            return 0
        if set(failures) <= expected and all("expected 200, got 401" in m for m in failures.values()):
            print("RED: BUG-001 reproduced. Valid logins returned 401. Both controls passed.")
            return 1
        raise RuntimeError("Unexpected failure. Do not classify this as BUG-001 automatically.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ai", action="store_true", help="Run the existing Planner and Explorer first")
    parser.add_argument("--show", action="store_true", help="Print the regression test code only")
    args = parser.parse_args()
    if args.show:
        print(TESTS)
        return 0
    if args.ai:
        from explorer_agent import run, DEFAULT
        result = run(DEFAULT)
        print("Explorer hypothesis:", result["report"])
        evidence = " ".join(result["evidence"])
        if "get_by_email" not in evidence or "LoginRequest" not in evidence:
            raise ValueError("Expected login evidence missing. Review the Explorer output.")
    print("Testing BUG-001 on a temporary copy...", flush=True)
    return test_backend(BACKEND)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"INCONCLUSIVE: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)
