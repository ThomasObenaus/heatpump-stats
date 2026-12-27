# Backup

The `influx-backup` service backs up the complete InfluxDB (all buckets, users and tokens) once per week on Sunday at 03:00 (`TZ`, schedule configurable via `BACKUP_SCHEDULE`) using `influx backup`.

- **Target**: In production the backup is written to the NAS share mounted at `NAS_BACKUP_PATH` on the Docker host, into `influxdb/latest/`. Every run replaces this folder, but only after the new backup has been completed.
- **Monitoring**: After every successful backup a `backup_status` heartbeat is written to the raw bucket. The Grafana dashboard "System Health" shows the age of the last successful backup (green < 7 d 2 h, orange < 14 d 2 h, red otherwise). Failed runs are logged in the container log of `influx-backup`.
- **Mount guard**: A run only starts if the target folder contains the marker file `.nas-backup-target`. If the NAS share is not mounted, the run fails instead of filling the local disk, and the Grafana panel turns orange/red.
- **Manual run**: `docker exec influx-backup influx-backup.sh`

## Prerequisites (production)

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

## Local testing

In the local setup the service is opt-in and writes to `cmd/local-setup/.backup-target` instead of the NAS:

```bash
docker compose --env-file ./cmd/local-setup/.env.docker -f ./cmd/local-setup/docker-compose.local.yml --profile backup up -d influx-backup
docker compose -p local-setup exec influx-backup touch /backup/.nas-backup-target  # once
docker compose -p local-setup exec influx-backup influx-backup.sh
```

## Restore

The backup is restored directly from the NAS share through the `influx-backup` container, which already has the share mounted at `/backup` and the InfluxDB token configured. `--full` restores all buckets, users and tokens, so afterwards the original `INFLUXDB_TOKEN` is valid again and the rest of the stack keeps working unchanged.

1. Deploy the stack with the usual environment variables (on a new machine this creates a fresh, empty InfluxDB). Do this well before the next scheduled backup run (Sunday 03:00): a run against the empty database would replace `influxdb/latest/` - in that case use the previous version from the NAS versioning.
2. Stop the services that write into InfluxDB:

   ```bash
   docker stop heatpump-collector heatpump-backend
   ```

3. Restore the backup (this overwrites the data in the running InfluxDB):

   ```bash
   docker exec influx-backup sh -c '. /etc/influx-backup.env && unset INFLUX_ORG && influx restore --full /backup/influxdb/latest'
   ```

4. Start the services again and check the dashboards:

   ```bash
   docker start heatpump-backend heatpump-collector
   ```

To restore an older version, copy it from the NAS versioning into a folder on the share (e.g. `influxdb/restore/`) and use that path in step 3.

## Restore test

[docker-compose.restore-test.yml](cmd/local-setup/docker-compose.restore-test.yml) restores the latest backup into an isolated InfluxDB and shows it in Grafana, without touching the production stack. It mounts the NAS folder read-only, uses its own containers and volumes, and runs no collector or backup service.

1. In Portainer, create a new stack named `heatpump-restore-test`) on the same Docker host as production, using `docker-compose.restore-test.yml` as stack file.
2. Set the same environment variables as for the production stack: `INFLUXDB_ADMIN_PASSWORD`, `INFLUXDB_TOKEN`, `INFLUXDB_ORG`, `INFLUXDB_BUCKET_RAW`,`GRAFANA_ADMIN_USER=admin`, `GRAFANA_ADMIN_PASSWORD=admin` .
   Optional:

   | EnvVar                    | Description                                              | Default           |
   | ------------------------- | -------------------------------------------------------- | ----------------- |
   | NAS_BACKUP_PATH           | Folder on the Docker host where the NAS share is mounted | `/mnt/nas-backup` |
   | RESTORE_BACKUP_DIR        | Backup folder below `NAS_BACKUP_PATH` to restore         | `influxdb/latest` |
   | RESTORE_TEST_GRAFANA_PORT | Host port of the test Grafana                            | `3001`            |

3. Deploy the stack, but not on Sunday around 03:00, when the weekly backup replaces `influxdb/latest/`.
4. Check the log of the one-shot container `restore-test-restore` (`docker logs restore-test-restore`). It ends with `RESTORE OK` and shows the buckets, the number of points in the raw bucket and the newest data point per measurement.
5. Open the test Grafana at `http://<docker-host-ip>:3001` (`http://192.168.1.141:3001`) and compare the dashboards with production: the history must be complete up to the backup time. The "Last Successful Backup" panel shows the age of the backup _before_ the restored one, because a backup never contains its own heartbeat.
6. Delete the stack in Portainer, including its volumes.

To test an older version, copy it from the NAS versioning into a folder on the share (e.g. `influxdb/restore/`) and set `RESTORE_BACKUP_DIR=influxdb/restore`.
