"""Tests for the Samsung AC network discovery."""

import socket
import threading
import types
from unittest.mock import MagicMock

import cbor2
import pytest
from smartthings_local.protocol.coap import (
    TYPE_CON,
    TYPE_NON,
    URI_PATH,
    build_coap,
    parse_coap,
)

from custom_components.samsung_ac_local import discovery as disc
from custom_components.samsung_ac_local.const import AC_RESOURCE_TYPE
from custom_components.samsung_ac_local.discovery import (
    DiscoveredAC,
    _directory_info,
    _is_candidate_reply,
    _local_ipv4_addresses,
    _read_identity,
    _read_plaintext_cbor,
    discover_air_conditioners,
)

TOKEN = b"\x01\x02\x03\x04\x05\x06\x07\x08"
DEVICE_ID = "3964ee8d-159a-59d2-bbf1-be831c4bd303"

DIRECTORY = [
    {
        "di": DEVICE_ID,
        "links": [
            {
                "href": "/oic/sec/doxm",
                "rt": ["oic.r.doxm"],
                "p": {"bm": 1, "sec": True, "port": 49154},
            },
            {
                "href": "/oic/d",
                "rt": ["oic.wk.d", AC_RESOURCE_TYPE],
                "p": {"bm": 1, "sec": False},
            },
        ],
    }
]


def _ip(is_ipv4, value):
    return types.SimpleNamespace(is_IPv4=is_ipv4, ip=value)


def _adapter(name, ips):
    return types.SimpleNamespace(name=name, ips=ips)


def _reply(*, token=TOKEN, code=69, mtype=TYPE_NON, payload=b""):
    return build_coap(
        mtype, code, 4321, token, [(URI_PATH, b"oic"), (URI_PATH, b"res")], payload
    )


def _free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


# --- interface enumeration ------------------------------------------------


def test_local_ipv4_addresses_filters_unusable(monkeypatch):
    """Test only routable, valid, unique IPv4 addresses are kept."""
    adapters = [
        _adapter("lo", [_ip(True, "127.0.0.1")]),
        _adapter(
            "wlan",
            [
                _ip(True, "192.168.1.51"),
                _ip(True, "169.254.7.7"),
                _ip(True, "0.0.0.0"),
                _ip(True, "not-an-ip"),
                _ip(False, ("fe80::1", 0, 1)),
                _ip(False, "::1"),
            ],
        ),
        _adapter("wlan-again", [_ip(True, "192.168.1.51")]),
    ]
    monkeypatch.setattr(disc.ifaddr, "get_adapters", lambda: adapters)

    assert _local_ipv4_addresses() == ["192.168.1.51"]


# --- multicast reply matching ----------------------------------------------


def test_candidate_reply_accepts_matching_token():
    """Test a 2.05 NON reply echoing our token is a candidate."""
    assert _is_candidate_reply(_reply(), {TOKEN}) is True


def test_candidate_reply_accepts_con():
    """Test a confirming reply is a candidate too."""
    assert _is_candidate_reply(_reply(mtype=TYPE_CON), {TOKEN}) is True


def test_candidate_reply_rejects_wrong_token():
    """Test replies to other probes are ignored."""
    assert _is_candidate_reply(_reply(), {b"\xff" * 8}) is False


def test_candidate_reply_rejects_error_code():
    """Test CoAP error responses are not candidates."""
    assert _is_candidate_reply(_reply(code=132), {TOKEN}) is False


def test_candidate_reply_rejects_reset():
    """Test RST messages are not candidates."""
    assert _is_candidate_reply(_reply(mtype=3), {TOKEN}) is False


def test_candidate_reply_rejects_garbage():
    """Test malformed datagrams fail closed."""
    assert _is_candidate_reply(b"\x00", {TOKEN}) is False


# --- unicast reads ----------------------------------------------------------


def test_read_plaintext_cbor_success(monkeypatch):
    """Test a successful read is decoded as CBOR."""
    result = MagicMock(successful=True, payload=cbor2.dumps({"n": "AC"}))
    monkeypatch.setattr(
        disc, "read_plaintext_ocf_resource", MagicMock(return_value=result)
    )

    assert _read_plaintext_cbor("192.168.1.125", "/oic/d") == {"n": "AC"}


def test_read_plaintext_cbor_socket_error(monkeypatch):
    """Test socket trouble comes back as None."""
    monkeypatch.setattr(
        disc,
        "read_plaintext_ocf_resource",
        MagicMock(side_effect=OSError("network down")),
    )

    assert _read_plaintext_cbor("h", "/oic/d") is None


def test_read_plaintext_cbor_unsuccessful(monkeypatch):
    """Test an unsuccessful CoAP response comes back as None."""
    result = MagicMock(successful=False, payload=None)
    monkeypatch.setattr(
        disc, "read_plaintext_ocf_resource", MagicMock(return_value=result)
    )

    assert _read_plaintext_cbor("h", "/oic/d") is None


def test_read_plaintext_cbor_malformed(monkeypatch):
    """Test an undecodable payload comes back as None."""
    result = MagicMock(successful=True, payload=b"\xa1")
    monkeypatch.setattr(
        disc, "read_plaintext_ocf_resource", MagicMock(return_value=result)
    )

    assert _read_plaintext_cbor("h", "/oic/d") is None


# --- directory parsing (pure) -----------------------------------------------


def test_directory_info_list_wrapped():
    """Test the array-wrapped directory shape Samsung emits."""
    assert _directory_info(DIRECTORY) == (DEVICE_ID, 49154)


def test_directory_info_bare_dict():
    """Test a bare directory object is accepted too."""
    assert _directory_info(DIRECTORY[0]) == (DEVICE_ID, 49154)


def test_directory_info_not_air_conditioner():
    """Test devices without the AC resource type are rejected."""
    other = [
        {
            "di": "other",
            "links": [{"href": "/oic/p", "rt": ["oic.wk.p"], "p": {"sec": True, "port": 49154}}],
        }
    ]

    assert _directory_info(other) is None


def test_directory_info_not_a_container():
    """Test non-directory payloads are rejected."""
    assert _directory_info("nope") is None
    assert _directory_info(42) is None
    assert _directory_info([]) is None


def test_directory_info_skips_broken_parts():
    """Test junk entries, links and policies are skipped, not fatal."""
    payload = [
        "not-a-dict",
        {"di": "abc", "links": "not-a-list"},
        {
            "links": [
                "not-a-dict",
                {"href": "/x", "rt": "not-a-list"},
                {"href": "/y", "rt": ["r"], "p": "not-a-dict"},
                {
                    "href": "/oic/d",
                    "rt": [AC_RESOURCE_TYPE],
                    "p": {"sec": True, "port": 49154},
                },
            ]
        },
    ]

    assert _directory_info(payload) == (None, 49154)


@pytest.mark.parametrize("port", [True, 0, 65536, "49154", None])
def test_directory_info_rejects_bad_ports(port):
    """Test only sane integer ports are accepted."""
    payload = [
        {
            "di": "d",
            "links": [
                {"href": "/oic/d", "rt": [AC_RESOURCE_TYPE]},
                {"href": "/x", "rt": ["r"], "p": {"sec": True, "port": port}},
            ],
        }
    ]

    assert _directory_info(payload) == ("d", None)


def test_directory_info_insecure_links_do_not_count():
    """Test ports behind sec=False are ignored."""
    payload = [
        {
            "di": "d",
            "links": [
                {"href": "/oic/d", "rt": [AC_RESOURCE_TYPE]},
                {"href": "/x", "rt": ["r"], "p": {"sec": False, "port": 49154}},
            ],
        }
    ]

    assert _directory_info(payload) == ("d", None)


def test_directory_info_prefers_most_advertised_port():
    """Test the most advertised secure port wins."""
    links = [
        {"href": "/a", "rt": [AC_RESOURCE_TYPE]},
        {"href": "/b", "rt": ["r1"], "p": {"sec": True, "port": 49153}},
        {"href": "/c", "rt": ["r2"], "p": {"sec": True, "port": 49154}},
        {"href": "/d", "rt": ["r3"], "p": {"sec": True, "port": 49154}},
    ]

    assert _directory_info([{"di": "d", "links": links}])[1] == 49154


def test_directory_info_tie_breaks_on_lowest_port():
    """Test equal advertisement counts break on the lowest port."""
    links = [
        {"href": "/a", "rt": [AC_RESOURCE_TYPE]},
        {"href": "/b", "rt": ["r1"], "p": {"sec": True, "port": 49155}},
        {"href": "/c", "rt": ["r2"], "p": {"sec": True, "port": 49153}},
    ]

    assert _directory_info([{"di": "d", "links": links}])[1] == 49153


def test_directory_info_missing_device_id():
    """Test a missing or invalid di comes back as None."""
    links = [{"href": "/a", "rt": [AC_RESOURCE_TYPE], "p": {"sec": True, "port": 1}}]

    assert _directory_info([{"links": links}]) == (None, 1)
    assert _directory_info([{"di": "", "links": links}]) == (None, 1)
    assert _directory_info([{"di": 42, "links": links}]) == (None, 1)


# --- identity read ----------------------------------------------------------


def test_read_identity_returns_name_and_model(monkeypatch):
    """Test a well-formed /oic/d payload yields name and model."""
    monkeypatch.setattr(
        disc,
        "_read_plaintext_cbor",
        MagicMock(return_value={"n": "Samsung Room A/C", "mnmc": "AR50F24C1AHNEU"}),
    )

    assert _read_identity("h") == ("Samsung Room A/C", "AR50F24C1AHNEU")


def test_read_identity_without_payload(monkeypatch):
    """Test a failed read yields no name and model."""
    monkeypatch.setattr(disc, "_read_plaintext_cbor", MagicMock(return_value=None))

    assert _read_identity("h") == (None, None)


def test_read_identity_rejects_non_dict(monkeypatch):
    """Test a non-object payload yields no name and model."""
    monkeypatch.setattr(disc, "_read_plaintext_cbor", MagicMock(return_value=["list"]))

    assert _read_identity("h") == (None, None)


def test_read_identity_rejects_bad_values(monkeypatch):
    """Test non-string or empty name/model come back as None."""
    monkeypatch.setattr(
        disc, "_read_plaintext_cbor", MagicMock(return_value={"n": 42, "mnmc": ""})
    )

    assert _read_identity("h") == (None, None)


# --- end-to-end discovery ---------------------------------------------------


def _fake_socket_module(sock):
    constants = ("AF_INET", "SOCK_DGRAM", "IPPROTO_UDP", "IPPROTO_IP", "IP_MULTICAST_IF")
    return types.SimpleNamespace(
        **{name: getattr(socket, name) for name in constants},
        inet_aton=socket.inet_aton,
        socket=MagicMock(return_value=sock),
    )


def _fake_selector(events: list):
    sel = MagicMock()
    sel.select.side_effect = events
    return sel


def test_discover_without_interfaces(monkeypatch):
    """Test a machine without usable IPv4 discovers nothing."""
    monkeypatch.setattr(disc, "_local_ipv4_addresses", lambda: [])

    assert discover_air_conditioners(timeout=0.1) == []


def test_discover_socket_failure(monkeypatch):
    """Test an unopenable discovery socket is not fatal."""
    monkeypatch.setattr(disc, "_local_ipv4_addresses", lambda: ["192.168.1.51"])
    fake = _fake_socket_module(MagicMock())
    fake.socket = MagicMock(side_effect=OSError)
    monkeypatch.setattr(disc, "socket", fake)

    assert discover_air_conditioners(timeout=0.1) == []


def test_discover_send_and_recv_failures(monkeypatch):
    """Test send and receive errors end the collection gracefully."""
    sent: list = []

    class _Sock:
        def bind(self, addr):
            pass

        def setblocking(self, flag):
            pass

        def setsockopt(self, *args):
            pass

        def sendto(self, data, dest):
            sent.append(dest)
            raise OSError("send down")

        def recvfrom(self, size):
            raise OSError("recv down")

        def close(self):
            pass

    monkeypatch.setattr(disc, "_local_ipv4_addresses", lambda: ["192.168.1.51"])
    monkeypatch.setattr(disc, "socket", _fake_socket_module(_Sock()))
    monkeypatch.setattr(
        disc, "selectors", types.SimpleNamespace(DefaultSelector=_fake_selector([[1]]), EVENT_READ=1)
    )

    assert discover_air_conditioners(timeout=1.0) == []
    assert sent  # the send was attempted before it failed


def test_discover_select_error(monkeypatch):
    """Test a selector error ends the collection gracefully."""
    monkeypatch.setattr(disc, "_local_ipv4_addresses", lambda: ["192.168.1.51"])
    monkeypatch.setattr(disc, "socket", _fake_socket_module(MagicMock()))
    broken = MagicMock()
    broken.select.side_effect = OSError("epoll gone")
    monkeypatch.setattr(
        disc, "selectors", types.SimpleNamespace(DefaultSelector=lambda: broken, EVENT_READ=1)
    )

    assert discover_air_conditioners(timeout=1.0) == []


def test_discover_ignores_non_candidate_replies(monkeypatch):
    """Test replies that are not matching 2.05s never become candidates."""
    port = _free_udp_port()
    monkeypatch.setattr(disc, "DISCOVERY_PORT", port)
    monkeypatch.setattr(disc, "DISCOVERY_GROUP", "127.0.0.1")
    monkeypatch.setattr(disc, "_local_ipv4_addresses", lambda: ["127.0.0.1"])

    stop = threading.Event()
    bound = threading.Event()

    def responder():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", port))
        bound.set()
        sock.settimeout(0.2)
        while not stop.is_set():
            try:
                data, addr = sock.recvfrom(4096)
            except (TimeoutError, socket.timeout):
                continue
            _mtype, _code, _mid, token, _opts, _payload = parse_coap(data)
            # Wrong token and an error code: not a candidate.
            sock.sendto(_reply(token=b"\xee" * 8, code=132), addr)
        sock.close()

    thread = threading.Thread(target=responder, daemon=True)
    thread.start()
    assert bound.wait(timeout=5), "the fake responder never bound its socket"
    try:
        read = MagicMock()
        monkeypatch.setattr(disc, "read_plaintext_ocf_resource", read)
        devices = discover_air_conditioners(timeout=1.0)
    finally:
        stop.set()
        thread.join(timeout=2)

    assert devices == []
    read.assert_not_called()


def test_discover_finds_ac_over_loopback(monkeypatch):
    """Test a real multicast-style exchange produces a full device record."""
    port = _free_udp_port()
    monkeypatch.setattr(disc, "DISCOVERY_PORT", port)
    monkeypatch.setattr(disc, "DISCOVERY_GROUP", "127.0.0.1")
    monkeypatch.setattr(disc, "_local_ipv4_addresses", lambda: ["127.0.0.1"])

    stop = threading.Event()
    bound = threading.Event()

    def responder():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", port))
        bound.set()
        sock.settimeout(0.2)
        while not stop.is_set():
            try:
                data, addr = sock.recvfrom(4096)
            except (TimeoutError, socket.timeout):
                continue
            _mtype, _code, _mid, token, _opts, _payload = parse_coap(data)
            reply = _reply(
                token=token, payload=cbor2.dumps(DIRECTORY)
            )
            # Answer twice: the second datagram must be de-duplicated.
            sock.sendto(reply, addr)
            sock.sendto(reply, addr)
        sock.close()

    thread = threading.Thread(target=responder, daemon=True)
    thread.start()
    assert bound.wait(timeout=5), "the fake responder never bound its socket"
    try:

        def fake_read(host, href, **kwargs):
            if href == "/oic/res":
                return MagicMock(successful=True, payload=cbor2.dumps(DIRECTORY))
            return MagicMock(
                successful=True,
                payload=cbor2.dumps(
                    {"n": "Samsung Room A/C", "mnmc": "AR50F24C1AHNEU"}
                ),
            )

        monkeypatch.setattr(disc, "read_plaintext_ocf_resource", fake_read)
        devices = discover_air_conditioners(timeout=1.0)
    finally:
        stop.set()
        thread.join(timeout=2)

    assert devices == [
        DiscoveredAC(
            host="127.0.0.1",
            port=49154,
            di=DEVICE_ID,
            name="Samsung Room A/C",
            model="AR50F24C1AHNEU",
        )
    ]


def test_discover_skips_non_ac_candidates(monkeypatch):
    """Test a responder without the AC resource type is filtered out."""
    port = _free_udp_port()
    monkeypatch.setattr(disc, "DISCOVERY_PORT", port)
    monkeypatch.setattr(disc, "DISCOVERY_GROUP", "127.0.0.1")
    monkeypatch.setattr(disc, "_local_ipv4_addresses", lambda: ["127.0.0.1"])

    stop = threading.Event()
    bound = threading.Event()

    def responder():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", port))
        bound.set()
        sock.settimeout(0.2)
        while not stop.is_set():
            try:
                data, addr = sock.recvfrom(4096)
            except (TimeoutError, socket.timeout):
                continue
            _mtype, _code, _mid, token, _opts, _payload = parse_coap(data)
            sock.sendto(_reply(token=token), addr)
        sock.close()

    thread = threading.Thread(target=responder, daemon=True)
    thread.start()
    assert bound.wait(timeout=5), "the fake responder never bound its socket"
    try:
        non_ac = MagicMock(
            successful=True,
            payload=cbor2.dumps(
                [{"di": "x", "links": [{"href": "/oic/p", "rt": ["oic.wk.p"]}]}]
            ),
        )
        monkeypatch.setattr(
            disc, "read_plaintext_ocf_resource", MagicMock(return_value=non_ac)
        )
        devices = discover_air_conditioners(timeout=1.0)
    finally:
        stop.set()
        thread.join(timeout=2)

    assert devices == []
