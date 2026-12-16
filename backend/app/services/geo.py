"""
FYP2: IP -> approximate location for the live attack map, using MaxMind's
free GeoLite2-City database (free account + licence key; the database file is
downloaded by scripts/download_geolite2.py, never committed). City-level
accuracy only: good enough for a map, never used for blocking decisions.

If GEOIP_DB_PATH is unset or the file is missing, lookups return None and
the map simply shows nothing — no FYP1 behaviour depends on this.
"""
import logging
import os
import threading
from functools import lru_cache

logger = logging.getLogger("adshield.geo")
_reader = None
_reader_path = None
_lock = threading.Lock()

DEFAULT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "GeoLite2-City.mmdb")


def _db_path():
    return os.environ.get("GEOIP_DB_PATH") or DEFAULT_PATH


def _get_reader():
    global _reader, _reader_path
    path = _db_path()
    with _lock:
        if _reader_path == path:
            return _reader
        _reader_path = path
        _reader = None
        if os.path.exists(path):
            try:
                import maxminddb

                _reader = maxminddb.open_database(path)
                logger.info("GeoLite2 database loaded from %s", path)
            except Exception:
                logger.exception("could not open GeoLite2 database %s", path)
        return _reader


def set_reader_for_tests(reader):
    global _reader, _reader_path
    _reader, _reader_path = reader, _db_path()
    lookup.cache_clear()


@lru_cache(maxsize=20000)
def lookup(ip):
    reader = _get_reader()
    if reader is None or not ip:
        return None
    try:
        rec = reader.get(ip)
    except (ValueError, TypeError):
        return None
    if not rec or "location" not in rec:
        return None
    loc = rec["location"]
    if loc.get("latitude") is None:
        return None
    return {
        "lat": round(loc["latitude"], 2),
        "lon": round(loc["longitude"], 2),
        "country": (rec.get("country") or {}).get("iso_code"),
        "city": ((rec.get("city") or {}).get("names") or {}).get("en"),
    }


def available():
    return _get_reader() is not None
