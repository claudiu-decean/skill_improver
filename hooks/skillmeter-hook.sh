#!/bin/sh
# Claude Code Stop / SessionEnd hook: record per-item skill telemetry for this session.
# Reads the hook JSON on stdin. Never blocks or fails the session: all errors are swallowed.
# Set SKILLMETER_DISABLE=1 to turn it off; SKILLMETER_HOME to move the store (~/.skill-metrics).
[ -n "$SKILLMETER_DISABLE" ] && exit 0
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG="${SKILLMETER_HOME:-$HOME/.skill-metrics}/hook.log"
mkdir -p "$(dirname "$LOG")" 2>/dev/null
cd "$ROOT" && python3 -s -m skillmeter ingest --hook 2>>"$LOG" || true
exit 0
