"""Tests for adapter functionality."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from identity_automation.core.models import UserData, ProvisionResult
from identity_automation.core.config_loader import ZoomConfig, MiroConfig, HubSpotConfig
from identity_automation.adapters.zoom import ZoomAdapter
from identity_automation.adapters.miro import MiroAdapter
from identity_automation.adapters.hubspot import HubSpotAdapter


class TestUserData:
    """Tests for UserData model."""
    
    def test_create_user_data(self, sample_user):
        """Test creating UserData."""
        assert sample_user.email == "john.doe@example.com"
        assert sample_user.first_name == "John"
        assert sample_user.last_name == "Doe"
        assert sample_user.full_name == "John Doe"
    
    def test_display_name_auto_generated(self):
        """Test display name is auto-generated."""
        user = UserData(
            email="test@example.com",
            first_name="Test",
            last_name="User",
        )
        assert user.display_name == "Test User"
    
    def test_to_dict(self, sample_user):
        """Test converting to dictionary."""
        data = sample_user.to_dict()
        
        assert data["email"] == "john.doe@example.com"
        assert data["first_name"] == "John"
        assert data["department"] == "Engineering"


class TestProvisionResult:
    """Tests for ProvisionResult model."""
    
    def test_success_result(self):
        """Test creating successful result."""
        result = ProvisionResult(
            adapter="zoom",
            success=True,
            message="User created",
            system_user_id="zoom-123",
        )
        
        assert result.success is True
        assert result.error is None
        assert result.system_user_id == "zoom-123"
    
    def test_failure_result(self):
        """Test creating failed result."""
        result = ProvisionResult(
            adapter="zoom",
            success=False,
            error="API error",
        )
        
        assert result.success is False
        assert result.error == "API error"
        assert result.system_user_id is None
    
    def test_to_dict(self):
        """Test converting to dictionary."""
        result = ProvisionResult(
            adapter="zoom",
            success=True,
            message="Done",
        )
        data = result.to_dict()
        
        assert data["adapter"] == "zoom"
        assert data["success"] is True
        assert "timestamp" in data


class TestZoomAdapter:
    """Tests for Zoom SCIM adapter."""
    
    @pytest.fixture
    def zoom_adapter(self):
        """Create Zoom adapter with test config."""
        config = ZoomConfig(
            enabled=True,
            base_url="https://api.zoom.us/scim2",
            scim_token="test-token",
        )
        return ZoomAdapter(config)
    
    def test_get_headers(self, zoom_adapter):
        """Test SCIM headers."""
        headers = zoom_adapter._get_headers()
        
        assert "Bearer test-token" in headers["Authorization"]
        assert headers["Content-Type"] == "application/scim+json"
    
    def test_build_scim_user(self, zoom_adapter, sample_user):
        """Test building SCIM user representation."""
        scim_user = zoom_adapter._build_scim_user(sample_user)
        
        assert scim_user["userName"] == "john.doe@example.com"
        assert scim_user["name"]["givenName"] == "John"
        assert scim_user["name"]["familyName"] == "Doe"
        assert scim_user["active"] is True
    
    @pytest.mark.asyncio
    async def test_provision_user_success(self, zoom_adapter, sample_user):
        """Test successful user provisioning."""
        mock_response = MagicMock()
        mock_response.status_code = 201
        mock_response.json.return_value = {"id": "zoom-user-123"}
        
        with patch.object(zoom_adapter, "get_user", new_callable=AsyncMock, return_value=None):
            with patch("httpx.AsyncClient") as mock_client:
                mock_client.return_value.__aenter__.return_value.post = AsyncMock(
                    return_value=mock_response
                )
                
                result = await zoom_adapter.provision_user(sample_user)
        
        assert result.success is True
        assert result.system_user_id == "zoom-user-123"
    
    @pytest.mark.asyncio
    async def test_provision_user_already_exists(self, zoom_adapter, sample_user):
        """Test provisioning when user already exists."""
        existing_user = {"id": "existing-123", "userName": "john.doe@example.com"}
        
        with patch.object(
            zoom_adapter, "get_user", new_callable=AsyncMock, return_value=existing_user
        ):
            result = await zoom_adapter.provision_user(sample_user)
        
        assert result.success is True
        assert result.system_user_id == "existing-123"
        assert "already exists" in result.message
    
    @pytest.mark.asyncio
    async def test_deprovision_user_success(self, zoom_adapter):
        """Test successful user deprovisioning."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        
        with patch("httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__.return_value.patch = AsyncMock(
                return_value=mock_response
            )
            
            result = await zoom_adapter.deprovision_user("zoom-123")
        
        assert result.success is True
        assert result.system_user_id == "zoom-123"
    
    @pytest.mark.asyncio
    async def test_check_connection_success(self, zoom_adapter):
        """Test successful connection check."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        
        with patch("httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(
                return_value=mock_response
            )
            
            result = await zoom_adapter.check_connection()
        
        assert result is True
    
    @pytest.mark.asyncio
    async def test_check_connection_failure(self, zoom_adapter):
        """Test failed connection check."""
        with patch("httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(
                side_effect=httpx.ConnectError("Connection refused")
            )
            
            result = await zoom_adapter.check_connection()
        
        assert result is False


class TestMiroAdapter:
    """Tests for Miro SCIM adapter."""
    
    @pytest.fixture
    def miro_adapter(self):
        """Create Miro adapter with test config."""
        config = MiroConfig(
            enabled=True,
            base_url="https://miro.com/api/v1/scim",
            scim_token="test-miro-token",
        )
        return MiroAdapter(config)
    
    def test_get_headers(self, miro_adapter):
        """Test SCIM headers."""
        headers = miro_adapter._get_headers()
        
        assert "Bearer test-miro-token" in headers["Authorization"]
    
    @pytest.mark.asyncio
    async def test_provision_user_success(self, miro_adapter, sample_user):
        """Test successful provisioning."""
        mock_response = MagicMock()
        mock_response.status_code = 201
        mock_response.json.return_value = {"id": "miro-user-123"}
        
        with patch.object(miro_adapter, "get_user", new_callable=AsyncMock, return_value=None):
            with patch("httpx.AsyncClient") as mock_client:
                mock_client.return_value.__aenter__.return_value.post = AsyncMock(
                    return_value=mock_response
                )
                
                result = await miro_adapter.provision_user(sample_user)
        
        assert result.success is True
        assert result.system_user_id == "miro-user-123"


class TestHubSpotAdapter:
    """Tests for HubSpot adapter."""
    
    @pytest.fixture
    def hubspot_adapter(self):
        """Create HubSpot adapter with test config."""
        config = HubSpotConfig(
            enabled=True,
            base_url="https://api.hubapi.com",
            access_token="test-hubspot-token",
        )
        return HubSpotAdapter(config)
    
    def test_get_headers(self, hubspot_adapter):
        """Test headers."""
        headers = hubspot_adapter._get_headers()
        
        assert "Bearer test-hubspot-token" in headers["Authorization"]
        assert headers["Content-Type"] == "application/json"
    
    @pytest.mark.asyncio
    async def test_provision_user_success(self, hubspot_adapter, sample_user):
        """Test successful user invitation."""
        mock_response = MagicMock()
        mock_response.status_code = 201
        mock_response.json.return_value = {"id": "hubspot-123"}
        
        with patch.object(hubspot_adapter, "get_user", new_callable=AsyncMock, return_value=None):
            with patch.object(hubspot_adapter, "_get_role_id", new_callable=AsyncMock, return_value="role-1"):
                with patch("httpx.AsyncClient") as mock_client:
                    mock_client.return_value.__aenter__.return_value.post = AsyncMock(
                        return_value=mock_response
                    )
                    
                    result = await hubspot_adapter.provision_user(sample_user)
        
        assert result.success is True
        assert result.system_user_id == "hubspot-123"


class TestAdapterErrorHandling:
    """Tests for adapter error handling."""
    
    @pytest.fixture
    def zoom_adapter(self):
        config = ZoomConfig(enabled=True, scim_token="test-token")
        return ZoomAdapter(config)
    
    @pytest.mark.asyncio
    async def test_provision_api_error(self, zoom_adapter, sample_user):
        """Test handling API errors during provisioning."""
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.json.return_value = {"detail": "Internal server error"}
        
        with patch.object(zoom_adapter, "get_user", new_callable=AsyncMock, return_value=None):
            with patch("httpx.AsyncClient") as mock_client:
                mock_client.return_value.__aenter__.return_value.post = AsyncMock(
                    return_value=mock_response
                )
                
                result = await zoom_adapter.provision_user(sample_user)
        
        assert result.success is False
        assert "Internal server error" in result.error
    
    @pytest.mark.asyncio
    async def test_deprovision_not_found(self, zoom_adapter):
        """Test deprovisioning non-existent user."""
        mock_response = MagicMock()
        mock_response.status_code = 404
        
        with patch("httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__.return_value.patch = AsyncMock(
                return_value=mock_response
            )
            
            result = await zoom_adapter.deprovision_user("nonexistent-id")
        
        # Should succeed because user is already gone
        assert result.success is True
        assert "not found" in result.message.lower()
