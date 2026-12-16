"""Tests for the raising per-VDOM interface/route helpers used by Network Lookup."""

from unittest.mock import patch

import pytest

from app.fmg_client import FMGClient, FMGError


def _make_client():
    c = FMGClient.__new__(FMGClient)
    c.base_url = "https://fmg.test/jsonrpc"
    c.token = "tok"
    c.session = None
    c.verify_ssl = False
    c._req_id = 0
    return c


def _proxy_ok(payload, rpc_code=0, http_status=200):
    return {"rpc_code": rpc_code, "http_status": http_status, "payload": payload}


def test_routes_strict_tags_vdom_from_envelope():
    payload = [
        {"vdom": "root", "results": [{"ip_mask": "10.0.0.0/8"}]},
        {"vdom": "dmz", "results": [{"ip_mask": "10.1.0.0/16"}]},
    ]
    c = _make_client()
    with patch.object(c, "_proxy", return_value=_proxy_ok(payload)) as p:
        routes = c.get_device_routes_strict("ADOM", "FW-1")
    assert [(r["ip_mask"], r["vdom"]) for r in routes] == [
        ("10.0.0.0/8", "root"),
        ("10.1.0.0/16", "dmz"),
    ]
    assert "router/ipv4?vdom=*" in p.call_args.args[2]


def test_interfaces_strict_tags_vdom_and_keeps_secondaryip():
    payload = [
        {
            "vdom": "root",
            "results": [
                {
                    "name": "port1",
                    "ip": "10.1.1.1 255.255.255.0",
                    "secondaryip": [{"ip": "10.2.2.1 255.255.255.0"}],
                }
            ],
        }
    ]
    c = _make_client()
    with patch.object(c, "_proxy", return_value=_proxy_ok(payload)) as p:
        ifaces = c.get_device_interfaces_strict("ADOM", "FW-1")
    assert ifaces[0]["vdom"] == "root"
    assert ifaces[0]["secondaryip"] == [{"ip": "10.2.2.1 255.255.255.0"}]
    assert "cmdb/system/interface?vdom=*" in p.call_args.args[2]


def test_interfaces_strict_accepts_flat_list_with_vdom_field():
    payload = [{"name": "port1", "vdom": "dmz", "ip": "1.1.1.1 255.255.255.0"}]
    c = _make_client()
    with patch.object(c, "_proxy", return_value=_proxy_ok(payload)):
        ifaces = c.get_device_interfaces_strict("ADOM", "FW-1")
    assert ifaces == payload


@pytest.mark.parametrize(
    "method", ["get_device_routes_strict", "get_device_interfaces_strict"]
)
def test_strict_raises_on_http_error(method):
    c = _make_client()
    with patch.object(c, "_proxy", return_value=_proxy_ok([], http_status=500)):
        with pytest.raises(FMGError):
            getattr(c, method)("ADOM", "FW-1")


@pytest.mark.parametrize(
    "method", ["get_device_routes_strict", "get_device_interfaces_strict"]
)
def test_strict_raises_on_rpc_error(method):
    c = _make_client()
    with patch.object(c, "_proxy", return_value=_proxy_ok([], rpc_code=-3)):
        with pytest.raises(FMGError):
            getattr(c, method)("ADOM", "FW-1")


@pytest.mark.parametrize(
    "method", ["get_device_routes_strict", "get_device_interfaces_strict"]
)
def test_strict_raises_on_non_list_payload(method):
    c = _make_client()
    with patch.object(c, "_proxy", return_value=_proxy_ok("garbage")):
        with pytest.raises(FMGError):
            getattr(c, method)("ADOM", "FW-1")


def test_existing_all_vdoms_helper_still_swallows_errors():
    c = _make_client()
    with patch.object(c, "_proxy", side_effect=FMGError("down")):
        assert c.get_device_routes_all_vdoms("ADOM", "FW-1") == []


def test_interfaces_strict_dedupes_name_and_vdom_repeats():
    iface = {"name": "port1", "ip": "10.1.1.1 255.255.255.0"}
    payload = [
        {"vdom": "root", "results": [dict(iface), dict(iface)]},
        {"vdom": "dmz", "results": [dict(iface)]},
    ]
    c = _make_client()
    with patch.object(c, "_proxy", return_value=_proxy_ok(payload)):
        ifaces = c.get_device_interfaces_strict("ADOM", "FW-1")
    assert [(i["name"], i["vdom"]) for i in ifaces] == [
        ("port1", "root"),
        ("port1", "dmz"),
    ]
