# Design

## Context

- Production runs `cmd/local-setup/docker-compose.prod.yml` as a Portainer stack inside an **unprivileged Proxmox LXC container**. InfluxDB 2.7 (`influxdb` service, volumes `influxdb_data`/`influxdb_config`) is reachable in the stack network at `http://influxdb:8086`; the stack already has the operator token in `INFLUXDB_TOKEN`.
- No Proxmox-level backup exists, so this is the only copy of the data outside the laptop.
- The NAS exposes the target folder via SMB and handles versioning (snapshots) itself.
- Grafana dashboards are provisioned from `cmd/local-setup/grafana/provisioning/dashboards/` (baked into the `heatpump-stats-grafana` image) and query the raw bucket via the `${bucket}` variable using Flux.

Requirements: see `specs/metrics-backup/spec.md`.

## Goals / Non-Goals

**Goals:**
- Zero-maintenance, self-contained backup that is deployed together with the stack.
- No new custom image and no changes to the build/push pipeline.

**Non-Goals:**
- Retention, rotation or encryption of backups (NAS concern).
- Alerting beyond the Grafana panel (e.g. email/push notifications).
- Point-in-time restore finer than the daily backup.

## Decisions

### D1: Sidecar service based on the official `influxdb:2.7-alpine` image
A new compose service `influx-backup` uses `influxdb:2.7-alpine` only for its bundled `influx` CLI and busybox `crond`; it does not run `influxd`. It talks to the existing InfluxDB over the network (`influx backup --host http://influxdb:8086 --token $INFLUXDB_TOKEN`), so it never touches the InfluxDB volumes directly.
- *Alternative:* cron in the LXC using `docker exec` — rejected: lives outside the repo/Portainer and is lost on container rebuild.
- *Alternative:* Proxmox `vzdump` — rejected for now: coarse restore (whole container), crash-consistent only.
- *Alternative:* custom `thobe/heatpump-stats-backup` image — rejected: would require additions to `cmd/build/docker.mk` and the push pipeline for a few lines of shell.

### D2: Script inlined in the compose file, installed at container start
The entrypoint (`/bin/sh -c`) writes the backup script to `/usr/local/bin/influx-backup.sh`, writes a crontab line `0 3 * * * /usr/local/bin/influx-backup.sh > /proc/1/fd/1 2>&1`, and starts `crond -f`. Script output thus appears in the container log (Portainer). Installing the script as a file allows manual runs via `docker exec influx-backup influx-backup.sh` for testing.
- Compose `$` must be escaped as `$$` inside the inline script.
- busybox `crond` starts jobs with an empty environment, so the entrypoint persists the needed variables (`TZ`, `INFLUX_*`, `INFLUXDB_BUCKET_RAW`) to a root-only env file that the script sources.
- The service uses `init: true`: `crond` as PID 1 ignores SIGTERM (10 s kill on every stop); with Docker's init as PID 1 the container stops immediately and `/proc/1/fd/1` still is the container log.
- The schedule can be overridden with `BACKUP_SCHEDULE` (default `0 3 * * *`), mainly for testing.
- *Alternative:* bind-mounting a script file from the repo — rejected: Portainer git stacks don't reliably support relative bind mounts; the inline form keeps the stack self-contained.
- *Alternative:* `sleep 86400` loop — rejected: drifts with restarts and cannot hit a fixed time of day.

### D3: NAS share mounted on the Proxmox host, passed in via bind mounts
```
NAS --cifs--> Proxmox host /mnt/nas-heatpump --pct mp0--> LXC /mnt/nas-backup --bind--> influx-backup /backup
```
The Docker host is an unprivileged LXC container. The kernel allows CIFS mounts only with `CAP_SYS_ADMIN` in the initial user namespace, so neither a Docker CIFS volume nor a manual `mount -t cifs` works inside it (verified: `mount error(1): Operation not permitted`). Therefore:
- The Proxmox host mounts the share via `/etc/fstab` (credentials file on the host, `uid=100000,gid=100000` so that root inside the unprivileged container owns the files).
- `pct set <CTID> -mp0 /mnt/nas-heatpump,mp=/mnt/nas-backup` exposes it to the LXC.
- The compose service bind-mounts `${NAS_BACKUP_PATH:-/mnt/nas-backup}:/backup`. The stack holds no NAS credentials.
- *Alternative:* Docker CIFS volume (`driver_opts type=cifs`) — rejected: impossible in an unprivileged LXC (was the original design).
- *Alternative:* upload via `smbclient` from the sidecar — rejected: needs a custom image or package install at start, and the safe swap would have to be scripted as remote SMB operations.
- *Alternative:* privileged LXC — rejected: requires converting the container and weakens isolation.

### D3a: Marker file guards against a missing mount
If the host mount is missing (NAS down at boot, `nofail`, mount appearing only after the LXC started — bind mounts do not propagate later mounts), `/backup` is an empty local directory and backups would silently land on the local disk while the panel stays green. The script therefore requires the marker file `/backup/.nas-backup-target`, created once on the NAS share; without it the run fails before writing anything (no heartbeat → panel turns orange/red).

### D4: Stage-then-swap to keep `latest/` complete
Per run:
1. `rm -rf /backup/influxdb/.incoming && mkdir -p` it.
2. `influx backup /backup/influxdb/.incoming` — on failure: log, exit non-zero, leave `latest/` untouched.
3. Swap: `mv latest .previous` → `mv .incoming latest` → `rm -rf .previous`.
4. Write heartbeat (D5).

The two-rename swap keeps the window without a complete backup minimal and never mixes files of two runs (`influx backup` produces timestamped file names, so writing into the same directory would accumulate files). If the script dies between the renames, the next run self-heals; `.previous` still holds the old backup.

Directories are removed with a retry loop (up to 5 × `rm -rf`, 1 s apart): over SMB, a single `rm -rf` skips entries in folders with more than ~40 files (directory enumeration continues incorrectly after deletions), leaving a non-empty folder (observed in production with 58 files, reproduced locally with Samba). A failed cleanup before the backup aborts the run; a failed cleanup of `.previous` after a successful swap only logs a warning and is retried on the next run.

### D5: Heartbeat as an InfluxDB point in the raw bucket
After the swap: `influx write --bucket $INFLUXDB_BUCKET_RAW` with line protocol
`backup_status,target=nas success=1i,size_bytes=<du -sb>i,duration_s=<n>i` (timestamp = now).
Stored in the raw bucket so the existing Grafana datasource/`${bucket}` variable can read it without extra configuration. Only successful runs write a point; failure shows up as growing age.
- *Alternative:* writing failures too (`success=0`) — not needed for the age panel; can be added later.
- Consequence: a backup never contains its own heartbeat; harmless.

### D6: Grafana stat panel "Last successful backup"
Added to `system-health.json`. Flux:
```
import "array"
last_backup = from(bucket: "${bucket}")
  |> range(start: -30d)
  |> filter(fn: (r) => r._measurement == "backup_status" and r._field == "success")
  |> last()
  |> map(fn: (r) => ({ _time: r._time, _value: float(v: uint(v: now()) - uint(v: r._time)) / 1000000000.0 }))
union(tables: [last_backup, array.from(rows: [{_time: now(), _value: 2592000.0}])])
  |> group()
  |> min()
```
Unit `dtdurations` with `decimals: 1` (e.g. "1 day, 6 hours"), thresholds: base green, 93600 s (26 h) orange, 180000 s (50 h) red. A Grafana "no data" result would be colored with the base (green) threshold, so the query unions a 30-day sentinel instead; a range value mapping (≥ 30 d) renders it as red "never / > 30 d". The query uses a fixed range independent of the dashboard time picker.

### D7: Local setup via compose profile
`docker-compose.local.yml` gets the same service under `profiles: ["backup"]`, using a plain local bind/volume (`./.backup-target`, gitignored) instead of the NAS, so the flow and the Grafana panel can be tested without a NAS (`docker compose --profile backup up`, then `docker exec ... influx-backup.sh`).

### D8: Restore procedure (documented, not automated)
Restore into a freshly deployed stack: stop collector/backend, then run `influx restore --full /backup/influxdb/latest` inside the running `influx-backup` container, which already has the share mounted and the token configured, over the network against `influxdb`. Copying the files into the InfluxDB container is avoided because `influx backup` writes root-only (0600) files. `--full` restores all buckets, users and tokens, so afterwards the original `INFLUXDB_TOKEN` is valid again (verified even when the fresh instance was set up with a different token) and the rest of the stack works unchanged. Documented in `Docker.md`.

## Risks / Trade-offs

- [busybox `crond` uses the container's timezone; Alpine without `tzdata` ignores `TZ` → runs at 03:00 UTC] → Pass `TZ` and verify at implementation; if `tzdata` is missing, mount `/etc/localtime:ro` from the host, or accept/document UTC.
- [Host CIFS mount missing or not visible in the LXC] → Marker file guard (D3a): run fails, no heartbeat, Grafana panel turns orange/red.
- [Setup spans three layers (Proxmox host, LXC, stack)] → Step-by-step instructions in `Docker.md`.
- [NAS unreachable at 03:00 / volume mount stale] → Run fails, `latest/` unchanged, no heartbeat → Grafana panel turns orange/red.
- [NAS snapshot taken during the swap window captures `latest/` missing] → Ask user to schedule NAS snapshots after the backup (e.g. ≥ 04:00); previous NAS versions remain valid.
- [Backup holds the operator token and all data unencrypted on the NAS] → Accepted; the share should be restricted to the backup user.
- [Overwrite-only layout means a silently corrupted backup replaces a good one] → NAS versioning keeps older versions; restore procedure should be tested once after rollout.
- [Inline script in YAML is harder to read/lint] → Keep the script short; `$$` escaping documented in a comment.

## Migration Plan

1. Create the target folder and a backup user on the NAS.
2. On the Proxmox host: install `cifs-utils`, mount the share via fstab, add it to the LXC as `mp0`, create the marker file; optionally set `NAS_BACKUP_PATH` in the Portainer stack env.
3. Build/push the Grafana image (dashboard change), redeploy the stack.
4. Trigger a manual run (`docker exec influx-backup influx-backup.sh`), verify `latest/` on the NAS and the Grafana panel.
5. Perform one test restore into a throwaway container.

Rollback: remove the `influx-backup` service from the stack (and optionally `mp0` / the fstab entry); no data or schema changes to revert (the `backup_status` measurement can stay).
