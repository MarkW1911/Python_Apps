"""Zoho adapter.

Uses Zoho Directory API with OAuth 2.0.
"""

from datetime import datetime, timedelta
from typing import Any

import httpx

from identity_automation.adapters import BaseAdapter
from identity_automation.core.config_loader import ZohoConfig
from identity_automation.core.logging import get_logger
from identity_automation.core.models import UserData, ProvisionResult

logger = get_logger(__name__)


class ZohoAdapter(BaseAdapter):
    """Zoho adapter using Directory API."""
    
    NAME = "zoho"
    
    def __init__(self, config: ZohoConfig):
        """Initialize Zoho adapter."""
        self.config = config
        self.base_url = config.base_url.rstrip("/")
        self._access_token: str | None = None
        self._token_expires_at: datetime | None = None
        self._init_error: str | None = None
        
        # Check for missing/placeholder credentials
        missing = []
        if not config.client_id or "your-" in config.client_id:
            missing.append("client_id")
        if not config.client_secret or "your-" in config.client_secret:
            missing.append("client_secret")
        if not config.refresh_token or "your-" in config.refresh_token:
            missing.append("refresh_token")
        if not config.organization_id or "your-" in config.organization_id:
            missing.append("organization_id")
        
        if missing:
            self._init_error = f"Missing or placeholder: {', '.join(missing)} - update config.yaml"
    
    async def _get_access_token(self) -> str:
        """Get or refresh access token."""
        if (
            self._access_token
            and self._token_expires_at
            and datetime.utcnow() < self._token_expires_at - timedelta(minutes=5)
        ):
            return self._access_token
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                "https://accounts.zoho.com/oauth/v2/token",
                data={
                    "grant_type": "refresh_token",
                    "client_id": self.config.client_id,
                    "client_secret": self.config.client_secret,
                    "refresh_token": self.config.refresh_token,
                },
            )
            
            if response.status_code == 200:
                data = response.json()
                self._access_token = data["access_token"]
                self._token_expires_at = datetime.utcnow() + timedelta(
                    seconds=data.get("expires_in", 3600)
                )
                return self._access_token
            else:
                raise RuntimeError(f"Failed to refresh Zoho token: {response.text}")
    
    async def _get_headers(self) -> dict[str, str]:
        """Get HTTP headers."""
        token = await self._get_access_token()
        return {
            "Authorization": f"Zoho-oauthtoken {token}",
            "Content-Type": "application/json",
            "orgId": self.config.organization_id,
        }
    
    async def provision_user(self, user: UserData) -> ProvisionResult:
        """Create user in Zoho."""
        if self._init_error:
            return ProvisionResult(adapter=self.NAME, success=False, error=self._init_error)
        
        existing = await self.get_user(user.email)
        if existing:
            logger.info("User already exists", email=user.email)
            return ProvisionResult(
                adapter=self.NAME,
                success=True,
                message="User already exists",
                system_user_id=existing.get("ZUID"),
            )
        
        payload = {
            "users": [{
                "emailId": user.email,
                "firstName": user.first_name,
                "lastName": user.last_name,
                "displayName": user.display_name,
            }]
        }
        
        if user.department:
            payload["users"][0]["department"] = user.department
        if user.job_title:
            payload["users"][0]["designation"] = user.job_title
        
        logger.info("Creating user in Zoho", email=user.email)
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/api/v1/orgs/{self.config.organization_id}/users",
                headers=await self._get_headers(),
                json=payload,
            )
            
            if response.status_code in (200, 201):
                data = response.json()
                users = data.get("users", [])
                if users:
                    created = users[0]
                    logger.info("User created", email=user.email, zoho_id=created.get("ZUID"))
                    return ProvisionResult(
                        adapter=self.NAME,
                        success=True,
                        message="User created",
                        system_user_id=created.get("ZUID"),
                    )
                return ProvisionResult(adapter=self.NAME, success=False, error="No user returned")
            else:
                error = self._parse_error(response)
                logger.error("Failed to create user", email=user.email, error=error)
                return ProvisionResult(adapter=self.NAME, success=False, error=error)
    
    async def deprovision_user(self, system_user_id: str) -> ProvisionResult:
        """Deactivate user in Zoho."""
        logger.info("Deactivating user", zoho_id=system_user_id)
        
        async with httpx.AsyncClient() as client:
            response = await client.put(
                f"{self.base_url}/api/v1/orgs/{self.config.organization_id}/users/{system_user_id}/status",
                headers=await self._get_headers(),
                json={"status": "disabled"},
            )
            
            if response.status_code in (200, 204):
                logger.info("User deactivated", zoho_id=system_user_id)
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
        """Get user by email or ZUID."""
        async with httpx.AsyncClient() as client:
            if "@" in identifier:
                response = await client.get(
                    f"{self.base_url}/api/v1/orgs/{self.config.organization_id}/users",
                    headers=await self._get_headers(),
                    params={"searchKey": identifier},
                )
                if response.status_code == 200:
                    for user in response.json().get("users", []):
                        if user.get("emailId", "").lower() == identifier.lower():
                            return user
                return None
            else:
                response = await client.get(
                    f"{self.base_url}/api/v1/orgs/{self.config.organization_id}/users/{identifier}",
                    headers=await self._get_headers(),
                )
                if response.status_code == 200:
                    return response.json().get("user")
                return None
    
    async def update_user(self, system_user_id: str, user: UserData) -> ProvisionResult:
        """Update user attributes."""
        payload: dict[str, Any] = {}
        if user.first_name:
            payload["firstName"] = user.first_name
        if user.last_name:
            payload["lastName"] = user.last_name
        if user.display_name:
            payload["displayName"] = user.display_name
        if user.department:
            payload["department"] = user.department
        if user.job_title:
            payload["designation"] = user.job_title
        
        if not payload:
            return ProvisionResult(adapter=self.NAME, success=True, message="No updates")
        
        async with httpx.AsyncClient() as client:
            response = await client.put(
                f"{self.base_url}/api/v1/orgs/{self.config.organization_id}/users/{system_user_id}",
                headers=await self._get_headers(),
                json=payload,
            )
            
            if response.status_code == 200:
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
        """Check Zoho connectivity."""
        if self._init_error:
            logger.error("Zoho not configured", error=self._init_error)
            return False
        
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.base_url}/api/v1/orgs/{self.config.organization_id}",
                    headers=await self._get_headers(),
                )
                return response.status_code == 200
        except Exception as e:
            logger.error("Connection check failed", error=str(e))
            return False
    
    def _parse_error(self, response: httpx.Response) -> str:
        """Parse error response."""
        try:
            data = response.json()
            if "errors" in data:
                return str(data["errors"])
            return data.get("message", str(response.status_code))
        except Exception:
            return f"HTTP {response.status_code}"
