"""Synaptrix BUG-001 orchestrator. Run python orchestrator.py [--offline] [task].
The local Qwen planner runs inside the coding agent after regression confirmation.
Only the existing reviewed templates are tried, always on temporary copies.
"""
import argparse
import asyncio
from datetime import datetime
import hashlib
import json
import re
import sys

import debugging_agent as debugger
import explorer_agent as explorer
import review_agent as reviewer
import testing_agent as tester


async def check_mcp(patch):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=sys.executable,
        args=[str(tester.ROOT / "synaptrix_mcp.py"), "--server"])
    async with stdio_client(params) as streams:
        async with ClientSession(*streams) as client:
            await client.initialize()
            result = await client.call_tool("latest_review", arguments={})
            text = "\n".join(b.text for b in result.content if b.type == "text")
            if result.isError or not text.startswith(
                    f"Saved review: READY FOR HUMAN REVIEW | {patch.name}\n"):
                raise RuntimeError("MCP could not confirm this exact patch. Check reviews/.")
            print("MCP confirmed the saved review and patch hash.")


def supported(task):
    ids = re.findall(r"\bbug-\d+\b", task.lower())
    if ids:
        return set(ids) == {"bug-001"}
    return all(re.search(pattern, task, re.I) for pattern in (
        r"e-?mail", r"log[ -]?in|sign[ -]?in|authenticat",
        r"case|capital|upper|lower"))


def run(task, offline=False):
    if not supported(task):
        raise ValueError("Only BUG-001 (email capitalization at login) is supported.")
    print("[1/4] BUG-001 | Inspecting the original login flow", flush=True)
    facts = explorer.scan(explorer.APP)
    if not all(any(key in line for line in facts) for key in ("get_by_email", "LoginRequest")):
        raise RuntimeError("Expected login evidence missing.")
    print(len(facts), "source matches")
    print("[2/4] Reproduce, select a repair, test and retry if needed", flush=True)
    # coding_agent.choose imports explorer.DEFAULT at call time. Supply the
    # requested task for this CLI run without running the planner twice.
    previous = explorer.DEFAULT
    try:
        explorer.DEFAULT = f"BUG-001 (REQ-AUTH-004): {task}"
        patch = debugger.run(tester.BACKEND, reviewer.PATCHES, demo=False, ai=not offline)
    finally:
        explorer.DEFAULT = previous

    print("[3/4] Independent review on a fresh copy", flush=True)
    report = {"patch": patch.name, "status": "HOLD",
              "mode": "offline" if offline else "local Qwen", "matches": len(facts)}
    reviewer.REPORTS.mkdir(exist_ok=True)
    path = reviewer.REPORTS / datetime.now().strftime("BUG-001-%Y%m%d-%H%M%S-%f.json")
    try:
        reviewer.review(tester.BACKEND, patch, report)
        if (report["status"] != "READY FOR HUMAN REVIEW" or
                report.get("baseline_passed") != 42 or report.get("passed") != 51 or
                report.get("failed_tests") != [] or
                report.get("sha256") != hashlib.sha256(patch.read_bytes()).hexdigest()):
            raise RuntimeError("Review did not confirm this patch.")
    except (Exception, KeyboardInterrupt) as error:
        report.update(status="HOLD", reason=f"{type(error).__name__}: {error}")
        raise
    finally:
        with path.open("x", encoding="utf-8") as out:
            json.dump(report, out, indent=2)
        print("Report:", path, flush=True)

    print("[4/4] Checking the saved review over local MCP", flush=True)
    asyncio.run(asyncio.wait_for(check_mcp(patch), timeout=60))
    print("READY FOR HUMAN REVIEW | 51/51 passed")
    print("Patch:", patch)
    print("No patch applied to BugLab.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", nargs="*", help="BUG-001 or an email case login request")
    parser.add_argument("--offline", action="store_true", help="Skip Qwen and RAG. Use fixed repair strategies.")
    args = parser.parse_args()
    try:
        run(" ".join(args.task).strip() or explorer.DEFAULT, args.offline)
    except KeyboardInterrupt:
        sys.exit("Stopped. No patch applied.")
    except Exception as exc:
        sys.exit(f"HOLD | {type(exc).__name__}: {exc}")
