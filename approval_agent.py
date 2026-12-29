"""Local BUG-001 human review. Records a decision only. Never applies code."""
import getpass
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def latest(folder, suffix):
    directory = ROOT / folder
    if directory.resolve() != directory:
        raise ValueError(f"Expected a local {folder} directory.")
    files = list(directory.glob("BUG-001-*." + suffix))
    if not files:
        raise ValueError(f"No matching files in {folder}. Run orchestrator.py first.")
    path = max(files, key=lambda p: (p.stat().st_mtime_ns, p.name))
    if not path.is_file() or path.is_symlink():
        raise ValueError("Expected a regular file.")
    return path


def load_review():
    report = latest("reviews", "json")
    patch = latest("patches", "patch")
    raw = report.read_bytes()
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("status") != "READY FOR HUMAN REVIEW":
        raise ValueError("Latest report is not ready for human review.")
    if (data.get("passed") != 51 or data.get("baseline_passed") != 42
            or data.get("failed_tests") != []):
        raise ValueError("Expected 42 baseline and 51 patched passes with zero failures.")
    content = patch.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    if not content.strip() or data.get("patch") != patch.name or data.get("sha256") != digest:
        raise ValueError("Patch and review do not match. Run the orchestrator again.")
    return report, patch, raw, content, digest


def display(text):
    return "".join(c if c.isprintable() or c in "\n\t" else ascii(c)[1:-1] for c in text)


def main():
    snapshot = load_review()
    report, patch, raw, content, digest = snapshot
    log = ROOT / "approvals"
    if log.resolve() != log:
        raise ValueError("Expected a local approvals directory.")
    dest = log / report.name
    print("SYNAPTRIX | BUG-001 | Human review")
    print("Patch:", display(patch.name))
    print("Report:", display(report.name))
    print("SHA-256:", digest)
    print("Saved tests: baseline 42/42 | patched 51/51")
    print("This step does not rerun tests, verify current source or apply changes.")
    if dest.exists():
        print("Decision file already exists. No overwrite:", dest)
        return
    if input("Enter V to view the full patch or press Enter to exit: ").strip().upper() != "V":
        return
    print("\n--- Proposed changes ---")
    print(display(content.decode("utf-8").replace("\r\n", "\n")))
    print("--- End of patch ---")
    action = input("Type APPROVE or REJECT. Enter to cancel: ").strip().upper()
    if action not in ("APPROVE", "REJECT"):
        print("Cancelled. No decision recorded.")
        return
    note = input("Review note (optional): ").strip()
    record = dict(issue="BUG-001", decision={"APPROVE":"APPROVED", "REJECT":"REJECTED"}[action],
                  reviewer=getpass.getuser(), note=note, patch=patch.name, sha256=digest,
                  report=report.name, report_sha256=hashlib.sha256(raw).hexdigest(),
                  timestamp_utc=datetime.now(timezone.utc).isoformat(), applied=False)
    if load_review() != snapshot:
        raise ValueError("Review changed during inspection. Start again.")
    log.mkdir(exist_ok=True)
    if log.resolve() != log:
        raise ValueError("Unexpected approvals directory.")
    with dest.open("x", encoding="utf-8") as out:
        json.dump(record, out, indent=2)
    print(record["decision"], "| Decision saved:", dest)
    print("No patch applied to BugLab.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("Interrupted. Check approvals/ for any saved decision.")
    except (OSError, ValueError) as exc:
        sys.exit(f"HOLD | {exc}")
