#!/usr/bin/env bash
# Railway deploy control for CopyTrader (production).
#
#   scripts/railway_deploy_control.sh status                 read-only: auto-deploy, watch paths, current deployments
#   scripts/railway_deploy_control.sh autodeploy <svc> on|off --yes
#                                                          turn GitHub auto-deploy on/off for one service
#
# <svc> is one of: worker, api, web. Changing a setting needs --yes; `status` never changes anything.
# Check `status` before and after every change: the worker's deployment id must not change.
set -euo pipefail

PROJECT=f195e069-ec81-41ce-8435-0a5a6a59e7c7
ENV=08981b6c-f758-4e88-b303-b9f054728688
# macOS ships bash 3.2 (no associative arrays), so services are looked up with case.
service_id() {
  case $1 in
    worker) echo 62af346e-3151-4998-9376-f28b07cccf23 ;;
    web) echo 4495da63-dae0-4acc-af14-d92dc0c1beb5 ;;
    api) echo b255ebdc-baab-46ef-84fc-ccae82a31a6f ;;
    *) return 1 ;;
  esac
}
service_name() { case $1 in api) echo CopyTrader ;; *) echo "$1" ;; esac; }

status() {
  local svc
  for svc in worker api web; do
    local id; id=$(service_id "$svc")
    local settings deployment
    settings=$(railway api "query { serviceInstanceAutoDeployStatus(projectId: \"$PROJECT\", environmentId: \"$ENV\", serviceId: \"$id\") { enabled } serviceInstance(environmentId: \"$ENV\", serviceId: \"$id\") { watchPatterns } }" |
      python3 -c 'import json,sys; d=json.load(sys.stdin)["data"]; print("auto-deploy", "ON " if d["serviceInstanceAutoDeployStatus"]["enabled"] else "OFF", "| watch paths", d["serviceInstance"]["watchPatterns"] or "none")')
    deployment=$(railway deployment list -s "$(service_name "$svc")" --json |
      python3 -c 'import json,sys; x=json.load(sys.stdin)[0]; print(x["id"], x["status"], (x.get("meta") or {}).get("commitHash", "")[:7] or "cli-upload")')
    printf '%-7s %s | deployment %s\n' "$svc" "$settings" "$deployment"
  done
}

autodeploy() {
  local svc=${1:?service: worker|api|web} state=${2:?on|off} confirm=${3:-}
  local id; id=$(service_id "$svc") || { echo "unknown service: $svc" >&2; exit 2; }
  [[ $state == on || $state == off ]] || { echo "state must be on or off" >&2; exit 2; }
  [[ $confirm == --yes ]] || { echo "refusing without --yes (this changes production)" >&2; exit 2; }
  local enabled=false; [[ $state == on ]] && enabled=true
  echo "before:"; status
  railway api "mutation { serviceInstanceAutoDeployUpdate(input: { projectId: \"$PROJECT\", environmentId: \"$ENV\", serviceId: \"$id\", enabled: $enabled }) { enabled } }"
  echo; echo "after:"; status
}

case ${1:-status} in
  status) status ;;
  autodeploy) shift; autodeploy "$@" ;;
  *) echo "usage: $0 status | autodeploy <worker|api|web> <on|off> --yes" >&2; exit 2 ;;
esac
