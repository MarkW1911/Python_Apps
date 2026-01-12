"""HubSpot adapter.

Uses HubSpot REST API for user management.
"""

from typing import Any

import httpx

from identity_automation.adapters import BaseAdapter
from identity_automation.core.config_loader import HubSpotConfig
from identity_automation.core.logging import get_logger
from identity_automation.core.models import UserData, ProvisionResult

logger = get_logger(__name__)


class HubSpotAdapter(BaseAdapter):
    """HubSpot adapter using REST API."""
    
    NAME = "hubspot"
    
    def __init__(self, config: HubSpotConfig):
        """Initialize HubSpot adapter."""
        self.config = config
        self.base_url = config.base_url.rstrip("/")
        self._init_error: str | None = None
        
        if not config.access_token or "your-" in config.access_token:
            self._init_error = "Missing or placeholder access_token - update config.yaml"
    
    def _get_headers(self) -> dict[str, str]:
        """Get HTTP headers."""
        return {
            "Authorization": f"Bearer {self.config.access_token}",
            "Content-Type": "application/json",
        }
    
    async def provision_user(self, user: UserData) -> ProvisionResult:
        """Invite user to HubSpot."""
        if self._init_error:
            return ProvisionResult(adapter=self.NAME, success=False, error=self._init_error)
        
        existing = await self.get_user(user.email)
        if existing:
            logger.info("User already exists", email=user.email)
            return ProvisionResult(
                adapter=self.NAME,
                success=True,
                message="User already exists",
                system_user_id=existing.get("id"),
            )
        
        role_id = await self._get_role_id(self.config.default_role)
        
        payload = {
            "email": user.email,
            "roleId": role_id,
            "sendWelcomeEmail": True,
        }
        
        logger.info("Inviting user to HubSpot", email=user.email)
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/settings/v3/users",
                headers=self._get_headers(),
                json=payload,
            )
            
            if response.status_code in (200, 201):
                data = response.json()
                logger.info("User invited", email=user.email, hubspot_id=data.get("id"))
                return ProvisionResult(
                    adapter=self.NAME,
                    success=True,
                    message="User invited",
                    system_user_id=data.get("id"),
                )
            elif response.status_code == 409:
                existing = await self.get_user(user.email)
                return ProvisionResult(
                    adapter=self.NAME,
                    success=True,
                    message="User already exists",
                    system_user_id=existing.get("id") if existing else None,
                )
            else:
                error = self._parse_error(response)
                logger.error("Failed to invite user", email=user.email, error=error)
                return ProvisionResult(adapter=self.NAME, success=False, error=error)
    
    async def deprovision_user(self, system_user_id: str) -> ProvisionResult:
        """Remove user from HubSpot."""
        logger.info("Removing user", hubspot_id=system_user_id)
        
        async with httpx.AsyncClient() as client:
            response = await client.delete(
                f"{self.base_url}/settings/v3/users/{system_user_id}",
                headers=self._get_headers(),
            )
            
            if response.status_code == 204:
                logger.info("User removed", hubspot_id=system_user_id)
                return ProvisionResult(
                    adapter=self.NAME,
                    success=True,
                    message="User removed",
                    system_user_id=system_user_id,
                )
            elif response.status_code == 404:
                return ProvisionResult(adapter=self.NAME, success=True, message="User not found")
            else:
                error = self._parse_error(response)
                return ProvisionResult(adapter=self.NAME, success=False, error=error)
    
    async def get_user(self, identifier: str) -> dict[str, Any] | None:
        """Get user by email or ID."""
        async with httpx.AsyncClient() as client:
            if "@" in identifier:
                response = await client.get(
                    f"{self.base_url}/settings/v3/users",
                    headers=self._get_headers(),
                )
                if response.status_code == 200:
                    for user in response.json().get("results", []):
                        if user.get("email", "").lower() == identifier.lower():
                            return user
                return None
            else:
                response = await client.get(
                    f"{self.base_url}/settings/v3/users/{identifier}",
                    headers=self._get_headers(),
                )
                if response.status_code == 200:
                    return response.json()
                return None
    
    async def update_user(self, system_user_id: str, user: UserData) -> ProvisionResult:
        """Update user (limited in HubSpot)."""
        # HubSpot has very limited user update capabilities
        return ProvisionResult(adapter=self.NAME, success=True, message="No updates available")
    
    async def check_connection(self) -> bool:
        """Check HubSpot connectivity."""
        if self._init_error:
            logger.error("HubSpot not configured", error=self._init_error)
            return False
        
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.base_url}/settings/v3/users",
                    headers=self._get_headers(),
                    params={"limit": 1},
                )
                return response.status_code == 200
        except Exception as e:
            logger.error("Connection check failed", error=str(e))
            return False
    
    async def _get_role_id(self, role_name: str) -> str | None:
        """Get role ID by name."""
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.base_url}/settings/v3/users/roles",
                headers=self._get_headers(),
            )
            if response.status_code == 200:
                for role in response.json().get("results", []):
                    if role.get("name", "").lower() == role_name.lower():
                        return role.get("id")
        return None
    
    def _parse_error(self, response: httpx.Response) -> str:
        """Parse error response."""
        try:
            return response.json().get("message", str(response.status_code))
        except Exception:
            return f"HTTP {response.status_code}"
