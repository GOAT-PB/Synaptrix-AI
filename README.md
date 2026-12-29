# Synaptrix AI

**A local multi-agent workflow for reproducing, reviewing and repairing a login bug in BugLab AI.**

A user registers as `Maria.Lopez@buglab.test` and later signs in using a different capitalization. BugLab requirement `REQ-AUTH-004` says both spellings must identify the same account. In the original app, valid sign-ins returned HTTP 401.

Synaptrix connects the requirement to source evidence, reproduces the failure, tests a proposed patch on a temporary copy and presents the diff for review. A person separately decides whether to install the approved patch.

| BUG-001 demonstration | Observed result |
| --- | --- |
| Existing test suite | 42 of 42 passed before repair |
| Focused reproduction | 2 of 6 passed before repair. Four valid logins failed |
| Patched suite | 51 of 51 passed, including nine additional checks |
| Independent review | 51 of 51 passed on a fresh copy |
| Installation | 51 of 51 passed using a snapshot of the installed files |
| Live check | Original Maria login returned HTTP 200 and opened the dashboard |

These counts describe a recorded local run. The extra checks cover seeded and newly registered accounts, invalid passwords, duplicate registration and ambiguous legacy records. Separate browser sign-ins using all-lowercase and all-uppercase email variants remain to be documented.

## Architecture

```mermaid
flowchart TD
    UI["React dashboard"] --> API["FastAPI on localhost"]
    API --> O["Python orchestrator"]
    O --> T["Explorer and Tester reproduce BUG-001"]
    T -->|AI mode| P["LangGraph planner and source analysis"]
    D["PDF retrieval via TF-IDF and Qdrant"] --> P
    P --> Q["Qwen3 chooses a strategy or stops"]
    T -->|Offline mode| C["Coding Agent builds a candidate"]
    Q -->|Allowed choice| C
    C --> S["Pytest on a temporary copy"]
    S -->|Eligible failure| B["Debugging Agent"]
    B -->|Remaining strategy| C
    S -->|Pass| R["Reviewer checks a fresh copy"]
    R --> M["Local MCP confirms saved report and patch hash"]
    M --> H{"Human decision"}
    H -->|Reject| X["Record decision and stop"]
    H -->|Approve| A["Record approval"]
    A -->|Separate apply confirmation| I["Verify, back up and install"]
    I --> V["Run tests on installed source snapshot"]
    V -->|Pass| F["Record deployment"]
    V -->|Failure| Z["Attempt restore and verify original bytes"]
```

The six roles are Planner, Explorer, Tester, Coder, Debugger and Reviewer. Python controls the execution order and test gates. Qwen3 selects from two reviewed SQLite comparison templates or abstains. The coding step never runs arbitrary model-generated commands. The workflow currently supports **BUG-001 only**, with a fixed test inventory and ASCII email cases.

## Local setup

Use a trusted checkout with Python 3.11 and Git. The companion BugLab AI project and its sample PDFs are required separately. Keep the two projects beside each other. Use a disposable, unpatched BugLab checkout for a repeatable demonstration.

```text
workspace/
  Synaptrix-AI/
    orchestrator.py
    dashboard_v2/
  BugLab-AI/
    backend/
      app/
      tests/
      requirements.txt
      pytest.ini
    company_docs/
```

In Windows Command Prompt, start in the Synaptrix project root. For a fresh checkout run the following commands once. Reuse existing environments if already configured.

```bat
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
py -3.11 -m venv ..\BugLab-AI\backend\.venv
..\BugLab-AI\backend\.venv\Scripts\python.exe -m pip install -r ..\BugLab-AI\backend\requirements.txt
```

For AI mode, start Ollama locally and install both models.

```bat
ollama pull qwen3:4b
ollama pull nomic-embed-text
```

## Run the demo

```bat
.venv\Scripts\python.exe dashboard_v2\server.py
```

Open [the local dashboard](http://127.0.0.1:8765). The React build is included. Select Qwen3 or Offline, then run the task below.

> BUG-001: Fix the email capitalization issue according to REQ-AUTH-004.

1. Follow the Agent Monitor and inspect the retrieved references in Knowledge Base.
2. Compare the baseline, reproduction and patched test results. Check the diff in Code Review.
3. In Approvals, record an approval or rejection. Approval alone leaves the application unchanged.
4. To install on the disposable checkout, stop the BugLab server, save edits and confirm Apply Patch. Keep the Synaptrix server running.
5. Inspect the backup audit trail. Rollback restores the original bug and removes the added regression test. Use it only when that is intended.

### Command-line alternative

For a deterministic run without Ollama, use the following command instead of launching the workflow from the dashboard.

```bat
.venv\Scripts\python.exe orchestrator.py --offline
```

For AI mode omit `--offline`. Run `approval_agent.py` to inspect and record a decision. After approval, `patch_agent.py` performs a dry run. The optional `--apply` and `--rollback` flags modify the companion checkout after confirmation.

## Verification and limits

- With the configured BugLab backend running on localhost port 8000, run `backend\.venv\Scripts\python.exe scripts\reproduce_bug.py` from the BugLab root. HTTP 200 is the expected result after installation.
- A previously patched checkout cannot reproduce the original failure. Use a separate unpatched copy for another demonstration.
- The dashboard is single-user and local. Keep it on loopback. Use one workflow at a time. Local usernames and file hashes do not provide authenticated signatures.
- Backups contain source code. Keep approvals, reports, databases, vectors and deployments private. If restoration reports a conflict, preserve the backup and inspect local edits.
- The dependency list is a starting point for installation. The recorded tests used an existing environment.

## Technology

Python · LangGraph · Ollama · Qwen3 · Qdrant · scikit-learn · MCP · FastAPI · React · Pytest · SQLite

**Author** · [Praveen Balaji K](https://github.com/GOAT-PB)
