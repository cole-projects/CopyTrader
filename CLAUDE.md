# CopyTrader: working rules

These rules supersede the "Current development instructions" in `CopyTrader.md`. The project is deployed on Railway and the worker trades real money.

## Change workflow (permanent)

1. Make the requested change locally.
2. Run the tests (`.venv/bin/python -m unittest discover -s tests`; `npx tsc --noEmit -p frontend` for the dashboard) and verify the change works.
3. Summarize what changed, which Railway services the push will deploy (see watch paths below), and any risks. Say explicitly if the push would restart the live worker.
4. Ask: "The changes are ready. Do you approve committing and pushing to GitHub?"
5. Only after explicit approval, commit and push to `main`.
6. Railway deploys automatically from `main`. No second approval is needed unless an unexpected risk or configuration change comes up.
7. Verify: the deployments succeeded, the services are healthy, the worker heartbeat continues, and live trading settings are unchanged.

Approval to develop or test is not approval to commit or push. Never change trading settings, positions or risk limits without explicit approval.

## Railway services and watch paths

| Service | Deploys when a push changes | Notes |
|---|---|---|
| worker (live trading) | `/worker/**`, `/backend/**`, `/Dockerfile.worker`, except `/backend/app/routers/**` and `/backend/app/main.py` | A restart pauses copying briefly; orders are deduplicated and the watermark persists |
| CopyTrader (API) | `/backend/**`, `/worker/**`, `/Dockerfile.api` | Also runs the paper forward test and the hourly P&L check |
| web (dashboard) | `/frontend/**`, `/Dockerfile.web` | |

- Changes only to `docs/`, `tests/`, `scripts/` or root files deploy nothing.
- Watch paths were set on 2026-11-25 and are not yet verified in practice. After each push, check which services deployed and which show SKIPPED (`scripts/railway_deploy_control.sh status`).
- Both the API and the worker run `alembic upgrade head` on start. Keep migrations additive.
- Details and history: `docs/RAILWAY_DEPLOY_CONTROL.md`.
