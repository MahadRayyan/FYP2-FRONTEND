import { useEffect, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Ban, Loader2, ShieldOff, Trash2 } from "lucide-react";
import { fetchBlockedIps, blockIp, unblockIp } from "../lib/api";

const REASON_LABEL = {
  auto_honeypot: { text: "Auto · honeypot", cls: "text-danger bg-danger/10 border-danger/30" },
  manual: { text: "Manual", cls: "text-signal bg-signal/10 border-signal/30" },
};

export default function BlockedIpsPanel() {
  const [ips, setIps] = useState([]);
  const [loading, setLoading] = useState(true);
  const [input, setInput] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function load() {
    try {
      const data = await fetchBlockedIps();
      setIps(data);
    } catch {
      // panel just stays empty; dashboard already shows a global offline banner
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function handleBlock(e) {
    e.preventDefault();
    if (!input.trim()) return;
    setSubmitting(true);
    setError("");
    try {
      await blockIp(input.trim());
      setInput("");
      await load();
    } catch (err) {
      setError(err.message || "Could not block that IP.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleUnblock(id) {
    setIps((prev) => prev.filter((row) => row.id !== id)); // optimistic
    try {
      await unblockIp(id);
    } catch {
      load(); // revert on failure
    }
  }

  return (
    <div className="rounded-2xl bg-panel/90 border border-line-soft overflow-hidden instrument-panel">
      <div className="flex items-center justify-between px-4 py-3 border-b border-line-soft">
        <div>
          <p className="text-[10px] font-mono uppercase tracking-[0.18em] text-text-faint mb-0.5">Access control</p>
          <h3 className="font-display text-sm font-semibold tracking-tight flex items-center gap-1.5">
            <ShieldOff size={14} className="text-danger" /> Blocked IPs
          </h3>
        </div>
      </div>

      <form onSubmit={handleBlock} className="flex items-center gap-2 px-4 py-3 border-b border-line-soft">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Block an IP manually — e.g. 203.0.113.5"
          className="flex-1 min-w-0 rounded-lg border border-line-soft bg-ink-soft/60 px-3 py-2 text-sm font-mono outline-none focus:border-signal/50"
        />
        <button
          type="submit"
          disabled={submitting || !input.trim()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-danger/30 bg-danger/10 px-3 py-2 text-xs font-semibold text-danger disabled:opacity-40 shrink-0"
        >
          {submitting ? <Loader2 size={13} className="animate-spin" /> : <Ban size={13} />}
          Block
        </button>
      </form>
      {error && <p className="text-xs text-danger px-4 pt-2">{error}</p>}

      {loading ? (
        <p className="text-sm text-text-faint px-4 py-10 text-center">Loading…</p>
      ) : ips.length === 0 ? (
        <p className="text-sm text-text-faint px-4 py-10 text-center">
          No IPs blocked yet. Confirmed bot hits are blocked here automatically.
        </p>
      ) : (
        <div className="divide-y divide-line-soft max-h-[320px] overflow-y-auto">
          <AnimatePresence initial={false}>
            {ips.map((row) => {
              const label = REASON_LABEL[row.reason] || REASON_LABEL.manual;
              return (
                <motion.div
                  key={row.id}
                  layout
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0, x: -12 }}
                  className="flex items-center justify-between gap-3 px-4 py-3 text-sm"
                >
                  <span className="min-w-0">
                    <span className="block font-mono truncate">{row.ip}</span>
                    <span className={`inline-block mt-1 text-[10px] px-2 py-0.5 rounded-full border ${label.cls}`}>
                      {label.text}
                    </span>
                  </span>
                  <button
                    type="button"
                    onClick={() => handleUnblock(row.id)}
                    className="shrink-0 inline-flex items-center gap-1 text-xs text-text-faint hover:text-danger transition-colors"
                  >
                    <Trash2 size={13} /> Unblock
                  </button>
                </motion.div>
              );
            })}
          </AnimatePresence>
        </div>
      )}
    </div>
  );
}
