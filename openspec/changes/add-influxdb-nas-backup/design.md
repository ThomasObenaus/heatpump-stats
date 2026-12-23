# Design

## Context

- Production runs `cmd/local-setup/docker-compose.prod.yml` as a Portainer stack inside a Proxmox VM. InfluxDB 2.7 (`influxdb` service, volumes `influxdb_data`/`influxdb_config`) is reachable in the stack network at `http://influxdb:8086`; the stack already has the operator token in `INFLUXDB_TOKEN`.
- No VM-level backup exists, so this is the only copy of the data outside the laptop.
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
- *Alternative:* cron on the VM host using `docker exec` — rejected: lives outside the repo/Portainer and is lost on VM rebuild.
- *Alternative:* Proxmox `vzdump` — rejected for now: coarse restore (whole VM), crash-consistent only.
- *Alternative:* custom `thobe/heatpump-stats-backup` image — rejected: would require additions to `cmd/build/docker.mk` and the push pipeline for a few lines of shell.

### D2: Script inlined in the compose file, installed at container start
The entrypoint (`/bin/sh -c`) writes the backup script to `/usr/local/bin/influx-backup.sh`, writes a crontab line `0 3 * * * /usr/local/bin/influx-backup.sh > /proc/1/fd/1 2>&1`, and starts `crond -f`. Script output thus appears in the container log (Portainer). Installing the script as a file allows manual runs via `docker exec influx-backup influx-backup.sh` for testing.
- Compose `$` must be escaped as `$$` inside the inline script.
- busybox `crond` starts jobs with an empty environment, so the entrypoint persists the needed variables (`TZ`, `INFLUX_*`, `INFLUXDB_BUCKET_RAW`) to a root-only env file that the script sources.
- The service uses `init: true`: `crond` as PID 1 ignores SIGTERM (10 s kill on every stop); with Docker's init as PID 1 the container stops immediately and `/proc/1/fd/1` still is the container log.
- The schedule can be overridden with `BACKUP_SCHEDULE` (default `0 3 * * *`), mainly for testing.
- *Alternative:* bind-mounting a script file from the repo — rejected: Portainer git stacks don't reliably support relative bind mounts; the inline form keeps the stack self-contained.
- *Alternative:* `sleep 86400` loop — rejected: drifts with restarts and cannot hit a fixed time of day.

### D3: SMB share as a Docker CIFS volume
```yaml
volumes:
  nas_backup:
    driver: local
    driver_opts:
      type: cifs
      device: "${NAS_BACKUP_SHARE}"          # e.g. //nas.local/backup/heatpump-stats
      o: "username=${NAS_BACKUP_USER},password=${NAS_BACKUP_PASSWORD},uid=0,gid=0,vers=3.0"
```
Mounted at `/backup` in the sidecar. Credentials live only in Portainer env vars / local `.env` files (gitignored).
- Requires `cifs-utils` on the Docker host (the VM), because the mount is performed by the host's Docker daemon.
- Docker evaluates `driver_opts` only when the volume is first created; changing credentials requires removing the volume (`docker volume rm heatpump-stats_nas_backup`) before redeploying.

### D4: Stage-then-swap to keep `latest/` complete
Per run:
1. `rm -rf /backup/influxdb/.incoming && mkdir -p` it.
2. `influx backup /backup/influxdb/.incoming` — on failure: log, exit non-zero, leave `latest/` untouched.
3. Swap: `mv latest .previous` → `mv .incoming latest` → `rm -rf .previous`.
4. Write heartbeat (D5).

The two-rename swap keeps the window without a complete backup minimal and never mixes files of two runs (`influx backup` produces timestamped file names, so writing into the same directory would accumulate files). If the script dies between the renames, the next run self-heals; `.previous` still holds the old backup.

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
`docker-compose.local.yml` gets the same service under `profiles: ["backup"]`, using a plain local bind/volume (`./.backup-target`, gitignored) instead of CIFS, so the flow and the Grafana panel can be tested without a NAS (`docker compose --profile backup up`, then `docker exec ... influx-backup.sh`).

### D8: Restore procedure (documented, not automated)
Restore into a freshly deployed stack: stop collector/backend, then run `influx restore --full /backup/influxdb/latest` inside the running `influx-backup` container, which already has the share mounted and the token configured, over the network against `influxdb`. Copying the files into the InfluxDB container is avoided because `influx backup` writes root-only (0600) files. `--full` restores all buckets, users and tokens, so afterwards the original `INFLUXDB_TOKEN` is valid again (verified even when the fresh instance was set up with a different token) and the rest of the stack works unchanged. Documented in `Docker.md`.

## Risks / Trade-offs

- [busybox `crond` uses the container's timezone; Alpine without `tzdata` ignores `TZ` → runs at 03:00 UTC] → Pass `TZ` and verify at implementation; if `tzdata` is missing, mount `/etc/localtime:ro` from the host, or accept/document UTC.
- [`cifs-utils` missing on VM → stack fails to start the sidecar] → Documented prerequisite; only the sidecar is affected, InfluxDB/collector keep running.
- [NAS unreachable at 03:00 / volume mount stale] → Run fails, `latest/` unchanged, no heartbeat → Grafana panel turns orange/red.
- [NAS snapshot taken during the swap window captures `latest/` missing] → Ask user to schedule NAS snapshots after the backup (e.g. ≥ 04:00); previous NAS versions remain valid.
- [Backup holds the operator token and all data unencrypted on the NAS] → Accepted; the share should be restricted to the backup user.
- [Overwrite-only layout means a silently corrupted backup replaces a good one] → NAS versioning keeps older versions; restore procedure should be tested once after rollout.
- [Inline script in YAML is harder to read/lint] → Keep the script short; `$$` escaping documented in a comment.

## Migration Plan

1. Install `cifs-utils` on the VM; create the target folder and a backup user on the NAS.
2. Add `NAS_BACKUP_SHARE`, `NAS_BACKUP_USER`, `NAS_BACKUP_PASSWORD` to the Portainer stack env.
3. Build/push the Grafana image (dashboard change), redeploy the stack.
4. Trigger a manual run (`docker exec influx-backup influx-backup.sh`), verify `latest/` on the NAS and the Grafana panel.
5. Perform one test restore into a throwaway container.

Rollback: remove the `influx-backup` service and `nas_backup` volume from the stack; no data or schema changes to revert (the `backup_status` measurement can stay).
