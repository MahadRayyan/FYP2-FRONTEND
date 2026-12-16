# AdShield alerts and weekly reports with n8n (zero cost)

These two n8n workflows add WhatsApp/Telegram attack alerts and a weekly PDF
fraud report by email. Everything used here has a free tier that costs
$0:

| Piece | What it does | Cost / licence |
|---|---|---|
| n8n Community Edition (self-hosted) | Runs the two workflows | Free, Sustainable Use Licence (fine for your own business use) |
| CallMeBot WhatsApp API | Sends the WhatsApp message | Free, but **unofficial**: a personal service, no SLA, may rate-limit |
| Telegram Bot API | Fallback channel, very reliable | Free, official |
| Gmail SMTP with an app password | Sends the weekly PDF | Free (Gmail limit ~500 mails/day) |

Without n8n at all, the backend can still alert directly
(`ALERT_TRANSPORT=direct`): it calls CallMeBot or Telegram itself. n8n is the
recommended route because you can change message wording, add channels, or
add new automations without touching the backend.

## 1. How it works

```
honeypot hit / high ML risk  ──►  backend spike detector (per store)
                                    │  threshold in a time window + cooldown
                                    ▼
                     POST {N8N_WEBHOOK_URL}  (X-AdShield-Key header, HMAC signature)
                                    ▼
             n8n "AdShield attack alerts" ──► WhatsApp (CallMeBot) or Telegram

n8n "AdShield weekly report" (every Monday 09:00)
   ──► GET /api/internal/weekly-report/recipients   (X-AdShield-Key)
   ──► GET /api/internal/weekly-report/<site_id>.pdf
   ──► Gmail SMTP: email the PDF to each store owner who turned it on
```

The store owner sets their channel (WhatsApp or Telegram), phone/chat id,
thresholds and the weekly-report toggle in the dashboard under
**Integrations → Attack alerts**. The CallMeBot key is stored encrypted.
Default rule: alert when 5 honeypot-confirmed bots **or** 20 high-ML-risk
sessions arrive within 10 minutes, then stay quiet for 30 minutes (cooldown),
so an owner is never spammed.

## 2. Run n8n for free

Pick one:

- **Your own PC/laptop** (simplest for the demo/viva):
  `cd integrations/n8n && docker compose up -d`, then open
  http://localhost:5678. To let the Render backend reach it, expose it with a
  free Cloudflare quick tunnel: `cloudflared tunnel --url http://localhost:5678`
  and set `WEBHOOK_URL` in `docker-compose.yml` to the tunnel URL.
  (Quick-tunnel URLs change on restart, which is the same limitation FYP1 hit.)
- **Oracle Cloud Always Free VM** (stays on 24/7, $0): install Docker and run
  the same compose file. Capacity can be unavailable in some regions, as
  FYP1 found.
- **Without Docker**: `npx n8n` (needs Node.js 20+).

## 3. Import the workflows

1. In n8n: **Workflows → Import from file** → `adshield-attack-alerts.json`,
   then again for `adshield-weekly-report.json`.
2. Create these credentials (n8n → Credentials → New). The names must match:

| Credential name | Type | Value |
|---|---|---|
| AdShield webhook key | Header Auth | Name `X-AdShield-Key`, Value = the backend's `N8N_WEBHOOK_SECRET` |
| AdShield Telegram bot | Telegram API | Bot token from @BotFather |
| AdShield internal API key | Header Auth | Name `X-AdShield-Key`, Value = the backend's `N8N_INTERNAL_API_KEY` |
| Gmail SMTP (app password) | SMTP | Host `smtp.gmail.com`, port 465, SSL on, user = your Gmail, password = a Gmail app password |

3. Open the weekly-report workflow, edit the **Settings (edit me)** node:
   `apiUrl` = your backend URL, `fromEmail` = the Gmail address.
4. Activate both workflows (toggle at the top right). Copy the attack-alert
   workflow's **Production URL** (it ends in `/webhook/adshield-alert`).

Generate the two shared keys once and use the same values in n8n and Render:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## 4. Backend settings (Render → Environment)

```
ALERT_TRANSPORT=n8n
N8N_WEBHOOK_URL=https://<your-n8n>/webhook/adshield-alert
N8N_WEBHOOK_SECRET=<key 1>
N8N_INTERNAL_API_KEY=<key 2>
ALERT_DASHBOARD_URL=https://<your-frontend>.vercel.app/dashboard
```

The internal weekly-report endpoints return 404 while `N8N_INTERNAL_API_KEY`
is empty, so they are switched off by default.

## 5. Each store owner's one-time setup

**WhatsApp (CallMeBot):**
1. Save the number shown on https://www.callmebot.com/blog/free-api-whatsapp-messages/
   in your phone contacts.
2. Send it the WhatsApp message `I allow callmebot to send me messages`.
3. You receive an API key. In the AdShield dashboard → Integrations →
   Attack alerts, choose WhatsApp, enter your phone with country code
   (for example +923001234567) and the key, then press **Send test alert**.

**Telegram (recommended backup):**
1. Open your AdShield bot in Telegram (the one created with @BotFather) and
   press **Start**, otherwise the bot is not allowed to message you.
2. Get your numeric chat id from @userinfobot.
3. In the dashboard choose Telegram, paste the chat id, **Send test alert**.

**Weekly report:** tick "Email me a weekly PDF report". The PDF can also be
downloaded at any time from the same card.

## 6. Payload sent to n8n

```json
{
  "event": "adshield.attack_alert",
  "kind": "honeypot_spike",
  "confidence": "honeypot_confirmed",
  "siteId": "a1b2c3d4e5f6",
  "store": "My Store",
  "windowMinutes": 10,
  "honeypotDetections": 7,
  "mlHighRiskSessions": 3,
  "topIps": [{"ip": "198.51.100.66", "hits": 5}],
  "message": "AdShield ALERT for My Store: 7 bot(s) confirmed by the honeypot trap ...",
  "sentAt": "2026-12-15T10:00:00+00:00",
  "recipient": {"channel": "whatsapp", "whatsappPhone": "+92...", "callmebotApiKey": "...", "telegramChatId": null}
}
```

`kind` is `honeypot_spike` (confirmed, IPs already blocked), `ml_high_risk_spike`
(an estimate; the message says so) or `test`.
`X-AdShield-Signature: sha256=<HMAC of the raw body with N8N_WEBHOOK_SECRET>`
is also sent, for anyone who wants to verify integrity inside n8n.

## 7. Limits to state honestly

- CallMeBot is a free personal project, not an official WhatsApp Business
  API. It can be slow or unavailable; that is why Telegram is offered too.
  The official WhatsApp Cloud API has per-conversation charges, which is why
  it was not used ($0 requirement).
- A self-hosted n8n is only as available as the machine it runs on.
- Every alert attempt (sent, failed, or suppressed by cooldown) is written to
  the `alert_events` table so delivery can be audited.
