"""Adapter registry and base classes.

Each adapter is a separate module that can be independently configured.
"""

from abc import ABC, abstractmethod
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from identity_automation.core.models import UserData, ProvisionResult


class BaseAdapter(ABC):
    """Base class for all identity adapters.
    
    Each adapter must implement:
    - provision_user: Create/invite user
    - deprovision_user: Disable/remove user
    - get_user: Look up user by identifier
    - update_user: Update user attributes
    - check_connection: Verify API connectivity
    """
    
    NAME: str = "base"
    
    @abstractmethod
    async def provision_user(self, user: "UserData") -> "ProvisionResult":
        """Provision a user in the external system.
        
        Args:
            user: User data to provision
            
        Returns:
            ProvisionResult with success/failure details
        """
        pass
    
    @abstractmethod
    async def deprovision_user(self, system_user_id: str) -> "ProvisionResult":
        """Deprovision a user from the external system.
        
        Args:
            system_user_id: The user's ID in the external system
            
        Returns:
            ProvisionResult with success/failure details
        """
        pass
    
    @abstractmethod
    async def get_user(self, identifier: str) -> dict[str, Any] | None:
        """Get user by email or system ID.
        
        Args:
            identifier: Email address or system user ID
            
        Returns:
            User data dict or None if not found
        """
        pass
    
    @abstractmethod
    async def update_user(self, system_user_id: str, user: "UserData") -> "ProvisionResult":
        """Update user attributes.
        
        Args:
            system_user_id: The user's ID in the external system
            user: Updated user data
            
        Returns:
            ProvisionResult with success/failure details
        """
        pass
    
    @abstractmethod
    async def check_connection(self) -> bool:
        """Check if the adapter can connect to the external system.
        
        Returns:
            True if connection is successful
        """
        pass


class SCIMAdapter(BaseAdapter):
    """Base class for SCIM 2.0 adapters.
    
    Provides common SCIM functionality for Zoom, Miro, RingCentral, etc.
    """
    
    BASE_URL: str = ""
    TOKEN: str = ""
    
    def _get_headers(self) -> dict[str, str]:
        """Get SCIM request headers."""
        return {
            "Authorization": f"Bearer {self.TOKEN}",
            "Content-Type": "application/scim+json",
            "Accept": "application/scim+json",
        }
    
    def _build_scim_user(self, user: "UserData") -> dict[str, Any]:
        """Build SCIM user representation."""
        return {
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
            "userName": user.email,
            "name": {
                "givenName": user.first_name,
                "familyName": user.last_name,
                "formatted": user.display_name or f"{user.first_name} {user.last_name}",
            },
            "displayName": user.display_name or f"{user.first_name} {user.last_name}",
            "emails": [{"value": user.email, "type": "work", "primary": True}],
            "active": True,
        }


# Adapter registry
_adapters: dict[str, BaseAdapter] = {}


def register_adapter(name: str, adapter: BaseAdapter) -> None:
    """Register an adapter instance.
    
    Args:
        name: Adapter name (e.g., "azure_ad", "zoom")
        adapter: Adapter instance
    """
    _adapters[name] = adapter


def get_adapter(name: str) -> BaseAdapter | None:
    """Get a registered adapter by name.
    
    Args:
        name: Adapter name
        
    Returns:
        Adapter instance or None if not registered
    """
    # Lazy initialization of adapters
    if not _adapters:
        _initialize_adapters()
    
    return _adapters.get(name)


def get_all_adapters() -> dict[str, BaseAdapter]:
    """Get all registered adapters.
    
    Returns:
        Dict of adapter name to adapter instance
    """
    if not _adapters:
        _initialize_adapters()
    
    return _adapters.copy()


def _initialize_adapters() -> None:
    """Initialize all enabled adapters based on config."""
    from identity_automation.core.config_loader import get_config
    
    config = get_config()
    
    # Azure AD
    if config.adapters.azure_ad.enabled:
        from identity_automation.adapters.azure_ad import AzureADAdapter
        _adapters["azure_ad"] = AzureADAdapter(config.adapters.azure_ad)
    
    # Zoom
    if config.adapters.zoom.enabled:
        from identity_automation.adapters.zoom import ZoomAdapter
        _adapters["zoom"] = ZoomAdapter(config.adapters.zoom)
    
    # Miro
    if config.adapters.miro.enabled:
        from identity_automation.adapters.miro import MiroAdapter
        _adapters["miro"] = MiroAdapter(config.adapters.miro)
    
    # HubSpot
    if config.adapters.hubspot.enabled:
        from identity_automation.adapters.hubspot import HubSpotAdapter
        _adapters["hubspot"] = HubSpotAdapter(config.adapters.hubspot)
    
    # Zoho
    if config.adapters.zoho.enabled:
        from identity_automation.adapters.zoho import ZohoAdapter
        _adapters["zoho"] = ZohoAdapter(config.adapters.zoho)
    
    # RingCentral
    if config.adapters.ringcentral.enabled:
        from identity_automation.adapters.ringcentral import RingCentralAdapter
        _adapters["ringcentral"] = RingCentralAdapter(config.adapters.ringcentral)
    
    # ChatGPT
    if config.adapters.chatgpt.enabled:
        from identity_automation.adapters.chatgpt import ChatGPTAdapter
        _adapters["chatgpt"] = ChatGPTAdapter(config.adapters.chatgpt)


def reset_adapters() -> None:
    """Reset adapter registry. Useful for testing."""
    global _adapters
    _adapters = {}
