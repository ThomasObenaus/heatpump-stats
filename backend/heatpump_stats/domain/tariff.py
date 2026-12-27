from datetime import date

from pydantic import BaseModel, Field


class Tariff(BaseModel):
    """Electricity price valid from 00:00 local time on `valid_from` until the next tariff starts."""

    valid_from: date
    price_ct_per_kwh: float = Field(gt=0)


class TariffAlreadyExistsError(Exception):
    def __init__(self, valid_from: date):
        super().__init__(f"A tariff for {valid_from.isoformat()} already exists")
        self.valid_from = valid_from


class TariffNotFoundError(Exception):
    def __init__(self, valid_from: date):
        super().__init__(f"No tariff for {valid_from.isoformat()} exists")
        self.valid_from = valid_from


class TariffStorageError(Exception):
    pass
