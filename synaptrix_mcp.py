"""Local read-only Synaptrix tools. Run without arguments for a client demo."""
import asyncio
from contextlib import redirect_stdout
import hashlib
import json
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP

import explorer_agent as explorer
import review_agent as review

server = FastMCP("Synaptrix", log_level="WARNING")


@server.tool()
def latest_review() -> str:
    """Read the last saved BUG-001 result for the latest patch. Never approve or apply it."""
    retry = "HOLD | Run python review_agent.py to refresh the report."
    try:
        patch = review.latest(review.PATCHES)
        reports = [p for p in review.REPORTS.glob("BUG-001-*.json") if p.is_file()]
        if not reports:
            return retry
        path = max(reports, key=lambda p: (p.stat().st_mtime_ns, p.name))
        if path.is_symlink() or patch.is_symlink():
            return "HOLD | Expected regular files."
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return retry
        if (data.get("patch") != patch.name or
                data.get("sha256") != hashlib.sha256(patch.read_bytes()).hexdigest()):
            return "Patch name or contents changed. " + retry
        if data.get("status") == "HOLD":
            return "HOLD | Inspect reviews/" + path.name
        if (data.get("status") != "READY FOR HUMAN REVIEW" or
                data.get("baseline_passed") != 42 or data.get("passed") != 51 or
                data.get("failed_tests") != []):
            return retry
        return (f"Saved review: READY FOR HUMAN REVIEW | {patch.name}\n"
                "Baseline 42/42 | Patched 51/51 | Patch SHA-256 matches.\n"
                "No tests rerun. Current source not verified. No patch applied.")
    except FileNotFoundError:
        return "HOLD | Check patches/ and reviews/ for BUG-001 files."
    except (OSError, ValueError):
        return retry


@server.tool()
def explorer_evidence() -> str:
    """Return only email/login file and line references from the original BugLab app."""
    try:
        with redirect_stdout(sys.stderr):
            facts = explorer.scan(explorer.APP)
        refs = [line.split()[0] for line in facts]
        return f"{len(refs)} source matches. First {min(8, len(refs))}:\n" + "\n".join(refs[:8])
    except (OSError, SyntaxError, ValueError):
        return "Scan unavailable. Run python explorer_agent.py --scan to diagnose."


async def demo():
    params = StdioServerParameters(command=sys.executable,
                                   args=[str(Path(__file__).resolve()), "--server"])
    async with stdio_client(params) as streams:
        async with ClientSession(*streams) as client:
            await client.initialize()
            names = {tool.name for tool in (await client.list_tools()).tools}
            print("MCP connected |", ", ".join(sorted(names)), flush=True)
            for name in ("latest_review", "explorer_evidence"):
                if name not in names:
                    raise RuntimeError(f"Missing tool {name}")
                result = await client.call_tool(name, arguments={})
                if result.isError:
                    raise RuntimeError(f"{name} failed")
                print("\n" + name)
                for block in result.content:
                    if block.type == "text":
                        print(block.text)


if __name__ == "__main__":
    if sys.argv[1:] == ["--server"]:
        server.run(transport="stdio")
    elif len(sys.argv) == 1:
        asyncio.run(demo())
    else:
        sys.exit("Run python synaptrix_mcp.py")
