import { useEffect, useState } from "react";
import { Bell, FileDown, Link2, Loader2, Plug, Send, Unplug } from "lucide-react";
import {
  configurePlatform,
  connectPlatform,
  disconnectPlatform,
  downloadWeeklyReport,
  fetchAlertSettings,
  fetchExclusionAudit,
  fetchIntegrations,
  saveAlertSettings,
  sendTestAlert,
} from "../lib/api";

// FYP2 Phase 5 + alerts. Google Ads / Meta connections (OAuth per platform),
// exclusion audit log, WhatsApp/Telegram attack alerts and the weekly report.

const PLATFORM_LABEL = { google_ads: "Google Ads", meta: "Meta (Facebook / Instagram)" };
const STATUS_CLS = {
  success: "text-safe",
  mock_success: "text-signal",
  failed: "text-danger",
  skipped: "text-text-faint",
};

export default function IntegrationsPanel({ lastExclusion }) {
  const [info, setInfo] = useState(null);
  const [audit, setAudit] = useState([]);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");

  async function load() {
    try {
      const [i, a] = await Promise.all([fetchIntegrations(), fetchExclusionAudit()]);
      setInfo(i);
      setAudit(a);
    } catch (e) {
      setMsg(e.message);
    }
  }

  useEffect(() => {
    load();
    const params = new URLSearchParams(window.location.search);
    if (params.get("integration") === "connected") setMsg(`${PLATFORM_LABEL[params.get("platform")] || "Account"} connected.`);
    if (params.get("integration") === "error") setMsg("Connecting the ad account failed. Please try again.");
  }, []);

  useEffect(() => {
    if (lastExclusion) fetchExclusionAudit().then(setAudit).catch(() => {});
  }, [lastExclusion]);

  async function connect(platform) {
    setBusy(platform);
    setMsg("");
    try {
      const res = await connectPlatform(platform);
      if (res.authUrl) {
        window.location.href = res.authUrl; // Google / Meta consent screen
        return;
      }
      await load();
    } catch (e) {
      setMsg(e.message);
    } finally {
      setBusy("");
    }
  }

  async function disconnect(platform) {
    setBusy(platform);
    try {
      await disconnectPlatform(platform);
      await load();
    } catch (e) {
      setMsg(e.message);
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="space-y-4">
      {msg && <div className="rounded-xl border border-signal/30 bg-signal/10 text-sm px-3 py-2">{msg}</div>}

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        {info &&
          Object.entries(info.platforms).map(([platform, conn]) => (
            <PlatformCard
              key={platform}
              platform={platform}
              conn={conn}
              note={info.notes?.[platform]}
              mode={info.mode}
              busy={busy === platform}
              onConnect={() => connect(platform)}
              onDisconnect={() => disconnect(platform)}
              onSaved={load}
            />
          ))}
      </div>

      <div className="rounded-2xl bg-panel/90 border border-line-soft overflow-hidden instrument-panel">
        <div className="px-4 py-3 border-b border-line-soft">
          <p className="text-[10px] font-mono uppercase tracking-[0.18em] text-text-faint">Audit log</p>
          <h3 className="font-display text-sm font-semibold">Ad-platform exclusion attempts</h3>
          <p className="text-[11px] text-text-faint mt-0.5">
            Only honeypot-confirmed bots are sent. Every attempt is recorded, including failures.
          </p>
        </div>
        {audit.length === 0 ? (
          <p className="text-sm text-text-faint px-4 py-8 text-center">No exclusion attempts yet.</p>
        ) : (
          <div className="divide-y divide-line-soft max-h-[300px] overflow-y-auto">
            {audit.map((a) => (
              <div key={a.id} className="grid grid-cols-[1fr_auto] gap-2 px-4 py-2.5 text-sm">
                <span className="min-w-0">
                  <span className="font-mono text-xs">{a.ip}</span>
                  <span className="text-text-faint text-xs"> → {PLATFORM_LABEL[a.platform] || a.platform}</span>
                  <span className="block text-[11px] text-text-muted truncate">{a.detail}</span>
                </span>
                <span className="text-right">
                  <span className={`text-[11px] font-mono ${STATUS_CLS[a.status] || ""}`}>
                    {a.status === "mock_success" ? "mock ok" : a.status}
                  </span>
                  <span className="block text-[10px] text-text-faint">{new Date(a.createdAt).toLocaleString()}</span>
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      <AlertsCard />
    </div>
  );
}

function PlatformCard({ platform, conn, note, mode, busy, onConnect, onDisconnect, onSaved }) {
  const connected = conn.status === "connected";
  const cfg = conn.config || {};
  const [form, setForm] = useState({});
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    setForm(
      platform === "google_ads"
        ? {
            customerId: cfg.customerId || "",
            loginCustomerId: cfg.loginCustomerId || "",
            campaignIds: (cfg.campaignIds || []).join(", "),
          }
        : { adAccountId: cfg.adAccountId || "", pixelId: cfg.pixelId || "", adSetIds: (cfg.adSetIds || []).join(", ") }
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conn.config, platform]);

  async function save(e) {
    e.preventDefault();
    setSaving(true);
    setErr("");
    try {
      await configurePlatform(platform, form);
      await onSaved();
    } catch (ex) {
      setErr(ex.message);
    } finally {
      setSaving(false);
    }
  }

  const fields =
    platform === "google_ads"
      ? [
          ["customerId", "Customer ID (123-456-7890)"],
          ["loginCustomerId", "Manager account ID (optional)"],
          ["campaignIds", "Campaign IDs, comma-separated"],
        ]
      : [
          ["adAccountId", "Ad account ID (act_…)"],
          ["pixelId", "Pixel / dataset ID"],
          ["adSetIds", "Ad set IDs to protect, comma-separated"],
        ];

  return (
    <div className="instrument-panel rounded-2xl border border-line-soft bg-panel p-4 space-y-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="font-display text-sm font-semibold flex items-center gap-1.5">
            <Link2 size={14} className="text-signal" /> {PLATFORM_LABEL[platform]}
          </h3>
          <p className="text-[11px] text-text-faint mt-0.5">{note}</p>
        </div>
        <span
          className={`text-[10px] font-mono px-2 py-0.5 rounded-full border ${
            connected ? "text-safe border-safe/30" : "text-text-faint border-line-soft"
          }`}
        >
          {connected ? `connected · ${conn.mode}` : "not connected"}
        </span>
      </div>

      {mode === "mock" && (
        <p className="text-[11px] text-alert">
          Demo mode: no real ad account is contacted. Each exclusion is recorded exactly as it would be sent.
        </p>
      )}

      {!connected ? (
        <button type="button" onClick={onConnect} disabled={busy} className="btn-primary text-sm w-full">
          {busy ? <Loader2 size={14} className="animate-spin" /> : <Plug size={14} />} Connect {PLATFORM_LABEL[platform]}
        </button>
      ) : (
        <form onSubmit={save} className="space-y-2">
          {fields.map(([k, label]) => (
            <label key={k} className="block">
              <span className="text-[11px] text-text-faint">{label}</span>
              <input
                value={form[k] || ""}
                onChange={(e) => setForm({ ...form, [k]: e.target.value })}
                className="mt-0.5 w-full rounded-lg border border-line-soft bg-ink-soft/60 px-3 py-1.5 text-sm font-mono outline-none focus:border-signal/50"
              />
            </label>
          ))}
          {err && <p className="text-xs text-danger">{err}</p>}
          <div className="flex gap-2">
            <button type="submit" disabled={saving} className="btn-primary text-xs flex-1">
              {saving ? <Loader2 size={13} className="animate-spin" /> : null} Save
            </button>
            <button
              type="button"
              onClick={onDisconnect}
              className="inline-flex items-center gap-1 rounded-lg border border-danger/30 px-3 text-xs text-danger"
            >
              <Unplug size={13} /> Disconnect
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

function AlertsCard() {
  const [s, setS] = useState(null);
  const [transport, setTransport] = useState("");
  const [recent, setRecent] = useState([]);
  const [form, setForm] = useState({});
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    const d = await fetchAlertSettings();
    setS(d.settings);
    setTransport(d.transport);
    setRecent(d.recent);
    setForm({
      enabled: d.settings.enabled,
      channel: d.settings.channel,
      telegramChatId: d.settings.telegramChatId || "",
      whatsappPhone: "",
      callmebotApiKey: "",
      honeypotThreshold: d.settings.honeypotThreshold,
      mlHighThreshold: d.settings.mlHighThreshold,
      windowMinutes: d.settings.windowMinutes,
      cooldownMinutes: d.settings.cooldownMinutes,
      weeklyReportEnabled: d.settings.weeklyReportEnabled,
    });
  }

  useEffect(() => {
    load().catch((e) => setStatus(e.message));
  }, []);

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    setStatus("");
    try {
      await saveAlertSettings(form);
      await load();
      setStatus("Saved.");
    } catch (ex) {
      setStatus(ex.message);
    } finally {
      setBusy(false);
    }
  }

  async function test() {
    setBusy(true);
    try {
      const r = await sendTestAlert();
      setStatus(`Test alert: ${r.status} (${r.detail})`);
      await load();
    } catch (ex) {
      setStatus(ex.message);
    } finally {
      setBusy(false);
    }
  }

  async function report() {
    try {
      await downloadWeeklyReport();
    } catch (ex) {
      setStatus(ex.message);
    }
  }

  if (!s) return null;
  const num = (k) => (
    <input
      type="number"
      min={1}
      value={form[k]}
      onChange={(e) => setForm({ ...form, [k]: e.target.value })}
      className="w-20 rounded border border-line-soft bg-ink-soft/60 px-2 py-1 text-sm tabular-nums"
    />
  );

  return (
    <div className="instrument-panel rounded-2xl border border-line-soft bg-panel p-4 space-y-3">
      <h3 className="font-display text-sm font-semibold flex items-center gap-1.5">
        <Bell size={14} className="text-alert" /> Attack alerts (free)
      </h3>
      <p className="text-[11px] text-text-faint">
        Get a WhatsApp or Telegram message when an attack spike starts. Delivered through your self-hosted n8n
        (server transport: <span className="font-mono">{transport}</span>). WhatsApp uses CallMeBot, a free but
        unofficial service; Telegram is the official, free option.
      </p>
      <form onSubmit={save} className="space-y-3 text-sm">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={!!form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} />
          Send attack alerts
        </label>
        <div className="flex gap-2">
          {["telegram", "whatsapp"].map((c) => (
            <button
              key={c}
              type="button"
              onClick={() => setForm({ ...form, channel: c })}
              className={`px-3 py-1 rounded-full text-xs border ${form.channel === c ? "border-signal text-signal" : "border-line-soft"}`}
            >
              {c === "telegram" ? "Telegram" : "WhatsApp"}
            </button>
          ))}
        </div>
        {form.channel === "telegram" ? (
          <label className="block">
            <span className="text-[11px] text-text-faint">Your Telegram chat id (message @userinfobot to get it, then press Start on the AdShield bot)</span>
            <input
              value={form.telegramChatId}
              onChange={(e) => setForm({ ...form, telegramChatId: e.target.value })}
              className="mt-0.5 w-full rounded-lg border border-line-soft bg-ink-soft/60 px-3 py-1.5 font-mono"
            />
          </label>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <label className="block">
              <span className="text-[11px] text-text-faint">WhatsApp number {s.whatsappPhoneMasked && `(saved: ${s.whatsappPhoneMasked})`}</span>
              <input
                value={form.whatsappPhone}
                placeholder="+923001234567"
                onChange={(e) => setForm({ ...form, whatsappPhone: e.target.value })}
                className="mt-0.5 w-full rounded-lg border border-line-soft bg-ink-soft/60 px-3 py-1.5 font-mono"
              />
            </label>
            <label className="block">
              <span className="text-[11px] text-text-faint">CallMeBot API key {s.hasCallmebotKey && "(saved)"}</span>
              <input
                value={form.callmebotApiKey}
                onChange={(e) => setForm({ ...form, callmebotApiKey: e.target.value })}
                className="mt-0.5 w-full rounded-lg border border-line-soft bg-ink-soft/60 px-3 py-1.5 font-mono"
              />
            </label>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-text-muted">
          <span>Alert at {num("honeypotThreshold")} honeypot bots</span>
          <span>or {num("mlHighThreshold")} ML high-risk sessions</span>
          <span>within {num("windowMinutes")} min</span>
          <span>at most once per {num("cooldownMinutes")} min</span>
        </div>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={!!form.weeklyReportEnabled}
            onChange={(e) => setForm({ ...form, weeklyReportEnabled: e.target.checked })}
          />
          Email me a weekly PDF fraud report (every Monday)
        </label>
        <div className="flex flex-wrap gap-2">
          <button type="submit" disabled={busy} className="btn-primary text-xs">
            Save
          </button>
          <button type="button" onClick={test} disabled={busy} className="inline-flex items-center gap-1 rounded-lg border border-line-soft px-3 py-1.5 text-xs">
            <Send size={13} /> Send test alert
          </button>
          <button type="button" onClick={report} className="inline-flex items-center gap-1 rounded-lg border border-line-soft px-3 py-1.5 text-xs">
            <FileDown size={13} /> Download this week's PDF
          </button>
        </div>
        {status && <p className="text-xs text-text-muted">{status}</p>}
      </form>
      {recent.length > 0 && (
        <div className="text-[11px] text-text-faint space-y-0.5">
          {recent.slice(0, 4).map((r) => (
            <p key={r.id}>
              {new Date(r.createdAt).toLocaleString()} · {r.kind} · {r.channel} · {r.status}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
