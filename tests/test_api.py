"""Tests for the Samsung AC DTLS/CoAP API client."""

from unittest.mock import MagicMock

import cbor2
import pytest
from smartthings_local.errors import SessionError, SessionTimeoutError

from custom_components.samsung_ac_local import api
from custom_components.samsung_ac_local.api import (
    SamsungACAuthError,
    SamsungACClient,
    SamsungACConnectionError,
    SamsungACError,
    SamsungACNotFoundError,
    _decode_payload,
    _device_info,
    _is_success,
    _path_segments,
    _ports_to_try,
    connect_ac,
    read_pem_file,
)
from custom_components.samsung_ac_local.const import DOMAIN

DEVICE = {
    "rt": ["oic.d.airconditioner", "oic.r.device"],
    "n": "Samsung Room A/C",
    "di": "3964ee8d-159a-59d2-bbf1-be831c4bd303",
    "mnmc": "AR50F24C1AHNEU",
}


def _cbor(payload: dict) -> bytes:
    return cbor2.dumps(payload)


def _make_session(**overrides) -> MagicMock:
    """Build a mocked DtlsCoapSession answering /oic/d with the device."""
    session = MagicMock()
    session.get = MagicMock(return_value=(69, _cbor(DEVICE)))
    session.post = MagicMock(return_value=(68, _cbor({"result": True})))
    for name, value in overrides.items():
        setattr(session, name, value)
    return session


def _get_responder(responses: dict[tuple[str, ...], tuple | BaseException]) -> MagicMock:
    """Build a session.get mock keyed by path segments, defaulting to /oic/d.

    Values that are exceptions are raised instead of returned.
    """

    def _get(segments, timeout=None):  # noqa: ANN001, ARG001
        value = responses.get(tuple(segments))
        if isinstance(value, BaseException):
            raise value
        if value is not None:
            return value
        return (69, _cbor(DEVICE))

    return MagicMock(side_effect=_get)


def _patch_transport(monkeypatch, session: MagicMock, fail_ports: tuple[int, ...] = ()):
    """Patch DtlsCoapSession/CertificateAuth so connect() uses the mock.

    Ports listed in fail_ports raise OSError on construction, simulating
    unreachable ports for the fallback logic.
    """
    sessions_by_port: dict[int, MagicMock] = {}

    def _session_factory(host, port, auth=None):  # noqa: ANN001
        if port in fail_ports:
            raise SessionTimeoutError()
        if port not in sessions_by_port:
            sessions_by_port[port] = session
        return sessions_by_port[port]

    factory = MagicMock(side_effect=_session_factory)
    monkeypatch.setattr(api, "DtlsCoapSession", factory)
    monkeypatch.setattr(api, "CertificateAuth", MagicMock())
    return factory


def test_path_segments():
    """Test splitting a resource path into CoAP segments."""
    assert _path_segments("/wind/strength/vs/0") == ["wind", "strength", "vs", "0"]
    assert _path_segments("/") == []


def test_ports_to_try():
    """Test port selection: fallbacks only for the default port."""
    assert _ports_to_try(49154) == [49154, 49155, 49153]
    assert _ports_to_try(1234) == [1234]


def test_is_success():
    """Test CoAP success detection (class 2)."""
    assert _is_success(68)  # 2.04 Changed
    assert _is_success(69)  # 2.05 Content
    assert not _is_success(132)  # 4.04 Not Found
    assert not _is_success(128)  # 4.05


def test_decode_payload_variants():
    """Test CBOR payload decoding for all input shapes."""
    assert _decode_payload({"a": 1}) == {"a": 1}
    assert _decode_payload(_cbor({"a": 1})) == {"a": 1}
    assert _decode_payload(b"") == {}
    assert _decode_payload(None) == {}
    assert _decode_payload(_cbor([1, 2])) == {}
    with pytest.raises(SamsungACError, match="invalid CBOR"):
        _decode_payload(b"\xff\xfe not cbor at all")


def test_read_pem_file(tmp_path):
    """Test reading a PEM file from disk."""
    pem = tmp_path / "client.pem"
    pem.write_text("-----BEGIN CERTIFICATE-----\n", encoding="utf-8")
    assert read_pem_file(str(pem)).startswith("-----BEGIN")


def test_device_info():
    """Test building device registry info from /oic/d."""
    info = _device_info(DEVICE)
    assert info["identifiers"] == {(DOMAIN, DEVICE["di"])}
    assert info["name"] == "Samsung Room A/C"
    assert info["model"] == "AR50F24C1AHNEU"
    assert info["manufacturer"] == "Samsung"
    assert info["serial_number"] == DEVICE["di"]


def test_device_info_minimal():
    """Test device info falls back when fields are missing."""
    info = _device_info({})
    assert info["identifiers"] == {(DOMAIN, "")}
    assert info["name"] == "Samsung AC"
    assert info["model"] is None


async def test_connect_success(monkeypatch):
    """Test a successful connect verifies the device and stores info."""
    session = _make_session()
    _patch_transport(monkeypatch, session)
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")

    device = await client.connect()

    assert device == DEVICE
    assert client.connected
    assert client.device == DEVICE
    assert client.device_info["name"] == "Samsung Room A/C"
    session.connect.assert_called_once()
    session.start_reader.assert_called_once()
    session.get.assert_called_once()


async def test_connect_session_error(monkeypatch):
    """Test a failing DTLS handshake becomes a connection error."""
    session = _make_session(connect=MagicMock(side_effect=SessionTimeoutError()))
    _patch_transport(monkeypatch, session)
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")

    with pytest.raises(SamsungACConnectionError, match="cannot connect"):
        await client.connect()

    assert not client.connected


async def test_connect_auth_error(monkeypatch):
    """Test an invalid certificate becomes an auth error (no fallback)."""
    auth = MagicMock()
    auth.from_memory.side_effect = ValueError("bad key")
    monkeypatch.setattr(api, "CertificateAuth", auth)
    monkeypatch.setattr(api, "DtlsCoapSession", MagicMock())
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")

    with pytest.raises(SamsungACAuthError, match="invalid client certificate"):
        await client.connect()


async def test_connect_bad_code(monkeypatch):
    """Test a non-2.xx answer on /oic/d becomes a connection error."""
    session = _make_session(get=MagicMock(return_value=(132, b"")))
    _patch_transport(monkeypatch, session)
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")

    with pytest.raises(SamsungACConnectionError, match="CoAP code 132"):
        await client.connect()

    assert not client.connected


async def test_connect_exchange_error(monkeypatch):
    """Test a session error while reading /oic/d becomes a connection error."""
    session = _make_session(get=MagicMock(side_effect=SessionError()))
    _patch_transport(monkeypatch, session)
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")

    with pytest.raises(SamsungACConnectionError, match="cannot read /oic/d"):
        await client.connect()

    assert not client.connected


async def test_connect_invalid_cbor(monkeypatch):
    """Test garbage CBOR on /oic/d becomes a client error."""
    session = _make_session(get=MagicMock(return_value=(69, b"\xff\xfe garbage")))
    _patch_transport(monkeypatch, session)
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")

    with pytest.raises(SamsungACError, match="invalid CBOR"):
        await client.connect()

    assert not client.connected


async def test_connect_not_an_air_conditioner(monkeypatch):
    """Test a device without the air conditioner rt is rejected."""
    device = dict(DEVICE, rt=["oic.d.light"])
    session = _make_session(get=MagicMock(return_value=(69, _cbor(device))))
    _patch_transport(monkeypatch, session)
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")

    with pytest.raises(SamsungACConnectionError, match="not an air conditioner"):
        await client.connect()

    assert not client.connected


async def test_get_resource_success(monkeypatch):
    """Test GET returns the decoded payload."""
    session = _make_session(
        get=_get_responder({("power", "vs", "0"): (69, _cbor({"x.com.samsung.da.power": "On"}))})
    )
    _patch_transport(monkeypatch, session)
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")
    await client.connect()

    payload = await client.get_resource("/power/vs/0")

    assert payload == {"x.com.samsung.da.power": "On"}
    session.get.assert_called_with(["power", "vs", "0"], timeout=api.REQUEST_TIMEOUT)


async def test_set_resource_success(monkeypatch):
    """Test POST sends a CBOR body and returns the decoded reply."""
    session = _make_session()
    _patch_transport(monkeypatch, session)
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")
    await client.connect()

    payload = await client.set_resource("/power/vs/0", {"x.com.samsung.da.power": "Off"})

    assert payload == {"result": True}
    session.post.assert_called_once_with(
        ["power", "vs", "0"],
        cbor2.dumps({"x.com.samsung.da.power": "Off"}),
        timeout=api.REQUEST_TIMEOUT,
    )


async def test_request_not_connected():
    """Test requests before connect() fail cleanly."""
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")

    with pytest.raises(SamsungACConnectionError, match="not connected"):
        await client.get_resource("/power/vs/0")


async def test_request_not_found(monkeypatch):
    """Test CoAP 4.04 becomes a not-found error."""
    session = _make_session(
        get=_get_responder({("nope", "vs", "0"): (132, b"")})
    )
    _patch_transport(monkeypatch, session)
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")
    await client.connect()

    with pytest.raises(SamsungACNotFoundError, match="does not exist"):
        await client.get_resource("/nope/vs/0")


async def test_request_error_code(monkeypatch):
    """Test other non-2.xx codes become a client error."""
    session = _make_session(
        get=_get_responder({("power", "vs", "0"): (128, b"")})
    )
    _patch_transport(monkeypatch, session)
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")
    await client.connect()

    with pytest.raises(SamsungACError, match="CoAP code 128"):
        await client.get_resource("/power/vs/0")


async def test_request_reconnects_once(monkeypatch):
    """Test a broken session is reconnected and the request retried."""
    s1 = _make_session(
        get=_get_responder({("power", "vs", "0"): SessionError()})
    )
    fresh = _make_session(
        get=_get_responder({("power", "vs", "0"): (69, _cbor({"x.com.samsung.da.power": "On"}))})
    )
    _patch_transport(monkeypatch, s1)
    api.DtlsCoapSession.side_effect = [s1, fresh]
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")
    await client.connect()

    payload = await client.get_resource("/power/vs/0")

    assert payload == {"x.com.samsung.da.power": "On"}
    s1.close.assert_called_once()
    fresh.connect.assert_called_once()


async def test_request_reconnect_fails(monkeypatch):
    """Test a failing reconnect surfaces as a connection error."""
    s1 = _make_session(
        get=_get_responder({("power", "vs", "0"): SessionError()})
    )
    _patch_transport(monkeypatch, s1)
    api.DtlsCoapSession.side_effect = [s1, OSError("still down")]
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")
    await client.connect()

    with pytest.raises(SamsungACConnectionError, match="cannot reconnect"):
        await client.get_resource("/power/vs/0")


async def test_request_fails_twice(monkeypatch):
    """Test two consecutive session failures raise a connection error."""
    session = _make_session()
    _patch_transport(monkeypatch, session)
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")
    await client.connect()
    session.get.side_effect = [SessionError(), SessionError()]

    with pytest.raises(SamsungACConnectionError, match="GET /power/vs/0 failed"):
        await client.get_resource("/power/vs/0")


async def test_close_with_session(monkeypatch):
    """Test closing shuts the session down."""
    session = _make_session()
    _patch_transport(monkeypatch, session)
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")
    await client.connect()

    await client.close()

    session.close.assert_called_once()
    assert not client.connected


async def test_close_error_is_swallowed(monkeypatch):
    """Test close() never raises, even when the session misbehaves."""
    session = _make_session(close=MagicMock(side_effect=RuntimeError("boom")))
    _patch_transport(monkeypatch, session)
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")
    await client.connect()

    await client.close()

    assert not client.connected


async def test_close_without_session():
    """Test closing an unconnected client is a no-op."""
    client = SamsungACClient("192.168.1.125", 49154, "cert", "key")

    await client.close()

    assert not client.connected


async def test_connect_ac_first_port(monkeypatch):
    """Test connect_ac returns the client when the first port works."""
    session = _make_session()
    _patch_transport(monkeypatch, session)

    client, port = await connect_ac("192.168.1.125", 49154, "cert", "key")

    assert port == 49154
    assert client.connected
    await client.close()


async def test_connect_ac_fallback_port(monkeypatch):
    """Test connect_ac falls back to 49155 when 49154 is unreachable."""
    session = _make_session()
    _patch_transport(monkeypatch, session, fail_ports=(49154,))

    client, port = await connect_ac("192.168.1.125", 49154, "cert", "key")

    assert port == 49155
    assert client.connected
    await client.close()


async def test_connect_ac_all_ports_fail(monkeypatch):
    """Test connect_ac raises when no port answers."""
    _patch_transport(monkeypatch, _make_session(), fail_ports=(49154, 49155, 49153))

    with pytest.raises(SamsungACConnectionError, match="cannot connect to 192.168.1.125"):
        await connect_ac("192.168.1.125", 49154, "cert", "key")


async def test_connect_ac_auth_error_no_fallback(monkeypatch):
    """Test an auth error aborts the port fallback loop immediately."""
    auth = MagicMock()
    auth.from_memory.side_effect = ValueError("bad key")
    factory = MagicMock()
    monkeypatch.setattr(api, "CertificateAuth", auth)
    monkeypatch.setattr(api, "DtlsCoapSession", factory)

    with pytest.raises(SamsungACAuthError):
        await connect_ac("192.168.1.125", 49154, "cert", "key")

    factory.assert_not_called()
