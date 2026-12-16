import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Globe2 } from "lucide-react";
import { fetchGeoPoints } from "../lib/api";

// FYP2: live attack map. Free stack: Leaflet (BSD-2) + OpenStreetMap tiles
// + MaxMind GeoLite2 on the server. Red = honeypot-confirmed bot,
// amber = suspicious, green = legit. Locations are city-level estimates.
const COLORS = { bot: "#ff6b7a", suspicious: "#f0b429", legit: "#4ade80" };

function dominant(p) {
  if (p.bot) return "bot";
  if (p.suspicious) return "suspicious";
  return "legit";
}

export default function AttackMap({ pings = [] }) {
  const el = useRef(null);
  const map = useRef(null);
  const layer = useRef(null);
  const [data, setData] = useState({ points: [], geoAvailable: true });
  const [hours, setHours] = useState(24);

  useEffect(() => {
    if (!el.current || map.current) return;
    map.current = L.map(el.current, { worldCopyJump: true, zoomControl: true, attributionControl: true }).setView(
      [25, 40],
      2
    );
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 10,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · GeoLite2 by MaxMind',
    }).addTo(map.current);
    layer.current = L.layerGroup().addTo(map.current);
    return () => {
      map.current?.remove();
      map.current = null;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetchGeoPoints(hours)
      .then((d) => !cancelled && setData(d))
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [hours]);

  useEffect(() => {
    if (!layer.current) return;
    layer.current.clearLayers();
    for (const p of data.points || []) {
      const kind = dominant(p);
      const total = (p.bot || 0) + (p.suspicious || 0) + (p.legit || 0);
      L.circleMarker([p.lat, p.lon], {
        radius: Math.min(4 + Math.sqrt(total) * 2, 22),
        color: COLORS[kind],
        fillColor: COLORS[kind],
        fillOpacity: 0.45,
        weight: 1.5,
      })
        .bindTooltip(
          `${p.city || "?"}, ${p.country || "?"}<br/>bots ${p.bot || 0} · suspicious ${p.suspicious || 0} · legit ${p.legit || 0}`
        )
        .addTo(layer.current);
    }
    // live pings from the socket: a short pulse at the new location
    for (const g of pings.slice(0, 20)) {
      if (Date.now() - g.at > 60000) continue;
      L.circleMarker([g.lat, g.lon], {
        radius: 9,
        color: COLORS[g.label] || COLORS.legit,
        fillOpacity: 0.9,
        weight: 2,
        className: "map-ping",
      }).addTo(layer.current);
    }
  }, [data, pings]);

  return (
    <div className="rounded-2xl bg-panel/90 border border-line-soft overflow-hidden instrument-panel">
      <div className="flex items-center justify-between px-4 py-3 border-b border-line-soft">
        <h3 className="font-display text-sm font-semibold flex items-center gap-1.5">
          <Globe2 size={15} className="text-signal" /> Attack map
        </h3>
        <div className="flex items-center gap-3 text-[11px]">
          <Legend color={COLORS.bot} text="bot" />
          <Legend color={COLORS.suspicious} text="suspicious" />
          <Legend color={COLORS.legit} text="legit" />
          <select
            value={hours}
            onChange={(e) => setHours(Number(e.target.value))}
            className="rounded border border-line-soft bg-ink-soft px-1.5 py-0.5"
          >
            <option value={1}>1 h</option>
            <option value={24}>24 h</option>
            <option value={168}>7 days</option>
          </select>
        </div>
      </div>
      {!data.geoAvailable && (
        <p className="text-xs text-alert px-4 py-2 border-b border-line-soft">
          Location lookup is off on the server (GeoLite2 database not installed). See the deployment guide.
        </p>
      )}
      <div ref={el} className="h-[420px] w-full z-0" />
    </div>
  );
}

function Legend({ color, text }) {
  return (
    <span className="inline-flex items-center gap-1 text-text-muted">
      <span className="h-2 w-2 rounded-full" style={{ background: color }} />
      {text}
    </span>
  );
}
