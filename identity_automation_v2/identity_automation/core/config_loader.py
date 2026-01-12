"""YAML configuration loader.

Loads and validates configuration from config/ directory.
Supports multiple named config files (e.g., config/production.yaml, config/staging.yaml).
"""

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

# Default config directory
CONFIG_DIR = Path("config")

# Default config paths to search (in order)
CONFIG_PATHS = [
    CONFIG_DIR / "config.yaml",
    CONFIG_DIR / "config.yml",
    Path.home() / ".config" / "identity_automation" / "config.yaml",
    Path("/etc/identity_automation/config.yaml"),
]

# Global config instance
_config: "Config | None" = None


class AzureADConfig(BaseModel):
    """Azure AD adapter configuration."""
    enabled: bool = False
    tenant_id: str = ""
    client_id: str = ""
    client_secret: str = ""
    default_usage_location: str = "US"
    license_skus: list[str] = Field(default_factory=list)
    default_groups: list[str] = Field(default_factory=list)


class ZoomConfig(BaseModel):
    """Zoom adapter configuration."""
    enabled: bool = False
    base_url: str = "https://api.zoom.us/scim2"
    scim_token: str = ""
    default_license_type: str = "Licensed"


class MiroConfig(BaseModel):
    """Miro adapter configuration."""
    enabled: bool = False
    base_url: str = "https://miro.com/api/v1/scim"
    scim_token: str = ""
    default_role: str = "member"


class HubSpotConfig(BaseModel):
    """HubSpot adapter configuration."""
    enabled: bool = False
    base_url: str = "https://api.hubapi.com"
    access_token: str = ""
    default_role: str = "user"


class ZohoConfig(BaseModel):
    """Zoho adapter configuration."""
    enabled: bool = False
    base_url: str = "https://directory.zoho.com"
    client_id: str = ""
    client_secret: str = ""
    refresh_token: str = ""
    organization_id: str = ""


class RingCentralConfig(BaseModel):
    """RingCentral adapter configuration."""
    enabled: bool = False
    base_url: str = "https://platform.ringcentral.com/scim/v2"
    scim_token: str = ""


class ChatGPTConfig(BaseModel):
    """ChatGPT adapter configuration."""
    enabled: bool = False
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    organization_id: str = ""
    default_role: str = "reader"


class AdaptersConfig(BaseModel):
    """All adapter configurations."""
    azure_ad: AzureADConfig = Field(default_factory=AzureADConfig)
    zoom: ZoomConfig = Field(default_factory=ZoomConfig)
    miro: MiroConfig = Field(default_factory=MiroConfig)
    hubspot: HubSpotConfig = Field(default_factory=HubSpotConfig)
    zoho: ZohoConfig = Field(default_factory=ZohoConfig)
    ringcentral: RingCentralConfig = Field(default_factory=RingCentralConfig)
    chatgpt: ChatGPTConfig = Field(default_factory=ChatGPTConfig)


class SettingsConfig(BaseModel):
    """Global settings configuration."""
    log_level: str = "INFO"
    log_file: str | None = None
    dry_run: bool = False


class Config(BaseModel):
    """Root configuration model."""
    settings: SettingsConfig = Field(default_factory=SettingsConfig)
    adapters: AdaptersConfig = Field(default_factory=AdaptersConfig)

    def get_enabled_adapters(self) -> list[str]:
        """Return list of enabled adapter names."""
        enabled = []
        for name in ["azure_ad", "zoom", "miro", "hubspot", "zoho", "ringcentral", "chatgpt"]:
            adapter_config = getattr(self.adapters, name)
            if adapter_config.enabled:
                enabled.append(name)
        return enabled


def find_config_file(custom_path: str | Path | None = None) -> Path | None:
    """Find the configuration file.
    
    Args:
        custom_path: Optional custom path to config file
        
    Returns:
        Path to config file or None if not found
    """
    if custom_path:
        path = Path(custom_path)
        if path.exists():
            return path
        return None
    
    for path in CONFIG_PATHS:
        if path.exists():
            return path
    
    return None


def get_config_path(name: str) -> Path:
    """Get path to a named config file.
    
    Args:
        name: Config name (e.g., "production", "staging", "test")
              Can be with or without .yaml extension
              
    Returns:
        Path to config file in config/ directory
        
    Example:
        get_config_path("production")  # -> config/production.yaml
        get_config_path("staging.yaml")  # -> config/staging.yaml
    """
    if not name.endswith((".yaml", ".yml")):
        name = f"{name}.yaml"
    
    return CONFIG_DIR / name


def list_configs() -> list[dict[str, Any]]:
    """List all available config files in the config/ directory.
    
    Returns:
        List of dicts with config info:
        [{"name": "production", "path": Path(...), "enabled_adapters": [...]}]
    """
    configs = []
    
    if not CONFIG_DIR.exists():
        return configs
    
    for path in CONFIG_DIR.glob("*.yaml"):
        if path.name.startswith("config.example"):
            continue
            
        try:
            with open(path, "r") as f:
                raw = yaml.safe_load(f) or {}
            
            # Parse to get enabled adapters
            cfg = Config(**raw)
            enabled = cfg.get_enabled_adapters()
            
            configs.append({
                "name": path.stem,
                "path": path,
                "enabled_adapters": enabled,
                "dry_run": cfg.settings.dry_run,
            })
        except Exception as e:
            configs.append({
                "name": path.stem,
                "path": path,
                "error": str(e),
            })
    
    return sorted(configs, key=lambda x: x["name"])


def load_config(config_path: str | Path | None = None, name: str | None = None) -> Config:
    """Load configuration from YAML file.
    
    Args:
        config_path: Optional explicit path to config file
        name: Optional config name (e.g., "production", "staging")
              Looks for config/{name}.yaml
                    
    Returns:
        Config object with validated settings
        
    Raises:
        FileNotFoundError: If specified config not found
        ValueError: If config file is invalid
        
    Examples:
        load_config()                        # Loads config/config.yaml
        load_config(name="production")       # Loads config/production.yaml
        load_config(name="staging")          # Loads config/staging.yaml
        load_config("/custom/path.yaml")     # Loads specific file
    """
    global _config
    
    # Determine which path to use
    if config_path:
        path = find_config_file(config_path)
    elif name:
        path = get_config_path(name)
        if not path.exists():
            raise FileNotFoundError(f"Config '{name}' not found at {path}")
    else:
        path = find_config_file()
    
    if path is None:
        # Return default config if no file found
        _config = Config()
        return _config
    
    try:
        with open(path, "r") as f:
            raw_config = yaml.safe_load(f) or {}
    except yaml.YAMLError as e:
        raise ValueError(f"Invalid YAML in config file: {e}")
    
    _config = Config(**raw_config)
    return _config


def get_config() -> Config:
    """Get the current configuration.
    
    Returns:
        Current Config instance
        
    Raises:
        RuntimeError: If config hasn't been loaded yet
    """
    global _config
    
    if _config is None:
        _config = load_config()
    
    return _config


def reload_config(config_path: str | Path | None = None) -> Config:
    """Reload configuration from file.
    
    Args:
        config_path: Optional path to config file
        
    Returns:
        Newly loaded Config object
    """
    global _config
    _config = None
    return load_config(config_path)
