# Spec Delta

## Purpose

Lets the user maintain the history of electricity prices (ct/kWh, valid from a calendar date) so that energy costs can be calculated with the price that applied at the time.

## ADDED Requirements

### Requirement: Price entry model
A price entry SHALL consist of a calendar date `valid_from` and a price `price_ct_per_kwh` greater than 0. An entry SHALL apply from 00:00 local time (`TZ`) on `valid_from` until the start of the next entry's `valid_from`, or indefinitely if no later entry exists. At most one entry SHALL exist per date.

#### Scenario: Price applies until the next entry
- **GIVEN** entries 35.71 ct/kWh valid from 2025-01-01 and 26.57 ct/kWh valid from 2026-03-04
- **WHEN** the price for 2026-03-03 is determined
- **THEN** it is 35.71 ct/kWh
- **AND** the price for 2026-03-04 and any later day is 26.57 ct/kWh

#### Scenario: No price before the first entry
- **GIVEN** the earliest entry is valid from 2025-01-01
- **WHEN** the price for 2024-12-31 is determined
- **THEN** no price applies to that day

### Requirement: List price entries
The API SHALL provide `GET /api/tariffs` returning all price entries ordered by `valid_from` ascending, each with `valid_from` (ISO date) and `price_ct_per_kwh`.

#### Scenario: List existing entries
- **GIVEN** entries for 2026-03-04 and 2025-01-01 exist
- **WHEN** an authenticated client calls `GET /api/tariffs`
- **THEN** the response is 200 with the 2025-01-01 entry first and the 2026-03-04 entry second

#### Scenario: No entries
- **WHEN** an authenticated client calls `GET /api/tariffs` and no entries exist
- **THEN** the response is 200 with an empty list

### Requirement: Add price entry
The API SHALL provide `POST /api/tariffs` accepting `valid_from` (ISO date) and `price_ct_per_kwh`, storing a new entry and returning it with status 201. If an entry for that date already exists, it MUST respond 409 and leave the existing entry unchanged.

#### Scenario: Add a new price
- **WHEN** an authenticated client posts `{"valid_from": "2027-01-01", "price_ct_per_kwh": 29.9}`
- **THEN** the response is 201 with the stored entry
- **AND** the entry is returned by `GET /api/tariffs`

#### Scenario: Date already exists
- **GIVEN** an entry for 2026-03-04 exists
- **WHEN** an authenticated client posts an entry for 2026-03-04
- **THEN** the response is 409 and the stored price for 2026-03-04 is unchanged

### Requirement: Correct price of an existing entry
The API SHALL provide `PUT /api/tariffs/{valid_from}` accepting `price_ct_per_kwh`, replacing the price of the existing entry for that date, including entries in the past, and returning the updated entry. The date of an entry MUST NOT be changeable. If no entry exists for the date, it MUST respond 404.

#### Scenario: Correct a past price
- **GIVEN** an entry 35.71 ct/kWh valid from 2025-01-01
- **WHEN** an authenticated client puts `{"price_ct_per_kwh": 35.5}` to `/api/tariffs/2025-01-01`
- **THEN** the response is 200 and `GET /api/tariffs` returns 35.5 ct/kWh for 2025-01-01

#### Scenario: Unknown date
- **WHEN** an authenticated client puts a price to `/api/tariffs/2024-06-01` and no entry exists for that date
- **THEN** the response is 404

### Requirement: Price entry validation
The API MUST reject a request with status 422 if `price_ct_per_kwh` is missing, not a number, or not greater than 0, or if `valid_from` is not a valid calendar date, and MUST NOT store anything.

#### Scenario: Non-positive price
- **WHEN** an authenticated client posts an entry with `price_ct_per_kwh` 0
- **THEN** the response is 422 and no entry is stored

#### Scenario: Invalid date
- **WHEN** an authenticated client posts an entry with `valid_from` "2026-02-30"
- **THEN** the response is 422 and no entry is stored

### Requirement: Tariff API authentication
All `/api/tariffs` endpoints MUST require a valid bearer token, like the other `/api/*` endpoints.

#### Scenario: Missing token
- **WHEN** a client calls any `/api/tariffs` endpoint without a valid token
- **THEN** the response is 401 and nothing is read or stored

### Requirement: Storage failures are reported
If the price history cannot be read from or written to the metrics database, the API MUST respond with status 503 and MUST NOT report success or an empty list.

#### Scenario: Database unavailable on save
- **WHEN** an authenticated client adds a price while the metrics database is unreachable
- **THEN** the response is 503

#### Scenario: Database unavailable on list
- **WHEN** an authenticated client lists prices while the metrics database is unreachable
- **THEN** the response is 503 instead of an empty list

### Requirement: Settings page price table
The frontend SHALL provide a protected "Settings" page, reachable from the sidebar navigation, showing all price entries in a table with the columns "Valid from", "Valid until", and "Price (ct/kWh)". "Valid until" SHALL be the day before the next entry's date, or "open" for the newest entry, which SHALL be marked as "current". Prices SHALL be displayed with two decimals in German number format (e.g. "26,57").

#### Scenario: Show price periods
- **GIVEN** entries 35.71 valid from 2025-01-01 and 26.57 valid from 2026-03-04
- **WHEN** the user opens the Settings page
- **THEN** the table shows 2026-03-04 / open / 26,57 marked "current" and 2025-01-01 / 2026-03-03 / 35,71

#### Scenario: No prices yet
- **WHEN** the user opens the Settings page and no entries exist
- **THEN** the page states that no prices exist and that costs cannot be calculated

### Requirement: Add price from Settings page
The Settings page SHALL provide an "Add new price" form with a labelled date field "Valid from" and a labelled price field in ct/kWh. Submitting it SHALL add the entry and refresh the table. Invalid input and an already existing date SHALL be reported inline at the form, the latter pointing the user to correct the existing row.

#### Scenario: Add price
- **WHEN** the user enters 2027-01-01 and 29,90 and submits
- **THEN** the new entry appears in the table and becomes "current"

#### Scenario: Date already exists
- **WHEN** the user submits a date that already has an entry
- **THEN** an inline message states that a price exists for this date and that it can be corrected in the table, and no entry is changed

### Requirement: Correct price from Settings page
Each table row SHALL offer an edit action that makes only the price editable inline, with save and cancel actions (Enter saves, Escape cancels). While editing a row whose period has started, the page SHALL warn that the change also recalculates past costs for that period.

#### Scenario: Correct a past price
- **WHEN** the user edits the 2025-01-01 row, enters 35,50 and saves
- **THEN** the row shows 35,50 and the date stays 2025-01-01

#### Scenario: Cancel editing
- **WHEN** the user edits a row and presses Escape
- **THEN** the row shows the unchanged price and nothing is sent to the API
