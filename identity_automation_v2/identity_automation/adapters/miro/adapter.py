"""Miro SCIM adapter.

Uses Miro's SCIM 2.0 API for user provisioning.
"""

from typing import Any

import httpx

from identity_automation.adapters import SCIMAdapter
from identity_automation.core.config_loader import MiroConfig
from identity_automation.core.logging import get_logger
from identity_automation.core.models import UserData, ProvisionResult

logger = get_logger(__name__)


class MiroAdapter(SCIMAdapter):
    """Miro adapter using SCIM 2.0."""
    
    NAME = "miro"
    
    def __init__(self, config: MiroConfig):
        """Initialize Miro adapter."""
        self.config = config
        self.BASE_URL = config.base_url.rstrip("/")
        self.TOKEN = config.scim_token
        self._init_error: str | None = None
        
        if not config.scim_token or "your-" in config.scim_token:
            self._init_error = "Missing or placeholder scim_token - update config.yaml"
    
    async def provision_user(self, user: UserData) -> ProvisionResult:
        """Create user in Miro."""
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
        
        scim_user = self._build_scim_user(user)
        
        # Add Miro-specific role
        if self.config.default_role:
            scim_user["roles"] = [{"value": self.config.default_role, "primary": True}]
        
        logger.info("Creating user in Miro", email=user.email)
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.BASE_URL}/Users",
                headers=self._get_headers(),
                json=scim_user,
            )
            
            if response.status_code == 201:
                data = response.json()
                logger.info("User created", email=user.email, miro_id=data.get("id"))
                return ProvisionResult(
                    adapter=self.NAME,
                    success=True,
                    message="User created",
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
                logger.error("Failed to create user", email=user.email, error=error)
                return ProvisionResult(adapter=self.NAME, success=False, error=error)
    
    async def deprovision_user(self, system_user_id: str) -> ProvisionResult:
        """Deactivate user in Miro."""
        logger.info("Deactivating user", miro_id=system_user_id)
        
        patch_payload = {
            "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
            "Operations": [{"op": "replace", "path": "active", "value": False}],
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.patch(
                f"{self.BASE_URL}/Users/{system_user_id}",
                headers=self._get_headers(),
                json=patch_payload,
            )
            
            if response.status_code in (200, 204):
                logger.info("User deactivated", miro_id=system_user_id)
                return ProvisionResult(
                    adapter=self.NAME,
                    success=True,
                    message="User deactivated",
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
            if "@" not in identifier:
                response = await client.get(
                    f"{self.BASE_URL}/Users/{identifier}",
                    headers=self._get_headers(),
                )
                if response.status_code == 200:
                    return response.json()
            
            response = await client.get(
                f"{self.BASE_URL}/Users",
                headers=self._get_headers(),
                params={"filter": f'userName eq "{identifier}"'},
            )
            
            if response.status_code == 200:
                data = response.json()
                resources = data.get("Resources", [])
                if resources:
                    return resources[0]
            return None
    
    async def update_user(self, system_user_id: str, user: UserData) -> ProvisionResult:
        """Update user attributes."""
        operations = []
        
        if user.first_name or user.last_name:
            name_value = {}
            if user.first_name:
                name_value["givenName"] = user.first_name
            if user.last_name:
                name_value["familyName"] = user.last_name
            operations.append({"op": "replace", "path": "name", "value": name_value})
        
        if user.display_name:
            operations.append({"op": "replace", "path": "displayName", "value": user.display_name})
        
        if not operations:
            return ProvisionResult(adapter=self.NAME, success=True, message="No updates")
        
        patch_payload = {
            "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
            "Operations": operations,
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.patch(
                f"{self.BASE_URL}/Users/{system_user_id}",
                headers=self._get_headers(),
                json=patch_payload,
            )
            
            if response.status_code in (200, 204):
                return ProvisionResult(
                    adapter=self.NAME,
                    success=True,
                    message="User updated",
                    system_user_id=system_user_id,
                )
            else:
                error = self._parse_error(response)
                return ProvisionResult(adapter=self.NAME, success=False, error=error)
    
    async def check_connection(self) -> bool:
        """Check Miro SCIM connectivity."""
        if self._init_error:
            logger.error("Miro not configured", error=self._init_error)
            return False
        
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.BASE_URL}/ServiceProviderConfig",
                    headers=self._get_headers(),
                )
                return response.status_code == 200
        except Exception as e:
            logger.error("Connection check failed", error=str(e))
            return False
    
    def _parse_error(self, response: httpx.Response) -> str:
        """Parse SCIM error response."""
        try:
            data = response.json()
            return data.get("detail", data.get("message", str(response.status_code)))
        except Exception:
            return f"HTTP {response.status_code}"
