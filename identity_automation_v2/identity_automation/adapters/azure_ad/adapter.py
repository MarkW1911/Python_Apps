"""Azure AD / Microsoft Entra ID adapter.

Uses Microsoft Graph API for user provisioning.
Supports both app-only and delegated (interactive) authentication.
"""

import json
import secrets
import string
from pathlib import Path
from typing import Any

import httpx
from msal import ConfidentialClientApplication, PublicClientApplication, SerializableTokenCache

from identity_automation.adapters import BaseAdapter
from identity_automation.core.config_loader import AzureADConfig
from identity_automation.core.logging import get_logger
from identity_automation.core.models import UserData, ProvisionResult

logger = get_logger(__name__)

GRAPH_API_URL = "https://graph.microsoft.com/v1.0"

# Microsoft's well-known public client ID for Azure CLI / device code flow
# This is safe to use - it's Microsoft's official public client for CLI tools
AZURE_CLI_CLIENT_ID = "04b07795-8ddb-461a-bbee-02f9e1bf7b46"

# Scopes needed for user/group management
GRAPH_SCOPES = [
    "https://graph.microsoft.com/User.Read",
    "https://graph.microsoft.com/User.ReadWrite.All",
    "https://graph.microsoft.com/Group.Read.All",
    "https://graph.microsoft.com/GroupMember.ReadWrite.All",
]

# Token cache file location
TOKEN_CACHE_FILE = Path.home() / ".identity_automation" / "token_cache.json"


def _load_token_cache() -> SerializableTokenCache:
    """Load token cache from disk."""
    cache = SerializableTokenCache()
    
    if TOKEN_CACHE_FILE.exists():
        try:
            cache.deserialize(TOKEN_CACHE_FILE.read_text())
            logger.info("Loaded token cache from disk")
        except Exception as e:
            logger.warning("Failed to load token cache", error=str(e))
    
    return cache


def _save_token_cache(cache: SerializableTokenCache) -> None:
    """Save token cache to disk."""
    if cache.has_state_changed:
        try:
            TOKEN_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            TOKEN_CACHE_FILE.write_text(cache.serialize())
            logger.info("Saved token cache to disk")
        except Exception as e:
            logger.warning("Failed to save token cache", error=str(e))


class AzureADAdapter(BaseAdapter):
    """Azure AD adapter using Microsoft Graph API."""
    
    NAME = "azure_ad"
    
    def __init__(self, config: AzureADConfig):
        """Initialize Azure AD adapter.
        
        Args:
            config: Azure AD configuration
        """
        self.config = config
        self._access_token: str | None = None
        self._msal_app = None
        self._init_error: str | None = None
        self._use_interactive = False
        self._token_cache: SerializableTokenCache | None = None
        
        # Check if we should use interactive (delegated) auth
        # Use interactive if client_id/client_secret are missing or placeholders
        has_app_creds = (
            config.client_id and 
            config.client_secret and 
            "your-" not in config.client_id and
            "your-" not in config.client_secret
        )
        
        if not config.tenant_id or "your-" in config.tenant_id:
            self._init_error = "Missing tenant_id - update config.yaml"
            return
        
        if has_app_creds:
            # App-only authentication (service principal)
            try:
                self._msal_app = ConfidentialClientApplication(
                    client_id=config.client_id,
                    client_credential=config.client_secret,
                    authority=f"https://login.microsoftonline.com/{config.tenant_id}",
                )
                logger.info("Azure AD using app-only authentication")
            except Exception as e:
                self._init_error = f"MSAL initialization failed: {e}"
        else:
            # Interactive authentication (delegated/user)
            try:
                # Load persistent token cache
                self._token_cache = _load_token_cache()
                
                self._msal_app = PublicClientApplication(
                    client_id=AZURE_CLI_CLIENT_ID,
                    authority=f"https://login.microsoftonline.com/{config.tenant_id}",
                    token_cache=self._token_cache,
                )
                self._use_interactive = True
                logger.info("Azure AD using interactive authentication")
            except Exception as e:
                self._init_error = f"MSAL initialization failed: {e}"
    
    async def _get_access_token(self) -> str:
        """Acquire access token using appropriate flow."""
        # Return cached token if available
        if self._access_token:
            return self._access_token
        
        if self._use_interactive:
            token = self._get_token_interactive_sync()
        else:
            token = self._get_token_app_only_sync()
        
        self._access_token = token
        return token
    
    def _get_token_app_only_sync(self) -> str:
        """Acquire token using client credentials (app-only)."""
        result = self._msal_app.acquire_token_for_client(
            scopes=["https://graph.microsoft.com/.default"]
        )
        
        if "access_token" not in result:
            error = result.get("error_description", "Unknown error")
            raise RuntimeError(f"Failed to acquire Azure AD token: {error}")
        
        return result["access_token"]
    
    def _get_token_interactive_sync(self) -> str:
        """Acquire token using device code flow (interactive)."""
        import webbrowser
        
        # First, try to get token silently from cache
        accounts = self._msal_app.get_accounts()
        if accounts:
            result = self._msal_app.acquire_token_silent(GRAPH_SCOPES, account=accounts[0])
            if result and "access_token" in result:
                logger.info("Using cached Azure AD token")
                print("✓ Using cached authentication\n")
                return result["access_token"]
        
        # No cached token, need to authenticate
        flow = self._msal_app.initiate_device_flow(scopes=GRAPH_SCOPES)
        
        if "user_code" not in flow:
            error = flow.get("error_description", "Failed to initiate device flow")
            raise RuntimeError(f"Device flow error: {error}")
        
        # Print instructions for the user
        print("\n" + "=" * 60)
        print("AZURE AD AUTHENTICATION REQUIRED")
        print("=" * 60)
        print(f"\nYour code: {flow['user_code']}")
        print("\nOpening browser to https://microsoft.com/devicelogin ...")
        print("Paste the code above and sign in with your Azure AD account.")
        print("\nWaiting for authentication...")
        print("=" * 60 + "\n")
        
        # Auto-open browser
        try:
            webbrowser.open("https://microsoft.com/devicelogin")
        except Exception:
            print("Could not open browser automatically.")
            print("Please open https://microsoft.com/devicelogin manually.")
        
        # Wait for user to complete authentication (blocking call)
        result = self._msal_app.acquire_token_by_device_flow(flow)
        
        if "access_token" not in result:
            error = result.get("error_description", "Unknown error")
            raise RuntimeError(f"Failed to acquire token: {error}")
        
        # Save token cache to disk
        if self._token_cache:
            _save_token_cache(self._token_cache)
        
        logger.info("Interactive authentication successful", 
                   user=result.get("id_token_claims", {}).get("preferred_username", "unknown"))
        print("✓ Authentication successful!\n")
        
        return result["access_token"]
    
    def _get_headers(self) -> dict[str, str]:
        """Get HTTP headers."""
        if not self._access_token:
            raise RuntimeError("Access token not available")
        return {
            "Authorization": f"Bearer {self._access_token}",
            "Content-Type": "application/json",
        }
    
    def _generate_password(self) -> str:
        """Generate temporary password."""
        chars = string.ascii_letters + string.digits + "!@#$%^&*"
        password = [
            secrets.choice(string.ascii_uppercase),
            secrets.choice(string.ascii_lowercase),
            secrets.choice(string.digits),
            secrets.choice("!@#$%^&*"),
        ]
        password.extend(secrets.choice(chars) for _ in range(12))
        secrets.SystemRandom().shuffle(password)
        return "".join(password)
    
    async def provision_user(self, user: UserData) -> ProvisionResult:
        """Create user in Azure AD."""
        if self._init_error:
            return ProvisionResult(
                adapter=self.NAME,
                success=False,
                error=self._init_error,
            )
        
        self._access_token = await self._get_access_token()
        
        # Check if exists
        existing = await self.get_user(user.email)
        if existing:
            logger.info("User already exists", email=user.email)
            return ProvisionResult(
                adapter=self.NAME,
                success=True,
                message="User already exists",
                system_user_id=existing["id"],
            )
        
        temp_password = self._generate_password()
        
        payload = {
            "accountEnabled": True,
            "displayName": user.display_name,
            "givenName": user.first_name,
            "surname": user.last_name,
            "mailNickname": user.email.split("@")[0],
            "userPrincipalName": user.email,
            "mail": user.email,
            "passwordProfile": {
                "forceChangePasswordNextSignIn": True,
                "password": temp_password,
            },
            "usageLocation": self.config.default_usage_location,
        }
        
        if user.department:
            payload["department"] = user.department
        if user.job_title:
            payload["jobTitle"] = user.job_title
        if user.employee_id:
            payload["employeeId"] = user.employee_id
        
        logger.info("Creating user in Azure AD", email=user.email)
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{GRAPH_API_URL}/users",
                headers=self._get_headers(),
                json=payload,
            )
            
            if response.status_code == 201:
                data = response.json()
                logger.info("User created", email=user.email, azure_id=data["id"])
                
                # Assign licenses if configured
                if self.config.license_skus:
                    for sku in self.config.license_skus:
                        await self._assign_license(data["id"], sku)
                
                # Add to groups if configured
                for group_id in self.config.default_groups:
                    await self._add_to_group(data["id"], group_id)
                
                return ProvisionResult(
                    adapter=self.NAME,
                    success=True,
                    message="User created",
                    system_user_id=data["id"],
                    external_data={"temporary_password": temp_password},
                )
            else:
                error = response.json().get("error", {}).get("message", response.text)
                logger.error("Failed to create user", email=user.email, error=error)
                return ProvisionResult(
                    adapter=self.NAME,
                    success=False,
                    error=error,
                )
    
    async def deprovision_user(self, system_user_id: str) -> ProvisionResult:
        """Disable user in Azure AD."""
        self._access_token = await self._get_access_token()
        
        logger.info("Disabling user", azure_id=system_user_id)
        
        async with httpx.AsyncClient() as client:
            # Disable account
            response = await client.patch(
                f"{GRAPH_API_URL}/users/{system_user_id}",
                headers=self._get_headers(),
                json={"accountEnabled": False},
            )
            
            if response.status_code != 204:
                error = response.json().get("error", {}).get("message", response.text)
                return ProvisionResult(
                    adapter=self.NAME,
                    success=False,
                    error=error,
                )
            
            # Revoke sessions
            await client.post(
                f"{GRAPH_API_URL}/users/{system_user_id}/revokeSignInSessions",
                headers=self._get_headers(),
            )
            
            logger.info("User disabled", azure_id=system_user_id)
            return ProvisionResult(
                adapter=self.NAME,
                success=True,
                message="User disabled and sessions revoked",
                system_user_id=system_user_id,
            )
    
    async def get_user(self, identifier: str) -> dict[str, Any] | None:
        """Get user by email or ID."""
        self._access_token = await self._get_access_token()
        
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{GRAPH_API_URL}/users/{identifier}",
                headers=self._get_headers(),
                params={"$select": "id,displayName,givenName,surname,mail,userPrincipalName,accountEnabled,department,jobTitle"},
            )
            
            if response.status_code == 200:
                return response.json()
            return None
    
    async def enable_user(self, system_user_id: str) -> ProvisionResult:
        """Enable a disabled user account in Azure AD."""
        if self._init_error:
            return ProvisionResult(
                adapter=self.NAME,
                success=False,
                error=self._init_error,
            )
        
        self._access_token = await self._get_access_token()
        
        logger.info("Enabling user", azure_id=system_user_id)
        
        async with httpx.AsyncClient() as client:
            response = await client.patch(
                f"{GRAPH_API_URL}/users/{system_user_id}",
                headers=self._get_headers(),
                json={"accountEnabled": True},
            )
            
            if response.status_code == 204:
                logger.info("User enabled", azure_id=system_user_id)
                return ProvisionResult(
                    adapter=self.NAME,
                    success=True,
                    message="User account enabled",
                    system_user_id=system_user_id,
                )
            else:
                error = response.json().get("error", {}).get("message", response.text)
                logger.error("Failed to enable user", azure_id=system_user_id, error=error)
                return ProvisionResult(
                    adapter=self.NAME,
                    success=False,
                    error=error,
                )
    
    async def update_user(self, system_user_id: str, user: UserData) -> ProvisionResult:
        """Update user attributes."""
        self._access_token = await self._get_access_token()
        
        payload: dict[str, Any] = {}
        if user.first_name:
            payload["givenName"] = user.first_name
        if user.last_name:
            payload["surname"] = user.last_name
        if user.display_name:
            payload["displayName"] = user.display_name
        if user.department:
            payload["department"] = user.department
        if user.job_title:
            payload["jobTitle"] = user.job_title
        
        if not payload:
            return ProvisionResult(adapter=self.NAME, success=True, message="No updates")
        
        async with httpx.AsyncClient() as client:
            response = await client.patch(
                f"{GRAPH_API_URL}/users/{system_user_id}",
                headers=self._get_headers(),
                json=payload,
            )
            
            if response.status_code == 204:
                return ProvisionResult(
                    adapter=self.NAME,
                    success=True,
                    message="User updated",
                    system_user_id=system_user_id,
                )
            else:
                error = response.json().get("error", {}).get("message", response.text)
                return ProvisionResult(adapter=self.NAME, success=False, error=error)
    
    async def check_connection(self) -> bool:
        """Check Azure AD connectivity."""
        if self._init_error:
            logger.error("Azure AD not configured", error=self._init_error)
            return False
        
        try:
            self._access_token = await self._get_access_token()
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{GRAPH_API_URL}/organization",
                    headers=self._get_headers(),
                )
                return response.status_code == 200
        except Exception as e:
            logger.error("Connection check failed", error=str(e))
            return False
    
    async def _assign_license(self, user_id: str, sku_id: str) -> None:
        """Assign license to user."""
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{GRAPH_API_URL}/users/{user_id}/assignLicense",
                headers=self._get_headers(),
                json={"addLicenses": [{"skuId": sku_id}], "removeLicenses": []},
            )
    
    async def _add_to_group(self, user_id: str, group_id: str) -> None:
        """Add user to group."""
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{GRAPH_API_URL}/groups/{group_id}/members/$ref",
                headers=self._get_headers(),
                json={"@odata.id": f"{GRAPH_API_URL}/directoryObjects/{user_id}"},
            )
    
    async def get_user_groups(self, user_identifier: str) -> list[dict[str, Any]]:
        """Get all groups a user is a member of.
        
        Args:
            user_identifier: User email or Azure AD ID
            
        Returns:
            List of group objects with id, displayName, description
        """
        if self._init_error:
            logger.error("Azure AD not configured", error=self._init_error)
            return []
        
        self._access_token = await self._get_access_token()
        
        # Get user ID if email provided
        user = await self.get_user(user_identifier)
        if not user:
            logger.error("User not found", identifier=user_identifier)
            return []
        
        user_id = user["id"]
        groups = []
        
        async with httpx.AsyncClient() as client:
            # Get member groups (transitive - includes nested groups)
            response = await client.get(
                f"{GRAPH_API_URL}/users/{user_id}/memberOf",
                headers=self._get_headers(),
                params={"$select": "id,displayName,description,groupTypes,mailEnabled,securityEnabled"},
            )
            
            if response.status_code == 200:
                data = response.json()
                for item in data.get("value", []):
                    # Only include groups (not roles or other directory objects)
                    if item.get("@odata.type") == "#microsoft.graph.group":
                        groups.append({
                            "id": item["id"],
                            "displayName": item.get("displayName", ""),
                            "description": item.get("description", ""),
                            "groupTypes": item.get("groupTypes", []),
                            "mailEnabled": item.get("mailEnabled", False),
                            "securityEnabled": item.get("securityEnabled", False),
                        })
                
                logger.info("Retrieved user groups", 
                           user=user_identifier, 
                           group_count=len(groups))
            else:
                error = response.json().get("error", {}).get("message", response.text)
                logger.error("Failed to get user groups", user=user_identifier, error=error)
        
        return groups
    
    async def clone_groups(
        self, 
        source_email: str, 
        target_email: str,
        dry_run: bool = False,
        execute: bool = True,
    ) -> dict[str, Any]:
        """Clone group memberships from one user to another.
        
        Args:
            source_email: Email of user to copy groups FROM
            target_email: Email of user to copy groups TO
            dry_run: If True, only report what would happen
            execute: If False, only return preview without making changes
            
        Returns:
            Dict with results: {
                "success": bool,
                "source_user": str,
                "target_user": str,
                "groups_found": int,
                "groups_to_add": list[str],  # Groups that will be added (preview)
                "groups_added": list[str],   # Groups actually added (after execute)
                "groups_skipped": list[str],
                "groups_failed": list[str],
                "errors": list[str],
            }
        """
        result = {
            "success": False,
            "source_user": source_email,
            "target_user": target_email,
            "groups_found": 0,
            "groups_to_add": [],
            "groups_added": [],
            "groups_skipped": [],
            "groups_failed": [],
            "errors": [],
        }
        
        if self._init_error:
            result["errors"].append(self._init_error)
            return result
        
        self._access_token = await self._get_access_token()
        
        # Get source user
        source_user = await self.get_user(source_email)
        if not source_user:
            result["errors"].append(f"Source user not found: {source_email}")
            return result
        
        # Get target user
        target_user = await self.get_user(target_email)
        if not target_user:
            result["errors"].append(f"Target user not found: {target_email}")
            return result
        
        target_user_id = target_user["id"]
        
        # Get source user's groups
        source_groups = await self.get_user_groups(source_email)
        result["groups_found"] = len(source_groups)
        
        if not source_groups:
            result["errors"].append(f"No groups found for source user: {source_email}")
            return result
        
        # Get target user's existing groups
        target_groups = await self.get_user_groups(target_email)
        target_group_ids = {g["id"] for g in target_groups}
        
        # Calculate what will be added vs skipped
        groups_to_process = []
        for group in source_groups:
            group_id = group["id"]
            group_name = group["displayName"]
            
            if group_id in target_group_ids:
                result["groups_skipped"].append(group_name)
            else:
                result["groups_to_add"].append(group_name)
                groups_to_process.append(group)
        
        # If only preview requested, return now
        if not execute or dry_run:
            result["success"] = True
            if dry_run:
                result["groups_added"] = result["groups_to_add"].copy()
            logger.info("Group clone preview", 
                       source=source_email, 
                       target=target_email,
                       to_add=len(result["groups_to_add"]),
                       skipped=len(result["groups_skipped"]))
            return result
        
        logger.info("Cloning groups", 
                   source=source_email, 
                   target=target_email,
                   source_groups=len(source_groups),
                   target_existing_groups=len(target_groups),
                   dry_run=dry_run)
        
        # Add target user to each group
        async with httpx.AsyncClient() as client:
            for group in groups_to_process:
                group_id = group["id"]
                group_name = group["displayName"]
                
                # Add to group
                try:
                    response = await client.post(
                        f"{GRAPH_API_URL}/groups/{group_id}/members/$ref",
                        headers=self._get_headers(),
                        json={"@odata.id": f"{GRAPH_API_URL}/directoryObjects/{target_user_id}"},
                    )
                    
                    if response.status_code in (204, 200):
                        result["groups_added"].append(group_name)
                        logger.info("Added to group", group=group_name, target=target_email)
                    elif response.status_code == 400:
                        # Often means already a member (race condition) or group doesn't allow
                        error_msg = response.json().get("error", {}).get("message", "")
                        if "already exist" in error_msg.lower():
                            result["groups_skipped"].append(group_name)
                        else:
                            result["groups_failed"].append(group_name)
                            logger.warning("Failed to add to group", 
                                          group=group_name, 
                                          error=error_msg)
                    else:
                        error = response.json().get("error", {}).get("message", response.text)
                        result["groups_failed"].append(group_name)
                        logger.error("Failed to add to group", 
                                    group=group_name, 
                                    target=target_email, 
                                    error=error)
                except Exception as e:
                    result["groups_failed"].append(group_name)
                    logger.error("Exception adding to group", 
                                group=group_name, 
                                error=str(e))
        
        result["success"] = len(result["groups_failed"]) == 0
        
        logger.info("Group cloning complete",
                   source=source_email,
                   target=target_email,
                   added=len(result["groups_added"]),
                   skipped=len(result["groups_skipped"]),
                   failed=len(result["groups_failed"]))
        
        return result
