"""ChatGPT / OpenAI adapter.

Uses OpenAI API for managing ChatGPT Team/Enterprise seats.
"""

from typing import Any

import httpx

from identity_automation.adapters import BaseAdapter
from identity_automation.core.config_loader import ChatGPTConfig
from identity_automation.core.logging import get_logger
from identity_automation.core.models import UserData, ProvisionResult

logger = get_logger(__name__)


class ChatGPTAdapter(BaseAdapter):
    """ChatGPT adapter using OpenAI API."""
    
    NAME = "chatgpt"
    
    def __init__(self, config: ChatGPTConfig):
        """Initialize ChatGPT adapter."""
        self.config = config
        self.base_url = config.base_url.rstrip("/")
        self._init_error: str | None = None
        
        if not config.api_key or "your-" in config.api_key:
            self._init_error = "Missing or placeholder api_key - update config.yaml"
    
    def _get_headers(self) -> dict[str, str]:
        """Get HTTP headers."""
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }
        if self.config.organization_id:
            headers["OpenAI-Organization"] = self.config.organization_id
        return headers
    
    async def provision_user(self, user: UserData) -> ProvisionResult:
        """Invite user to ChatGPT organization."""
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
        
        payload = {
            "email": user.email,
            "role": self.config.default_role,
        }
        
        logger.info("Inviting user to ChatGPT", email=user.email)
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/organization/invites",
                headers=self._get_headers(),
                json=payload,
            )
            
            if response.status_code in (200, 201):
                data = response.json()
                logger.info("User invited", email=user.email, invite_id=data.get("id"))
                return ProvisionResult(
                    adapter=self.NAME,
                    success=True,
                    message="Invitation sent",
                    system_user_id=data.get("id"),
                )
            elif response.status_code == 409:
                existing = await self.get_user(user.email)
                return ProvisionResult(
                    adapter=self.NAME,
                    success=True,
                    message="User already invited",
                    system_user_id=existing.get("id") if existing else None,
                )
            else:
                error = self._parse_error(response)
                logger.error("Failed to invite user", email=user.email, error=error)
                return ProvisionResult(adapter=self.NAME, success=False, error=error)
    
    async def deprovision_user(self, system_user_id: str) -> ProvisionResult:
        """Remove user from ChatGPT organization."""
        logger.info("Removing user", user_id=system_user_id)
        
        async with httpx.AsyncClient() as client:
            response = await client.delete(
                f"{self.base_url}/organization/users/{system_user_id}",
                headers=self._get_headers(),
            )
            
            if response.status_code in (200, 204):
                logger.info("User removed", user_id=system_user_id)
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
            # Check users
            response = await client.get(
                f"{self.base_url}/organization/users",
                headers=self._get_headers(),
            )
            
            if response.status_code == 200:
                for user in response.json().get("data", []):
                    if user.get("email", "").lower() == identifier.lower():
                        return user
                    if user.get("id") == identifier:
                        return user
            
            # Check pending invites
            response = await client.get(
                f"{self.base_url}/organization/invites",
                headers=self._get_headers(),
            )
            
            if response.status_code == 200:
                for invite in response.json().get("data", []):
                    if invite.get("email", "").lower() == identifier.lower():
                        return {**invite, "status": "invited"}
            
            return None
    
    async def update_user(self, system_user_id: str, user: UserData) -> ProvisionResult:
        """Update user role."""
        role = user.attributes.get("chatgpt_role") if user.attributes else None
        if not role:
            return ProvisionResult(adapter=self.NAME, success=True, message="No updates")
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/organization/users/{system_user_id}",
                headers=self._get_headers(),
                json={"role": role},
            )
            
            if response.status_code == 200:
                return ProvisionResult(
                    adapter=self.NAME,
                    success=True,
                    message=f"Role updated to {role}",
                    system_user_id=system_user_id,
                )
            else:
                error = self._parse_error(response)
                return ProvisionResult(adapter=self.NAME, success=False, error=error)
    
    async def check_connection(self) -> bool:
        """Check ChatGPT API connectivity."""
        if self._init_error:
            logger.error("ChatGPT not configured", error=self._init_error)
            return False
        
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.base_url}/organization/users",
                    headers=self._get_headers(),
                    params={"limit": 1},
                )
                return response.status_code == 200
        except Exception as e:
            logger.error("Connection check failed", error=str(e))
            return False
    
    def _parse_error(self, response: httpx.Response) -> str:
        """Parse error response."""
        try:
            error = response.json().get("error", {})
            return error.get("message", str(response.status_code))
        except Exception:
            return f"HTTP {response.status_code}"
