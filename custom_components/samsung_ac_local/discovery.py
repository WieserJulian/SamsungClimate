"""Discovery of Samsung air conditioners on the local network.

Samsung ACs run an OCF server that answers plaintext CoAP discovery: a
GET /oic/res sent to the well-known multicast group makes the AC reply
with its resource directory. The multicast reply is only a detection
signal here -- Samsung firmware truncates it at 1024 payload bytes -- so
each candidate host is then read unicast (where the directory arrives
complete, block-wise transfers included) to obtain the device UUID, the
secure (DTLS) port and the air conditioner resource type.

Everything here is blocking socket code; run it in an executor.
"""

from __future__ import annotations

import ipaddress
import logging
import selectors
import secrets
import socket
import time
from collections import Counter
from dataclasses import dataclass
from typing import Any

import cbor2
import ifaddr
from smartthings_local.errors import MalformedMessageError
from smartthings_local.protocol.coap import (
    ACCEPT,
    CF_CBOR,
    METHOD_GET,
    TYPE_CON,
    TYPE_NON,
    URI_PATH,
    build_coap,
    parse_coap,
)
from smartthings_local.protocol.ocf_discovery import read_plaintext_ocf_resource

from .const import (
    AC_RESOURCE_TYPE,
    DISCOVERY_GROUP,
    DISCOVERY_PORT,
    DISCOVERY_TIMEOUT,
    PATH_DEVICE,
    PATH_DIRECTORY,
)

_LOGGER = logging.getLogger(__name__)

_MAX_DATAGRAM_BYTES = 8192
_CONTENT = 69  # CoAP 2.05 Content
_READ_TIMEOUT = 2.0


@dataclass(frozen=True)
class DiscoveredAC:
    """One air conditioner found on the network."""

    host: str
    port: int | None
    di: str | None
    name: str | None
    model: str | None


def _local_ipv4_addresses() -> list[str]:
    """IPv4 addresses of non-loopback interfaces to send discovery from."""
    addresses: list[str] = []
    for adapter in ifaddr.get_adapters():
        for ip in adapter.ips:
            if not ip.is_IPv4 or not isinstance(ip.ip, str):
                continue
            try:
                address = ipaddress.ip_address(ip.ip)
            except ValueError:
                continue
            if address.is_loopback or address.is_link_local or address.is_unspecified:
                continue
            if ip.ip not in addresses:
                addresses.append(ip.ip)
    return addresses


def _build_request(token: bytes) -> bytes:
    """One CoAP GET /oic/res request (NON, CBOR accept)."""
    return build_coap(
        TYPE_NON,
        METHOD_GET,
        secrets.randbits(16),
        token,
        [(URI_PATH, b"oic"), (URI_PATH, b"res"), (ACCEPT, CF_CBOR)],
    )


def _is_candidate_reply(datagram: bytes, tokens: set[bytes]) -> bool:
    """True when the datagram is a 2.05 reply echoing one of our tokens.

    The payload is deliberately not parsed: Samsung firmware truncates
    the multicast directory, so the unicast read below decides whether
    the host is actually an air conditioner.
    """
    try:
        message_type, code, _mid, token, _options, _payload = parse_coap(datagram)
    except (IndexError, ValueError, MalformedMessageError):
        return False
    return (
        token in tokens
        and code == _CONTENT
        and message_type in (TYPE_NON, TYPE_CON)
    )


def _read_plaintext_cbor(host: str, href: str) -> Any | None:
    """Unicast plaintext CoAP GET, decoded as CBOR, or None."""
    try:
        result = read_plaintext_ocf_resource(
            host,
            href,
            port=DISCOVERY_PORT,
            timeout=_READ_TIMEOUT,
            retries=1,
        )
    except Exception:  # noqa: BLE001 - discovery must never raise
        _LOGGER.debug("Plaintext read of %s %s failed", host, href, exc_info=True)
        return None
    if not result.successful:
        _LOGGER.debug("Unsuccessful plaintext read of %s %s", host, href)
        return None
    try:
        return cbor2.loads(result.payload)
    except Exception:  # noqa: BLE001 - untrusted payload must fail closed
        _LOGGER.debug("Malformed CBOR in reply from %s %s", host, href)
        return None


def _directory_info(decoded: Any) -> tuple[str | None, int | None] | None:
    """Extract (device UUID, DTLS port) from a decoded /oic/res directory.

    The directory is an array of directory objects; a bare object is
    accepted too. Returns None when the payload is not a directory or
    the device does not declare the air conditioner resource type.
    Pure: safe to unit-test on captured structures.
    """
    if isinstance(decoded, dict):
        entries = [decoded]
    elif isinstance(decoded, list):
        entries = [item for item in decoded if isinstance(item, dict)]
    else:
        return None
    is_air_conditioner = False
    secure_ports: Counter = Counter()
    device_id: str | None = None
    for entry in entries:
        links = entry.get("links")
        if not isinstance(links, list):
            continue
        for link in links:
            if not isinstance(link, dict):
                continue
            resource_types = link.get("rt")
            if isinstance(resource_types, list) and AC_RESOURCE_TYPE in resource_types:
                is_air_conditioner = True
            policy = link.get("p")
            if isinstance(policy, dict) and policy.get("sec") is True:
                port = policy.get("port")
                if (
                    isinstance(port, int)
                    and not isinstance(port, bool)
                    and 0 < port < 65536
                ):
                    secure_ports[port] += 1
        if device_id is None:
            candidate = entry.get("di")
            if isinstance(candidate, str) and candidate:
                device_id = candidate
    if not is_air_conditioner:
        return None
    # The most advertised secure port wins; ties break on the lowest port.
    port = (
        min(secure_ports, key=lambda value: (-secure_ports[value], value))
        if secure_ports
        else None
    )
    return device_id, port


def _read_identity(host: str) -> tuple[str | None, str | None]:
    """Best-effort plaintext /oic/d read for the device name and model."""
    device = _read_plaintext_cbor(host, PATH_DEVICE)
    if not isinstance(device, dict):
        return None, None
    name = device.get("n")
    model = device.get("mnmc")
    return (
        name if isinstance(name, str) and name else None,
        model if isinstance(model, str) and model else None,
    )


def discover_air_conditioners(
    timeout: float = DISCOVERY_TIMEOUT,
) -> list[DiscoveredAC]:
    """Blocking: find Samsung ACs on the local network via OCF multicast.

    Sends one GET /oic/res per local interface to the multicast group,
    collects candidate hosts until the deadline, then reads each
    candidate's directory and identity unicast. Never raises: network
    trouble comes back as an empty (or partial) list.
    """
    addresses = _local_ipv4_addresses()
    if not addresses:
        _LOGGER.debug("No usable IPv4 interface for AC discovery")
        return []

    selector = selectors.DefaultSelector()
    sock: socket.socket | None = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.bind(("0.0.0.0", 0))
        sock.setblocking(False)
        selector.register(sock, selectors.EVENT_READ)
    except (OSError, ValueError):
        _LOGGER.debug("Could not open the discovery socket", exc_info=True)
        selector.close()
        return []

    tokens: set[bytes] = set()
    candidates: set[str] = set()
    try:
        deadline = time.monotonic() + timeout
        for address in addresses:
            token = secrets.token_bytes(8)
            tokens.add(token)
            try:
                sock.setsockopt(
                    socket.IPPROTO_IP,
                    socket.IP_MULTICAST_IF,
                    socket.inet_aton(address),
                )
                sock.sendto(_build_request(token), (DISCOVERY_GROUP, DISCOVERY_PORT))
            except OSError:
                _LOGGER.debug("Cannot send discovery from %s", address)

        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            try:
                events = selector.select(remaining)
            except (OSError, ValueError):
                break
            if not events:
                break
            try:
                datagram, source = sock.recvfrom(_MAX_DATAGRAM_BYTES)
            except OSError:
                break
            host = source[0]
            if host in candidates:
                continue
            if _is_candidate_reply(datagram, tokens):
                candidates.add(host)

        devices: list[DiscoveredAC] = []
        for host in sorted(candidates):
            info = _directory_info(_read_plaintext_cbor(host, PATH_DIRECTORY))
            if info is None:
                continue
            di, port = info
            name, model = _read_identity(host)
            devices.append(
                DiscoveredAC(host=host, port=port, di=di, name=name, model=model)
            )
        devices.sort(key=lambda device: device.host)
        _LOGGER.debug("AC discovery found %d device(s)", len(devices))
        return devices
    finally:
        selector.close()
        if sock is not None:
            sock.close()
