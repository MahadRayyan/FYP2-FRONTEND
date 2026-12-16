"""
Minimal IP intelligence for the ML `ip_datacenter` feature: is this IP inside
a published cloud/datacenter range? Answers "datacenter" or None (unknown) —
never "residential", because absence from a list proves nothing.

Ranges: app/data/datacenter_cidrs.txt (AWS EC2, refreshed by
scripts/update_datacenter_ranges.py) plus DATACENTER_CIDRS from the
environment (comma-separated) for other providers.
"""
import bisect
import ipaddress
import os
from functools import lru_cache

_DATA_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "datacenter_cidrs.txt")


@lru_cache(maxsize=1)
def _ranges():
    cidrs = []
    try:
        with open(_DATA_FILE) as fh:
            cidrs.extend(line.strip() for line in fh if line.strip() and not line.startswith("#"))
    except OSError:
        pass
    cidrs.extend(c.strip() for c in os.environ.get("DATACENTER_CIDRS", "").split(",") if c.strip())
    tables = {4: [], 6: []}
    for c in cidrs:
        try:
            net = ipaddress.ip_network(c, strict=False)
        except ValueError:
            continue
        tables[net.version].append((int(net.network_address), int(net.broadcast_address)))
    out = {}
    for v, spans in tables.items():
        spans.sort()
        out[v] = ([s for s, _ in spans], [e for _, e in spans])
    return out


def is_datacenter(ip):
    try:
        addr = ipaddress.ip_address(ip)
    except (ValueError, TypeError):
        return False
    starts, ends = _ranges()[addr.version]
    n = int(addr)
    i = bisect.bisect_right(starts, n) - 1
    # Collapsed lists don't overlap, so checking the nearest start is enough.
    return i >= 0 and n <= ends[i]


def classify_ip(ip):
    return "datacenter" if is_datacenter(ip) else None


def reload():
    _ranges.cache_clear()
