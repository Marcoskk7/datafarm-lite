#!/usr/bin/env bash
# Stage wrapper: source the deployment env (including the FYP gateway credentials
# by variable name only) and the server Codex's Node bin dir, then exec the stage.
set -euo pipefail
if [ -n "${ISAAC_ENV:-}" ] && [ -f "$ISAAC_ENV" ]; then
  source "$ISAAC_ENV"
fi
FYP_ENV="${FYP_ENV:-/home/isaac/fyp-bridge/FYP-marcus20220122.env}"
if [ -f "$FYP_ENV" ]; then
  set -a
  . "$FYP_ENV"
  set +a
fi
TAILSCALE_ENV="${TAILSCALE_ENV:-/opt/data/private/isaaclab/tailscale/proxy.env}"
if [ -f "$TAILSCALE_ENV" ]; then
  set -a
  . "$TAILSCALE_ENV"
  set +a
fi
export PATH="/home/isaac/node/bin:${PATH}"
export FYP_PROXY_URL="${FYP_PROXY_URL:-http://127.0.0.1:1055}"
exec "$@"
