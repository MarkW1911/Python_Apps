"""Tests for Azure AD group cloning feature.

Run with: pytest tests/test_clone_groups.py -v
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch


# Mock user data returned by Azure AD
MOCK_USERS = {
    "jane.smith@example.com": {
        "id": "jane-guid-1234",
        "displayName": "Jane Smith",
        "mail": "jane.smith@example.com",
    },
    "john.doe@example.com": {
        "id": "john-guid-5678",
        "displayName": "John Doe",
        "mail": "john.doe@example.com",
    },
}

# Mock groups that jane.smith belongs to
JANE_GROUPS = [
    {
        "@odata.type": "#microsoft.graph.group",
        "id": "group-engineering-001",
        "displayName": "Engineering Team",
        "description": "All engineers",
        "groupTypes": [],
        "mailEnabled": False,
        "securityEnabled": True,
    },
    {
        "@odata.type": "#microsoft.graph.group",
        "id": "group-all-employees-002",
        "displayName": "All Employees",
        "description": "Company-wide group",
        "groupTypes": ["Unified"],
        "mailEnabled": True,
        "securityEnabled": False,
    },
    {
        "@odata.type": "#microsoft.graph.group",
        "id": "group-project-alpha-003",
        "displayName": "Project Alpha",
        "description": "Project Alpha team",
        "groupTypes": [],
        "mailEnabled": False,
        "securityEnabled": True,
    },
    {
        "@odata.type": "#microsoft.graph.directoryRole",  # Not a group - should be filtered
        "id": "role-reader-999",
        "displayName": "Global Reader",
    },
]

# Mock groups that john.doe already belongs to
JOHN_GROUPS = [
    {
        "@odata.type": "#microsoft.graph.group",
        "id": "group-all-employees-002",  # Same as jane - should be skipped
        "displayName": "All Employees",
        "description": "Company-wide group",
        "groupTypes": ["Unified"],
        "mailEnabled": True,
        "securityEnabled": False,
    },
]


class MockResponse:
    """Mock HTTP response."""
    
    def __init__(self, status_code: int, json_data: dict = None):
        self.status_code = status_code
        self._json_data = json_data or {}
    
    def json(self):
        return self._json_data


class TestGetUserGroups:
    """Tests for get_user_groups method."""
    
    @pytest.mark.asyncio
    async def test_get_user_groups_returns_only_groups(self):
        """Should filter out non-group objects like directoryRoles."""
        from identity_automation.adapters.azure_ad.adapter import AzureADAdapter
        from identity_automation.core.config_loader import AzureADConfig
        
        # Create adapter with mock config
        config = AzureADConfig(
            enabled=True,
            tenant_id="test-tenant",
            client_id="test-client",
            client_secret="test-secret",
        )
        
        adapter = AzureADAdapter(config)
        adapter._init_error = None  # Clear any init errors
        adapter._access_token = "mock-token"
        
        # Mock the HTTP client
        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value.__aenter__.return_value = mock_client
            
            # Mock get_user response
            mock_client.get.side_effect = [
                # First call: get_user
                MockResponse(200, MOCK_USERS["jane.smith@example.com"]),
                # Second call: memberOf
                MockResponse(200, {"value": JANE_GROUPS}),
            ]
            
            # Mock _get_access_token
            adapter._get_access_token = AsyncMock(return_value="mock-token")
            
            groups = await adapter.get_user_groups("jane.smith@example.com")
        
        # Should return 3 groups (filtering out the directoryRole)
        assert len(groups) == 3
        
        # Verify group names
        group_names = [g["displayName"] for g in groups]
        assert "Engineering Team" in group_names
        assert "All Employees" in group_names
        assert "Project Alpha" in group_names
        assert "Global Reader" not in group_names  # This was a role, not a group
    
    @pytest.mark.asyncio
    async def test_get_user_groups_user_not_found(self):
        """Should return empty list if user doesn't exist."""
        from identity_automation.adapters.azure_ad.adapter import AzureADAdapter
        from identity_automation.core.config_loader import AzureADConfig
        
        config = AzureADConfig(
            enabled=True,
            tenant_id="test-tenant",
            client_id="test-client",
            client_secret="test-secret",
        )
        
        adapter = AzureADAdapter(config)
        adapter._init_error = None
        adapter._access_token = "mock-token"
        
        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value.__aenter__.return_value = mock_client
            
            # User not found
            mock_client.get.return_value = MockResponse(404)
            
            adapter._get_access_token = AsyncMock(return_value="mock-token")
            
            groups = await adapter.get_user_groups("nonexistent@example.com")
        
        assert groups == []


class TestCloneGroups:
    """Tests for clone_groups method."""
    
    @pytest.mark.asyncio
    async def test_clone_groups_success(self):
        """Should clone groups from source to target user."""
        from identity_automation.adapters.azure_ad.adapter import AzureADAdapter
        from identity_automation.core.config_loader import AzureADConfig
        
        config = AzureADConfig(
            enabled=True,
            tenant_id="test-tenant",
            client_id="test-client",
            client_secret="test-secret",
        )
        
        adapter = AzureADAdapter(config)
        adapter._init_error = None
        adapter._access_token = "mock-token"
        adapter._get_access_token = AsyncMock(return_value="mock-token")
        
        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value.__aenter__.return_value = mock_client
            
            # Setup mock responses
            def get_side_effect(url, **kwargs):
                if "jane.smith" in url:
                    return MockResponse(200, MOCK_USERS["jane.smith@example.com"])
                elif "john.doe" in url:
                    return MockResponse(200, MOCK_USERS["john.doe@example.com"])
                elif "jane-guid-1234/memberOf" in url:
                    return MockResponse(200, {"value": JANE_GROUPS})
                elif "john-guid-5678/memberOf" in url:
                    return MockResponse(200, {"value": JOHN_GROUPS})
                return MockResponse(404)
            
            mock_client.get.side_effect = get_side_effect
            
            # All group additions succeed
            mock_client.post.return_value = MockResponse(204)
            
            result = await adapter.clone_groups(
                "jane.smith@example.com",
                "john.doe@example.com",
                dry_run=False,
            )
        
        assert result["success"] is True
        assert result["groups_found"] == 3  # 3 groups (role filtered out)
        assert len(result["groups_added"]) == 2  # Engineering + Project Alpha
        assert len(result["groups_skipped"]) == 1  # All Employees (already member)
        assert len(result["groups_failed"]) == 0
        assert "Engineering Team" in result["groups_added"]
        assert "Project Alpha" in result["groups_added"]
        assert "All Employees" in result["groups_skipped"]
    
    @pytest.mark.asyncio
    async def test_clone_groups_dry_run(self):
        """Dry run should not make any POST requests."""
        from identity_automation.adapters.azure_ad.adapter import AzureADAdapter
        from identity_automation.core.config_loader import AzureADConfig
        
        config = AzureADConfig(
            enabled=True,
            tenant_id="test-tenant",
            client_id="test-client",
            client_secret="test-secret",
        )
        
        adapter = AzureADAdapter(config)
        adapter._init_error = None
        adapter._access_token = "mock-token"
        adapter._get_access_token = AsyncMock(return_value="mock-token")
        
        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value.__aenter__.return_value = mock_client
            
            def get_side_effect(url, **kwargs):
                if "jane.smith" in url:
                    return MockResponse(200, MOCK_USERS["jane.smith@example.com"])
                elif "john.doe" in url:
                    return MockResponse(200, MOCK_USERS["john.doe@example.com"])
                elif "jane-guid-1234/memberOf" in url:
                    return MockResponse(200, {"value": JANE_GROUPS})
                elif "john-guid-5678/memberOf" in url:
                    return MockResponse(200, {"value": JOHN_GROUPS})
                return MockResponse(404)
            
            mock_client.get.side_effect = get_side_effect
            
            result = await adapter.clone_groups(
                "jane.smith@example.com",
                "john.doe@example.com",
                dry_run=True,  # DRY RUN
            )
        
        # POST should never be called in dry run
        mock_client.post.assert_not_called()
        
        # But groups should still be "added" (simulated)
        assert len(result["groups_added"]) == 2
        assert len(result["groups_skipped"]) == 1
    
    @pytest.mark.asyncio
    async def test_clone_groups_source_not_found(self):
        """Should fail if source user doesn't exist."""
        from identity_automation.adapters.azure_ad.adapter import AzureADAdapter
        from identity_automation.core.config_loader import AzureADConfig
        
        config = AzureADConfig(
            enabled=True,
            tenant_id="test-tenant",
            client_id="test-client",
            client_secret="test-secret",
        )
        
        adapter = AzureADAdapter(config)
        adapter._init_error = None
        adapter._access_token = "mock-token"
        adapter._get_access_token = AsyncMock(return_value="mock-token")
        
        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value.__aenter__.return_value = mock_client
            
            # Source user not found
            mock_client.get.return_value = MockResponse(404)
            
            result = await adapter.clone_groups(
                "nonexistent@example.com",
                "john.doe@example.com",
            )
        
        assert result["success"] is False
        assert "Source user not found" in result["errors"][0]
    
    @pytest.mark.asyncio
    async def test_clone_groups_target_not_found(self):
        """Should fail if target user doesn't exist."""
        from identity_automation.adapters.azure_ad.adapter import AzureADAdapter
        from identity_automation.core.config_loader import AzureADConfig
        
        config = AzureADConfig(
            enabled=True,
            tenant_id="test-tenant",
            client_id="test-client",
            client_secret="test-secret",
        )
        
        adapter = AzureADAdapter(config)
        adapter._init_error = None
        adapter._access_token = "mock-token"
        adapter._get_access_token = AsyncMock(return_value="mock-token")
        
        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value.__aenter__.return_value = mock_client
            
            def get_side_effect(url, **kwargs):
                if "jane.smith" in url:
                    return MockResponse(200, MOCK_USERS["jane.smith@example.com"])
                # Target not found
                return MockResponse(404)
            
            mock_client.get.side_effect = get_side_effect
            
            result = await adapter.clone_groups(
                "jane.smith@example.com",
                "nonexistent@example.com",
            )
        
        assert result["success"] is False
        assert "Target user not found" in result["errors"][0]
    
    @pytest.mark.asyncio
    async def test_clone_groups_partial_failure(self):
        """Should handle partial failures (some groups fail to add)."""
        from identity_automation.adapters.azure_ad.adapter import AzureADAdapter
        from identity_automation.core.config_loader import AzureADConfig
        
        config = AzureADConfig(
            enabled=True,
            tenant_id="test-tenant",
            client_id="test-client",
            client_secret="test-secret",
        )
        
        adapter = AzureADAdapter(config)
        adapter._init_error = None
        adapter._access_token = "mock-token"
        adapter._get_access_token = AsyncMock(return_value="mock-token")
        
        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value.__aenter__.return_value = mock_client
            
            def get_side_effect(url, **kwargs):
                if "jane.smith" in url:
                    return MockResponse(200, MOCK_USERS["jane.smith@example.com"])
                elif "john.doe" in url:
                    return MockResponse(200, MOCK_USERS["john.doe@example.com"])
                elif "jane-guid-1234/memberOf" in url:
                    return MockResponse(200, {"value": JANE_GROUPS})
                elif "john-guid-5678/memberOf" in url:
                    return MockResponse(200, {"value": JOHN_GROUPS})
                return MockResponse(404)
            
            mock_client.get.side_effect = get_side_effect
            
            # First POST succeeds, second fails
            mock_client.post.side_effect = [
                MockResponse(204),  # Engineering Team - success
                MockResponse(403, {"error": {"message": "Insufficient privileges"}}),  # Project Alpha - fail
            ]
            
            result = await adapter.clone_groups(
                "jane.smith@example.com",
                "john.doe@example.com",
            )
        
        assert result["success"] is False  # Partial failure = not success
        assert len(result["groups_added"]) == 1
        assert len(result["groups_failed"]) == 1
        assert "Engineering Team" in result["groups_added"]
        assert "Project Alpha" in result["groups_failed"]


class TestCloneGroupsWorkflow:
    """Tests for the workflow-level clone_user_groups function."""
    
    @pytest.mark.asyncio
    async def test_workflow_clone_groups_no_adapter(self):
        """Should return error if Azure AD adapter is not available."""
        from identity_automation.core.workflow import clone_user_groups
        
        with patch("identity_automation.core.workflow.get_adapter") as mock_get:
            mock_get.return_value = None  # No adapter available
            
            with patch("identity_automation.core.workflow.get_config") as mock_config:
                mock_config.return_value.settings.dry_run = False
                
                result = await clone_user_groups(
                    "jane@example.com",
                    "john@example.com",
                )
        
        assert result["success"] is False
        assert "Azure AD adapter not available" in result["errors"][0]


# Run a quick simulation without pytest
if __name__ == "__main__":
    print("=" * 60)
    print("Clone Groups Feature - Manual Test Simulation")
    print("=" * 60)
    
    print("\nScenario: Clone groups from jane.smith to john.doe")
    print("\nSource user (jane.smith) groups:")
    for g in JANE_GROUPS:
        if g.get("@odata.type") == "#microsoft.graph.group":
            print(f"  - {g['displayName']}")
    
    print("\nTarget user (john.doe) existing groups:")
    for g in JOHN_GROUPS:
        print(f"  - {g['displayName']}")
    
    print("\nExpected results:")
    print("  Groups to add: Engineering Team, Project Alpha")
    print("  Groups to skip: All Employees (already member)")
    print("  Roles filtered out: Global Reader")
    
    print("\nRun 'pytest tests/test_clone_groups.py -v' to execute tests")
