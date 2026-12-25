import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from custom_components.samsung_ac_local.api import SamsungACClient
from custom_components.samsung_ac_local.const import URI_PROPERTY

@pytest.mark.asyncio
async def test_get_resource_success():
    """Test getting a resource successfully."""
    mock_context = AsyncMock()
    mock_response = MagicMock()
    mock_response.payload = b'{"temperature": 22.0, "hvac_mode": "cool"}'
    mock_context.request.return_value.response = mock_response

    client = SamsungACClient("192.168.1.100", 49154)
    client.context = mock_context

    response = await client.get_resource("/device/0/properties")
    assert response["temperature"] == 22.0
    assert response["hvac_mode"] == "cool"

@pytest.mark.asyncio
async def test_get_resource_failure():
    """Test getting a resource failure."""
    mock_context = AsyncMock()
    mock_context.request.side_effect = Exception("Network error")

    client = SamsungACClient("192.168.1.100", 49154)
    client.context = mock_context

    with pytest.raises(Exception) as excinfo:
        await client.get_resource("/device/0/properties")
    assert "Network error" in str(excinfo.value)

@pytest.mark.asyncio
async def test_put_resource_success():
    """Test putting a resource successfully."""
    mock_context = AsyncMock()
    mock_context.request.return_value.response = MagicMock(payload=b'{"status": "ok"}')

    client = SamsungACClient("192.168.1.100", 49154)
    client.context = mock_context

    response = await client.put_resource("/device/0/properties/target_temperature", b'{"target_temperature": 25}')
    assert response["status"] == "ok"

@pytest.mark.asyncio
async def test_put_resource_failure():
    """Test putting a resource failure."""
    mock_context = AsyncMock()
    mock_context.request.side_effect = Exception("Failure")

    client = SamsungACClient("192.168.1.100", 49154)
    client.context = mock_context

    with pytest.raises(Exception):
        await client.put_resource("/device/0/properties/target_temperature", b'{"target_temperature": 25}')
