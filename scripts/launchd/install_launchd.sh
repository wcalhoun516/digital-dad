#!/bin/bash
# Idempotent installer for digital-dad's own launchd jobs.
#
# The v1 daily product-dev agent (com.calhoun.digitaldad-daily, daily_routine.sh) is
# RETIRED: the fleet v2 agents (com.calhoun.agent-digital-dad-{builder,reviewer,roadmap},
# installed by the fleet repo's scripts/install_fleet.sh) replace it. This installer never
# installs it; uninstall_launchd.sh removes a leftover copy.
#
# What it installs: the weekly job (com.calhoun.digitaldad-weekly), whose trampoline
# runs under the fleet digital-dad lock (via install_weekly.sh). The dashboard has its
# own installer (install_dashboard.sh).
#
# Safe to re-run.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
bash "$SCRIPT_DIR/install_weekly.sh"

cat <<'MSG'

------------------------------------------------------------------------------
ONE-TIME Full Disk Access grant (required — repo is on an external volume):

  System Settings → Privacy & Security → Full Disk Access → enable an entry
  for /bin/bash. To add it: click "+", press Cmd-Shift-G, enter /bin/bash,
  add it, and toggle it on. Without this, scheduled jobs cannot read the
  repo on /Volumes/FamilyWorkDrive when they fire unattended.
------------------------------------------------------------------------------

The v1 daily agent (com.calhoun.digitaldad-daily) is retired; remove a leftover
copy with scripts/launchd/uninstall_launchd.sh. The builder/reviewer/roadmap
agents are fleet v2 jobs: AGENT_RUN_DRY=1 ~/var/fleet/bin/agent-run.sh digital-dad builder
MSG
