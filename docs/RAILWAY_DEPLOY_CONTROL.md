# Railway deploy control

Current configuration, set 2026-11-25. None of these changes triggered a deployment.

| Service | Railway id | Auto-deploy | Watch paths |
|---|---|---|---|
| worker | 62af346e-3151-4998-9376-f28b07cccf23 | on (GitHub `main`) | `/worker/**`, `/backend/**`, `/Dockerfile.worker`, `!/backend/app/routers/**`, `!/backend/app/main.py` |
| CopyTrader (API) | b255ebdc-baab-46ef-84fc-ccae82a31a6f | on (GitHub `main`) | `/backend/**`, `/worker/**`, `/Dockerfile.api` |
| web | 4495da63-dae0-4acc-af14-d92dc0c1beb5 | on (GitHub `main`) | `/frontend/**`, `/Dockerfile.web` |

Project f195e069-ec81-41ce-8435-0a5a6a59e7c7, environment production 08981b6c-f758-4e88-b303-b9f054728688. No CI wait. No `railway.json` / `railway.toml`; Railway stops reading those on 2026-12-01, so don't add one.

## Why the worker paths are broad

The worker image contains all of `backend/`, and the worker imports 26 backend files (models, config, database, the Polymarket adapter and 12 services). Only `backend/app/routers/` and `backend/app/main.py` are API-only. A narrower list would silently stop deploying the worker when it starts importing a new module. A change under `backend/app/services/` therefore restarts the worker, even if only the API uses that file.

## How it was applied (and how to change it)

1. GitHub `main` was synced to production (1a2e050) while auto-deploy was off, so no older commit could deploy.
2. Watch paths were committed with the GraphQL `environmentPatchCommit(environmentId, patch, skipDeploys: true)`. The patch shape is `{"services": {"<id>": {"build": {"watchPatterns": [...]}}}}`. It merges; builder, source and variables were checked unchanged afterwards. Watch paths are not in `serviceInstanceUpdate`.
3. Auto-deploy was turned on with `serviceInstanceAutoDeployUpdate`, one service at a time (web, API, worker). Each was watched for 2 minutes with a cancel ready; none deployed. Turning auto-deploy off deletes the service's GitHub deployment trigger, and turning it on recreates it.

`scripts/railway_deploy_control.sh status` shows auto-deploy, watch paths and the current deployment for each service. `autodeploy <worker|api|web> <on|off> --yes` flips one service and prints the status before and after.

## Verification still owed

Watch paths are compared against the files a push changes; non-matching services get a SKIPPED deployment entry. A community report says Railway's newer build environment (these services use V3) may ignore them. Until a push confirms it, assume any push could deploy all three services. After each push, record which services deployed and which were skipped.
