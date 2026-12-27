# Local Setup

This document describes how to run the application locally.

## Build and run

1. Start the infrastructure services: `make infra.up`
2. Start the backend collector daemon: `make backend.daemon.prod`
3. Start the backend API: `make backend.api.run`
4. Start the frontend: `make frontend.ui.serve`
5. Open The frontend in the browser at http://localhost:5173
6. (optional) Open Grafana at http://localhost:3000

### Details

#### Infrastructure Services

```bash
# starts the surrounding infrastructure that is just used bit not developed:
# InfluxDB
# Grafana
make infra.up

# stops the surrounding infrastructure
make infra.down
```

#### Backend Collector Daemon

```bash
# starts the backend (daemon collector) that collects the data from the heatpump
# a) Using a production configuration (real shelly and real heatpump)
make backend.daemon.prod

# b) Using a development configuration (mock shelly and mock heatpump)
make backend.daemon.mock

# c) Using a simulation configuration (mock shelly and mock heatpump with simulation data)
make backend.daemon.sim
```

#### Backend API

```bash
# starts the backend API that serves the data to the frontend
make backend.api.run
```

#### Frontend

```bash
# starts the frontend
make frontend.ui.serve
```

## Secrets and Environment Variables

The environment-variables for the local setup can be provided via .env file.
This file has to be placed at [cmd/local-setup](cmd/local-setup).
One can just use the example file [.env.example](./cmd/local-setup/.env.example), fill the variables and rename it to .env.

## Electricity Prices

The cost panels of the Grafana "Heat Pump Overview" dashboard price each day's energy with the electricity price valid on that day.
Prices are managed on the **Settings** page of the frontend: add a new price with the date it is valid from, or correct the price of an existing entry (also past ones; past costs are recalculated).
The prices are stored in InfluxDB (measurement `electricity_tariff` in the raw bucket) and are included in the backup.

After the first deployment of this feature, enter the existing prices once on the Settings page, starting with a date on or before the first day with power data.
Until a price exists for every day of the current year, the cost panels show "No data".

### Timezone

A price is valid from 00:00 local time. The local time is defined twice and both values must match:

- `TZ` of the `backend` service (default `Europe/Berlin`, see [docker-compose.prod.yml](./cmd/local-setup/docker-compose.prod.yml))
- the hidden `timezone` variable of the Grafana "Heat Pump Overview" dashboard (default `Europe/Berlin`, see [overview.json](./cmd/local-setup/grafana/provisioning/dashboards/overview.json))

Set the timezone once before entering prices. Changing it later shifts the stored price boundaries; re-enter the prices afterwards.

### Removing a wrongly dated price

Entries cannot be deleted or moved to another date through the UI. To remove an entry, delete its point in InfluxDB. The point's timestamp is 00:00 local time of the entry's date in UTC (e.g. `2026-03-04` in Europe/Berlin is `2026-03-03T23:00:00Z`):

```bash
docker exec influxdb influx delete --bucket heatpump_raw \
  --start 2026-03-03T23:00:00Z --stop 2026-03-03T23:00:01Z \
  --predicate '_measurement="electricity_tariff"'
```
