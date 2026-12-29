"""Bounded BUG-001 retry workflow. Only temporary BugLab copies are executed."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import coding_agent as coder
import testing_agent as tester

CASES = {f"test_{kind}_case[{variant}]" for kind in ("registered", "seeded")
         for variant in ("original", "lowercase")}
CONTROLS = {"test_control", "test_bad_password"}
EXTRAS = {"test_duplicate_capitalization", "test_legacy_wrong_password",
          "test_ambiguous_legacy_identity"}
PARTIAL = "registration-only"


def failures(rows):
    return {r.get("name"): r.find("failure").get("message", "") for r in rows
            if r.find("failure") is not None}


def inventory(rows):
    return sorted((r.get("classname", ""), r.get("name", "")) for r in rows)


def diagnose(errors):
    """Never retry unrelated failures or regressions in the negative controls."""
    if not errors or not set(errors) <= CASES | (EXTRAS - {"test_legacy_wrong_password"}):
        raise RuntimeError("Unexpected failure or control regression. Manual review needed.")
    if any(k in CASES and "expected 200, got 401" not in v for k, v in errors.items()):
        raise RuntimeError("Login failure differs from BUG-001. Inspect the test report.")
    reasons = []
    if any(k.startswith("test_seeded_case") for k in errors):
        reasons.append("Legacy mixed-case accounts still fail. Check lookup of stored addresses.")
    if any(k.startswith("test_registered_case") for k in errors):
        reasons.append("New registrations still fail. Compare registration and login normalization.")
    if "test_duplicate_capitalization" in errors:
        reasons.append("Case-variant duplicate detection failed.")
    if "test_ambiguous_legacy_identity" in errors:
        reasons.append("Ambiguous legacy records need a unique login match and duplicate rejection.")
    return " ".join(reasons)


def retry_choice(remaining, reason, ai):
    if not remaining:
        return None
    if not ai:
        return remaining[0]
    from llm import client, MODEL
    schema = {"type": "object", "properties": {
        "choice": {"type": "string", "enum": remaining + ["stop"]}}, "required": ["choice"]}
    result = client.chat(model=MODEL, format=schema, think=False,
        messages=[{"role": "system", "content": "Select an untried SQLite email repair or stop. "
                   "lower normalizes both operands. nocase uses NOCASE equality. "
                   "Both reject ambiguous login and normalize registration. Stop if uncertain."},
                  {"role": "user", "content": reason + " Remaining: " + ", ".join(remaining)}],
        options={"temperature": 0, "num_predict": 80})
    choice = json.loads(result["message"]["content"])["choice"]
    return choice if choice in remaining else None


def run(backend, output, demo=False, ai=False):
    backend = Path(backend).resolve()
    python = backend / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        raise FileNotFoundError(f"Missing BugLab interpreter: {python}")
    with tempfile.TemporaryDirectory(prefix="synaptrix_debug_") as tmp:
        root = Path(tmp)
        clean = root / "clean"
        coder.snapshot(backend, clean)
        original = {p: (clean / p).read_text(encoding="utf-8")
                    for p in (coder.REPO, coder.SERVICE, coder.SCHEMA)}
        before = root / "before"
        shutil.copytree(clean, before)
        base = tester.run_suite(python, before, "tests", "Baseline")
        if len(base) != 42 or failures(base):
            raise RuntimeError("Expected 42 passing baseline tests.")
        (before / coder.REGRESSION).write_text(tester.TESTS, encoding="utf-8")
        red = tester.run_suite(python, before, coder.REGRESSION, "Before")
        errors = failures(red)
        if (len(red) != 6 or {r.get("name") for r in red} != CASES | CONTROLS
                or set(errors) != CASES or any("expected 200, got 401" not in m for m in errors.values())):
            raise RuntimeError("BUG-001 signature missing or already fixed. No patch generated.")

        if demo:
            print("DEMO: first attempt deliberately normalizes new registrations only.")
        choice = PARTIAL if demo else coder.choose(ai)
        remaining = ["lower", "nocase"]
        for attempt in range(1, 4):
            if choice != PARTIAL:
                remaining.remove(choice)
            print(f"Attempt {attempt}: {choice}", flush=True)
            folder = root / f"trial{attempt}"
            shutil.copytree(clean, folder)
            fixed = coder.candidate(original, "lower" if choice == PARTIAL else choice)
            if choice == PARTIAL:
                for p in (coder.REPO, coder.SERVICE):
                    fixed[p] = original[p]
            for p, text in fixed.items():
                (folder / p).write_text(text, encoding="utf-8")
            rows = tester.run_suite(python, folder, "tests", f"Trial{attempt}")
            old = [r for r in rows if not r.get("classname", "").endswith(Path(coder.REGRESSION).stem)]
            added = [r for r in rows if r not in old]
            if (inventory(old) != inventory(base) or len(added) != 9
                    or {r.get("name") for r in added} != CASES | CONTROLS | EXTRAS or failures(old)):
                raise RuntimeError("Test inventory changed or baseline regressed. Stopping.")
            errors = failures(added)
            if not errors:
                if choice == PARTIAL:
                    raise RuntimeError("Unexpected demo result. Partial changes cannot be exported.")
                if any((backend / p).read_text(encoding="utf-8") != text for p, text in original.items()):
                    raise RuntimeError("Source changed during testing. Run again.")
                if (backend / coder.REGRESSION).exists():
                    raise RuntimeError("Regression file already exists.")
                output = Path(output)
                output.mkdir(parents=True, exist_ok=True)
                path = output / ("BUG-001-debug-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".patch")
                with path.open("x", encoding="utf-8", newline="\n") as f:
                    f.write(coder.make_patch(original, fixed))
                print(f"GREEN: 51/51 on attempt {attempt}. Original BugLab unchanged.")
                print("Review patch:", path)
                return path
            reason = diagnose(errors)
            print("Diagnosis:", reason, flush=True)
            choice = retry_choice(remaining, reason, ai)
            if not choice:
                break
        raise RuntimeError("No further approved strategy. No patch exported.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Exercise recovery with a deliberately incomplete first attempt")
    parser.add_argument("--ai", action="store_true", help="Use local Qwen3 for selection. With --demo only retries use Qwen3.")
    args = parser.parse_args()
    try:
        run(tester.BACKEND, tester.ROOT / "patches", args.demo, args.ai)
    except KeyboardInterrupt:
        sys.exit("Cancelled.")
    except Exception as exc:
        sys.exit(f"STOP: {type(exc).__name__}: {exc}")
