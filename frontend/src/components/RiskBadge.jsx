// FYP2: compact ML risk indicator. Deliberately styled differently from the
// FYP1 legit/suspicious/bot pill, so the two signals are never confused:
// the FYP1 label stays the primary verdict, the ML score is an extra estimate.
const TIER = {
  high: { text: "ML high", cls: "text-danger border-danger/40" },
  medium: { text: "ML med", cls: "text-alert border-alert/40" },
  low: { text: "ML low", cls: "text-text-faint border-line-soft" },
};

export default function RiskBadge({ ml, showScore = true }) {
  if (!ml) return null;
  const t = TIER[ml.tier] || TIER.low;
  return (
    <span
      title={`ML risk score ${ml.riskScore}/100 (estimate, model ${ml.modelVersion})`}
      className={`inline-flex items-center gap-1 text-[10px] font-mono px-1.5 py-0.5 rounded border border-dashed ${t.cls}`}
    >
      {t.text}
      {showScore && <span className="tabular-nums">{ml.riskScore}</span>}
    </span>
  );
}
