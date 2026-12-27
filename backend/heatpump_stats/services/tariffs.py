from datetime import date
from typing import List

from heatpump_stats.domain.tariff import Tariff, TariffAlreadyExistsError, TariffNotFoundError
from heatpump_stats.ports.repository import TariffRepositoryPort


class TariffService:
    def __init__(self, repository: TariffRepositoryPort):
        self.repository = repository

    async def list(self) -> List[Tariff]:
        return await self.repository.list_tariffs()

    async def add(self, tariff: Tariff) -> Tariff:
        if await self._exists(tariff.valid_from):
            raise TariffAlreadyExistsError(tariff.valid_from)
        await self.repository.save_tariff(tariff)
        return tariff

    async def update_price(self, valid_from: date, price_ct_per_kwh: float) -> Tariff:
        if not await self._exists(valid_from):
            raise TariffNotFoundError(valid_from)
        tariff = Tariff(valid_from=valid_from, price_ct_per_kwh=price_ct_per_kwh)
        await self.repository.save_tariff(tariff)
        return tariff

    async def _exists(self, valid_from: date) -> bool:
        return any(t.valid_from == valid_from for t in await self.repository.list_tariffs())
