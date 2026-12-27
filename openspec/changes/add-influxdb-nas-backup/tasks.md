# Tasks

## 1. Backup sidecar (local setup first)

- [x] 1.1 Add the `influx-backup` service to `cmd/local-setup/docker-compose.local.yml` under `profiles: ["backup"]` (image `influxdb:2.7-alpine`, env `INFLUXDB_TOKEN`, `INFLUXDB_ORG`, `INFLUXDB_BUCKET_RAW`, `TZ`; target `./.backup-target` bind mount at `/backup`) with the inline entrypoint that installs `/usr/local/bin/influx-backup.sh` and a `0 3 * * *` crontab and runs `crond -f` (design D2, D7); add `.backup-target/` to `.gitignore`. Verify: `docker compose -f cmd/local-setup/docker-compose.local.yml --profile backup config` succeeds and the container stays running with `crond` as PID 1.
- [x] 1.2 Implement the backup script: stage into `influxdb/.incoming`, swap to `influxdb/latest` via `.previous`, log start/end/size, exit non-zero on failure (design D4). Verify: `docker exec <container> influx-backup.sh` twice produces a `latest/` containing only the second run's files and no `.incoming`/`.previous` leftovers.
- [x] 1.3 Verify failure handling: stop `influxdb`, run the script manually, and confirm it exits non-zero, logs the error to the container log, and leaves `latest/` unchanged.
- [x] 1.4 Verify scheduling and timezone: check `date` inside the container honours `TZ`; if `tzdata` is missing, apply the mitigation from design (mount `/etc/localtime:ro`) and confirm cron would fire at 03:00 local time (e.g. temporarily set the crontab to the next minute and observe a run in `docker logs`).
- [x] 1.5 Guard against a missing NAS mount: the script fails before writing anything unless `/backup/.nas-backup-target` exists (design D3a). Verify: without the marker a run exits non-zero, logs the reason, writes no files and no heartbeat; with the marker it succeeds.
- [x] 1.6 Make directory cleanup robust on SMB shares: retry `rm -rf` until the folder is gone, since a single `rm -rf` skips entries in larger folders over SMB (design D4). Verify: against an SMB share seeded with 60-file `latest/` and `.previous/` folders, a run leaves only `latest/` with exactly one timestamp.

## 2. Heartbeat and Grafana panel

- [x] 2.1 After a successful swap, write `backup_status,target=nas success=1i,size_bytes=…i,duration_s=…i` to `INFLUXDB_BUCKET_RAW` via `influx write` (design D5); a failed run writes nothing. Verify: Flux query `from(bucket) |> range(start:-1h) |> filter(fn:(r)=>r._measurement=="backup_status")` returns exactly one point per successful run and none after the failure test from 1.3.
- [x] 2.2 Add the "Last successful backup" stat panel to `cmd/local-setup/grafana/provisioning/dashboards/system-health.json` with the Flux query, unit `s`, thresholds 26 h / 50 h and red "no value" mapping (design D6). Verify in the local Grafana (http://localhost:3000): green after a manual run, red with no heartbeat (fresh volume); orange checked by temporarily lowering the threshold or writing a back-dated point.

## 3. Production stack with NAS

- [x] 3.1 Replace the CIFS volume in `cmd/local-setup/docker-compose.prod.yml` with a bind mount `${NAS_BACKUP_PATH:-/mnt/nas-backup}:/backup` (design D3), keeping the inline entrypoint identical to the local file. Verify: `docker compose -f cmd/local-setup/docker-compose.prod.yml config` succeeds without any NAS credential variables, and a run of the prod service against a bind-mounted folder with marker produces `influxdb/latest/`.
- [x] 3.2 Replace the `NAS_BACKUP_SHARE/USER/PASSWORD` variables with `NAS_BACKUP_PATH` in `.env.docker.example` and `Docker.md`, and document the Proxmox setup (host `cifs-utils` + fstab mount with `uid=100000,gid=100000`, `pct set -mp0`, marker file) and the NAS snapshot timing. Verify: the documented variables match the compose files and no NAS credential variable remains (`git grep NAS_BACKUP_PASSWORD`).

## 4. Restore runbook

- [x] 4.1 Document the restore procedure in `Docker.md` (design D8: fresh InfluxDB container, copy `latest/`, `influx restore --full`). Verify by executing it exactly as written against a backup from task 1.2 in a throwaway container and confirming the raw and downsampled buckets contain the backed-up data and the original token works.

## 5. Rollout verification

- [x] 5.1 Deploy to production per the design's migration plan (Proxmox host mount + `mp0` + marker file, rebuild/push the Grafana image via `make docker.build docker.push`, redeploy the stack). Verify: a manual `docker exec influx-backup influx-backup.sh` creates `influxdb/latest/` on the NAS and the Grafana panel turns green; after the next 03:00 the panel shows an age < 24 h.
