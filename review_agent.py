"""Review a Synaptrix BUG-001 patch against the trusted local BugLab checkout."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import coding_agent as c
import testing_agent as t
from debugging_agent import CASES, CONTROLS, EXTRAS, failures, inventory

PATCHES = t.ROOT / "patches"
REPORTS = t.ROOT / "reviews"


def latest(directory):
    files = [f for f in directory.glob("BUG-001-*.patch") if f.is_file()]
    if not files:
        raise FileNotFoundError(f"No BUG-001 patches in {directory}. Run python debugging_agent.py first.")
    return max(files, key=lambda p: (p.stat().st_mtime_ns, p.name))


def review(backend, patch, report):
    backend = Path(backend).resolve()
    python = backend / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    raw = patch.read_bytes()
    report["sha256"] = hashlib.sha256(raw).hexdigest()
    text = raw.decode("utf-8").replace("\r\n", "\n")
    with tempfile.TemporaryDirectory(prefix="synaptrix_review_") as temp:
        root = Path(temp)
        work = root / "backend"
        c.snapshot(backend, work)
        original = {p: (work / p).read_text(encoding="utf-8") for p in (c.REPO, c.SERVICE, c.SCHEMA)}
        # Reject any extra edits, including changes to existing tests, before execution.
        for strategy in ("lower", "nocase"):
            fixed = c.candidate(original, strategy)
            if c.make_patch(original, fixed) == text:
                break
        else:
            raise ValueError("Patch is stale, changed, or outside the two known BUG-001 templates.")
        report.update(strategy=strategy, files=list(fixed))
        print("Matched BUG-001 template:", strategy, flush=True)
        if not python.is_file():
            raise FileNotFoundError(f"Missing backend virtual environment: {python}")
        # A fresh repository keeps git apply independent of any parent Git checkout.
        env = {k: v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
        def git(*args, data=None):
            result = subprocess.run(["git", *args], cwd=root, env=env, input=data,
                                    capture_output=True, timeout=30)
            if result.returncode:
                raise RuntimeError(result.stderr.decode(errors="replace")[:500])
        git("init", "-q")
        git("apply", "--check", "-", data=text.encode())
        base = t.run_suite(python, work, "tests", "Baseline")
        if len(base) != 42 or failures(base):
            raise ValueError("Original suite did not pass all 42 tests.")
        report["baseline_passed"] = len(base)
        git("apply", "-", data=text.encode())
        for p, content in fixed.items():
            if (work / p).read_text(encoding="utf-8") != content:
                raise ValueError(f"Unexpected result after applying {p}")
        rows = t.run_suite(python, work, "tests", "Review")
        old = [r for r in rows if r.get("classname","").split(".")[-1] != Path(c.REGRESSION).stem]
        new = [r for r in rows if r not in old]
        report["failed_tests"] = list(failures(rows))
        if inventory(old) != inventory(base) or len(rows) != 51 or failures(rows) or (
                {r.get("name") for r in new} != CASES | CONTROLS | EXTRAS):
            raise ValueError("Test inventory or results failed review.")
        if patch.read_bytes() != raw or any((backend / p).read_text(encoding="utf-8") != s
                                            for p,s in original.items()):
            raise RuntimeError("Patch or source changed while reviewing. Run again.")
        report.update(status="READY FOR HUMAN REVIEW", passed=len(rows),
                      scope="BUG-001 SQLite ASCII email cases only. No approval or merge.",
                      checks=["Legacy and new account sign-in", "Wrong password rejection",
                              "Duplicate registration", "Ambiguous legacy identities"])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("patch", nargs="?", type=Path, help="Default: newest BUG-001 patch")
    args = ap.parse_args()
    patch = args.patch or latest(PATCHES)
    print("Reviewing:", patch.name)
    report = {"patch": patch.name, "status": "HOLD"}
    try:
        review(t.BACKEND, patch, report)
    except Exception as exc:
        report["reason"] = f"{type(exc).__name__}: {exc}"
        print(report["reason"])
    REPORTS.mkdir(exist_ok=True)
    dest = REPORTS / ("BUG-001-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json")
    with dest.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(report["status"], "| Original BugLab unchanged.")
    print("Report:", dest)
    return int(report["status"] == "HOLD")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, KeyboardInterrupt) as exc:
        sys.exit(f"Review stopped: {exc}")
