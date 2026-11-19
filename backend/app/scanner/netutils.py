"""Port, protocol and address helpers for the SSH/RDP exposure checks."""

from __future__ import annotations

import ipaddress
from typing import Any

from app.scanner.helpers import clean, show
from app.scanner.registry import MalformedResource

# The admin ports the exposure checks look for.
ADMIN_PORTS: dict[int, str] = {22: "SSH", 3389: "RDP"}

ALL_PROTOCOLS = frozenset({"-1", "all", "*", "any"})
# SSH runs over TCP; RDP over TCP and UDP. A rule on any of these (or on all
# protocols) can expose an admin port.
RELEVANT_PROTOCOLS = frozenset({"tcp", "udp"}) | ALL_PROTOCOLS
_PROTOCOL_NUMBERS = {"6": "tcp", "17": "udp"}

# Azure NSG source values that mean "any address on the internet".
AZURE_INTERNET_SOURCES = frozenset({"*", "internet", "any"})

PortRange = tuple[int, int]
ALL_PORTS: PortRange = (0, 65535)


def normalize_protocol(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise MalformedResource(f"protocol must be a string, got {show(value)}")
    text = str(value).strip().lower()
    return _PROTOCOL_NUMBERS.get(text, text)


def is_relevant_protocol(protocol: str) -> bool:
    return protocol in RELEVANT_PROTOCOLS


def is_all_protocols(protocol: str) -> bool:
    return protocol in ALL_PROTOCOLS


def parse_port(value: Any, field: str = "port") -> int:
    """Parse a single port number. Rejects booleans, floats and words."""
    if isinstance(value, bool):
        port = None
    elif isinstance(value, int):
        port = value
    elif isinstance(value, str) and value.strip().isdigit():
        port = int(value.strip())
    else:
        port = None
    if port is None or not 0 <= port <= 65535:
        raise MalformedResource(f"{field} {show(value)} is not a valid port number")
    return port


def parse_port_spec(spec: Any) -> PortRange:
    """Parse "22", "3380-3400" or "*" into an inclusive range."""
    if isinstance(spec, int) and not isinstance(spec, bool):
        port = parse_port(spec)
        return port, port
    if not isinstance(spec, str) or not spec.strip():
        raise MalformedResource(f"port {show(spec)} is not a valid port or range")
    text = spec.strip()
    if text.lower() in ("*", "any", "all"):
        return ALL_PORTS
    if "-" in text:
        low_text, high_text = text.split("-", 1)
        low, high = parse_port(low_text, "port"), parse_port(high_text, "port")
    else:
        low = high = parse_port(text, "port")
    if low > high:
        raise MalformedResource(f"port range {show(spec)} starts after it ends")
    return low, high


def parse_port_list(value: Any) -> list[PortRange]:
    """Parse a list of specs, or one comma-separated string of specs."""
    if isinstance(value, str):
        parts: list[Any] = [p for p in value.split(",") if p.strip()]
    elif isinstance(value, list):
        parts = value
    elif isinstance(value, int) and not isinstance(value, bool):
        parts = [value]
    else:
        raise MalformedResource(f"ports {show(value)} must be a string or list")
    if not parts:
        raise MalformedResource("port list is empty")
    return [parse_port_spec(p) for p in parts]


def admin_ports_in(port_range: PortRange) -> list[str]:
    low, high = port_range
    return [f"{name}/{port}" for port, name in ADMIN_PORTS.items() if low <= port <= high]


def describe_ports(port_range: PortRange) -> str:
    low, high = port_range
    if port_range == ALL_PORTS:
        return "all ports"
    return f"port {low}" if low == high else f"ports {low}-{high}"


def is_internet_cidr(value: Any) -> bool:
    """True when the CIDR covers every address (0.0.0.0/0 or ::/0)."""
    if not isinstance(value, str):
        raise MalformedResource(f"CIDR {show(value)} must be a string")
    try:
        network = ipaddress.ip_network(value.strip(), strict=False)
    except ValueError as exc:
        raise MalformedResource(f"{show(value)} is not a valid CIDR") from exc
    return network.prefixlen == 0


def is_internet_azure_source(value: Any) -> bool:
    """Azure sources may be a CIDR, an IP or a service tag like 'Internet'."""
    if not isinstance(value, str) or not value.strip():
        raise MalformedResource(f"source {show(value)} must be a non-empty string")
    text = value.strip()
    if text.lower() in AZURE_INTERNET_SOURCES:
        return True
    try:
        return ipaddress.ip_network(text, strict=False).prefixlen == 0
    except ValueError:
        # Another service tag (VirtualNetwork, AzureLoadBalancer, ...) - not the internet.
        return False


def label(value: Any) -> str:
    """A short, safe rendering of an untrusted value for details text."""
    return clean(value, 80)
