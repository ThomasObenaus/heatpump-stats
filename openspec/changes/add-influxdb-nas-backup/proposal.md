# Proposal

## Why

All heat pump and Shelly metrics live only in the InfluxDB container volume on a single laptop (Proxmox VM → Docker/Portainer). There is no VM-level or application-level backup, so a disk failure or broken volume would lose the entire metric history. A versioning NAS is available on the local network and should hold a regularly refreshed copy.

## What Changes

- Add a backup sidecar service to the production compose stack that runs `influx backup` against the InfluxDB service once per day (03:00).
- Write each backup to an SMB share on the NAS, mounted as a Docker CIFS volume; credentials come from environment variables (Portainer), never from the repository.
- Keep exactly one current backup (`influxdb/latest/`) on the share; it is replaced only after a new backup completed successfully. Historical versions are the NAS's responsibility (NAS snapshots/versioning).
- After each successful backup, record a heartbeat data point in InfluxDB.
- Add a Grafana panel to the provisioned "System Health" dashboard that shows the age of the last successful backup and turns orange/red when backups are overdue.
- Make the sidecar available in the local compose setup for testing against a local folder instead of the NAS.
- Document configuration (new env vars, `cifs-utils` on the Docker host) and a restore procedure.

Out of scope: backing up the SQLite configuration history and Grafana data; backup retention/rotation inside the application; off-site backups.

## Capabilities

### New Capabilities
- `metrics-backup`: Scheduled backup of the InfluxDB metric data to an external network share, including integrity of the stored backup, monitoring of backup freshness, and restorability.

### Modified Capabilities
<!-- none -->

## Impact

- `cmd/local-setup/docker-compose.prod.yml`: new `influx-backup` service and CIFS-backed volume.
- `cmd/local-setup/docker-compose.local.yml`: same service, opt-in (compose profile), targeting a local folder.
- `cmd/local-setup/.env.example`, `.env.docker.example`: new NAS/backup environment variables.
- `cmd/local-setup/grafana/provisioning/dashboards/system-health.json`: new "Last successful backup" stat panel.
- Docs (`Docker.md`, Portainer section): setup prerequisites, env vars, restore runbook.
- No new custom Docker image; uses the official `influxdb:2.7-alpine` image. No backend/frontend code changes.
- Host prerequisite: `cifs-utils` installed on the Docker host VM; NAS snapshot schedule should run after 03:00.
