# metrics-backup Specification

## Purpose

Protects the collected heat pump and power meter metrics against data loss by regularly copying a restorable InfluxDB backup to an external network share, and makes the freshness of that backup visible.

## Requirements

### Requirement: Scheduled weekly backup
The system SHALL create a full backup of the InfluxDB metric data once per week on Sunday at 03:00 local time (`TZ`), without stopping or interrupting metric collection.

#### Scenario: Backup runs on schedule
- **WHEN** the stack is running and the local time reaches Sunday 03:00
- **THEN** a full InfluxDB backup is created
- **AND** the collector keeps writing metrics during the backup

#### Scenario: Stack restarted before schedule
- **GIVEN** the backup service was restarted on Sunday at 02:00
- **WHEN** the local time reaches Sunday 03:00
- **THEN** the backup runs as scheduled

### Requirement: Backup stored on network share
The system SHALL store the backup in a target folder that the host provides as a mounted NAS share; the folder path inside the Docker host is configurable via an environment variable. NAS credentials MUST NOT be stored in the repository or in the stack configuration.

#### Scenario: Backup written to NAS
- **WHEN** a backup completes successfully
- **THEN** the backup files are present in the `influxdb/latest/` folder of the NAS share

#### Scenario: No credentials in the stack
- **WHEN** the stack is deployed with the NAS share mounted by the host
- **THEN** the stack only needs the target folder path and no NAS credential appears in committed files or stack environment variables

### Requirement: Missing backup target detected
A backup run SHALL only write to the target folder if it contains a marker file identifying it as the NAS backup target. Without the marker, the run MUST fail without writing backup files or a heartbeat.

#### Scenario: NAS share not mounted
- **GIVEN** the NAS share is not mounted on the host, so the target folder is an empty local directory
- **WHEN** a backup run starts
- **THEN** the run fails with an error in the backup service log
- **AND** no backup files and no heartbeat are written

### Requirement: Single complete current backup
The share SHALL contain exactly one current backup in `influxdb/latest/`. It MUST only be replaced after a new backup completed successfully, and MUST never contain a mix of files from different backup runs.

#### Scenario: Successful run replaces previous backup
- **GIVEN** `influxdb/latest/` contains the backup from the previous day
- **WHEN** a new backup completes successfully
- **THEN** `influxdb/latest/` contains only the files of the new backup

#### Scenario: Failed run keeps previous backup
- **GIVEN** `influxdb/latest/` contains a complete backup
- **WHEN** a new backup fails (e.g. InfluxDB or the share is unreachable)
- **THEN** `influxdb/latest/` remains unchanged
- **AND** the failure is reported in the backup service log

### Requirement: Backup freshness heartbeat
After every successful backup, the system SHALL record a heartbeat data point in InfluxDB containing the completion time. Failed backups MUST NOT record a heartbeat.

#### Scenario: Heartbeat on success
- **WHEN** a backup completes and is stored as the current backup
- **THEN** a heartbeat data point with the completion time is written to InfluxDB

#### Scenario: No heartbeat on failure
- **WHEN** a backup run fails
- **THEN** no heartbeat data point is written

### Requirement: Backup age visible in Grafana
The provisioned "System Health" Grafana dashboard SHALL show the age of the last successful backup, colored green when younger than 7 days and 2 hours, orange when younger than 14 days and 2 hours, and red otherwise.

#### Scenario: Recent backup
- **WHEN** the last successful backup finished 5 hours ago
- **THEN** the panel shows an age of about 5 hours in green

#### Scenario: One backup missed
- **WHEN** the last successful backup finished 9 days ago
- **THEN** the panel shows the age in orange

#### Scenario: Backups failing or never run
- **WHEN** the last successful backup is older than 14 days and 2 hours or no heartbeat exists
- **THEN** the panel is shown in red

### Requirement: Restorable backup
A backup stored in `influxdb/latest/` SHALL be restorable into a fresh InfluxDB instance using a documented procedure, recovering all buckets of the organization.

#### Scenario: Restore into empty instance
- **GIVEN** a fresh InfluxDB container and a copy of `influxdb/latest/`
- **WHEN** the documented restore procedure is executed
- **THEN** the raw and downsampled buckets contain the metrics up to the backup time
