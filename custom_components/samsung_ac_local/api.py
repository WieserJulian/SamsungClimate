"""API client for local CoAP-over-DTLS control of Samsung air conditioners."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import cbor2
from smartthings_local.errors import SmartThingsLocalError
from smartthings_local.protocol.auth import CertificateAuth
from smartthings_local.protocol.dtls_session import DtlsCoapSession

from .const import (
    CONNECT_TIMEOUT,
    DEFAULT_PORT,
    DOMAIN,
    FALLBACK_PORTS,
    PATH_DEVICE,
    REQUEST_TIMEOUT,
)

_LOGGER = logging.getLogger(__name__)


class SamsungACError(Exception):
    """Base error for the Samsung AC client."""


class SamsungACConnectionError(SamsungACError):
    """Raised when the device cannot be reached or misbehaves."""


class SamsungACAuthError(SamsungACError):
    """Raised when the client certificate or key is invalid."""


class SamsungACNotFoundError(SamsungACError):
    """Raised when a resource does not exist on the device."""


def _path_segments(path: str) -> list[str]:
    """Split a resource path like "/wind/strength/vs/0" into CoAP segments."""
    return [segment for segment in path.strip("/").split("/") if segment]


def _ports_to_try(port: int) -> list[int]:
    """Ports to attempt: the configured one, plus Samsung fallbacks if default."""
    if port != DEFAULT_PORT:
        return [port]
    return [DEFAULT_PORT, *FALLBACK_PORTS]


def _is_success(code: int) -> bool:
    """True for CoAP 2.xx responses (68 = 2.04 Changed, 69 = 2.05 Content)."""
    return code >> 5 == 2


def _decode_payload(payload: Any) -> dict:
    """Decode a CBOR response payload into a dict."""
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, (bytes, bytearray)) and payload:
        try:
            decoded = cbor2.loads(bytes(payload))
        except Exception as err:
            raise SamsungACError(f"invalid CBOR payload: {err}") from err
        if isinstance(decoded, dict):
            return decoded
    return {}


def read_pem_file(path: str) -> str:
    """Read a PEM file (certificate or key) from disk."""
    with open(path, encoding="utf-8") as pem_file:
        return pem_file.read()


def _device_info(device: dict) -> dict[str, Any]:
    """Build Home Assistant device registry info from the /oic/d payload."""
    device_id = device.get("di")
    return {
        "identifiers": {(DOMAIN, device_id or "")},
        "name": device.get("n", "Samsung AC"),
        "model": device.get("mnmc"),
        "manufacturer": "Samsung",
        "serial_number": device_id,
    }


class SamsungACClient:
    """Async wrapper around the synchronous smartthings-local DTLS session.

    All session calls block, so they run in the default executor thread and
    are serialized with a lock: one request at a time per device.
    """

    def __init__(self, host: str, port: int, cert_pem: str, key_pem: str) -> None:
        """Initialize the client (call connect() before using it)."""
        self.host = host
        self.port = port
        self.device: dict[str, Any] = {}
        self.device_info: dict[str, Any] = {}
        self._cert_pem = cert_pem
        self._key_pem = key_pem
        self._session: DtlsCoapSession | None = None
        self._lock = asyncio.Lock()

    @property
    def connected(self) -> bool:
        """Whether a DTLS session is currently open."""
        return self._session is not None

    async def connect(self) -> dict:
        """(Re)connect and verify the device is an air conditioner.

        Returns the decoded /oic/d payload.
        """
        async with self._lock:
            return await self._connect_unlocked()

    async def close(self) -> None:
        """Close the DTLS session."""
        async with self._lock:
            await self._aclose_session()

    async def get_resource(self, path: str) -> dict:
        """GET a resource and return its decoded CBOR payload."""
        async with self._lock:
            return await self._request("get", path)

    async def set_resource(self, path: str, body: dict) -> dict:
        """POST a CBOR body to a resource and return the decoded reply."""
        async with self._lock:
            return await self._request("post", path, body)

    async def _connect_unlocked(self) -> dict:
        """Open a session and read /oic/d; the caller holds the lock."""
        await self._aclose_session()
        try:
            session = await asyncio.to_thread(self._create_session)
        except (SmartThingsLocalError, OSError) as err:
            raise SamsungACConnectionError(
                f"cannot connect to {self.host}:{self.port}: {err}"
            ) from err
        self._session = session
        try:
            code, payload = await self._exchange(session, "get", PATH_DEVICE)
            if not _is_success(code):
                raise SamsungACConnectionError(
                    f"GET {PATH_DEVICE} returned CoAP code {code}"
                )
            device = _decode_payload(payload)
        except SamsungACError:
            await self._aclose_session()
            raise
        except (SmartThingsLocalError, OSError) as err:
            await self._aclose_session()
            raise SamsungACConnectionError(
                f"cannot read {PATH_DEVICE} from {self.host}: {err}"
            ) from err
        resource_types = device.get("rt", [])
        if "oic.d.airconditioner" not in resource_types:
            await self._aclose_session()
            raise SamsungACConnectionError(
                f"{self.host} is not an air conditioner (rt: {resource_types})"
            )
        self.device = device
        self.device_info = _device_info(device)
        _LOGGER.debug("Connected to %s (%s)", self.host, device.get("n"))
        return device

    def _create_session(self) -> DtlsCoapSession:
        """Blocking: build, connect and start reading a DTLS session."""
        try:
            auth = CertificateAuth.from_memory(self._cert_pem, self._key_pem)
        except Exception as err:
            raise SamsungACAuthError(f"invalid client certificate or key: {err}") from err
        session = DtlsCoapSession(self.host, self.port, auth=auth)
        session.connect(timeout=CONNECT_TIMEOUT)
        session.start_reader()
        return session

    async def _exchange(
        self, session: DtlsCoapSession, method: str, path: str, body: dict | None = None
    ) -> tuple[int, Any]:
        """Run one blocking CoAP exchange in a worker thread."""
        segments = _path_segments(path)
        if method == "get":
            return await asyncio.to_thread(
                session.get, segments, timeout=REQUEST_TIMEOUT
            )
        return await asyncio.to_thread(
            session.post, segments, cbor2.dumps(body), timeout=REQUEST_TIMEOUT
        )

    async def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        """Run a request, reconnecting once if the session broke."""
        last_error: SamsungACError | None = None
        for attempt in (1, 2):
            session = self._session
            if session is None:
                raise SamsungACConnectionError("not connected")
            try:
                code, payload = await self._exchange(session, method, path, body)
            except (SmartThingsLocalError, OSError) as err:
                last_error = SamsungACConnectionError(
                    f"{method.upper()} {path} failed: {err}"
                )
                if attempt == 2:
                    raise last_error from err
                _LOGGER.warning("Session to %s broke (%s); reconnecting", self.host, err)
                await self._reconnect_unlocked()
                continue
            if code == 132:  # 4.04 Not Found
                raise SamsungACNotFoundError(f"{path} does not exist on {self.host}")
            if not _is_success(code):
                raise SamsungACError(f"{method.upper()} {path} returned CoAP code {code}")
            return _decode_payload(payload)
        raise last_error  # pragma: no cover - loop always returns or raises

    async def _reconnect_unlocked(self) -> None:
        """Replace a broken session; the caller holds the lock."""
        await self._aclose_session()
        try:
            self._session = await asyncio.to_thread(self._create_session)
        except (SmartThingsLocalError, OSError) as err:
            raise SamsungACConnectionError(
                f"cannot reconnect to {self.host}:{self.port}: {err}"
            ) from err

    async def _aclose_session(self) -> None:
        """Close and forget the current session, ignoring close errors."""
        session, self._session = self._session, None
        if session is not None:
            try:
                await asyncio.to_thread(session.close)
            except Exception:  # noqa: BLE001 - closing must not raise
                _LOGGER.debug("Error while closing the session", exc_info=True)


async def connect_ac(
    host: str, port: int, cert_pem: str, key_pem: str
) -> tuple[SamsungACClient, int]:
    """Create a client and connect, trying Samsung fallback ports if needed.

    Returns the connected client and the port that worked.
    """
    last_error: SamsungACError | None = None
    for try_port in _ports_to_try(port):
        client = SamsungACClient(host, try_port, cert_pem, key_pem)
        try:
            await client.connect()
            return client, try_port
        except SamsungACAuthError:
            raise
        except SamsungACError as err:
            last_error = err
            _LOGGER.debug("Connect to %s:%s failed: %s", host, try_port, err)
    raise SamsungACConnectionError(f"cannot connect to {host}: {last_error}")
