"""
Weekly fraud report (PDF) for one store owner — FYP2 addition.

Built with ReportLab (free, BSD). Downloadable from the dashboard and
fetched by the self-hosted n8n workflow
(integrations/n8n/adshield-weekly-report.json), which emails it through a
free Gmail account (SMTP + app password). Numbers are exactly what the
dashboard shows; estimates are labelled as estimates (Rules.md #4).
"""
import io
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from flask import current_app
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import (AdExclusionAttempt, BlockedIP, HoneypotDetection, MlScore, SessionBehavior,
                        TrafficEvent)
from app.services import geo
from app.services.scoring import estimate_budget_saved


def _aware(dt):
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def collect(user, end=None, days=7):
    end = end or datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    events = TrafficEvent.query.filter(TrafficEvent.user_id == user.id, TrafficEvent.created_at >= start,
                                       TrafficEvent.created_at < end).all()
    per_day = defaultdict(lambda: {"legit": 0, "suspicious": 0, "bot": 0})
    for e in events:
        per_day[_aware(e.created_at).date().isoformat()][e.label] += 1
    detections = HoneypotDetection.query.filter(HoneypotDetection.user_id == user.id,
                                                HoneypotDetection.created_at >= start,
                                                HoneypotDetection.created_at < end).all()
    ip_counts = Counter(d.ip for d in detections)
    countries = Counter()
    for ip, n in ip_counts.items():
        g = geo.lookup(ip)
        countries[(g or {}).get("country") or "unknown"] += n
    ml = MlScore.query.filter(MlScore.user_id == user.id, MlScore.scored_at >= start, MlScore.scored_at < end).all()
    exclusions = AdExclusionAttempt.query.filter(AdExclusionAttempt.user_id == user.id,
                                                 AdExclusionAttempt.created_at >= start,
                                                 AdExclusionAttempt.created_at < end).all()
    devices = {b.fp_hash for b in SessionBehavior.query.filter(
        SessionBehavior.user_id == user.id, SessionBehavior.updated_at >= start,
        SessionBehavior.updated_at < end).all() if b.fp_hash}
    bots = sum(1 for e in events if e.label == "bot")
    return {
        "store": user.store_name, "start": start, "end": end,
        "visitors": len({e.ip for e in events}),
        "devices": len(devices),
        "events": len(events),
        "bots": bots,
        "suspicious": sum(1 for e in events if e.label == "suspicious"),
        "legit": sum(1 for e in events if e.label == "legit"),
        "ml_high": sum(1 for m in ml if m.tier == "high"),
        "ml_medium": sum(1 for m in ml if m.tier == "medium"),
        "blocked_total": BlockedIP.query.filter_by(user_id=user.id).count(),
        "exclusions_ok": sum(1 for a in exclusions if a.status in ("success", "mock_success")),
        "exclusions_failed": sum(1 for a in exclusions if a.status == "failed"),
        "budget_saved": estimate_budget_saved(bots, current_app.config["ASSUMED_CPC_USD"]),
        "per_day": dict(sorted(per_day.items())),
        "top_ips": ip_counts.most_common(5),
        "top_countries": countries.most_common(5),
    }


def render_pdf(stats):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"AdShield weekly report - {stats['store']}")
    st = getSampleStyleSheet()
    story = [
        Paragraph("AdShield AI — weekly fraud report", st["Title"]),
        Paragraph(f"<b>{stats['store']}</b> &nbsp;·&nbsp; {stats['start']:%d %b %Y} to {stats['end']:%d %b %Y} (UTC)",
                  st["Normal"]),
        Spacer(1, 6 * mm),
    ]

    def table(rows, widths, header=True):
        t = Table(rows, colWidths=widths)
        style = [("FONT", (0, 0), (-1, -1), "Helvetica", 9),
                 ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#C8CDD3")),
                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                 ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F7F9")])]
        if header:
            style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F2A37")),
                      ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                      ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9)]
        t.setStyle(TableStyle(style))
        return t

    summary = [
        ["Measure", "This week", "How it is measured"],
        ["Unique visitor IPs", stats["visitors"], "distinct IPs in tracked events"],
        ["Unique devices", stats["devices"], "distinct device fingerprints (FingerprintJS)"],
        ["Bots caught by honeypot", stats["bots"], "confirmed — no human can trigger the trap"],
        ["Suspicious events", stats["suspicious"], "FYP1 rule-based heuristic (estimate)"],
        ["High-risk sessions (ML)", stats["ml_high"], "XGBoost model score (estimate, not a confirmation)"],
        ["Ad-platform exclusions sent", stats["exclusions_ok"], f"{stats['exclusions_failed']} failed (see dashboard audit log)"],
        ["IPs on your blocklist", stats["blocked_total"], "all time"],
        ["Ad spend protected", f"${stats['budget_saved']:.2f}", "rough estimate: bots x assumed CPC"],
    ]
    story += [table(summary, [55 * mm, 28 * mm, 90 * mm]), Spacer(1, 6 * mm)]

    story.append(Paragraph("Traffic per day", st["Heading3"]))
    rows = [["Day", "Legit", "Suspicious", "Bot (honeypot)"]]
    rows += [[d, v["legit"], v["suspicious"], v["bot"]] for d, v in stats["per_day"].items()] or [["no traffic", "", "", ""]]
    story += [table(rows, [45 * mm, 35 * mm, 35 * mm, 40 * mm]), Spacer(1, 6 * mm)]

    story.append(Paragraph("Top attacking IPs and countries (honeypot-confirmed)", st["Heading3"]))
    ip_rows = [["IP", "Hits"]] + ([[ip, n] for ip, n in stats["top_ips"]] or [["none", ""]])
    c_rows = [["Country", "Hits"]] + ([[c, n] for c, n in stats["top_countries"]] or [["none", ""]])
    side = Table([[table(ip_rows, [45 * mm, 20 * mm]), table(c_rows, [35 * mm, 20 * mm])]])
    story += [side, Spacer(1, 8 * mm)]

    story.append(Paragraph(
        "<font size=8 color='#555555'>Bots caught by the honeypot are confirmed; ML and heuristic figures are "
        "estimates and can be wrong in both directions. Excluding an IP stops future ads being shown to it; it "
        "does not refund clicks already charged. Location data: GeoLite2 by MaxMind (approximate).</font>",
        st["Normal"]))
    doc.build(story)
    return buf.getvalue()


def weekly_pdf(user, end=None):
    return render_pdf(collect(user, end=end))
