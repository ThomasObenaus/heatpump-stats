from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest

from heatpump_stats.domain.tariff import Tariff, TariffAlreadyExistsError, TariffNotFoundError
from heatpump_stats.services.tariffs import TariffService

EXISTING = [
    Tariff(valid_from=date(2025, 1, 1), price_ct_per_kwh=35.71),
    Tariff(valid_from=date(2026, 3, 4), price_ct_per_kwh=26.57),
]


@pytest.fixture
def repo():
    repo = MagicMock()
    repo.list_tariffs = AsyncMock(return_value=list(EXISTING))
    repo.save_tariff = AsyncMock()
    return repo


@pytest.fixture
def service(repo):
    return TariffService(repository=repo)


async def test_add_new_tariff_is_saved(service, repo):
    new = Tariff(valid_from=date(2027, 1, 1), price_ct_per_kwh=29.9)

    result = await service.add(new)

    assert result == new
    repo.save_tariff.assert_awaited_once_with(new)


async def test_add_existing_date_raises_and_does_not_save(service, repo):
    with pytest.raises(TariffAlreadyExistsError):
        await service.add(Tariff(valid_from=date(2026, 3, 4), price_ct_per_kwh=30.0))

    repo.save_tariff.assert_not_awaited()


async def test_update_price_of_past_entry_overwrites_it(service, repo):
    result = await service.update_price(date(2025, 1, 1), 35.5)

    assert result == Tariff(valid_from=date(2025, 1, 1), price_ct_per_kwh=35.5)
    repo.save_tariff.assert_awaited_once_with(result)


async def test_update_price_of_unknown_date_raises_and_does_not_save(service, repo):
    with pytest.raises(TariffNotFoundError):
        await service.update_price(date(2024, 6, 1), 30.0)

    repo.save_tariff.assert_not_awaited()
