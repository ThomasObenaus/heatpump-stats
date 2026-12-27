# Spec Delta

## Purpose

Shows the electricity cost of the heat pump on the Grafana "Heat Pump Overview" dashboard, priced with the electricity price that was valid when the energy was consumed.

## ADDED Requirements

### Requirement: Cost priced per day with the valid price
The cost SHALL be calculated by pricing the electrical energy consumed (power meter) on each local calendar day (`TZ`) with the price entry valid on that day, and summing these daily costs. Cost SHALL be shown in € (ct/kWh × kWh / 100).

#### Scenario: Year spanning a price change
- **GIVEN** entries 35.71 ct/kWh valid from 2025-01-01 and 26.57 ct/kWh valid from 2026-03-04
- **AND** 100 kWh were consumed on 2026-03-03 and 100 kWh on 2026-03-04
- **WHEN** the cost of these two days is calculated
- **THEN** it is 35.71 € + 26.57 € = 62.28 €

#### Scenario: Corrected past price
- **WHEN** the price of a past entry is corrected
- **THEN** the cost panels use the corrected price for that entry's period on their next refresh, without any data migration

### Requirement: This year's cost
The "This Year's Cost (€)" panel SHALL show the cost from 00:00 local time on January 1 of the current year until now.

#### Scenario: Year boundary in local time
- **GIVEN** `TZ` is Europe/Berlin
- **WHEN** the panel is evaluated on 2026-01-01 at 00:30 local time
- **THEN** only energy consumed since 2026-01-01 00:00 Europe/Berlin is included

### Requirement: Average monthly cost
The "Average Monthly Cost (€)" panel SHALL show this year's cost divided by the number of months elapsed in the current year, counting the current month as a started month (January = 1, …, December = 12).

#### Scenario: Average in March
- **GIVEN** this year's cost on March 15 is 300 €
- **WHEN** the panel is evaluated
- **THEN** it shows 100 €

### Requirement: Missing price is visible
If at least one day with consumed energy in the evaluated period has no valid price entry, the cost panels MUST NOT show a cost that silently treats that energy as free; they SHALL show no value instead.

#### Scenario: Energy before the first price
- **GIVEN** the earliest entry is valid from 2026-02-01 and energy was consumed in January 2026
- **WHEN** the cost panels are evaluated in 2026
- **THEN** they show no value

### Requirement: Price history is the only price source
The cost panels SHALL take prices only from the price history. The dashboard MUST NOT offer a dashboard variable to override the price per kWh, and panel descriptions MUST NOT state a fixed price.

#### Scenario: Dashboard variables
- **WHEN** the user opens the "Heat Pump Overview" dashboard
- **THEN** there is no "Price per kWh" variable and the cost panel descriptions refer to the price history on the Settings page
