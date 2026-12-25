"""Plan und Wirklichkeit: zu Beginn jeder Stunde wird festgehalten, was der Energiefahrplan für sie vorsieht; danach mit den
gemessenen Kilowattstunden von Autos, Warmwasser und Heizung verglichen."""
import datetime
from html import escape

import advisor
import fahrplan

GERAETE = (("auto", ("autos",)), ("ww", ("wwpower",)), ("heiz", ("wp1", "wp2")))
KEEP_H = 24 * 8
SPAET_S = 900                    # the plan counts when it was made in the first minutes of the hour
AN_KWH = 0.15                    # less is standby

VALUES = [
    ("plan_treffer_proz", "Energiefahrplan eingehalten (24 h)", "%", True),
    ("plan_ausserhalb_kwh", "Strom außerhalb des Fahrplans (24 h)", "kWh", True),
    ("plan_mehrkosten_eur", "Mehrkosten außerhalb des Fahrplans (24 h)", "€", True),
]


def remember(book, rows, plan, cfg, now):
    """-> True when this hour was added"""
    h = rows[0]
    if not 0 <= now - h["ts"] < SPAET_S or str(h["ts"]) in book:
        return False
    water = next((x[1] for x in plan.get("zeiten") or [] if x[0] == "Warmwasser heizen"), [])
    warm = plan.get("heizung") or {}
    e = {"auto": round((plan.get("auto_kw") or {}).get(h["ts"], 0.0), 2), "ct": round(advisor.real(h)["bezug"], 2)}
    if cfg.get("ww_enabled"):
        e["ww"] = float(cfg["ww_kw"]) if h["ts"] in water else 0.0
    if h["ts"] in (warm.get("h") or {}):
        e["heiz"] = warm["h"][h["ts"]]
    book[str(h["ts"])] = e
    for ts in sorted(book, key=int)[:-KEEP_H]:
        book.pop(ts)
    return True


def _spans(stamps):
    hm = lambda ts: datetime.datetime.fromtimestamp(ts).strftime("%H:%M")  # noqa: E731
    return ", ".join("%s–%s" % (hm(b[0]), hm(b[-1] + 3600)) for b in fahrplan.blocks(stamps))


def evaluate(book, days, now, names):
    """last 24 complete hours -> {"zeilen": [...], "stunden": for chart(), "werte": {...}} or None"""
    first = int(now // 3600) * 3600
    hours, rows = [ts for ts in range(first - 86400, first, 3600) if str(ts) in book], []
    if len(hours) < 3:
        return None
    lanes, hit, most, off, extra = [], 0.0, 0.0, 0.0, 0.0
    for key, sources in GERAETE:
        soll, ist, free = {}, {}, {}
        for ts in hours:
            dt = datetime.datetime.fromtimestamp(ts)
            d = days.get(dt.date().isoformat()) or {}
            # points of the day so far: earlier hours of a day the measurement began on are unknown, not zero
            end = (now - datetime.datetime(dt.year, dt.month, dt.day).timestamp()) / 3600.0
            dev = [g for k, g in (d.get("geraete") or {}).items() if k in sources and dt.hour >= min(24.0, end) - g["n"] / 12.0 - 0.5]
            if not dev or key not in book[str(ts)]:
                continue
            soll[ts], ist[ts] = book[str(ts)][key], sum(g["h"][dt.hour] for g in dev)
            free[ts] = max(0.0, (d.get("load") or [0.0] * 24)[dt.hour] - (d.get("bezug") or [0.0] * 24)[dt.hour]) if d.get("netz_n") else 0.0
        a, b = sum(soll.values()), sum(ist.values())
        if len(ist) < 3 or max(a, b) < 0.3:
            continue
        both = sum(min(soll[t], ist[t]) for t in ist)
        # grid power used outside the plan; own sunshine or the battery cost nothing extra
        out = {t: max(0.0, min(ist[t] - soll[t], ist[t] - free[t])) for t in ist} if key != "heiz" else {}
        cheap = [(soll[t], book[str(t)]["ct"]) for t in soll if soll[t] > 0.1]
        ref = sum(x * ct for x, ct in cheap) / sum(x for x, _ in cheap) if cheap else min(book[str(t)]["ct"] for t in hours)
        cost = max(0.0, sum(x * (book[str(t)]["ct"] - ref) for t, x in out.items()) / 100)
        hit, most, off, extra = hit + both, most + max(a, b), off + sum(out.values()), extra + cost
        rows.append({"name": names[key], "art": key, "soll": round(a, 1), "ist": round(b, 1), "treffer": round(100 * both / max(a, b)), "mehr": round(cost, 2),
                     "soll_zeit": _spans([t for t in soll if soll[t] > AN_KWH]) if key != "heiz" else "", "ist_zeit": _spans([t for t in ist if ist[t] > AN_KWH]) if key != "heiz" else ""})
        lanes.append((names[key], soll, ist))
    if not rows:
        return None
    return {"zeilen": rows, "stunden": lanes, "seit": len(hours),
            "werte": {"plan_treffer_proz": round(100 * hit / most), "plan_ausserhalb_kwh": round(off, 1), "plan_mehrkosten_eur": round(extra, 2)}}


def chart(lanes, now):
    """per device two rows of columns: planned (grey, up) and measured (orange, down)"""
    w, left, right, half, gap = 720, 8, 8, 24, 26
    t0 = int(now // 3600) * 3600 - 86400
    pw, height = (w - left - right) / 24.0, 18 + len(lanes) * (2 * half + gap) + 4
    o = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Plan und Wirklichkeit der letzten 24 Stunden">' % (w, height)]
    for i in range(24):
        d = datetime.datetime.fromtimestamp(t0 + i * 3600)
        if d.hour % 3 == 0:
            o.append('<path class="%s" d="M%.1f 16V%d"/><text x="%.1f" y="12" text-anchor="middle">%s</text>'
                     % ("z" if d.hour == 0 else "g", left + i * pw, height - 4, left + i * pw + (14 if i == 0 else 0), "Heute" if d.hour == 0 else "%d h" % d.hour))
    for n, (name, soll, ist) in enumerate(lanes):
        mid = 18 + n * (2 * half + gap) + gap - 4 + half
        top = max([0.5] + list(soll.values()) + list(ist.values()))
        o.append('<text class="nm" x="%d" y="%d">%s<tspan dx="8" style="fill:var(--ch-ink);font-size:12px;font-weight:400">bis %s kWh je Stunde</tspan></text>' % (left, mid - half - 6, escape(name), _de(top)))
        o.append('<rect class="tr" x="%d" y="%d" width="%d" height="%d" rx="4" style="fill-opacity:.7"/>' % (left, mid - half, w - left - right, 2 * half))
        for i in range(24):
            ts = t0 + i * 3600
            if ts not in ist:
                continue
            x = left + i * pw + 1
            a, b = soll[ts] / top * (half - 2), ist[ts] / top * (half - 2)
            if a > 0.3:
                o.append('<rect class="s3" x="%.1f" y="%.1f" width="%.1f" height="%.1f"/>' % (x, mid - a - 0.5, pw - 2, a))
            if b > 0.3:
                o.append('<rect class="s1" x="%.1f" y="%.1f" width="%.1f" height="%.1f"/>' % (x, mid + 0.5, pw - 2, b))
            o.append('<rect class="hit" x="%.1f" y="%d" width="%.1f" height="%d"><title>%s: %s\ngeplant %s kWh\ngemessen %s kWh</title></rect>'
                     % (x - 1, mid - half, pw, 2 * half, escape(name), datetime.datetime.fromtimestamp(ts).strftime("%d.%m. %H:00"), _de(soll[ts]), _de(ist[ts])))
        o.append('<path class="z" d="M%d %dH%d"/>' % (left, mid, w - right))
    return ('<div class="ch fp"><div class="chl"><span><i style="background:#808086"></i>geplant (oben)</span><span><i style="background:#eba53c"></i>gemessen (unten)</span></div>%s</svg></div>' % "".join(o))


def _de(x):
    return ("%.1f" % x).replace(".", ",")
