"""Refresh app/data/datacenter_cidrs.txt from AWS's published ranges.
Usage (from backend/):  python scripts/update_datacenter_ranges.py"""
import ipaddress
import json
import os
import urllib.request

URL = "https://ip-ranges.amazonaws.com/ip-ranges.json"
OUT = os.path.join(os.path.dirname(__file__), "..", "app", "data", "datacenter_cidrs.txt")

with urllib.request.urlopen(URL, timeout=30) as resp:
    data = json.load(resp)
v4 = ipaddress.collapse_addresses(ipaddress.ip_network(p["ip_prefix"]) for p in data["prefixes"] if p["service"] == "EC2")
v6 = ipaddress.collapse_addresses(ipaddress.ip_network(p["ipv6_prefix"]) for p in data["ipv6_prefixes"] if p["service"] == "EC2")
lines = [str(n) for n in list(v4) + list(v6)]
with open(OUT, "w") as fh:
    fh.write("# Datacenter / cloud IP ranges used for the ip_datacenter ML feature.\n")
    fh.write(f"# Source: AWS EC2 ranges from {URL} (syncToken {data['syncToken']}).\n")
    fh.write("# Refresh with: python scripts/update_datacenter_ranges.py\n")
    fh.write("# Add other providers with the DATACENTER_CIDRS env var or by appending here.\n")
    fh.write("\n".join(lines) + "\n")
print(f"wrote {len(lines)} ranges to {OUT}")
