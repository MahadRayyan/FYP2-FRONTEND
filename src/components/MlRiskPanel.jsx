import { useEffect, useState } from "react";
import { BrainCircuit, Info, Loader2 } from "lucide-react";
import { fetchMlModel, fetchRiskySessions } from "../lib/api";
import RiskBadge from "./RiskBadge";

function pct(v) {
  return v == null ? "—" : `${(v * 100).toFixed(1)}%`;
}

export default function MlRiskPanel({ summary, refreshKey }) {
  const [model, setModel] = useState(null);
  const [tier, setTier] = useState("high");
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchMlModel().then(setModel).catch(() => setModel({ available: false }));
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    fetchRiskySessions(tier)
      .then((r) => !cancelled && setRows(r))
      .catch(() => !cancelled && setRows([]))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [tier, refreshKey]);

  const synthetic = (model?.data_origin || []).includes("synthetic");

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <div className="instrument-panel rounded-2xl border border-line-soft bg-panel p-4 space-y-3 xl:col-span-1">
          <p className="text-[10px] font-mono uppercase tracking-[0.18em] text-text-faint">Model card</p>
          <h3 className="font-display text-sm font-semibold flex items-center gap-1.5">
            <BrainCircuit size={15} className="text-signal" /> ML risk score
          </h3>
          {model?.available ? (
            <dl className="text-xs space-y-1.5">
              <Row k="Model" v={model.model_version} mono />
              <Row k="Trained" v={model.trained_at ? new Date(model.trained_at).toLocaleDateString() : "—"} />
              <Row k="Data" v={synthetic ? "synthetic (prototype)" : (model.data_origin || []).join(", ")} />
              <Row k="Honeypot bots flagged" v={pct(model.test_summary?.honeypot_detection_rate_any_flag)} />
              <Row k="Fraud vs genuine acc." v={pct(model.test_summary?.accuracy_fraud_vs_genuine)} />
            </dl>
          ) : (
            <p className="text-xs text-text-faint">No model loaded on the server.</p>
          )}
          <p className="text-[11px] text-text-muted leading-relaxed flex gap-1.5">
            <Info size={13} className="shrink-0 mt-0.5 text-copper" />
            The ML score is an extra estimate next to your existing labels. Only honeypot-confirmed bots are
            blocked or sent to ad platforms automatically.
            {synthetic && " This model was trained on synthetic data and will be retrained on real store traffic."}
          </p>
        </div>

        <div className="xl:col-span-2 grid grid-cols-3 gap-3">
          <Tile label="High risk (24h)" value={summary.mlHighRisk} cls="text-danger" />
          <Tile label="Medium risk (24h)" value={summary.mlMediumRisk} cls="text-alert" />
          <Tile label="Sessions scored" value={summary.mlScoredSessions} cls="text-signal" />
          <Tile label="Unique devices" value={summary.uniqueDevicesToday} cls="text-copper" />
          <Tile label="Unique IPs" value={summary.visitorsToday} cls="text-text" />
          <Tile label="Honeypot bots" value={summary.botsCaught} cls="text-danger" />
        </div>
      </div>

      <div className="rounded-2xl bg-panel/90 border border-line-soft overflow-hidden instrument-panel">
        <div className="flex items-center justify-between px-4 py-3 border-b border-line-soft">
          <h3 className="font-display text-sm font-semibold">Riskiest sessions · last 24 h</h3>
          <div className="flex gap-1">
            {["high", "medium", "low"].map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTier(t)}
                className={`px-2.5 py-1 rounded-full text-[11px] border ${
                  tier === t ? "border-signal text-signal" : "border-line-soft text-text-muted"
                }`}
              >
                {t}
              </button>
            ))}
          </div>
        </div>
        {loading ? (
          <p className="text-sm text-text-faint px-4 py-10 text-center">
            <Loader2 size={14} className="inline animate-spin" /> Loading…
          </p>
        ) : rows.length === 0 ? (
          <p className="text-sm text-text-faint px-4 py-10 text-center">No {tier}-risk sessions in the last 24 h.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-[10px] font-mono uppercase tracking-wider text-text-faint">
                <tr className="border-b border-line-soft">
                  <th className="text-left px-4 py-2">IP</th>
                  <th className="text-left px-2 py-2">Device</th>
                  <th className="text-right px-2 py-2">Pages</th>
                  <th className="text-right px-2 py-2">Clicks</th>
                  <th className="text-left px-2 py-2">Risk</th>
                  <th className="text-left px-4 py-2">Why</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-soft">
                {rows.map((r) => (
                  <tr key={r.sessionId}>
                    <td className="px-4 py-2 font-mono text-xs">{r.ip}</td>
                    <td className="px-2 py-2 text-xs text-text-muted">
                      {r.browser || "—"} · {r.os || "—"}
                    </td>
                    <td className="px-2 py-2 text-right tabular-nums">{r.pages}</td>
                    <td className="px-2 py-2 text-right tabular-nums">{r.clicks}</td>
                    <td className="px-2 py-2">
                      <RiskBadge ml={r} />
                    </td>
                    <td className="px-4 py-2 text-xs text-text-muted">{(r.topSignals || []).join(" · ") || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

function Row({ k, v, mono }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-text-faint">{k}</dt>
      <dd className={`text-right break-all ${mono ? "font-mono text-[11px]" : ""}`}>{v}</dd>
    </div>
  );
}

function Tile({ label, value, cls }) {
  return (
    <div className="rounded-2xl border border-line-soft bg-panel p-3">
      <p className={`font-mono text-2xl tabular-nums font-semibold ${cls}`}>{(value || 0).toLocaleString()}</p>
      <p className="text-[10px] font-mono uppercase tracking-wider text-text-faint mt-0.5">{label}</p>
    </div>
  );
}
