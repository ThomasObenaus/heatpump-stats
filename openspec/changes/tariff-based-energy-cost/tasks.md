# Tasks

## 1. Domain and storage

- [x] 1.1 Add `Tariff` (`valid_from: date`, `price_ct_per_kwh: float > 0`) and the errors `TariffAlreadyExistsError`, `TariffNotFoundError`, `TariffStorageError` in `backend/heatpump_stats/domain/tariff.py`; verify with `make backend.code-quality`
- [x] 1.2 Add `TariffRepositoryPort` (`list_tariffs`, `save_tariff`) to `backend/heatpump_stats/ports/repository.py`; verify with `make backend.code-quality`
- [x] 1.3 Implement `list_tariffs`/`save_tariff` in `InfluxDBAdapter`: measurement `electricity_tariff`, field `price_ct_per_kwh`, timestamp = local midnight (`settings.TZ`) of `valid_from` in UTC, list via `range(start: 0, stop: 2200-01-01T00:00:00Z)` (future-dated entries included) sorted ascending, client errors raised as `TariffStorageError` (do not reuse `_write`/`_query`). Add tests in `backend/tests/adapters/test_influxdb.py` for timestamp conversion (Europe/Berlin, including a DST date), round trip to `date`, and error propagation; verify with `make backend.test.unit`

## 2. Service and API

- [x] 2.1 Implement `TariffService` in `backend/heatpump_stats/services/tariffs.py` (`list`, `add` with 409 semantics, `update_price` with 404 semantics). Add `backend/tests/services/test_tariffs.py` covering add new, add duplicate, update existing past entry, and update unknown; verify with `make backend.test.unit`
- [x] 2.2 Add `TariffResponse`, `CreateTariffRequest`, `UpdateTariffRequest` (`price_ct_per_kwh: float = Field(gt=0)`) to `entrypoints/api/schemas.py`. Wire `TariffService` in `main.py` lifespan and add `dependencies.get_tariff_service`; verify with `make backend.code-quality`
- [x] 2.3 Add `GET /api/tariffs`, `POST /api/tariffs` (201/409), and `PUT /api/tariffs/{valid_from}` (200/404) with auth, mapping `TariffStorageError` to 503. Add tests in `backend/tests/entrypoints/api/test_data_endpoints.py` for each spec scenario: ordering, empty list, 201, 409, past correction, 404, 422 for price 0 and for "2026-02-30", 401 without token, and 503 on list and save; verify with `make backend.test.unit`

## 3. Deployment configuration

- [x] 3.1 Add `TZ=${TZ:-Europe/Berlin}` to the `backend` service in `cmd/local-setup/docker-compose.local.yml` and `docker-compose.prod.yml`; verify with `docker compose -f cmd/local-setup/docker-compose.prod.yml config` that the backend service has `TZ`
- [x] 3.2 Document in `LocalSetup.md`: price management via the Settings page, `TZ` and the Grafana `timezone` variable must match (set once), the manual `influx delete` command for a wrongly dated entry, and the post-deploy step to enter the existing prices; verify the documented `influx delete` command removes a test entry in the local stack

## 4. Frontend Settings page

- [x] 4.1 Add a `Tariff` type to `frontend/src/types/index.ts` and a helper that derives "Valid until" and "current" from the sorted list; verify with `npm run lint` in `frontend/`
- [x] 4.2 Create `frontend/src/pages/Settings.tsx` with the price table (Valid from, Valid until, Price in `de-DE` format with 2 decimals, "current" badge), the empty state, a loading spinner, and an error box styled like Changelog; verify with `npm run build`
- [x] 4.3 Add the "Add new price" card (labelled `type="date"` and `type="number" step="0.01" min="0.01"` fields, unit ct/kWh) posting to `/api/tariffs`, refreshing the table, and showing 409 ("price exists for this date, correct it in the table"), 422 and 503 messages inline; verify with `npm run build`
- [x] 4.4 Add inline price editing per row (pencil with `aria-label`, ✓/✕, Enter saves, Escape cancels, date read-only) calling `PUT /api/tariffs/{valid_from}`, with the past-cost warning for rows whose period has started; verify with `npm run lint && npm run build`
- [x] 4.5 Register route `/settings` in `App.tsx` inside `ProtectedRoute` and add a "Settings" nav item in `Layout.tsx`; verify with `npm run build` and manually against the local stack (`make docker.local.up`) that adding, duplicate rejection, correcting, and cancelling behave as in the spec scenarios

## 5. Grafana cost panels

- [x] 5.1 In `cmd/local-setup/grafana/provisioning/dashboards/overview.json`, replace the `price_per_kwh` variable with a hidden constant variable `timezone` (`Europe/Berlin`); verify the JSON is valid with `python3 -m json.tool`
- [x] 5.2 Rewrite the "This Year's Cost (€)" query per design D6 (local-time year start, daily kWh, `fill(usePrevious)` price join, no value when a day lacks a price) and update its description to refer to the Settings price history; verify in local Grafana that the result matches a manual calculation from test data
- [x] 5.3 Rewrite "Average Monthly Cost (€)" with the same query divided by `date.month(t: now())`, rename it from "Average Monthly Cost Cost (€)", and update its description; verify in local Grafana that it equals the yearly cost divided by the current month number

## 6. Integration check

- [x] 6.1 In the local stack, write test power data around a price change (for example a constant 1 kW across 2026-03-03 and 2026-03-04 with prices 35.71/26.57). Verify that both panels match the spec scenarios, that correcting the past price via the Settings page changes the panels on refresh, and that deleting the earliest price makes the panels show "No data"
