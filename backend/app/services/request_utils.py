"""
Client IP resolution — FYP2 Phase 6 fix for the X-Forwarded-For spoofing gap
(Design.md §7.1/§7.2, Rules.md #9).

FYP1 took the FIRST X-Forwarded-For entry. That entry is whatever the client
put in the header, so anyone could send `X-Forwarded-For: <any IP>` together
with a public site_id and get an innocent IP auto-blocked through a fake
honeypot hit.

How proxies behave: each trusted proxy APPENDS the address it actually saw to
the right-hand end of X-Forwarded-For and does not remove what the client
sent. So the only trustworthy entries are on the right, added by our own
infrastructure. The fix walks the chain from the right (starting with the TCP
peer, request.remote_addr), skipping hops that are known proxies, and returns
the first address that is NOT a trusted proxy. Anything to the left of that
is client-supplied and is ignored.

Deviation from Design.md §7.2 (logged in Memory.md): §7.2 says "take the
last hop, assuming exactly one proxy". Public reports of Render's network
show TWO hops in front of the app (Cloudflare's edge, then Render's internal
proxy), in which case the literal last X-Forwarded-For entry is a Cloudflare
edge IP, not the visitor; blocking it would block many real visitors. The
right-to-left walk below gives the §7.2 result when there is one proxy and
the correct result when there are two, without guessing a fixed hop count.
Verify on the real deployment with the /api/debug/ip endpoint (off by
default, see routes/health.py) and docs/SECURITY.md.
"""

import ipaddress
from functools import lru_cache

from flask import current_app, has_app_context

# Private / loopback / link-local ranges: platform-internal proxies (Render's
# own load balancer is on a 10.x address). 100.64.0.0/10 (carrier-grade NAT)
# is deliberately NOT trusted: it can be a real client's address.
_PRIVATE_PROXY_CIDRS = (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8",
    "169.254.0.0/16", "::1/128", "fc00::/7", "fe80::/10",
)

# Cloudflare's published edge ranges (https://www.cloudflare.com/ips/).
# Only trusted when TRUST_CLOUDFLARE is on (default), because Render fronts
# services with Cloudflare. Refresh if Cloudflare changes them.
CLOUDFLARE_CIDRS = (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22",
    "141.101.64.0/18", "108.162.192.0/18", "190.93.240.0/20", "188.114.96.0/20",
    "197.234.240.0/22", "198.41.128.0/17", "162.158.0.0/15", "104.16.0.0/13",
    "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22",
    "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32",
    "2405:8100::/32", "2a06:98c0::/29", "2c0f:f248::/32",
)

MAX_CHAIN_LENGTH = 20  # ignore absurdly long, attacker-padded headers


@lru_cache(maxsize=8)
def _networks(trust_cloudflare, extra):
    cidrs = list(_PRIVATE_PROXY_CIDRS)
    if trust_cloudflare:
        cidrs.extend(CLOUDFLARE_CIDRS)
    cidrs.extend(c.strip() for c in extra.split(",") if c.strip())
    return tuple(ipaddress.ip_network(c, strict=False) for c in cidrs)


def _settings():
    if has_app_context():
        cfg = current_app.config
        return (bool(cfg.get("TRUST_CLOUDFLARE", True)), cfg.get("TRUSTED_PROXY_CIDRS", "") or "")
    return True, ""


def _parse_ip(value):
    value = (value or "").strip()
    if not value:
        return None
    # tolerate "1.2.3.4:5678" and "[2001:db8::1]:443" forms some proxies emit
    if value.startswith("[") and "]" in value:
        value = value[1:value.index("]")]
    elif value.count(":") == 1 and "." in value:
        value = value.split(":", 1)[0]
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def is_trusted_proxy(ip, networks=None):
    if networks is None:
        networks = _networks(*_settings())
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip in net for net in networks if net.version == ip.version)


def resolve_client_ip(remote_addr, forwarded_for, trust_cloudflare=True, extra_trusted=""):
    """Pure function (no Flask) so it can be unit-tested directly."""
    networks = _networks(trust_cloudflare, extra_trusted)
    peer = _parse_ip(remote_addr)
    if peer is None:
        return remote_addr or "unknown"
    # Direct connection from an untrusted peer: X-Forwarded-For is entirely
    # client-controlled, ignore it.
    if not is_trusted_proxy(peer, networks):
        return str(peer)

    hops = [h for h in (forwarded_for or "").split(",")][-MAX_CHAIN_LENGTH:]
    candidate = peer
    for raw in reversed(hops):
        ip = _parse_ip(raw)
        if ip is None:
            # Garbage in the chain where a trusted proxy should have written an
            # address: stop and use the last address we could verify.
            break
        candidate = ip
        if not is_trusted_proxy(ip, networks):
            return str(ip)
    return str(candidate)


def get_client_ip(req):
    """
    Resolved server-side, never trusted from the client (FYP1 Phases.md
    Phase 2). Same signature as FYP1 so every caller is unchanged.
    """
    trust_cf, extra = _settings()
    return resolve_client_ip(req.remote_addr, req.headers.get("X-Forwarded-For", ""), trust_cf, extra)


def get_client_ip_fyp1_original(req):
    """The FYP1 implementation, kept ONLY so the before/after spoofing test
    (tests/test_security.py, docs/evidence) can demonstrate the vulnerability.
    Never call this from application code."""
    forwarded = req.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return req.remote_addr or "unknown"
