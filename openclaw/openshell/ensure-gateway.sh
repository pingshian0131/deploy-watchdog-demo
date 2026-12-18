#!/bin/sh
# Keep the Deploy Watchdog's OpenClaw gateway running inside its OpenShell sandbox.
# Run by a LaunchAgent every 5 minutes; does nothing when everything is up.
export PATH=/opt/homebrew/bin:/usr/bin:/bin
SB=deploy-watchdog
log() { echo "$(date '+%F %T') $*"; }

openshell status >/dev/null 2>&1 || { log "openshell gateway not reachable; skipping"; exit 0; }
phase=$(openshell sandbox list 2>/dev/null | awk -v n="$SB" '$1==n {print $NF}')
case "$phase" in
  Ready) ;;
  "") log "sandbox $SB not found"; exit 1 ;;
  *) log "sandbox $SB is $phase; starting"; openshell sandbox start "$SB" >/dev/null 2>&1; sleep 10 ;;
esac
if openshell sandbox exec -n "$SB" --no-login-shell -- pgrep -f "^node /usr/local/bin/openclaw gateway run" >/dev/null 2>&1; then
  exit 0
fi
log "starting OpenClaw gateway in $SB"
openshell sandbox exec -n "$SB" --no-login-shell -- env HOME=/home/node TMPDIR=/tmp SQLITE_TMPDIR=/tmp \
  sh -c 'cd /home/node && setsid nohup openclaw gateway run >> /home/node/.openclaw/logs/gateway-run.log 2>&1 < /dev/null &'
