import logging
from datetime import date, datetime, time, timezone
from typing import List, Optional
from zoneinfo import ZoneInfo
from influxdb_client.client.influxdb_client_async import InfluxDBClientAsync
from influxdb_client.client.write.point import Point

from heatpump_stats.domain.metrics import HeatPumpData, PowerReading, SystemStatus, CircuitData
from heatpump_stats.domain.tariff import Tariff, TariffStorageError

logger = logging.getLogger(__name__)

TARIFF_MEASUREMENT = "electricity_tariff"
TARIFF_FIELD = "price_ct_per_kwh"
# Without an explicit stop, range() ends at now() and future-dated tariffs would be invisible.
TARIFF_RANGE_STOP = "2200-01-01T00:00:00Z"


class InfluxDBAdapter:
    def __init__(
        self,
        url: str,
        token: str,
        org: str,
        bucket_raw: str,
        bucket_downsampled: str,
        timezone_name: str = "UTC",
    ):
        self.url = url
        self.token = token
        self.org = org
        self.bucket = bucket_raw
        self.bucket_downsampled = bucket_downsampled
        self.tz = ZoneInfo(timezone_name)
        self._client = None

    @property
    def client(self):
        if self._client is None:
            self._client = InfluxDBClientAsync(url=self.url, token=self.token, org=self.org)
        return self._client

    async def close(self):
        if self._client:
            await self._client.close()

    async def save_heat_pump_data(self, data: HeatPumpData) -> None:
        if not data.is_connected:
            return  # Or log connection error separately

        points = []

        # Main Heat Pump Point
        p = (
            Point("heat_pump")
            .time(data.timestamp)
            .field("outside_temp", data.outside_temperature)
            .field("return_temp", data.return_temperature)
            .field("dhw_storage_temp", data.dhw_storage_temperature)
            .field("compressor_modulation", data.compressor_modulation)
            .field("compressor_power_rated", data.compressor_power_rated)
            .field("compressor_runtime", data.compressor_runtime_hours)
            .field("dhw_pump_active", 1 if data.circulation_pump_active else 0)
        )

        if data.estimated_thermal_power is not None:
            p.field("thermal_power", data.estimated_thermal_power)

        if data.estimated_thermal_power_delta_t is not None:
            p.field("thermal_power_delta_t", data.estimated_thermal_power_delta_t)

        # Primary Circuit (Ground Source / Evaporator Side)
        if data.primary_supply_temp is not None:
            p.field("primary_supply_temp", data.primary_supply_temp)
        if data.primary_return_temp is not None:
            p.field("primary_return_temp", data.primary_return_temp)
        if data.primary_pump_rotation is not None:
            p.field("primary_pump_rotation", data.primary_pump_rotation)

        # Secondary Circuit (Condenser Side)
        if data.secondary_supply_temp is not None:
            p.field("secondary_supply_temp", data.secondary_supply_temp)

        points.append(p)

        # Circuits
        for circuit in data.circuits:
            cp = Point("heating_circuit").time(data.timestamp).tag("circuit_id", str(circuit.circuit_id)).field("active", 1)

            if circuit.supply_temperature is not None:
                cp.field("supply_temp", circuit.supply_temperature)

            if circuit.pump_status:
                cp.field("pump_status", circuit.pump_status)

            points.append(cp)

        await self._write(points)

    async def save_power_reading(self, reading: PowerReading) -> None:
        p = (
            Point("power_meter")
            .time(reading.timestamp)
            .field("power_watts", reading.power_watts)
            .field("voltage", reading.voltage)
            .field("current", reading.current)
            .field("total_energy_wh", reading.total_energy_wh)
        )

        await self._write([p])

    async def save_system_status(self, status: SystemStatus) -> None:
        p = (
            Point("system_status")
            .time(status.last_update)
            .field("hp_online", 1 if status.heat_pump_online else 0)
            .field("pm_online", 1 if status.power_meter_online else 0)
            .field("db_connected", 1 if status.database_connected else 0)
            .field("message", status.message)
        )

        await self._write([p])

    async def _write(self, points):
        try:
            write_api = self.client.write_api()
            await write_api.write(bucket=self.bucket, record=points)
        except Exception as e:
            logger.error(f"Failed to write to InfluxDB: {e}")

    def _tariff_timestamp(self, valid_from: date) -> datetime:
        return datetime.combine(valid_from, time.min, tzinfo=self.tz).astimezone(timezone.utc)

    async def list_tariffs(self) -> List[Tariff]:
        query = f"""
        from(bucket: "{self.bucket}")
          |> range(start: 0, stop: {TARIFF_RANGE_STOP})
          |> filter(fn: (r) => r["_measurement"] == "{TARIFF_MEASUREMENT}" and r["_field"] == "{TARIFF_FIELD}")
          |> group()
          |> sort(columns: ["_time"])
        """
        # Errors are raised instead of swallowed (unlike _query) so the API never reports an outage as "no tariffs".
        try:
            result = await self.client.query_api().query(query=query)
        except Exception as e:
            raise TariffStorageError(f"Failed to read tariffs from InfluxDB: {e}") from e

        tariffs = [
            Tariff(
                valid_from=record.get_time().astimezone(self.tz).date(),
                price_ct_per_kwh=record.get_value(),
            )
            for table in result
            for record in table.records
        ]
        return sorted(tariffs, key=lambda t: t.valid_from)

    async def save_tariff(self, tariff: Tariff) -> None:
        p = Point(TARIFF_MEASUREMENT).time(self._tariff_timestamp(tariff.valid_from)).field(TARIFF_FIELD, float(tariff.price_ct_per_kwh))
        try:
            await self.client.write_api().write(bucket=self.bucket, record=[p])
        except Exception as e:
            raise TariffStorageError(f"Failed to write tariff to InfluxDB: {e}") from e

    async def get_heat_pump_history(self, start: datetime, end: datetime) -> List[HeatPumpData]:
        # 1. Fetch main heat pump data
        query_hp = f"""
        from(bucket: "{self.bucket}")
            |> range(start: time(v: "{start.isoformat()}"), stop: time(v: "{end.isoformat()}"))
            |> filter(fn: (r) => r["_measurement"] == "heat_pump")
            |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
        """
        hp_records = await self._query(query_hp)

        # 2. Fetch circuit data
        query_circuits = f"""
        from(bucket: "{self.bucket}")
            |> range(start: time(v: "{start.isoformat()}"), stop: time(v: "{end.isoformat()}"))
            |> filter(fn: (r) => r["_measurement"] == "heating_circuit")
            |> pivot(rowKey:["_time", "circuit_id"], columnKey: ["_field"], valueColumn: "_value")
        """
        circuit_records = await self._query(query_circuits)

        # Organize circuit records by timestamp
        circuits_by_time = {}
        for r in circuit_records:
            ts = r["_time"]
            if ts not in circuits_by_time:
                circuits_by_time[ts] = []

            try:
                cid_val = r.get("circuit_id")
                if cid_val is None:
                    continue
                cid = int(cid_val)
                circuits_by_time[ts].append(
                    CircuitData(
                        circuit_id=cid,
                        supply_temperature=r.get("supply_temp"),
                        pump_status=r.get("pump_status"),
                    )
                )
            except (ValueError, TypeError):
                continue

        return [
            HeatPumpData(
                timestamp=record["_time"],
                outside_temperature=record.get("outside_temp"),
                return_temperature=record.get("return_temp"),
                dhw_storage_temperature=record.get("dhw_storage_temp"),
                compressor_modulation=record.get("compressor_modulation"),
                compressor_power_rated=record.get("compressor_power_rated"),
                compressor_runtime_hours=record.get("compressor_runtime"),
                estimated_thermal_power=record.get("thermal_power"),
                estimated_thermal_power_delta_t=record.get("thermal_power_delta_t"),
                primary_supply_temp=record.get("primary_supply_temp"),
                primary_return_temp=record.get("primary_return_temp"),
                primary_pump_rotation=record.get("primary_pump_rotation"),
                secondary_supply_temp=record.get("secondary_supply_temp"),
                circulation_pump_active=bool(record.get("dhw_pump_active", 0)),
                circuits=circuits_by_time.get(record["_time"], []),
            )
            for record in hp_records
        ]

    async def get_power_history(self, start: datetime, end: datetime) -> List[PowerReading]:
        query = f"""
        from(bucket: "{self.bucket}")
            |> range(start: time(v: "{start.isoformat()}"), stop: time(v: "{end.isoformat()}"))
            |> filter(fn: (r) => r["_measurement"] == "power_meter")
            |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
        """
        records = await self._query(query)
        return [
            PowerReading(
                timestamp=record["_time"],
                power_watts=record.get("power_watts", 0.0),
                voltage=record.get("voltage"),
                current=record.get("current"),
                total_energy_wh=record.get("total_energy_wh"),
            )
            for record in records
        ]

    async def get_latest_system_status(self) -> SystemStatus:
        query = f"""
        from(bucket: "{self.bucket}")
            |> range(start: -1h)
            |> filter(fn: (r) => r["_measurement"] == "system_status")
            |> last()
            |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
        """
        records = await self._query(query)

        latest_hp = await self.get_latest_heat_pump_data()
        latest_power = await self.get_latest_power_reading()

        if not records:
            return SystemStatus(
                heat_pump_online=False,
                power_meter_online=False,
                database_connected=False,
                message="No status data available",
                last_update=datetime.now(),
                latest_heat_pump_data=latest_hp,
                latest_power_reading=latest_power,
            )

        record = records[0]
        return SystemStatus(
            heat_pump_online=bool(record.get("hp_online", 0)),
            power_meter_online=bool(record.get("pm_online", 0)),
            database_connected=bool(record.get("db_connected", 0)),
            message=record.get("message", ""),
            last_update=record["_time"],
            latest_heat_pump_data=latest_hp,
            latest_power_reading=latest_power,
        )

    async def get_latest_heat_pump_data(self) -> Optional[HeatPumpData]:
        query = f"""
        from(bucket: "{self.bucket}")
            |> range(start: -1h)
            |> filter(fn: (r) => r["_measurement"] == "heat_pump")
            |> last()
            |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
        """
        records = await self._query(query)
        if not records:
            return None

        record = records[0]

        # Fetch circuits
        # We fetch raw data (fields separate) and aggregate in Python to avoid Flux pivot issues
        query_circuits = f"""
        from(bucket: "{self.bucket}")
            |> range(start: -1h)
            |> filter(fn: (r) => r["_measurement"] == "heating_circuit")
            |> last()
        """
        raw_records = await self._query(query_circuits)

        circuits_map = {}
        for r in raw_records:
            # InfluxDB returns fields as separate records/tables by default
            cid_str = r.get("circuit_id")
            if cid_str is None:
                logger.debug(f"Skipping record without circuit_id: {r}")
                continue

            try:
                cid = int(cid_str)
            except (ValueError, TypeError):
                logger.warning(f"Invalid circuit_id: {cid_str}")
                continue

            if cid not in circuits_map:
                circuits_map[cid] = {"circuit_id": cid}

            field = r.get("_field")
            value = r.get("_value")

            if field == "supply_temp":
                circuits_map[cid]["supply_temperature"] = value
            elif field == "pump_status":
                circuits_map[cid]["pump_status"] = value

        circuits = []
        for cid in sorted(circuits_map.keys()):
            data = circuits_map[cid]
            circuits.append(
                CircuitData(
                    circuit_id=cid,
                    supply_temperature=data.get("supply_temperature"),
                    pump_status=data.get("pump_status"),
                )
            )

        return HeatPumpData(
            timestamp=record["_time"],
            outside_temperature=record.get("outside_temp"),
            return_temperature=record.get("return_temp"),
            dhw_storage_temperature=record.get("dhw_storage_temp"),
            compressor_modulation=record.get("compressor_modulation"),
            compressor_power_rated=record.get("compressor_power_rated"),
            compressor_runtime_hours=record.get("compressor_runtime"),
            estimated_thermal_power=record.get("thermal_power"),
            estimated_thermal_power_delta_t=record.get("thermal_power_delta_t"),
            primary_supply_temp=record.get("primary_supply_temp"),
            primary_return_temp=record.get("primary_return_temp"),
            primary_pump_rotation=record.get("primary_pump_rotation"),
            secondary_supply_temp=record.get("secondary_supply_temp"),
            circulation_pump_active=bool(record.get("dhw_pump_active", 0)),
            circuits=circuits,
        )

    async def get_latest_power_reading(self) -> Optional[PowerReading]:
        query = f"""
        from(bucket: "{self.bucket}")
            |> range(start: -1h)
            |> filter(fn: (r) => r["_measurement"] == "power_meter")
            |> last()
            |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
        """
        records = await self._query(query)
        if not records:
            return None

        record = records[0]
        return PowerReading(
            timestamp=record["_time"],
            power_watts=record.get("power_watts", 0.0),
            voltage=record.get("voltage"),
            current=record.get("current"),
            total_energy_wh=record.get("total_energy_wh"),
        )

    async def get_energy_stats(self, start: datetime, end: datetime, interval: str) -> List[dict]:
        """
        Calculates energy consumption (kWh) and thermal output (kWh) aggregated by interval.
        interval: "1d", "1w", "1mo"
        """
        # Electrical Energy (kWh) = Integral of Power (W) / 1000 / 3600 (if unit is seconds)
        # InfluxDB integral unit defaults to 1s. If we set unit=1h, we get Wh directly if input is Watts?
        # No, integral(unit: 1h) of Watts gives Watt-hours.
        # Then divide by 1000 to get kWh.

        query_elec = f"""
        from(bucket: "{self.bucket}")
            |> range(start: time(v: "{start.isoformat()}"), stop: time(v: "{end.isoformat()}"))
            |> filter(fn: (r) => r["_measurement"] == "power_meter" and r["_field"] == "power_watts")
            |> aggregateWindow(every: {interval}, fn: (tables=<-, column) =>
                tables
                |> integral(unit: 1h)
                |> map(fn: (r) => ({{ r with _value: r._value / 1000.0 }}))
            )
        """
        elec_records = await self._query(query_elec)

        # Thermal Energy (kWh) = Integral of Thermal Power (kW)
        # Input is kW, so integral(unit: 1h) gives kWh directly.
        query_thermal = f"""
        from(bucket: "{self.bucket}")
            |> range(start: time(v: "{start.isoformat()}"), stop: time(v: "{end.isoformat()}"))
            |> filter(fn: (r) => r["_measurement"] == "heat_pump" and r["_field"] == "thermal_power")
            |> aggregateWindow(every: {interval}, fn: (tables=<-, column) =>
                tables
                |> integral(unit: 1h)
            )
        """
        thermal_records = await self._query(query_thermal)

        # Thermal Energy Delta T (kWh)
        query_thermal_dt = f"""
        from(bucket: "{self.bucket}")
            |> range(start: time(v: "{start.isoformat()}"), stop: time(v: "{end.isoformat()}"))
            |> filter(fn: (r) => r["_measurement"] == "heat_pump" and r["_field"] == "thermal_power_delta_t")
            |> aggregateWindow(every: {interval}, fn: (tables=<-, column) =>
                tables
                |> integral(unit: 1h)
            )
        """
        thermal_dt_records = await self._query(query_thermal_dt)

        # Format results
        results = {}

        for r in elec_records:
            ts = r["_time"]
            if ts not in results:
                results[ts] = {
                    "time": ts,
                    "electrical_energy_kwh": 0.0,
                    "thermal_energy_kwh": 0.0,
                    "thermal_energy_delta_t_kwh": 0.0,
                    "cop": None,
                }
            results[ts]["electrical_energy_kwh"] = r.get("_value", 0.0) or 0.0

        for r in thermal_records:
            ts = r["_time"]
            if ts not in results:
                results[ts] = {
                    "time": ts,
                    "electrical_energy_kwh": 0.0,
                    "thermal_energy_kwh": 0.0,
                    "thermal_energy_delta_t_kwh": 0.0,
                    "cop": None,
                }
            results[ts]["thermal_energy_kwh"] = r.get("_value", 0.0) or 0.0

        for r in thermal_dt_records:
            ts = r["_time"]
            if ts not in results:
                results[ts] = {
                    "time": ts,
                    "electrical_energy_kwh": 0.0,
                    "thermal_energy_kwh": 0.0,
                    "thermal_energy_delta_t_kwh": 0.0,
                    "cop": None,
                }
            results[ts]["thermal_energy_delta_t_kwh"] = r.get("_value", 0.0) or 0.0

        # Calculate COP
        final_results = []
        for item in results.values():
            elec = item["electrical_energy_kwh"]
            thermal = item["thermal_energy_kwh"]
            if elec > 0:
                item["cop"] = thermal / elec
            else:
                item["cop"] = (
                    0.0 if thermal == 0 else None
                )  # Avoid division by zero, but if thermal > 0 and elec = 0, it's infinite/undefined.
            final_results.append(item)

        return sorted(final_results, key=lambda x: x["time"])

    async def _query(self, query: str) -> List[dict]:
        try:
            query_api = self.client.query_api()
            result = await query_api.query(query=query)
            output = []
            for table in result:
                for record in table.records:
                    output.append(record.values)
            return output
        except Exception as e:
            logger.error(f"Failed to query InfluxDB: {e}")
            return []
