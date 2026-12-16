/*
 * AdShield AI tracking script (v1) — combines Phase 2 (tracker.js) and
 * Phase 3 (honeypot.js) into one file, since the client only pastes ONE
 * snippet (matches the "one line of JS, like Google Analytics" pitch in
 * the proposal, and the frontend's single InstallSnippet UI).
 *
 * Served at /embed.js (not /tracker.js) and posts to /api/event (not
 * /api/track) — those more "generic" names are deliberate. Filenames and
 * paths containing "track"/"analytics"/"collect" are common entries in
 * ad-blocker filter lists (uBlock Origin, EasyPrivacy, Brave Shields) and
 * built-in browser tracking protection (Safari ITP, Firefox ETP), which
 * silently block the request client-side — invisible to the visitor AND
 * to server-side logs, since the request never leaves the browser.
 *
 * Zero-dependency, zero-build-step, vanilla JS only (Rules.md #2's one
 * accepted exception to the Python-only backend rule).
 *
 * Hard requirement (Rules.md #8): must NEVER throw a visible error or
 * break the host page. Everything below is wrapped defensively.
 *
 * FYP2 additions (all additive; FYP1 pageview/click/honeypot unchanged):
 *  - signed ingestion token (Phase 6): fetched once from /api/session-token
 *    and attached as `t` to every request;
 *  - behaviour summary (Phase 4 ML features): scroll depth, pointer path,
 *    click timing, rage/dead clicks, JS error count, screen size, language,
 *    local time, referrer/UTM medium, sent as `type: "summary"`;
 *  - device fingerprint (PRD objective 5): a short hash of non-identifying
 *    browser properties, re-hashed with a server secret before storage.
 * Never collected: form values, keystrokes, page text, cookies other than
 * AdShield's own key, or anything else personal (Rules.md #5).
 */
(function () {
  try {
    var currentScript = document.currentScript;
    if (!currentScript) return;

    var siteId = currentScript.getAttribute("data-site-id");
    if (!siteId) return;

    var origin = new URL(currentScript.src).origin;
    var TRACK_URL = origin + "/api/event";
    var HONEYPOT_URL = origin + "/api/honeypot";
    var STORAGE_KEY = "adshield_session_key";

    function getSessionKey() {
      try {
        var key = localStorage.getItem(STORAGE_KEY);
        if (!key) {
          key =
            "s_" +
            Date.now().toString(36) +
            "_" +
            Math.random().toString(36).slice(2, 10);
          localStorage.setItem(STORAGE_KEY, key);
        }
        return key;
      } catch (e) {
        // localStorage unavailable (privacy mode, etc.) — fall back to an
        // in-memory key for this page load only.
        return "s_" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
      }
    }

    var isReturning = false;
    try {
      isReturning = !!localStorage.getItem(STORAGE_KEY);
    } catch (e) {}

    var sessionKey = getSessionKey();
    var TOKEN_URL = origin + "/api/session-token";
    var TOKEN_KEY = "adshield_token_" + siteId;
    var token = null;
    var fpId = null;
    var tokenReady = false;
    var queue = [];

    function rawSend(url, body) {
      try {
        var payload = JSON.stringify(body);
        // fetch(keepalive:true), not navigator.sendBeacon — sendBeacon
        // cannot set custom request headers, and this header is required
        // when the backend sits behind a free-tier ngrok tunnel: ngrok
        // shows an interstitial "visit site" warning page to any browser
        // request that hasn't clicked through it before, and silently
        // swallows the real request behind that page otherwise. The
        // header below tells ngrok to skip that page entirely. This is a
        // no-op (ignored) when NOT running through ngrok, so it's safe to
        // always send. keepalive:true keeps this reliable even when the
        // event fires right as the visitor navigates away.
        fetch(url, {
          method: "POST",
          headers: { "ngrok-skip-browser-warning": "true" },
          body: payload,
          keepalive: true,
        }).catch(function () {});
      } catch (e) {
        // fail silently — never let tracking break the host page
      }
    }

    // FYP2: every payload carries the signed token once we have it. Until
    // then (at most ~3 s) requests are queued; if no token can be obtained
    // they are sent without one (accepted while the server is in "soft" mode).
    function send(url, body) {
      if (!tokenReady) {
        queue.push([url, body]);
        return;
      }
      if (token) body.t = token;
      if (fpId) body.fp = fpId;
      rawSend(url, body);
    }

    function flushQueue() {
      if (tokenReady) return;
      tokenReady = true;
      var items = queue;
      queue = [];
      for (var i = 0; i < items.length; i++) send(items[i][0], items[i][1]);
    }

    function loadToken() {
      try {
        var cached = JSON.parse(sessionStorage.getItem(TOKEN_KEY) || "null");
        if (cached && cached.token && cached.exp * 1000 > Date.now() + 60000) {
          token = cached.token;
          flushQueue();
          return;
        }
      } catch (e) {}
      try {
        setTimeout(flushQueue, 3000);
        fetch(TOKEN_URL, {
          method: "POST",
          headers: { "ngrok-skip-browser-warning": "true" },
          body: JSON.stringify({ site_id: siteId }),
        })
          .then(function (r) {
            return r.ok ? r.json() : null;
          })
          .then(function (d) {
            if (d && d.token) {
              token = d.token;
              try {
                sessionStorage.setItem(TOKEN_KEY, JSON.stringify({ token: d.token, exp: d.expiresAt }));
              } catch (e) {}
            }
            flushQueue();
          })
          .catch(flushQueue);
      } catch (e) {
        flushQueue();
      }
    }
    loadToken();

    // FYP2 (PRD objective 5): open-source FingerprintJS v3 (MIT), served by
    // our own back end as /e2.js, loaded after the page so it never delays
    // the host site. Gives a visitorId that survives IP changes and
    // separates devices sharing one WiFi IP. Falls back to a simple hash.
    function loadFingerprint() {
      try {
        var s = document.createElement("script");
        s.src = origin + "/e2.js";
        s.async = true;
        s.onload = function () {
          try {
            window.__adshieldFP
              .load({ monitoring: false })
              .then(function (agent) {
                return agent.get();
              })
              .then(function (res) {
                fpId = "fpjs:" + res.visitorId;
              })
              .catch(function () {});
          } catch (e) {}
        };
        (document.head || document.documentElement).appendChild(s);
      } catch (e) {}
    }
    if (document.readyState === "complete") loadFingerprint();
    else window.addEventListener("load", loadFingerprint);

    function trackEvent(type) {
      send(TRACK_URL, {
        site_id: siteId,
        session_key: sessionKey,
        type: type,
        url: window.location.href,
      });
    }

    // --- Phase 2: tracker ---
    trackEvent("pageview");
    document.addEventListener(
      "click",
      function () {
        trackEvent("click");
      },
      { passive: true }
    );

    // --- Phase 3: honeypot ---
    // Invisible trap link, hidden via CSS (not `display:none`/`hidden`,
    // which some crawlers skip fetching styles for — off-screen positioning
    // is a more reliable trap since bots parsing raw HTML still see the
    // anchor and its href).
    function injectHoneypot() {
      try {
        var trap = document.createElement("a");
        trap.href = "#";
        trap.setAttribute("data-adshield-trap", "true");
        trap.setAttribute("aria-hidden", "true");
        trap.tabIndex = -1;
        trap.style.position = "absolute";
        trap.style.left = "-9999px";
        trap.style.top = "-9999px";
        trap.style.width = "1px";
        trap.style.height = "1px";
        trap.style.overflow = "hidden";
        trap.innerText = "Special offer";

        trap.addEventListener("click", function (e) {
          e.preventDefault();
          send(HONEYPOT_URL, {
            site_id: siteId,
            session_key: sessionKey,
            field_name: "trap_link",
            url: window.location.href,
          });
        });

        (document.body || document.documentElement).appendChild(trap);
      } catch (e) {
        // fail silently
      }
    }

    // --- FYP2: behaviour summary for the ML risk score ---------------------
    var startedAt = Date.now();
    var visibleMs = 0;
    var visibleSince = document.visibilityState === "hidden" ? null : Date.now();
    var maxScroll = 0;
    var moves = 0;
    var pathLen = 0;
    var segStart = null;
    var lastPt = null;
    var straightSum = 0;
    var straightN = 0;
    var clickTimes = [];
    var firstClickAt = null;
    var rage = 0;
    var dead = 0;
    var jsErrors = 0;
    var recent = [];

    function scrollPct() {
      try {
        var doc = document.documentElement;
        var h = Math.max(doc.scrollHeight, document.body ? document.body.scrollHeight : 0);
        var seen = (window.scrollY || doc.scrollTop || 0) + window.innerHeight;
        return h > 0 ? Math.min(100, Math.round((seen / h) * 100)) : 0;
      } catch (e) {
        return 0;
      }
    }

    window.addEventListener(
      "scroll",
      function () {
        var p = scrollPct();
        if (p > maxScroll) maxScroll = p;
      },
      { passive: true }
    );

    // Pointer straightness: for each ~20-move segment, straight-line distance
    // divided by the path actually travelled (1.0 = perfectly straight, which
    // is typical of scripted cursors).
    document.addEventListener(
      "mousemove",
      function (e) {
        moves++;
        var pt = [e.clientX, e.clientY];
        if (lastPt) pathLen += Math.sqrt(Math.pow(pt[0] - lastPt[0], 2) + Math.pow(pt[1] - lastPt[1], 2));
        if (!segStart) segStart = pt;
        lastPt = pt;
        if (moves % 20 === 0 && pathLen > 0) {
          var d = Math.sqrt(Math.pow(pt[0] - segStart[0], 2) + Math.pow(pt[1] - segStart[1], 2));
          straightSum += Math.min(1, d / pathLen);
          straightN++;
          segStart = pt;
          pathLen = 0;
        }
      },
      { passive: true }
    );

    function interactive(el) {
      for (var i = 0; el && i < 6; i++, el = el.parentElement) {
        var tag = (el.tagName || "").toLowerCase();
        if (/^(a|button|input|select|textarea|label|summary|video|audio)$/.test(tag)) return true;
        if (el.getAttribute && (el.getAttribute("onclick") || el.getAttribute("role") === "button")) return true;
      }
      return false;
    }

    document.addEventListener(
      "click",
      function (e) {
        var now = Date.now();
        if (firstClickAt === null) firstClickAt = now;
        clickTimes.push(now);
        if (clickTimes.length > 200) clickTimes.shift();
        recent.push([now, e.clientX, e.clientY]);
        recent = recent.filter(function (r) {
          return now - r[0] < 700 && Math.abs(r[1] - e.clientX) < 30 && Math.abs(r[2] - e.clientY) < 30;
        });
        if (recent.length === 3) rage++;
        if (!interactive(e.target)) dead++;
      },
      { passive: true, capture: true }
    );

    window.addEventListener("error", function () {
      jsErrors++;
    });

    function intervals() {
      if (clickTimes.length < 3) return [null, null];
      var gaps = [];
      for (var i = 1; i < clickTimes.length; i++) gaps.push(clickTimes[i] - clickTimes[i - 1]);
      var mean = gaps.reduce(function (a, b) { return a + b; }, 0) / gaps.length;
      var v = gaps.reduce(function (a, b) { return a + Math.pow(b - mean, 2); }, 0) / gaps.length;
      return [Math.round(mean), mean > 0 ? Math.round((Math.sqrt(v) / mean) * 1000) / 1000 : null];
    }

    function hash(str) {
      // FNV-1a, 32-bit: a short, non-reversible label, not a security hash.
      var h = 0x811c9dc5;
      for (var i = 0; i < str.length; i++) {
        h ^= str.charCodeAt(i);
        h = (h + ((h << 1) + (h << 4) + (h << 7) + (h << 8) + (h << 24))) >>> 0;
      }
      return ("0000000" + h.toString(16)).slice(-8);
    }

    var params = {};
    try {
      new URL(window.location.href).searchParams.forEach(function (v, k) {
        params[k.toLowerCase()] = v;
      });
    } catch (e) {}

    function fingerprint() {
      try {
        var tz = "";
        try {
          tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
        } catch (e) {}
        return hash(
          [navigator.userAgent, screen.width + "x" + screen.height, screen.colorDepth, tz,
           navigator.language, navigator.platform, navigator.hardwareConcurrency || "",
           navigator.maxTouchPoints || 0].join("|")
        );
      } catch (e) {
        return null;
      }
    }

    function summary() {
      var now = Date.now();
      var vis = visibleMs + (visibleSince ? now - visibleSince : 0);
      var iv = intervals();
      var d = new Date();
      var doc = document.documentElement;
      return {
        duration_sec: Math.round(vis / 100) / 10,
        scroll_depth_pct: Math.max(maxScroll, scrollPct()),
        pointer_moves: moves,
        pointer_straightness: straightN ? Math.round((straightSum / straightN) * 1000) / 1000 : null,
        first_click_delay_ms: firstClickAt === null ? null : firstClickAt - startedAt,
        click_interval_mean_ms: iv[0],
        click_interval_cv: iv[1],
        rage_clicks: rage,
        dead_clicks: dead,
        js_errors: jsErrors,
        screen_res: screen.width + "x" + screen.height,
        language: navigator.language || null,
        local_hour: d.getHours(),
        day_of_week: (d.getDay() + 6) % 7, // Monday = 0, like the dataset
        is_returning: isReturning,
        landing_page_long: !!(doc && doc.scrollHeight > 2 * window.innerHeight),
        referrer: document.referrer || null,
        utm_medium: params.utm_medium || null,
        gclid: !!(params.gclid || params.gbraid || params.wbraid),
        fbclid: !!params.fbclid,
        fp: fpId || fingerprint(),
      };
    }

    var lastSummaryAt = 0;
    function sendSummary(force) {
      try {
        var now = Date.now();
        if (!force && now - lastSummaryAt < 15000) return;
        lastSummaryAt = now;
        send(TRACK_URL, { site_id: siteId, session_key: sessionKey, type: "summary", m: summary() });
      } catch (e) {}
    }

    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "hidden") {
        if (visibleSince) visibleMs += Date.now() - visibleSince;
        visibleSince = null;
        sendSummary(true);
      } else {
        visibleSince = Date.now();
      }
    });
    window.addEventListener("pagehide", function () {
      sendSummary(true);
    });
    // first snapshot after 5 s, then at most every 15 s while interacting
    setTimeout(function () {
      sendSummary(true);
    }, 5000);
    document.addEventListener("click", function () {
      sendSummary(false);
    }, { passive: true });
    window.addEventListener("scroll", function () {
      sendSummary(false);
    }, { passive: true });

    if (document.body) {
      injectHoneypot();
    } else {
      document.addEventListener("DOMContentLoaded", injectHoneypot);
    }
  } catch (e) {
    // top-level catch-all — this script must never throw into the host page
  }
})();
