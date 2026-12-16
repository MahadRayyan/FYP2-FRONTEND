"""
Download the free MaxMind GeoLite2-City database for the attack map.

1. Create a free account: https://www.maxmind.com/en/geolite2/signup
2. Account -> Manage License Keys -> Generate new licence key.
3. Run (from backend/):
       MAXMIND_ACCOUNT_ID=123456 MAXMIND_LICENSE_KEY=xxxx python scripts/download_geolite2.py
   The file lands in backend/data/GeoLite2-City.mmdb (git-ignored).
   On Render, add the two variables and put this script in the build command.
MaxMind's licence requires keeping the database reasonably up to date
(re-run weekly/monthly) and showing the attribution in the app (the map does).
"""
import io
import os
import sys
import tarfile

import requests

URL = "https://download.maxmind.com/geoip/databases/GeoLite2-City/download?suffix=tar.gz"
OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "data")

account = os.environ.get("MAXMIND_ACCOUNT_ID")
key = os.environ.get("MAXMIND_LICENSE_KEY")
if not (account and key):
    print("MAXMIND_ACCOUNT_ID / MAXMIND_LICENSE_KEY not set; skipping GeoLite2 download (map disabled).")
    sys.exit(0)

resp = requests.get(URL, auth=(account, key), timeout=120)
resp.raise_for_status()
os.makedirs(OUT_DIR, exist_ok=True)
with tarfile.open(fileobj=io.BytesIO(resp.content), mode="r:gz") as tar:
    member = next(m for m in tar.getmembers() if m.name.endswith("GeoLite2-City.mmdb"))
    with tar.extractfile(member) as src, open(os.path.join(OUT_DIR, "GeoLite2-City.mmdb"), "wb") as dst:
        dst.write(src.read())
print("GeoLite2-City.mmdb downloaded to", os.path.abspath(OUT_DIR))
