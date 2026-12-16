# AdShield AI — FYP2 Phase 6: Security Hardening

This file records every security change made in FYP2, what was found, how it was fixed, and how each fix was verified. Rules.md #9 requires a real attack before and after, not just a code review. The raw outputs are in `docs/evidence/`.

Rules.md #4 still applies. `/api/event` and `/api/honeypot` have to stay callable from any visitor's browser on any customer's site, so they can never be as well protected as an authenticated endpoint. The changes below reduce abuse; they don't make the endpoints unhackable.

## 1. Findings at a glance

| # | Finding | Severity | Status | Evidence |
|---|---|---|---|---|
| 1 | `get_client_ip()` trusted the first `X-Forwarded-For` value, so anyone could get an innocent IP auto-blocked | High | Fixed | `evidence/xff_spoof_before_after.txt`, `tests/test_security.py` |
| 2 | Design §7.2's "take the last hop" fix assumes one proxy. Public reports show Render behind Cloudflare (two hops), so the literal last hop would be a Cloudflare edge IP | High (if §7.2 were applied as written) | Fixed differently (right-to-left walk over trusted proxies) | `tests/test_security.py::test_xff_spoof_before_and_after[cloudflare + render]` |
| 3 | No rate limiting on public ingestion or login | Medium | Fixed | `evidence/rate_limit_and_token_demo.txt` |
| 4 | Plaintext `site_id` was the only trust anchor | Medium | Mitigated: signed, IP-bound, expiring tokens | same |
| 5 | FYP1 `.gitignore` was saved as UTF-16, which git can't read, so `.env`, `venv/` and `__pycache__/` were committed to the FYP1 GitHub repo | High | Fixed in FYP2 (ASCII `.gitignore`). **Action for the team:** see §6 | `git ls-files` of FYP1 |
| 6 | `config.py` falls back to well-known default `SECRET_KEY`/`JWT_SECRET_KEY`. If production ever ran with them, anyone could forge a dashboard login for any store | Critical if it happened | Fixed: production refuses to start with placeholder or short secrets | `test_production_refuses_placeholder_secrets`, `test_forged_jwt_with_fyp1_default_secret_is_rejected` |
| 7 | Over-long `session_key` / non-numeric `?limit=` / non-object JSON caused HTTP 500s | Low | Fixed: input validation, 400 instead of 500 | `tests/test_security.py` §4 |
| 8 | No request-size limit | Low | Fixed: 64 KB `MAX_CONTENT_LENGTH` | `test_body_size_limit` |
| 9 | HTTPS assumed, not enforced; no security headers | Low | Fixed: HTTP→HTTPS redirect + HSTS in production, `nosniff`, `Referrer-Policy`, `Cache-Control: no-store` on the API | `test_production_starts_with_strong_secrets`, `test_security_headers` |
| 10 | 20 known CVEs/advisories in pinned Python packages, 9 in npm packages | Medium | Fixed by upgrading; pip-audit and npm audit now report 0 | `evidence/pip-audit-*.txt`, `evidence/npm-audit.txt` |

## 2. X-Forwarded-For spoofing (Design.md §7.1/§7.2)

**The attack.** An attacker copies a store's `site_id` from its page source and sends:

```
POST /api/honeypot
X-Forwarded-For: 203.0.113.10          <- innocent victim, chosen by the attacker
{"site_id": "...", "session_key": "x", "field_name": "trap_link"}
```

The hosting proxy appends the address it actually saw, so the app receives `X-Forwarded-For: 203.0.113.10, 198.51.100.66`. FYP1 took the first entry, recorded a "confirmed bot" for the victim and auto-blocked them.

**Before (FYP1 code, real server, real HTTP)**, from `evidence/xff_spoof_before_after.txt`:

```
Blocklist afterwards:
{"blockedIps":[{"ip":"203.0.113.10","reason":"auto_honeypot", ...}]}     <- victim blocked
```

**After (FYP2):**

```
{"blockedIps":[{"ip":"198.51.100.66","reason":"auto_honeypot", ...}]}    <- the attacker's own address
```

**The fix** is in `backend/app/services/request_utils.py`. Starting from the TCP peer (`request.remote_addr`), it walks the chain from right to left, skipping hops that are known proxies (private ranges where Render's load balancer lives, plus Cloudflare's published edge ranges), and returns the first address that isn't a trusted proxy. If the TCP peer itself isn't a trusted proxy (a direct connection), `X-Forwarded-For` is ignored entirely.

**Why not just "the last hop"? (deviation from Design.md §7.2, logged in Memory.md)** A public write-up of Render's network shows `X-Forwarded-For: <client>, <Cloudflare edge>` with `REMOTE_ADDR` = Render's internal proxy, which means two hops. The literal last entry would then be a Cloudflare IP shared by many real visitors, and the honeypot would auto-block it. The right-to-left walk gives exactly the §7.2 answer when there is one proxy and the correct answer when there are two, so it doesn't depend on guessing the hop count. Source: <https://rohitpaulk.com/articles/render-rails-remote-ip>.

**Verify on the real deployment (5 minutes):**
1. Set `DEBUG_IP_ENDPOINT=true` on Render and redeploy.
2. From your phone on mobile data, open `https://<backend>/api/debug/ip`. `resolved_client_ip` must equal your phone's public IP (search "what is my IP").
3. Run `curl -H "X-Forwarded-For: 1.2.3.4" https://<backend>/api/debug/ip`. `resolved_client_ip` must not be `1.2.3.4`.
4. Set `DEBUG_IP_ENDPOINT=false` again.

If Render ever adds another proxy/CDN layer, add its ranges to `TRUSTED_PROXY_CIDRS`.

**Residual risk.** An attacker whose own traffic comes from a Cloudflare IP (for example a Cloudflare Worker) could make the walk continue one hop further left. This is narrow and documented; setting `TRUST_CLOUDFLARE=false` removes it if Render stops using Cloudflare.

## 3. `site_id` trust anchor: decision record (Design.md §7.3)

**Decision:** implement **rate limiting and signed ingestion tokens**, and roll out in `soft` mode.

- `site_id` stays public (Rules.md #10). Nothing tries to hide it.
- When the page loads, `embed.js` calls `POST /api/session-token`. The server returns `HMAC-SHA256(server secret, site_id | hash(client IP) | expiry | nonce)`, valid for 2 hours.
- Every `/api/event` and `/api/honeypot` call carries the token. The server checks the signature, the site, the expiry, and that the request comes from the IP the token was issued to (IP resolved with the fixed function above, so it can't be spoofed).
- **What it buys:** a forged request now needs a token issued to the attacker's own IP, so an attacker can only ever produce data attributed to themselves and never frame another IP. Tokens expire and their issuance is rate-limited.
- **What it doesn't buy:** a determined attacker can still script "get token, send fake events" from IPs they control. Rate limiting and the ML/heuristic layers bound how much damage that does.
- **Modes** (`INGEST_TOKEN_MODE`):
  - `off` is FYP1 behaviour.
  - `soft` (default) checks tokens and records the result per session (`session_behavior.token_status`) but still accepts the request. This covers browsers holding a cached old `embed.js` during rollout.
  - `enforce` rejects unsigned events with 401. Unsigned honeypot hits are still **logged** (`outcome = rejected_token`) but never promoted to detections, so they can't auto-block anyone. The FYP1 LOGGED-vs-DETECTED separation is kept.
- **Recommendation:** switch to `enforce` about a week after deploying, once `token_status` shows almost no `invalid_missing` sessions.

Anomaly detection on the ingestion endpoints (the third §7.3 option) is covered in part by the attack-spike alerts (`backend/app/services/alerts.py`), which flag unusual bursts of honeypot detections or ML high-risk sessions per site.

## 4. Rate limiting

Flask-Limiter is keyed on the fixed client IP, so a forged header can't dodge it. A second key per `site_id` means a single site can't be flooded from many IPs either.

| Endpoint | Per IP | Per site |
|---|---|---|
| `POST /api/event` | 120/min | 3000/min |
| `POST /api/honeypot` | 10/min | 300/min |
| `POST /api/session-token` | 30/min | — |
| `POST /api/auth/login`, `/signup` | 10/min | — |

Every limit can be changed with an environment variable (`RATELIMIT_*`). Storage is `memory://`, which is correct for the single eventlet worker in the Procfile; use `redis://` if the app is ever scaled out.

Trade-off: a honeypot hit rejected with 429 isn't written to `honeypot_logs`. Flask-Limiter logs it to the server log instead. Accepting this was deliberate, because otherwise a flood would fill the database.

## 5. Dependency scan

- `pip-audit -r backend/requirements.txt` found 20 advisories, in Flask, Werkzeug, Flask-CORS, python-socketio, python-dotenv, cryptography and pytest (`evidence/pip-audit-before.txt`). All were fixed by upgrading to the versions now pinned in `requirements.txt` (`evidence/pip-audit-after.txt`: "No known vulnerabilities found").
- Flask-CORS 4 → 6 changes path matching, so `tests/test_security.py` §5 checks that the public endpoints still allow any origin and that the dashboard and integrations APIs still allow only `FRONTEND_ORIGIN`.
- `npm audit` found 9 issues (1 moderate, 8 high) in vite, ws, react-router, postcss, nanoid and playwright. `npm audit fix` resolved all of them without breaking changes: the build and lint pass.
- The full test suite passes on the upgraded versions.

## 6. Secrets handling: action needed by the team

1. **FYP1 GitHub repo:** `.env` was committed (the UTF-16 `.gitignore` was ignored by git). The committed file contains a local database password and the placeholder secrets. Rotate that database password anywhere it's reused, and make sure Render's `SECRET_KEY`/`JWT_SECRET_KEY` are long random values, not the placeholders. To remove `.env` from history, use `git rm --cached .env` and then [`git filter-repo`](https://github.com/newren/git-filter-repo) or GitHub's guide to removing sensitive data. Rewriting history is your decision, so FYP2 hasn't done it.
2. The FYP2 deliverable contains no `.env`, `venv/` or `__pycache__/`, and the backend `.gitignore` is now plain ASCII.
3. OAuth refresh/long-lived tokens for Google Ads and Meta are stored Fernet-encrypted (`AD_TOKEN_ENCRYPTION_KEY`). They are never returned by any API or written to the audit log, which redacts token-like fields.
4. The CallMeBot key for WhatsApp alerts is stored encrypted and never echoed back. The dashboard only shows a masked phone number.
5. Production refuses to start if `SECRET_KEY` or `JWT_SECRET_KEY` is a placeholder or shorter than 32 characters.

## 7. Transport security

With `APP_ENV=production`, plain-HTTP GET requests are redirected to HTTPS (based on the proxy's `X-Forwarded-Proto`) and `Strict-Transport-Security` is sent. Render and Vercel already serve HTTPS. The redirect protects anyone who types `http://` by hand.
