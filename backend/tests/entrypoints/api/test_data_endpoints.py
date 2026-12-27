from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from heatpump_stats.config import settings
from heatpump_stats.domain.metrics import (
    ChangelogEntry,
    HeatPumpData,
    PowerReading,
    SystemStatus,
)
from heatpump_stats.entrypoints.api.main import app
from heatpump_stats.entrypoints.api import dependencies
from heatpump_stats.domain.tariff import Tariff, TariffStorageError
from heatpump_stats.services.tariffs import TariffService

client = TestClient(app)


@pytest.fixture
def mock_reporting_service():
    service = AsyncMock()
    app.dependency_overrides[dependencies.get_reporting_service] = lambda: service
    yield service
    app.dependency_overrides = {}


@pytest.fixture
def auth_headers():
    # Create a valid token
    from heatpump_stats.entrypoints.api import security

    access_token = security.create_access_token(data={"sub": settings.API_USERNAME})
    return {"Authorization": f"Bearer {access_token}"}


def test_health_check_no_auth_required():
    """Test that the health endpoint does not require authentication."""
    # No auth headers provided
    response = client.get("/health")

    assert response.status_code == 200


def test_login_invalid_username():
    """Test login with invalid username returns 401."""
    response = client.post(
        "/token",
        data={"username": "wrong_user", "password": settings.API_PASSWORD.get_secret_value()},
    )

    assert response.status_code == 401
    data = response.json()
    assert data["detail"] == "Incorrect username or password"


def test_login_invalid_password():
    """Test login with invalid password returns 401."""
    response = client.post(
        "/token",
        data={"username": settings.API_USERNAME, "password": "wrong_password"},
    )

    assert response.status_code == 401
    data = response.json()
    assert data["detail"] == "Incorrect username or password"


def test_login_empty_credentials():
    """Test login with empty credentials returns 401."""
    response = client.post(
        "/token",
        data={"username": "", "password": ""},
    )

    assert response.status_code == 401
    data = response.json()
    assert data["detail"] == "Incorrect username or password"


def test_login_token_can_be_used_for_auth():
    """Test that the token returned from login can be used for authentication."""
    # First, login to get a token
    login_response = client.post(
        "/token",
        data={"username": settings.API_USERNAME, "password": settings.API_PASSWORD.get_secret_value()},
    )
    assert login_response.status_code == 200
    token = login_response.json()["access_token"]

    # Use the token to access a protected endpoint
    response = client.get("/users/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    data = response.json()
    assert data["username"] == settings.API_USERNAME


def test_get_status_success(mock_reporting_service, auth_headers):
    # Mock the service response
    mock_status = SystemStatus(
        heat_pump_online=True,
        power_meter_online=True,
        database_connected=True,
        message="All systems go",
        last_update=datetime.now(timezone.utc),
    )
    mock_reporting_service.get_system_status.return_value = mock_status

    response = client.get("/api/status", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert data["heat_pump_online"] is True
    assert data["message"] == "All systems go"


def test_get_history_success(mock_reporting_service, auth_headers):
    # Mock the service response
    mock_hp_data = HeatPumpData(
        timestamp=datetime.now(timezone.utc),
        outside_temperature=10.0,
        return_temperature=30.0,
        dhw_storage_temperature=45.0,
        compressor_modulation=50.0,
        compressor_power_rated=10.0,
        compressor_runtime_hours=100.0,
        estimated_thermal_power=5.0,
        circulation_pump_active=True,
        circuits=[],
    )
    mock_power_data = PowerReading(
        timestamp=datetime.now(timezone.utc),
        power_watts=1000.0,
        voltage=230.0,
        current=4.3,
        total_energy_wh=5000.0,
    )

    mock_reporting_service.get_recent_history.return_value = {
        "heat_pump": [mock_hp_data],
        "power": [mock_power_data],
    }

    response = client.get("/api/history?hours=12", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert len(data["heat_pump"]) == 1
    assert len(data["power"]) == 1
    assert data["heat_pump"][0]["outside_temperature"] == 10.0
    assert data["power"][0]["power_watts"] == 1000.0

    # Verify service was called with correct duration
    mock_reporting_service.get_recent_history.assert_called_once()
    call_args = mock_reporting_service.get_recent_history.call_args
    assert call_args.kwargs["duration"] == timedelta(hours=12)


def test_get_changelog_success(mock_reporting_service, auth_headers):
    mock_entry = ChangelogEntry(
        id=1,
        timestamp=datetime.now(timezone.utc),
        category="note",
        author="user",
        message="Test note",
    )
    mock_reporting_service.get_changelog.return_value = [mock_entry]

    response = client.get("/api/changelog?limit=10&offset=0", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["message"] == "Test note"

    mock_reporting_service.get_changelog.assert_called_once_with(limit=10, offset=0, category=None)


def test_get_changelog_filtering(mock_reporting_service, auth_headers):
    mock_reporting_service.get_changelog.return_value = []

    response = client.get("/api/changelog?category=note", headers=auth_headers)

    assert response.status_code == 200
    mock_reporting_service.get_changelog.assert_called_once_with(limit=50, offset=0, category="note")


class InMemoryTariffRepository:
    def __init__(self, tariffs=None, fail=False):
        self.tariffs = {t.valid_from: t for t in (tariffs or [])}
        self.fail = fail

    async def list_tariffs(self):
        if self.fail:
            raise TariffStorageError("influx down")
        return sorted(self.tariffs.values(), key=lambda t: t.valid_from)

    async def save_tariff(self, tariff):
        if self.fail:
            raise TariffStorageError("influx down")
        self.tariffs[tariff.valid_from] = tariff


@pytest.fixture
def tariff_repo():
    repo = InMemoryTariffRepository(
        [
            Tariff(valid_from=date(2026, 3, 4), price_ct_per_kwh=26.57),
            Tariff(valid_from=date(2025, 1, 1), price_ct_per_kwh=35.71),
        ]
    )
    app.dependency_overrides[dependencies.get_tariff_service] = lambda: TariffService(repository=repo)
    yield repo
    app.dependency_overrides = {}


def test_list_tariffs_sorted_ascending(tariff_repo, auth_headers):
    response = client.get("/api/tariffs", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == [
        {"valid_from": "2025-01-01", "price_ct_per_kwh": 35.71},
        {"valid_from": "2026-03-04", "price_ct_per_kwh": 26.57},
    ]


def test_list_tariffs_empty(tariff_repo, auth_headers):
    tariff_repo.tariffs = {}

    response = client.get("/api/tariffs", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == []


def test_create_tariff(tariff_repo, auth_headers):
    response = client.post("/api/tariffs", json={"valid_from": "2027-01-01", "price_ct_per_kwh": 29.9}, headers=auth_headers)

    assert response.status_code == 201
    assert response.json() == {"valid_from": "2027-01-01", "price_ct_per_kwh": 29.9}
    listed = client.get("/api/tariffs", headers=auth_headers).json()
    assert listed[-1] == {"valid_from": "2027-01-01", "price_ct_per_kwh": 29.9}


def test_create_tariff_existing_date_conflict(tariff_repo, auth_headers):
    response = client.post("/api/tariffs", json={"valid_from": "2026-03-04", "price_ct_per_kwh": 30.0}, headers=auth_headers)

    assert response.status_code == 409
    assert tariff_repo.tariffs[date(2026, 3, 4)].price_ct_per_kwh == 26.57


def test_update_past_tariff_price(tariff_repo, auth_headers):
    response = client.put("/api/tariffs/2025-01-01", json={"price_ct_per_kwh": 35.5}, headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == {"valid_from": "2025-01-01", "price_ct_per_kwh": 35.5}
    listed = client.get("/api/tariffs", headers=auth_headers).json()
    assert listed[0] == {"valid_from": "2025-01-01", "price_ct_per_kwh": 35.5}


def test_update_unknown_tariff_not_found(tariff_repo, auth_headers):
    response = client.put("/api/tariffs/2024-06-01", json={"price_ct_per_kwh": 30.0}, headers=auth_headers)

    assert response.status_code == 404
    assert date(2024, 6, 1) not in tariff_repo.tariffs


@pytest.mark.parametrize(
    "body",
    [
        {"valid_from": "2027-01-01", "price_ct_per_kwh": 0},
        {"valid_from": "2027-01-01", "price_ct_per_kwh": -1.5},
        {"valid_from": "2027-01-01", "price_ct_per_kwh": "abc"},
        {"valid_from": "2027-01-01"},
        {"valid_from": "2026-02-30", "price_ct_per_kwh": 29.9},
    ],
)
def test_create_tariff_invalid_input(tariff_repo, auth_headers, body):
    response = client.post("/api/tariffs", json=body, headers=auth_headers)

    assert response.status_code == 422
    assert len(tariff_repo.tariffs) == 2


def test_update_tariff_invalid_input(tariff_repo, auth_headers):
    assert client.put("/api/tariffs/2025-01-01", json={"price_ct_per_kwh": 0}, headers=auth_headers).status_code == 422
    assert client.put("/api/tariffs/2026-02-30", json={"price_ct_per_kwh": 30.0}, headers=auth_headers).status_code == 422
    assert tariff_repo.tariffs[date(2025, 1, 1)].price_ct_per_kwh == 35.71


@pytest.mark.parametrize(
    "method, url, body",
    [
        ("get", "/api/tariffs", None),
        ("post", "/api/tariffs", {"valid_from": "2027-01-01", "price_ct_per_kwh": 29.9}),
        ("put", "/api/tariffs/2025-01-01", {"price_ct_per_kwh": 35.5}),
    ],
)
def test_tariff_endpoints_require_auth(tariff_repo, method, url, body):
    response = client.request(method, url, json=body)

    assert response.status_code == 401
    assert tariff_repo.tariffs[date(2025, 1, 1)].price_ct_per_kwh == 35.71
    assert date(2027, 1, 1) not in tariff_repo.tariffs


def test_list_tariffs_storage_error(tariff_repo, auth_headers):
    tariff_repo.fail = True

    response = client.get("/api/tariffs", headers=auth_headers)

    assert response.status_code == 503


def test_create_tariff_storage_error(tariff_repo, auth_headers):
    tariff_repo.fail = True

    response = client.post("/api/tariffs", json={"valid_from": "2027-01-01", "price_ct_per_kwh": 29.9}, headers=auth_headers)

    assert response.status_code == 503
