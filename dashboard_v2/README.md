# Synaptrix dashboard v2 | Local BUG-001 deployment
Extract dashboard_v2 beside patch_agent.py, approval_agent.py and orchestrator.py in Synaptrix-AI. Leave frontend and deployments in place. Requires the existing Synaptrix environment, Git and the existing sibling BugLab-AI/backend virtual environment. No Node installation needed to run.

Stop the previous dashboard with Ctrl+C when idle. From Synaptrix-AI in CMD run

    .venv\Scripts\python.exe dashboard_v2\server.py

If FastAPI or Uvicorn is missing, install with

    .venv\Scripts\python.exe -m pip install -r dashboard_v2\requirements.txt

Visit http://127.0.0.1:8765/#Approvals and refresh with Ctrl+F5. Use only on a trusted local machine. No network exposure or port forwarding. Decisions use the current OS username. Dashboard approval records a decision only.

- Applied means the four files match the latest deployment manifest and approval. No action needed. The audit trail shows prior test results.
- Ready or Restored allows application of the latest approved template after a fresh review. Check the diff and target first. Confirmation requires APPLY.
- Rollback requires RESTORE and undoes the fix, including removal of the added regression test. Only the latest matching backup is supported.
- Hold or Locked blocks actions. Check the displayed reason. Do not delete deployments or edit manifests.
- Stop BugLab and close unsaved source edits before either operation. Keep this dashboard running. Never run the CLI concurrently. After a crash inspect the backend and backups before using patch_agent.py recovery.
- Tests use temporary copies and an isolated database. No running service or production database is verified or migrated.
- Review history tracks decisions separately from installed file state. Logs in Agent Monitor are for the latest dashboard action. Backup events are in deployments/<id>/audit.jsonl.

React source in app.jsx, CSS in dist/style.css. For JSX edits run npm ci and npm run build inside dashboard_v2.
