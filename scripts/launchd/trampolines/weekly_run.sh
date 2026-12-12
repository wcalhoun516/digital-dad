#!/bin/bash
# Trampoline for the digital-dad WEEKLY cron (scrape / analyze / dashboard).
#
# launchd invokes a COPY of this script staged on the SYSTEM DISK
# (~/digital-dad-launchers/weekly_run.sh) — never a path on the external
# volume. This matters for two reasons:
#   1. The job can start before /Volumes/FamilyWorkDrive mounts; it then waits.
#   2. The plist's StandardOut/ErrorPath stay on /tmp. The previous weekly plist
#      pointed those at .../digital-dad/data/cron/launchd.{out,err}; when the job
#      fired while the volume was unmounted, launchd recreated
#      /Volumes/FamilyWorkDrive as a real directory on the boot disk to hold the
#      log. That squatter bumped the real volume to "FamilyWorkDrive 1" on the
#      next mount, breaking every absolute path on the drive. See the icedge
#      repo's docs/gotchas.md for the full post-mortem.
#
# Manual run:   bash ~/digital-dad-launchers/weekly_run.sh
#
# Requires: /bin/bash has Full Disk Access (System Settings → Privacy &
# Security → Full Disk Access), since the repo lives on an external volume.

set -u

PROJECT_ROOT="${DIGITAL_DAD_ROOT:-/Volumes/FamilyWorkDrive/development/digital-dad}"
VOLUME_ROOT="/Volumes/FamilyWorkDrive"
MOUNT_WAIT_SECONDS=90

# launchd gives a minimal PATH; rebuild a useful one.
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

# Wait for the external volume to mount.
waited=0
while [ ! -d "$VOLUME_ROOT" ] || [ ! -d "$PROJECT_ROOT" ]; do
  if [ "$waited" -ge "$MOUNT_WAIT_SECONDS" ]; then
    echo "ERROR: $PROJECT_ROOT not available after ${MOUNT_WAIT_SECONDS}s — volume not mounted?" >&2
    exit 1
  fi
  sleep 3
  waited=$((waited + 3))
done

cd "$PROJECT_ROOT" || { echo "ERROR: cannot cd to $PROJECT_ROOT" >&2; exit 1; }

# Hand off to the real on-volume runner, which owns its own logging into
# data/cron/weekly.log.
#
# It runs under the fleet per-project lock ($HOME/var/fleet/state/digital-dad.lock,
# shared with the daily routine's fleet merges/deploys and the nightly backup), so a
# deploy or fast-forward never lands mid-run. No `exec`: this shell must hold the lock
# until the runner returns. If the lock is not free within 7200 s the run is NOT done
# unlocked: it logs "lock timeout" and exits 75. If the fleet lock library is not
# installed yet (install order), the runner runs unlocked as before, with a WARN and
# one deduped fleet ALERT (lock-lib-missing-digital-dad).
FLEET_LOCK_LIB="$HOME/var/fleet/lib/fleet-lock.sh"
LOCK_TIMEOUT=7200
WEEKLY_LOG="$PROJECT_ROOT/data/cron/weekly.log"
RAN=0
run_weekly() {
  RAN=1
  /bin/bash "$PROJECT_ROOT/bin/weekly_run.sh"
}

STATUS=0
if [ -r "$FLEET_LOCK_LIB" ] && . "$FLEET_LOCK_LIB"; then
  with_project_lock digital-dad "$LOCK_TIMEOUT" run_weekly || STATUS=$?
  if [ "$STATUS" = 75 ] && [ "$RAN" = 0 ]; then
    msg="lock timeout: digital-dad lock not acquired within ${LOCK_TIMEOUT}s — weekly run skipped $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "$msg" >&2
    mkdir -p "$(dirname "$WEEKLY_LOG")" && echo "$msg" >> "$WEEKLY_LOG"
    exit 75
  fi
else
  echo "WARN: $FLEET_LOCK_LIB missing — running without the fleet lock" >&2
  FLEET_ALERT_SH="$HOME/var/fleet/bin/fleet-alert.sh"
  if [ -f "$FLEET_ALERT_SH" ]; then
    echo "weekly_run.sh: $FLEET_LOCK_LIB is missing, so the digital-dad weekly job runs without the fleet project lock. Re-run the fleet installer (scripts/install_fleet.sh)." \
      | /bin/bash "$FLEET_ALERT_SH" --kind ALERT --dedup lock-lib-missing-digital-dad "digital-dad: fleet lock library missing" >/dev/null 2>&1 || true
  fi
  run_weekly || STATUS=$?
fi
exit "$STATUS"
