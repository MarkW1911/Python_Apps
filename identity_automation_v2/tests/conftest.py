"""Pytest configuration and fixtures."""

import pytest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from identity_automation.core.config_loader import (
    Config,
    SettingsConfig,
    AdaptersConfig,
    AzureADConfig,
    ZoomConfig,
    MiroConfig,
    HubSpotConfig,
    reload_config,
)
from identity_automation.core.models import UserData, ProvisionResult
from identity_automation.adapters import reset_adapters


@pytest.fixture(autouse=True)
def reset_state():
    """Reset global state before each test."""
    reset_adapters()
    reload_config()
    yield


@pytest.fixture
def sample_user() -> UserData:
    """Sample user data for testing."""
    return UserData(
        email="john.doe@example.com",
        first_name="John",
        last_name="Doe",
        department="Engineering",
        job_title="Software Engineer",
        manager_email="jane.smith@example.com",
        employee_id="EMP001",
    )


@pytest.fixture
def sample_config() -> Config:
    """Sample configuration with some adapters enabled."""
    return Config(
        settings=SettingsConfig(
            log_level="DEBUG",
            dry_run=True,
        ),
        adapters=AdaptersConfig(
            azure_ad=AzureADConfig(
                enabled=True,
                tenant_id="test-tenant",
                client_id="test-client",
                client_secret="test-secret",
            ),
            zoom=ZoomConfig(
                enabled=True,
                scim_token="test-zoom-token",
            ),
        ),
    )


@pytest.fixture
def disabled_config() -> Config:
    """Configuration with all adapters disabled."""
    return Config(
        settings=SettingsConfig(
            log_level="INFO",
            dry_run=False,
        ),
        adapters=AdaptersConfig(),
    )


@pytest.fixture
def mock_successful_adapter():
    """Mock adapter that always succeeds."""
    adapter = MagicMock()
    adapter.NAME = "mock"
    adapter.provision_user = AsyncMock(
        return_value=ProvisionResult(
            adapter="mock",
            success=True,
            message="User created",
            system_user_id="mock-user-123",
        )
    )
    adapter.deprovision_user = AsyncMock(
        return_value=ProvisionResult(
            adapter="mock",
            success=True,
            message="User deactivated",
        )
    )
    adapter.get_user = AsyncMock(return_value=None)
    adapter.check_connection = AsyncMock(return_value=True)
    return adapter


@pytest.fixture
def mock_failing_adapter():
    """Mock adapter that always fails."""
    adapter = MagicMock()
    adapter.NAME = "mock_fail"
    adapter.provision_user = AsyncMock(
        return_value=ProvisionResult(
            adapter="mock_fail",
            success=False,
            error="Connection refused",
        )
    )
    adapter.deprovision_user = AsyncMock(
        return_value=ProvisionResult(
            adapter="mock_fail",
            success=False,
            error="Connection refused",
        )
    )
    adapter.get_user = AsyncMock(return_value=None)
    adapter.check_connection = AsyncMock(return_value=False)
    return adapter


@pytest.fixture
def temp_config_file(tmp_path) -> Path:
    """Create a temporary config file."""
    config_content = """
settings:
  log_level: DEBUG
  dry_run: true

adapters:
  azure_ad:
    enabled: true
    tenant_id: test-tenant-id
    client_id: test-client-id
    client_secret: test-client-secret
  
  zoom:
    enabled: true
    scim_token: test-zoom-token
  
  miro:
    enabled: false
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content)
    return config_file


@pytest.fixture
def invalid_config_file(tmp_path) -> Path:
    """Create an invalid config file."""
    config_file = tmp_path / "invalid.yaml"
    config_file.write_text("this: is: not: valid: yaml: [")
    return config_file
