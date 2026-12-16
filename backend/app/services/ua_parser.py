"""
Deliberately tiny, dependency-free UA parsing — good enough to populate the
"Browser"/"OS" fields shown in the dashboard's EventModal. Not meant to be
exhaustive; swap for a proper library later if precision matters.

FYP2 fix (Phase 6 general review, logged in Memory.md): FYP1 checked
"Mac OS X" before "iPhone"/"iPad". Every iOS user agent contains the text
"like Mac OS X", so ALL iPhone and iPad traffic was stored as "macOS".
The more specific markers (iPhone/iPad/Android) are now checked first.
Two smaller fixes in the same pass: Samsung Internet and in-app browsers
(Facebook/Instagram) were reported as "Chrome" or "Unknown" because the
generic "Chrome/"/"Safari/" markers matched first.
"""

# Order matters: the first marker found wins, so more specific markers must
# come before generic ones ("SamsungBrowser/" UAs also contain "Chrome/",
# Edge/Opera UAs also contain "Chrome/", nearly everything contains "Safari/").
_BROWSER_MARKERS = [
    ("FBAN/", "Facebook In-App"),
    ("FBAV/", "Facebook In-App"),
    ("FB_IAB/", "Facebook In-App"),
    ("Instagram", "Facebook In-App"),
    ("SamsungBrowser/", "Samsung Internet"),
    ("EdgiOS/", "Edge"),
    ("EdgA/", "Edge"),
    ("Edg/", "Edge"),
    ("OPR/", "Opera"),
    ("OPiOS/", "Opera"),
    ("CriOS/", "Chrome"),
    ("Chrome/", "Chrome"),
    ("FxiOS/", "Firefox"),
    ("Firefox/", "Firefox"),
    ("Safari/", "Safari"),
]

# iPhone/iPad/iPod MUST precede "Mac OS X" (iOS UAs say "like Mac OS X"),
# and Android must precede Linux (Android UAs say "Linux; Android ...").
_OS_MARKERS = [
    ("iPhone", "iOS"),
    ("iPad", "iOS"),
    ("iPod", "iOS"),
    ("Android", "Android"),
    ("Windows NT", "Windows"),
    ("Mac OS X", "macOS"),
    ("Macintosh", "macOS"),
    ("CrOS", "Linux"),
    ("Linux", "Linux"),
]


def parse_user_agent(ua_string):
    """Returns (browser, os). Same signature and return shape as FYP1."""
    ua = ua_string or ""
    browser = "Unknown"
    for marker, name in _BROWSER_MARKERS:
        if marker in ua:
            browser = name
            break

    os_name = "Unknown"
    for marker, name in _OS_MARKERS:
        if marker in ua:
            os_name = name
            break

    return browser, os_name


def device_category(ua_string, screen_w=None):
    """mobile / tablet / desktop / unknown — used by the FYP2 ML features."""
    ua = ua_string or ""
    if not ua:
        return "unknown"
    if "iPad" in ua or "Tablet" in ua or ("Android" in ua and "Mobile" not in ua):
        return "tablet"
    if "Mobi" in ua or "iPhone" in ua or "iPod" in ua:
        return "mobile"
    if any(m in ua for m in ("Windows NT", "Macintosh", "X11", "CrOS", "Linux")):
        return "desktop"
    return "unknown"


def browser_major_version(ua_string):
    """Major version of the detected browser, or None."""
    ua = ua_string or ""
    for marker in ("SamsungBrowser/", "EdgiOS/", "EdgA/", "Edg/", "OPR/", "CriOS/",
                   "Chrome/", "FxiOS/", "Firefox/", "Version/"):
        idx = ua.find(marker)
        if idx >= 0:
            digits = ""
            for ch in ua[idx + len(marker):]:
                if ch.isdigit():
                    digits += ch
                else:
                    break
            if digits:
                return float(digits)
    return None
