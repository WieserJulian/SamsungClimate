"""Tests for the Samsung AC API client."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.samsung_ac_local import api
from custom_components.samsung_ac_local.api import SamsungACClient


def _mock_context(payload: bytes | None = b"{}"):
    """Build a context mock matching aiocoap's request().response pattern."""
    mock_response = MagicMock()
    mock_response.payload = payload

    async def _get_response():
        return mock_response

    mock_request = MagicMock()
    mock_request.response = _get_response()  # awaitable coroutine, like aiocoap
    mock_context = MagicMock()
    mock_context.request = MagicMock(return_value=mock_request)
    return mock_context


def _mock_failing_context(error: str):
    """Build a context mock whose requests raise."""
    mock_context = MagicMock()
    mock_context.request = MagicMock(side_effect=RuntimeError(error))
    return mock_context


def _mock_context_class(context):
    """Build a Context class mock creating the given context on connect."""
    mock_context_class = MagicMock()
    mock_context_class.create_client_core_context = AsyncMock(return_value=context)
    return mock_context_class


@pytest.mark.asyncio
async def test_get_resource_success():
    """Test getting a resource successfully."""
    client = SamsungACClient("192.168.1.100", 49154)
    client.context = _mock_context(b'{"temperature": 22.0, "hvac_mode": "cool"}')

    response = await client.get_resource("/device/0/properties")
    assert response["temperature"] == 22.0
    assert response["hvac_mode"] == "cool"

@pytest.mark.asyncio
async def test_get_resource_failure():
    """Test getting a resource failure."""
    client = SamsungACClient("192.168.1.100", 49154)
    client.context = _mock_failing_context("Network error")

    with pytest.raises(RuntimeError) as excinfo:
        await client.get_resource("/device/0/properties")
    assert "Network error" in str(excinfo.value)

@pytest.mark.asyncio
async def test_put_resource_success():
    """Test putting a resource successfully."""
    client = SamsungACClient("192.168.1.100", 49154)
    client.context = _mock_context(b'{"status": "ok"}')

    response = await client.put_resource("/device/0/properties/target_temperature", b'{"target_temperature": 25}')
    assert response["status"] == "ok"

@pytest.mark.asyncio
async def test_put_resource_failure():
    """Test putting a resource failure."""
    client = SamsungACClient("192.168.1.100", 49154)
    client.context = _mock_failing_context("Failure")

    with pytest.raises(RuntimeError):
        await client.put_resource("/device/0/properties/target_temperature", b'{"target_temperature": 25}')

@pytest.mark.asyncio
async def test_connect_success(monkeypatch):
    """Test connecting creates a new CoAP context."""
    mock_context = AsyncMock()
    monkeypatch.setattr(api, "Context", _mock_context_class(mock_context))

    client = SamsungACClient("192.168.1.100", 49154)
    await client.connect()

    assert client.context is mock_context

@pytest.mark.asyncio
async def test_connect_already_connected():
    """Test connecting again does nothing when a context exists."""
    client = SamsungACClient("192.168.1.100", 49154)
    existing = AsyncMock()
    client.context = existing

    await client.connect()

    assert client.context is existing

@pytest.mark.asyncio
async def test_connect_failure(monkeypatch):
    """Test a failing context creation is raised."""
    mock_context_class = MagicMock()
    mock_context_class.create_client_core_context = AsyncMock(side_effect=RuntimeError("boom"))
    monkeypatch.setattr(api, "Context", mock_context_class)

    client = SamsungACClient("192.168.1.100", 49154)
    with pytest.raises(RuntimeError):
        await client.connect()

@pytest.mark.asyncio
async def test_close_with_context():
    """Test closing shuts down an existing context."""
    client = SamsungACClient("192.168.1.100", 49154)
    client.context = AsyncMock()

    await client.close()

    assert client.context is None

@pytest.mark.asyncio
async def test_close_without_context():
    """Test closing without a context is a no-op."""
    client = SamsungACClient("192.168.1.100", 49154)

    await client.close()

    assert client.context is None

@pytest.mark.asyncio
async def test_get_resource_lazy_connect(monkeypatch):
    """Test that get_resource connects when no context exists yet."""
    mock_context = _mock_context(b'{"ok": true}')
    monkeypatch.setattr(api, "Context", _mock_context_class(mock_context))

    client = SamsungACClient("192.168.1.100", 49154)
    response = await client.get_resource("/device/0/properties")

    assert response == {"ok": True}
    assert client.context is mock_context

@pytest.mark.asyncio
async def test_put_resource_lazy_connect(monkeypatch):
    """Test that put_resource connects when no context exists yet."""
    mock_context = _mock_context(b'{"status": "ok"}')
    monkeypatch.setattr(api, "Context", _mock_context_class(mock_context))

    client = SamsungACClient("192.168.1.100", 49154)
    response = await client.put_resource("/device/0/properties", b'{"x": 1}')

    assert response == {"status": "ok"}
    assert client.context is mock_context

@pytest.mark.asyncio
async def test_discover_secure_port():
    """Test the default secure port discovery."""
    client = SamsungACClient("192.168.1.100", 49154)

    assert await client.discover_secure_port() == 49154
