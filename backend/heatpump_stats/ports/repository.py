from typing import Protocol, List, Optional
from datetime import datetime
from heatpump_stats.domain.metrics import HeatPumpData, PowerReading, SystemStatus, ChangelogEntry
from heatpump_stats.domain.configuration import HeatPumpConfig
from heatpump_stats.domain.tariff import Tariff


class RepositoryPort(Protocol):
    async def save_heat_pump_data(self, data: HeatPumpData) -> None:
        """
        Save heat pump metrics to the time-series database.
        """
        ...

    async def save_power_reading(self, reading: PowerReading) -> None:
        """
        Save power meter readings to the time-series database.
        """
        ...

    async def save_system_status(self, status: SystemStatus) -> None:
        """
        Save system status/logs.
        """
        ...

    async def get_heat_pump_history(self, start: datetime, end: datetime) -> list[HeatPumpData]:
        """
        Retrieve heat pump metrics for a given time range.
        """
        ...

    async def get_power_history(self, start: datetime, end: datetime) -> list[PowerReading]:
        """
        Retrieve power meter readings for a given time range.
        """
        ...

    async def get_latest_system_status(self) -> SystemStatus:
        """
        Retrieve the latest system status.
        """
        ...

    async def get_energy_stats(self, start: datetime, end: datetime, interval: str) -> List[dict]:
        """
        Retrieve aggregated energy statistics.
        """
        ...


class ConfigRepositoryPort(Protocol):
    async def save_config(self, config: HeatPumpConfig) -> bool:
        """
        Save heat pump configuration if it has changed.
        """
        ...

    async def save_changelog_entry(self, entry: ChangelogEntry) -> None:
        """
        Save a changelog entry (user note or system event).
        """
        ...

    async def get_changelog(self, limit: int = 50, offset: int = 0, category: Optional[str] = None) -> List[ChangelogEntry]:
        """
        Retrieve changelog entries.
        """
        ...

    async def update_changelog_name(self, entry_id: int, name: str) -> bool:
        """
        Update the name of a changelog entry.
        """
        ...

    async def update_changelog_note(self, entry_id: int, note: str) -> bool:
        """
        Update the note/message of a changelog entry.
        """
        ...


class TariffRepositoryPort(Protocol):
    async def list_tariffs(self) -> List[Tariff]:
        """
        Retrieve all tariffs ordered by valid_from ascending.
        Raises TariffStorageError if the store cannot be read.
        """
        ...

    async def save_tariff(self, tariff: Tariff) -> None:
        """
        Store a tariff, replacing the price of an existing tariff with the same valid_from.
        Raises TariffStorageError if the store cannot be written.
        """
        ...
