"""Tests for configuration loading and validation.

These tests verify that your config.yaml is correctly structured
and that enabled adapters have the required credentials.
"""

import pytest
from pathlib import Path

from identity_automation.core.config_loader import (
    load_config,
    Config,
    SettingsConfig,
    AzureADConfig,
    ZoomConfig,
    find_config_file,
)


class TestConfigLoading:
    """Tests for loading configuration files."""
    
    def test_load_default_config(self):
        """Test loading with no config file returns defaults."""
        config = load_config("/nonexistent/path.yaml")
        
        assert isinstance(config, Config)
        assert config.settings.log_level == "INFO"
        assert config.settings.dry_run is False
        assert config.adapters.azure_ad.enabled is False
    
    def test_load_from_file(self, temp_config_file):
        """Test loading from a valid YAML file."""
        config = load_config(temp_config_file)
        
        assert config.settings.log_level == "DEBUG"
        assert config.settings.dry_run is True
        assert config.adapters.azure_ad.enabled is True
        assert config.adapters.azure_ad.tenant_id == "test-tenant-id"
        assert config.adapters.zoom.enabled is True
        assert config.adapters.miro.enabled is False
    
    def test_load_invalid_yaml(self, invalid_config_file):
        """Test that invalid YAML raises an error."""
        with pytest.raises(ValueError, match="Invalid YAML"):
            load_config(invalid_config_file)
    
    def test_find_config_file_custom_path(self, temp_config_file):
        """Test finding config with custom path."""
        found = find_config_file(temp_config_file)
        assert found == temp_config_file
    
    def test_find_config_file_nonexistent(self):
        """Test finding nonexistent config returns None."""
        found = find_config_file("/nonexistent/config.yaml")
        assert found is None


class TestConfigValidation:
    """Tests for validating configuration values."""
    
    def test_get_enabled_adapters_none(self, disabled_config):
        """Test when no adapters are enabled."""
        enabled = disabled_config.get_enabled_adapters()
        assert enabled == []
    
    def test_get_enabled_adapters_some(self, sample_config):
        """Test when some adapters are enabled."""
        enabled = sample_config.get_enabled_adapters()
        assert "azure_ad" in enabled
        assert "zoom" in enabled
        assert "miro" not in enabled
    
    def test_settings_defaults(self):
        """Test default settings values."""
        settings = SettingsConfig()
        
        assert settings.log_level == "INFO"
        assert settings.log_file is None
        assert settings.dry_run is False
    
    def test_azure_config_defaults(self):
        """Test Azure AD config defaults."""
        config = AzureADConfig()
        
        assert config.enabled is False
        assert config.tenant_id == ""
        assert config.default_usage_location == "US"
        assert config.license_skus == []
        assert config.default_groups == []
    
    def test_zoom_config_defaults(self):
        """Test Zoom config defaults."""
        config = ZoomConfig()
        
        assert config.enabled is False
        assert config.base_url == "https://api.zoom.us/scim2"
        assert config.default_license_type == "Licensed"


class TestConfigRequirements:
    """Tests for required configuration when adapters are enabled."""
    
    def test_azure_requires_credentials(self):
        """Test that Azure AD needs credentials when enabled."""
        config = AzureADConfig(enabled=True)
        
        # These should be empty strings by default
        assert config.tenant_id == ""
        assert config.client_id == ""
        assert config.client_secret == ""
        
        # Application code should check these are set
        has_credentials = all([
            config.tenant_id,
            config.client_id,
            config.client_secret,
        ])
        assert has_credentials is False
    
    def test_zoom_requires_token(self):
        """Test that Zoom needs token when enabled."""
        config = ZoomConfig(enabled=True)
        
        assert config.scim_token == ""
        has_token = bool(config.scim_token)
        assert has_token is False
    
    def test_valid_azure_config(self):
        """Test valid Azure AD configuration."""
        config = AzureADConfig(
            enabled=True,
            tenant_id="my-tenant",
            client_id="my-client",
            client_secret="my-secret",
        )
        
        has_credentials = all([
            config.tenant_id,
            config.client_id,
            config.client_secret,
        ])
        assert has_credentials is True


class TestYAMLParsing:
    """Tests for YAML configuration parsing."""
    
    def test_parse_adapter_config(self, temp_config_file):
        """Test parsing adapter configuration from YAML."""
        config = load_config(temp_config_file)
        
        # Azure AD
        assert config.adapters.azure_ad.enabled is True
        assert config.adapters.azure_ad.tenant_id == "test-tenant-id"
        assert config.adapters.azure_ad.client_id == "test-client-id"
        assert config.adapters.azure_ad.client_secret == "test-client-secret"
        
        # Zoom
        assert config.adapters.zoom.enabled is True
        assert config.adapters.zoom.scim_token == "test-zoom-token"
        
        # Miro (disabled)
        assert config.adapters.miro.enabled is False
    
    def test_parse_settings(self, temp_config_file):
        """Test parsing settings from YAML."""
        config = load_config(temp_config_file)
        
        assert config.settings.log_level == "DEBUG"
        assert config.settings.dry_run is True
    
    def test_partial_config(self, tmp_path):
        """Test loading config with only some sections."""
        config_content = """
settings:
  dry_run: true
"""
        config_file = tmp_path / "partial.yaml"
        config_file.write_text(config_content)
        
        config = load_config(config_file)
        
        assert config.settings.dry_run is True
        assert config.settings.log_level == "INFO"  # Default
        assert config.adapters.azure_ad.enabled is False  # Default
    
    def test_empty_config(self, tmp_path):
        """Test loading empty config file."""
        config_file = tmp_path / "empty.yaml"
        config_file.write_text("")
        
        config = load_config(config_file)
        
        # Should use all defaults
        assert config.settings.log_level == "INFO"
        assert config.settings.dry_run is False


class TestConfigurationValidityCheck:
    """Integration tests for checking if config is production-ready."""
    
    def test_check_production_readiness(self, sample_config):
        """Check if configuration has all required values for enabled adapters."""
        issues = []
        
        # Check Azure AD
        if sample_config.adapters.azure_ad.enabled:
            azure = sample_config.adapters.azure_ad
            if not azure.tenant_id:
                issues.append("Azure AD: tenant_id is required")
            if not azure.client_id:
                issues.append("Azure AD: client_id is required")
            if not azure.client_secret:
                issues.append("Azure AD: client_secret is required")
        
        # Check Zoom
        if sample_config.adapters.zoom.enabled:
            zoom = sample_config.adapters.zoom
            if not zoom.scim_token:
                issues.append("Zoom: scim_token is required")
        
        # Check Miro
        if sample_config.adapters.miro.enabled:
            miro = sample_config.adapters.miro
            if not miro.scim_token:
                issues.append("Miro: scim_token is required")
        
        # Check HubSpot
        if sample_config.adapters.hubspot.enabled:
            hubspot = sample_config.adapters.hubspot
            if not hubspot.access_token:
                issues.append("HubSpot: access_token is required")
        
        # Check Zoho
        if sample_config.adapters.zoho.enabled:
            zoho = sample_config.adapters.zoho
            if not zoho.client_id:
                issues.append("Zoho: client_id is required")
            if not zoho.refresh_token:
                issues.append("Zoho: refresh_token is required")
        
        # Check ChatGPT
        if sample_config.adapters.chatgpt.enabled:
            chatgpt = sample_config.adapters.chatgpt
            if not chatgpt.api_key:
                issues.append("ChatGPT: api_key is required")
        
        # Sample config should have valid Azure and Zoom
        assert "Azure AD: tenant_id is required" not in issues
        assert "Zoom: scim_token is required" not in issues
