# Docker

This document describes how to build, push and run the application as a dockerized service.

## Image Structure

The frontend image contains an nginx that serves the UI application.
The backend image contains both the python API and the data collector daemon.

### API and Collector Containers

The backend image can be instantiated as a api container and a data collector daemon container. This is possible using the entrypoints as defined in [backend/Dockerfile](backend/Dockerfile).

## Build and run

```bash
# builds the:
# 1. backend image 'docker.io/thobe/heatpump-stats-backend' tagged as latest
# 2. frontend image 'docker.io/thobe/heatpump-stats-frontend' tagged as latest
make docker.build

# pushes the images to docker.io/thobe/
# maybe a docker login is required first
# The images are pushed with a version tag. The caller is prompted to provide the version tag.
# Per default the current git-tag is suggested.
make docker.push

# Start the whole setup (including the needed infrastructure, such as InfluxDB),
# using the latest locally build images
# The application can be reached at http://localhost:8081
make docker.local.up

# Stop the docker containers that were brought up with docker.local.up
make docker.local.down

# Start the whole setup (including the needed infrastructure, such as InfluxDB),
# using the latest images that where pushed to docker.io/thobe/
# The application can be reached at http://localhost:8081
make docker.prod.up

# Stop the docker containers that were brought up with docker.prod.up
make docker.prod.down
```

## Environment Variables

### Available Environment Variables

| EnvVar                      | Description                                                     | Default       | Container                                   |
| --------------------------- | --------------------------------------------------------------- | ------------- | ------------------------------------------- |
| INFLUXDB_ADMIN_USER         | Username for the InfluxDB admin user                            | admin         | influxdb, backend, collector                |
| INFLUXDB_ADMIN_PASSWORD     | Password for the InfluxDB admin user                            | -             | influxdb, backend, collector                |
| INFLUXDB_ORG                | InfluxDB organization name                                      | -             | influxdb, collector, influx-backup          |
| INFLUXDB_BUCKET_RAW         | InfluxDB bucket for raw data                                    | -             | influxdb, collector, influx-backup          |
| INFLUXDB_BUCKET_DOWNSAMPLED | InfluxDB bucket for downsampled data                            | -             | collector                                   |
| INFLUXDB_TOKEN              | InfluxDB admin token for authentication                         | -             | influxdb, backend, collector, influx-backup |
| INFLUXDB_URL                | URL to the InfluxDB instance                                    | -             | backend, collector                          |
| SQLITE_DB_PATH              | Path to the SQLite database file                                | -             | backend, collector                          |
| VIESSMANN_USER              | Viessmann API username                                          | -             | collector                                   |
| VIESSMANN_PASSWORD          | Viessmann API password                                          | -             | collector                                   |
| VIESSMANN_CLIENT_ID         | Viessmann API client ID                                         | -             | collector                                   |
| VIESSMANN_POLL_INTERVAL     | Polling interval for Viessmann data (seconds)                   | -             | collector                                   |
| VIESSMANN_CONFIG_INTERVAL   | Polling interval for Viessmann config (seconds)                 | -             | collector                                   |
| SHELLY_HOST                 | Hostname/IP of the Shelly power meter                           | -             | collector                                   |
| SHELLY_PASSWORD             | Password for the Shelly device                                  | -             | collector                                   |
| SHELLY_POLL_INTERVAL        | Polling interval for Shelly data (seconds)                      | -             | collector                                   |
| COLLECTOR_MODE              | Mode for the collector daemon                                   | -             | collector                                   |
| NAS_BACKUP_PATH             | Folder on the Docker host where the NAS share is mounted        | `/mnt/nas-backup` | influx-backup (prod)                    |
| BACKUP_SCHEDULE             | Cron expression for the backup                                  | `0 3 * * *`   | influx-backup                               |
| TZ                          | Timezone used for the backup schedule                           | Europe/Berlin | influx-backup                               |

### Local Setup

The environment-variables for the local setup can be provided via .env.docker file.
This file has to be placed at [cmd/local-setup](cmd/local-setup).
One can just use the example file [.env.docker.example](./cmd/local-setup/.env.docker.example), fill the variables and rename it to .env.docker.

### Portainer, Synology, Kubernetes or similar

The environment-variables can be also provided via pure environment variables.

#### Portainer

For portainer one can directly use the [cmd/local-setup/docker-compose.prod.yml](./cmd/local-setup/docker-compose.prod.yml) as stack-definition file.
![portainer-stack.png](./doc/portainer_stack.png)

And provide the environment variables in the "Env" section.
![portainer-env.png](./doc/portainer_env_vars.png)

For the backup, the NAS share has to be made available on the Docker host first, see [Backup](#backup).

## Backup

The `influx-backup` service backs up the complete InfluxDB (all buckets, users and tokens) once per day at 03:00 (`TZ`) using `influx backup`.

- **Target**: In production the backup is written to the NAS share mounted at `NAS_BACKUP_PATH` on the Docker host, into `influxdb/latest/`. Every run replaces this folder, but only after the new backup has been completed.
- **Monitoring**: After every successful backup a `backup_status` heartbeat is written to the raw bucket. The Grafana dashboard "System Health" shows the age of the last successful backup (green < 26 h, orange < 50 h, red otherwise). Failed runs are logged in the container log of `influx-backup`.
- **Mount guard**: A run only starts if the target folder contains the marker file `.nas-backup-target`. If the NAS share is not mounted, the run fails instead of filling the local disk, and the Grafana panel turns orange/red.
- **Manual run**: `docker exec influx-backup influx-backup.sh`

### Prerequisites (production)

The stack runs in an unprivileged Proxmox LXC container, which is not allowed to mount SMB/CIFS shares itself (`mount error(1): Operation not permitted`). Therefore the Proxmox host mounts the share and passes it into the container:

```text
NAS --cifs--> Proxmox host /mnt/nas-heatpump --mp0--> LXC /mnt/nas-backup --bind--> influx-backup /backup
```

1. On the NAS, create the target folder and a dedicated backup user with read/write access to it.
2. On the **Proxmox host** (as root), mount the share. `uid=100000,gid=100000` maps the files to root inside the unprivileged container:

   ```bash
   apt install cifs-utils
   # credentials file with two lines: username=<nas-user> and password=<nas-password>
   nano /root/.smbcredentials-heatpump && chmod 600 /root/.smbcredentials-heatpump
   mkdir -p /mnt/nas-heatpump
   echo '//<nas-ip>/<share>/<folder> /mnt/nas-heatpump cifs credentials=/root/.smbcredentials-heatpump,uid=100000,gid=100000,file_mode=0600,dir_mode=0700,vers=3.1.1,sec=ntlmssp,_netdev,nofail 0 0' >> /etc/fstab
   systemctl daemon-reload && mount /mnt/nas-heatpump
   touch /mnt/nas-heatpump/.nas-backup-target
   ```

3. Still on the Proxmox host, add the folder as mount point to the LXC container running Docker and restart it:

   ```bash
   pct set <CTID> -mp0 /mnt/nas-heatpump,mp=/mnt/nas-backup
   pct reboot <CTID>
   ```

   Inside the container, `ls -a /mnt/nas-backup` must now show `.nas-backup-target`.
4. If the folder inside the container is not `/mnt/nas-backup`, set `NAS_BACKUP_PATH` in the Portainer stack accordingly.
5. Schedule the NAS snapshot/versioning after the backup (e.g. 04:00), so each snapshot captures the latest backup.

If the NAS was not reachable when the Proxmox host booted, the share is missing (the panel turns orange/red and the log reports the missing marker). Mount it on the host with `mount /mnt/nas-heatpump` and restart the LXC container, because mounts made after the container start are not visible inside it.

### Local testing

In the local setup the service is opt-in and writes to `cmd/local-setup/.backup-target` instead of the NAS:

```bash
docker compose --env-file ./cmd/local-setup/.env.docker -f ./cmd/local-setup/docker-compose.local.yml --profile backup up -d influx-backup
docker compose -p local-setup exec influx-backup touch /backup/.nas-backup-target  # once
docker compose -p local-setup exec influx-backup influx-backup.sh
```

### Restore

The backup is restored directly from the NAS share through the `influx-backup` container, which already has the share mounted at `/backup` and the InfluxDB token configured. `--full` restores all buckets, users and tokens, so afterwards the original `INFLUXDB_TOKEN` is valid again and the rest of the stack keeps working unchanged.

1. Deploy the stack with the usual environment variables (on a new machine this creates a fresh, empty InfluxDB). Do this well before the next scheduled backup run (03:00): a run against the empty database would replace `influxdb/latest/` - in that case use the previous version from the NAS versioning.
2. Stop the services that write into InfluxDB:

   ```bash
   docker stop heatpump-collector heatpump-backend
   ```

3. Restore the backup (this overwrites the data in the running InfluxDB):

   ```bash
   docker exec influx-backup sh -c '. /etc/influx-backup.env && influx restore --full /backup/influxdb/latest'
   ```

4. Start the services again and check the dashboards:

   ```bash
   docker start heatpump-backend heatpump-collector
   ```

To restore an older version, copy it from the NAS versioning into a folder on the share (e.g. `influxdb/restore/`) and use that path in step 3.
