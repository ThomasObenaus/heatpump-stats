# Design

## Context

See proposal.md for motivation and specs/ for the required behavior.

Current state that shapes the approach:

- Cost is calculated only in Flux in `cmd/local-setup/grafana/provisioning/dashboards/overview.json` (panels "Average Monthly Cost Cost (€)" and "This Year's Cost (€)"), using `integral(unit: 1h)` over `power_meter.power_watts` since `date.truncate(t: now(), unit: 1y)` (UTC) and the textbox variable `price_per_kwh`.
- Grafana's only datasource is InfluxDB 2.7. The provisioned dashboards are baked into the `heatpump-stats-grafana` image.
- The backend is hexagonal: ports in `ports/`, the `InfluxDBAdapter` (raw bucket `heatpump_raw`, infinite retention, included in the weekly backup), services, and the FastAPI app in `entrypoints/api/main.py` with JWT-protected `/api/*` routes and services injected via `dependencies.py`.
- `InfluxDBAdapter._write` and `_query` log and swallow all errors (`_query` returns `[]`).
- The `backend` service in the compose files does not set `TZ`; `settings.TZ` defaults to `UTC`. Only the `influx-backup` service sets `TZ=${TZ:-Europe/Berlin}`.
- The frontend is React + Tailwind and calls the API with `axios` (auth header set globally in `AuthContext`). The Changelog page already uses an inline-edit pattern (pencil, ✓/✕). There is no frontend test runner; only `npm run lint` and `npm run build`.

## Goals / Non-Goals

**Goals:**
- A single source of truth for prices that both the API and Grafana read.
- Cost totals that update immediately when a price is added or corrected, without any recalculation or backfill job.

**Non-Goals:**
- Deleting price entries or moving an entry to another date (a wrongly dated entry must be removed manually in InfluxDB).
- Time-of-day tariffs, base fees, or other cost components.
- Showing cost in the frontend dashboard or other Grafana dashboards.
- Logging price changes to the changelog.

## Decisions

### D1: Store prices in InfluxDB, measurement `electricity_tariff`
One point per entry in the raw bucket: no tags, field `price_ct_per_kwh` (float), timestamp = 00:00 local time (`settings.TZ`) of `valid_from`, converted to UTC.
- Writing the same timestamp again overwrites the field value. This is how a price is corrected, with no delete API.
- Grafana can join prices with energy in a single Flux query.
- *Alternative*: SQLite (where config and changelog live). Rejected because Grafana has no SQLite datasource, so prices would have to be duplicated into InfluxDB.

### D2: Dedicated tariff port, service and API dependency
- Add a `TariffRepositoryPort` (`list_tariffs()`, `save_tariff(tariff)`), implemented by `InfluxDBAdapter`.
- Add a `TariffService` in `services/tariffs.py` with `list()`, `add(tariff)` (raises `TariffAlreadyExistsError`) and `update_price(valid_from, price)` (raises `TariffNotFoundError`), injected via `dependencies.get_tariff_service`.
- The domain model `Tariff(valid_from: date, price_ct_per_kwh: float)` lives in `domain/tariff.py`.
- `ReportingService` stays read-only reporting.
- *Alternative*: add the tariff methods to `ReportingService`/`RepositoryPort`. Rejected because it mixes concerns and inflates the existing mocks.

### D3: Tariff adapter methods raise instead of swallowing errors
The new methods use the InfluxDB client directly rather than `_write`/`_query`. Failures are raised as `TariffStorageError`, which the API maps to 503. Reusing the swallowing helpers would turn a failed save into a 201 and an outage into an empty list.

### D4: Existence checks in the service (read, then write)
`add` and `update_price` first list the entries to decide between 409/404 and writing.
- This is not atomic, which is acceptable for a single-user app. The worst case of a race is the same as an overwrite.
- Listing reads all entries with `range(start: 0, stop: 2200-01-01T00:00:00Z)`. The explicit stop is needed because `range()` otherwise ends at `now()`, which would hide future-dated prices. There will only ever be a handful of entries.

### D5: API shape and validation via Pydantic
- `GET /api/tariffs` → `List[TariffResponse]`
- `POST /api/tariffs` (`CreateTariffRequest`) → 201 `TariffResponse`
- `PUT /api/tariffs/{valid_from}` (`UpdateTariffRequest`) → 200 `TariffResponse`

`valid_from: date` and `price_ct_per_kwh: float = Field(gt=0)` give 422 on invalid input for free, including the path parameter.

### D6: Daily pricing in Flux with a hidden `timezone` dashboard variable
Both cost panels share the same query shape:

```
option location = timezone.location(name: "${timezone}")
start   = date.truncate(t: now(), unit: 1y)                      // local Jan 1
energy  = power_meter.power_watts since start
          |> aggregateWindow(every: 1d, fn: integral(unit: 1h)/1000, timeSrc: "_start")  // kWh per local day
prices  = electricity_tariff.price_ct_per_kwh, range(start: 0)
union(energy, prices) |> pivot by _time |> sort(_time)
  |> fill(column: "price", usePrevious: true)                     // price valid on each day
  |> filter(energy rows) |> map(cost = kWh * price / 100)
  |> reduce(sum cost, count rows with energy > 0 and null price)
  |> drop the result row if missing > 0                           // panel shows "No data"
```

"Average Monthly Cost" divides the sum by `date.month(t: now())`.

`timezone` is a hidden constant dashboard variable (default `Europe/Berlin`), because provisioned dashboard JSON cannot read container environment variables.
- *Alternative*: a per-point price lookup on raw data. Rejected because daily granularity is exact for day-based tariffs and much cheaper.
- *Alternative*: compute cost in the backend and write it to InfluxDB. Rejected because corrections would need a backfill.

### D7: Frontend Settings page (option A)
- `pages/Settings.tsx` with an "Add new price" card and a price table, reusing the Changelog inline-edit pattern.
- "Valid until" and "current" are derived client-side from the sorted list.
- Prices are displayed with `Intl.NumberFormat('de-DE', {minimumFractionDigits: 2, maximumFractionDigits: 2})` and entered via `<input type="number" step="0.01" min="0.01">`, so the browser handles the locale decimal separator. They are sent as JSON numbers.
- A 409 from POST is shown inline at the form; 422 and 503 errors are shown inline at the form or row.
- Route `/settings` inside `ProtectedRoute`, plus a sidebar entry in `Layout.tsx`. Types go in `types/index.ts`.

## Risks / Trade-offs

- **The `timezone` variable and the backend `TZ` can diverge**, shifting price boundaries by the UTC offset. → Document both in LocalSetup.md and default both to `Europe/Berlin`. Add `TZ=${TZ:-Europe/Berlin}` to the `backend` service in both compose files.
- **Changing `TZ` after entries exist** moves stored midnights to a different local time. → Documented as "set TZ once". Entries can be corrected by re-entering them.
- **A wrongly dated entry cannot be removed from the UI.** → Accepted (non-goal). Document the manual `influx delete` command in LocalSetup.md.
- **The `fill(usePrevious)` join is the most complex Flux in the project.** → Verify it against the spec scenarios (price change inside the year, missing price) with test data in the local stack before shipping.
- **Removing the `price_per_kwh` variable** breaks any bookmarked URLs that use `var-price_per_kwh`. → Acceptable, since the variable is then ignored.

## Migration Plan

1. Deploy the new backend, frontend and Grafana images with `TZ` set for the backend.
2. On the Settings page, enter 35,71 ct/kWh valid from the first day with power data (or earlier) and 26,57 ct/kWh valid from 2026-03-04.
3. Check that the cost panels show values. Until step 2 is done, they show "No data" (by design).
4. **Rollback:** redeploy the previous images. The `electricity_tariff` points are harmless and can stay.
