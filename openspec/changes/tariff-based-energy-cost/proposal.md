# Proposal

## Why

The "This Year's Cost" and "Average Monthly Cost" panels on the Grafana "Heat Pump Overview" dashboard multiply all energy consumed this year by a single price (`price_per_kwh` dashboard variable, 35.71 ct/kWh). The electricity price changed on 2026-03-04 (35.71 ct/kWh until 2026-03-03, 26.57 ct/kWh from 2026-03-04) and will change again, so the shown costs are wrong for any year that spans a price change. Prices can currently only be changed by editing the dashboard, and there is no record of which price applied when.

## What Changes

- Introduce an electricity price history: each entry is a price in ct/kWh that is valid from a calendar date (local time) until the day before the next entry.
- Store the price history in InfluxDB so that Grafana can use it directly.
- Add authenticated API endpoints to list price entries, add a new entry (rejected if the date already exists), and correct the price of an existing entry (including past entries). Entries cannot be deleted and their date cannot be changed.
- Add a "Settings" page to the frontend with an "Add new price" form and a price table with inline price correction (derived "Valid until" column, "current" marker, warning that correcting a past price changes past costs).
- Change the cost panels on the "Heat Pump Overview" dashboard to price each day's energy with the price valid on that day, with days and the year boundary in local time.
- Change "Average Monthly Cost" to year-to-date cost divided by the number of months elapsed this year, instead of divided by 12.
- **BREAKING** (dashboard): remove the `price_per_kwh` dashboard variable; prices are taken only from the price history. Fix the stale panel description ("0.40 €/kWh") and the duplicated "Cost Cost" title.

## Capabilities

### New Capabilities
- `electricity-tariffs`: Managing the history of electricity prices (ct/kWh with valid-from date) through the API and the frontend Settings page.
- `energy-cost`: Calculating and showing the electricity cost of the heat pump on the Grafana overview dashboard from the consumed energy and the price history.

### Modified Capabilities
<!-- none -->

## Impact

- **Backend**: InfluxDB adapter and repository port (new tariff read/write), reporting service, FastAPI app (`/api/tariffs` endpoints and schemas), tests.
- **Frontend**: new Settings page, route and sidebar navigation entry, types.
- **Grafana**: `cmd/local-setup/grafana/provisioning/dashboards/overview.json` cost panels and templating; requires rebuilding the Grafana image.
- **Deployment**: the `backend` service needs `TZ` in `docker-compose.local.yml` and `docker-compose.prod.yml` (it currently falls back to UTC). After deployment the existing prices must be entered once through the Settings page.
- **Data**: new InfluxDB measurement `electricity_tariff` in the raw bucket (infinite retention, already included in the backup).
