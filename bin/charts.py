"""Diagramme als SVG (ohne Skript): Energiefluss, Preise und Strombilanz je Stunde. Farben kommen als CSS-Variablen von der Seite."""
import datetime
import math
from html import escape

import quellen

W, H, L, R, T, B = 720, 240, 40, 12, 12, 28
CSS = (".ch{overflow-x:auto}.ch svg{display:block;width:100%;min-width:600px;height:auto;stroke:none;font:11px system-ui,sans-serif}.ch text{fill:var(--ch-ink);stroke:none}"
       ".ch .g{stroke:var(--ch-grid);stroke-width:1;fill:none}.ch .z{stroke:var(--ch-ink);stroke-width:1;fill:none}.ch .l{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:butt}"
       ".ch .f{fill:var(--ch-a);fill-opacity:.18;stroke:none}.ch .a{stroke:var(--ch-a)}.ch .b{stroke:var(--ch-b)}.ch .c{stroke:#9887ef}.ch .now{stroke:var(--ch-ink);stroke-width:1;stroke-dasharray:3 3}.ch .hit{fill:transparent;stroke:none}"
       ".ch .hit:hover{fill:var(--ch-ink);fill-opacity:.12}.chl{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:13px;margin:0 0 6px;position:sticky;left:0;max-width:100%}.ch .ax{paint-order:stroke;stroke:#1c1c1e;stroke-width:5px;stroke-linejoin:round;pointer-events:none}"
       ".ch .ba{fill:var(--ch-a);stroke:none}.ch .bb{fill:var(--ch-b);stroke:none}.ch .est{fill-opacity:.45}"
       ".chl i{display:inline-block;width:16px;height:3px;border-radius:2px;vertical-align:middle;margin-right:6px}")


FLOW_CSS = (".fl{display:block;width:100%;max-width:680px;margin:0 auto;height:auto;font-family:system-ui,'Segoe UI',Roboto,sans-serif;fill:none;stroke-linecap:round;stroke-linejoin:round}"
            ".fl .c,.fl .w{stroke:#808086;stroke-width:3}.fl .c{fill:var(--flow-bg,#1c1c1e)}.fl .cons{stroke:#eba53c}.fl .prod{stroke:#5fc043}.fl .hub{fill:#8a8a90;stroke:none}"
            ".fl .i{stroke:#fff;stroke-width:1.6}.fl .i.idle{stroke:#a5a5aa}.fl .v{fill:#fff;stroke:none;font-size:22px;font-weight:600}.fl .n{fill:#a5a5aa;stroke:none;font-size:17px}"
            "@media(max-width:560px){.fl .v{font-size:28px}.fl .n{font-size:22px;transform:translateY(5px)}}")
ICONS = {
    "netz": "M12 2v20M6 7h12M4 12h16M8 22l4-15 4 15", "pv": "M5 5h14l2 11H3zM12 5v11M4 10.5h16M12 16v4M8 20h8", "akku": "M3 8h15v9H3zM18 11h3v3h-3M7 10.5v4M10.5 10.5v4",
    "auto": "M4 17v-5l2-5h12l2 5v5zM4 12h16M7 17v2M17 17v2M7 14.5h1M16 14.5h1", "ww": "M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11z",
    "wp": "M7 4c-3 4 3 5 0 9-1.5 2.5-1 4 0 7M12 4c-3 4 3 5 0 9-1.5 2.5-1 4 0 7M17 4c-3 4 3 5 0 9-1.5 2.5-1 4 0 7", "haus": "M4 11l8-7 8 7M6 9.5V20h12V9.5",
}


def flow_chart(v, cfg):
    """Energy flow in the style of the Loxone app: orange = consumption and grid import, green = production and feed-in, grey = nothing"""
    g = v.get
    if g("netz_w") is None and g("pv_w") is None and g("verbrauch_w") is None:
        return ""
    nodes, rest, n = [], g("verbrauch_w"), quellen.namen(cfg)

    def node(icon, name, kw, kind):
        nodes.append((icon, name if len(name) <= 16 else name[:15] + "…", abs(kw), kind if abs(kw) >= 0.02 else "idle"))
    if g("netz_w") is not None:
        node("netz", "Einspeisung" if g("netz_w") < 0 else "Netz", g("netz_w") / 1000.0, "prod" if g("netz_w") < 0 else "cons")
    if g("pv_w") is not None:
        node("pv", "PV", max(0, g("pv_w")) / 1000.0, "prod")
    if g("batterie_soc") is not None or g("batterie_w") is not None:
        kw = (g("batterie_w") or 0) / 1000.0
        node("akku", n["speicher_name"][:11] + ("" if g("batterie_soc") is None else " %d %%" % round(g("batterie_soc"))), kw, "cons" if kw > 0 else "prod")
    for icon, key, name in (("auto", "autos_kw", "Autos"), ("ww", "ww_leistung_kw", "Warmwasser"), ("wp", "wp1_kw", n["wp1_name"]), ("wp", "wp2_kw", n["wp2_name"])):
        if g(key) is not None:
            node(icon, name, g(key), "cons")
            rest = None if rest is None else rest - g(key) * 1000
    if rest is not None:
        node("haus", "Haus" if rest == g("verbrauch_w") else "übriges Haus", max(0, rest) / 1000.0, "cons")
    w, h, r, rx, ry = 700, 430, 36, 165, 128
    cx, cy = w / 2.0, h / 2.0
    lines, dots = [], []
    for i, (icon, name, kw, kind) in enumerate(nodes):
        a = -math.pi / 2 + 2 * math.pi * i / len(nodes)
        dx, dy = math.cos(a), math.sin(a)
        x, y = cx + rx * dx, cy + ry * dy
        lines.append('<path class="w %s" d="M%.0f %.0fL%.0f %.0f"/>' % (kind, cx, cy, x, y))
        if abs(dy) < 0.8 and abs(dx) > 0.3:
            tx, ty, anchor = x + (r + 12 if dx > 0 else -r - 12), y - 2, "start" if dx > 0 else "end"
        else:
            tx, ty, anchor = x, y - r - 30 if dy < 0 else y + r + 24, "middle"
        dots.append('<circle class="c %s" cx="%.0f" cy="%.0f" r="%d"/><path class="i %s" transform="translate(%.1f %.1f) scale(1.6)" d="%s"/>' % (kind, x, y, r, kind, x - 19.2, y - 19.2, ICONS[icon])
                    + '<text class="v" x="%.0f" y="%.0f" text-anchor="%s">%s kW</text><text class="n" x="%.0f" y="%.0f" text-anchor="%s">%s</text>' % (tx, ty, anchor, _de(kw, 1 if kw >= 10 else 2), tx, ty + 21, anchor, escape(name)))
    label = "Energiefluss: " + ", ".join("%s %s kW" % (n, _de(kw, 2)) for _, n, kw, _ in nodes)
    return '<svg class="fl" viewBox="0 0 %d %d" role="img" aria-label="%s">%s<circle class="hub" cx="%.0f" cy="%.0f" r="9"/>%s</svg>' % (w, h, escape(label), "".join(lines), cx, cy, "".join(dots))


def _step(lo, hi):
    for s in (0.5, 1, 2, 5, 10, 20, 50, 100):
        if (hi - lo) / s <= 5:
            return s
    return 200


def _de(x, d=1):
    return ("%.*f" % (d, x)).replace(".", ",").replace("-", "−")


def chart(title, hours, name_a, name_b, unit, now, daily=False):
    """hours = [(ts, a or None, b or None)], one entry per hour (or day), gapless"""
    vals = [x for _, a, b in hours for x in (a, b) if x is not None]
    if len(hours) < 2 or not vals:
        return ""
    lo, hi = min(0.0, min(vals)), max(0.5, max(vals))
    s = _step(lo, hi)
    lo, hi = s * (lo // s), s * -(-hi // s)
    n, t0 = len(hours), hours[0][0]
    pw = (W - L - R) / n

    def x(i):
        return L + i * pw

    def y(v):
        return T + (hi - v) / (hi - lo) * (H - T - B)
    o = ['<svg viewBox="0 0 %d %d" role="img" aria-label="%s">' % (W, H, title)]
    k = lo
    while k <= hi + 1e-9:
        o.append('<path class="%s" d="M%d %.1fH%d"/><text x="%d" y="%.1f" text-anchor="end">%s</text>'
                 % ("z" if abs(k) < 1e-9 else "g", L, y(k), W - R, L - 6, y(k) + 4, _de(k, 1 if s < 1 else 0)))
        k += s
    for i, (ts, _, _) in enumerate(hours):
        d = datetime.datetime.fromtimestamp(ts)
        if daily:
            if i % 5 == 0:
                o.append('<text x="%.1f" y="%d" text-anchor="%s">%s</text>' % (x(i), H - 8, "middle" if i else "start", d.strftime("%d.%m.")))
        elif d.hour % 6 == 0:
            lab = d.strftime("%d.%m.") if d.hour == 0 else "%d h" % d.hour
            o.append('<text x="%.1f" y="%d" text-anchor="%s">%s</text>' % (x(i), H - 8, "middle" if i else "start", lab))
    for cls, col in (("a", 1), ("b", 2)):
        d, pen = [], False
        for i, h in enumerate(hours):
            if h[col] is None:
                pen = False
                continue
            d.append("%s%.1f %.1fH%.1f" % ("L" if pen else "M", x(i), y(h[col]), x(i + 1)))
            pen = True
        if cls == "a" and d and all(h[col] is not None for h in hours[:len(d)]):      # area under the first line: tells the two apart without colour
            o.append('<path class="f" d="%sV%.1fH%.1fZ"/>' % ("".join(d), y(0), x(0)))
        o.append('<path class="l %s" d="%s"/>' % (cls, "".join(d)))
    if not daily and t0 <= now < t0 + n * 3600:
        nx = x((now - t0) / 3600.0)
        o.append('<path class="now" d="M%.1f %dV%d"/>' % (nx, T, H - B))
    for i, (ts, a, b) in enumerate(hours):
        tip = datetime.datetime.fromtimestamp(ts).strftime("%d.%m. Tagesmittel" if daily else "%d.%m. %H:00")
        for nm, val in ((name_a, a), (name_b, b)):
            if val is not None:
                tip += "\n%s: %s %s" % (nm, _de(val), unit)
        o.append('<rect class="hit" x="%.1f" y="%d" width="%.2f" height="%d"><title>%s</title></rect>' % (x(i), T, pw, H - T - B, tip))
    legend = ('<div class="chl"><span><i style="background:var(--ch-a)"></i>%s</span><span><i style="background:var(--ch-b)"></i>%s</span><span>%s</span></div>'
              % (name_a, name_b, unit))
    return '<div class="ch">%s%s</svg></div>' % (legend, "".join(o))


def price_chart(series, total, now):
    return chart("Strompreis je Stunde", [(r["ts"], r["bezug"], r["lieferung"]) for r in series],
                 "Bezug gesamt" if total else "Bezug (Energie)", "Lieferung", "ct/kWh", now)


def price_days_chart(series, total, now):
    """daily means of the last weeks (complete days only)"""
    days = {}
    for r in series:
        days.setdefault(datetime.date.fromtimestamp(r["ts"]), []).append(r)
    rows = [(rs[0]["ts"], sum(r["bezug"] for r in rs) / len(rs), sum(r["lieferung"] for r in rs) / len(rs)) for _, rs in sorted(days.items()) if len(rs) >= 23]
    return chart("Strompreis, Tagesmittel", rows, "Bezug gesamt" if total else "Bezug (Energie)", "Lieferung", "ct/kWh", now, True)


def house_chart(line, start):
    """temperature of the house without heating, below it the outside temperature; both °C but too far apart for one scale"""
    inside, outside = line["innen"], line["aussen"]
    n = len(inside) - 1
    x = lambda i: L + i / float(n) * (W - L - R)  # noqa: E731
    o = []

    def panel(values, y0, y1, cls, extra=()):
        lo, hi = min(list(values) + list(extra)), max(list(values) + list(extra))
        s = next((q for q in (0.5, 1, 2, 5, 10) if (hi - lo) / q <= 4), 20)
        lo, hi = s * math.floor(lo / s), s * math.ceil(hi / s)
        hi = hi if hi > lo else lo + s
        y = lambda v: y0 + (hi - v) / float(hi - lo) * (y1 - y0)  # noqa: E731
        for i in range(int(round((hi - lo) / s)) + 1):
            v = lo + i * s
            o.append('<path class="g" d="M%d %.1fH%d"/><text x="%d" y="%.1f" text-anchor="end">%s</text>' % (L, y(v), W - R, L - 6, y(v) + 4, _de(v, 1 if s < 1 else 0)))
        o.append('<path class="l %s" d="M%s"/>' % (cls, "L".join("%.1f %.1f" % (x(i), y(v)) for i, v in enumerate(values))))
        return y
    y = panel(inside, 14, 128, "a", (line["min"],))
    o.append('<path class="now" d="M%d %.1fH%d"/>' % (L, y(line["min"]), W - R))
    panel(outside + outside[-1:], 158, 232, "c")
    for i in range(n + 1):
        t = datetime.datetime.fromtimestamp(start + i * 3600)
        if t.hour % 6 == 0:
            o.append('<text x="%.1f" y="252" text-anchor="middle">%s</text>' % (min(max(x(i), L + 14), W - R - 14), t.strftime("%H:00") if t.hour else ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")[t.weekday()]))
        if i < n:
            o.append('<rect class="hit" x="%.1f" y="10" width="%.1f" height="226"><title>%s: Haus %s °C, außen %s °C</title></rect>' % (x(i), x(1) - x(0), t.strftime("%d.%m. %H:00"), _de(inside[i], 1), _de(outside[i], 1)))
    return ('<div class="ch"><div class="chl"><span><i style="background:var(--ch-a)"></i>Haus ohne Heizung</span><span><i style="background:#9887ef"></i>außen</span><span>gestrichelt: mindestens %s °C</span></div>'
            '<svg viewBox="0 0 %d 258" role="img" aria-label="Temperatur im Haus ohne Heizung und Außentemperatur">%s</svg></div>' % (_de(line["min"], 1), W, "".join(o)))


def energy_chart(start, pv, load, now):
    pv, load = pv or [None] * 48, load or [None] * 48
    n = 48 if any(x is not None for x in pv[24:] + load[24:]) else 24
    return chart("PV und Verbrauch je Stunde", [(start + i * 3600, pv[i], load[i]) for i in range(n)], "PV-Prognose", "Verbrauch", "kWh", now)


def bill_chart(rows, month=""):
    """bill and feed-in revenue per month; pale = estimated"""
    if len(rows) < 2:
        return ""
    lo, hi = min([0.0] + [r["erloes"] for r in rows]), max([1.0] + [x for r in rows for x in (r["summe"], r["erloes"])])
    s = next((x for x in (5, 10, 20, 50, 100, 200, 500, 1000) if (hi - lo) / x <= 5), 2000)
    lo, hi = s * (lo // s), s * -(-hi // s)
    pw = (W - L - R) / float(len(rows))

    def y(v):
        return T + (hi - v) / (hi - lo) * (H - T - B)
    o, k = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Stromrechnung und Einspeiseerlös je Monat">' % (W, H)], lo
    while k <= hi + 1e-9:
        o.append('<path class="%s" d="M%d %.1fH%d"/><text x="%d" y="%.1f" text-anchor="end">%s</text>' % ("z" if abs(k) < 1e-9 else "g", L, y(k), W - R, L - 6, y(k) + 4, _de(k, 0)))
        k += s
    for i, r in enumerate(rows):
        x, w = L + i * pw, (pw - 12) / 2
        for j, (cls, v) in enumerate((("ba", r["summe"]), ("bb", r["erloes"]))):
            a, b = sorted((y(v), y(0)))
            o.append('<rect class="%s%s" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2"/>' % (cls, "" if r["gemessen"] >= 0.5 else " est", x + 5 + j * (w + 2), a, w, max(0.0, b - a)))
        o.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (x + pw / 2, H - 8, r["name"]))
        o.append('<rect class="hit" x="%.1f" y="%d" width="%.1f" height="%d"><title>%s %s\nRechnung: %s €\nEinspeisung: %s €\n%s</title></rect>'
                 % (x, T, pw, H - T - B, r["name"], r["monat"][:4], _de(r["summe"], 0), _de(r["erloes"], 0), "geschätzt" if r["gemessen"] == 0 else "%d %% gemessen" % round(100 * r["gemessen"])))
    at = next((i for i, r in enumerate(rows) if r["monat"] == month), 0)
    return ('<div class="ch" data-at="%d">' % (L + at * pw) + '<div class="chl"><span><i style="background:var(--ch-a)"></i>Stromrechnung</span><span><i style="background:var(--ch-b)"></i>Einspeiseerlös</span>'
            '<span>€ je Monat, blass = geschätzt</span></div>%s</svg></div>' % "".join(o))


def review_chart(rows):
    """[(date, forecast, real, stored?)] -> consumption per day, forecast in grey next to the measured one; pale = worked out afterwards"""
    top = max(x for _, f, real, _ in rows for x in (f, real)) * 1.05
    s = next((x for x in (1, 2, 5, 10, 20, 50, 100) if top / x <= 5), 200)
    pw = (W - L - R) / float(len(rows))

    def y(v):
        return T + (1 - v / top) * (H - T - B)
    o = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Verbrauch je Tag, Prognose und Messung">' % (W, H)]
    for k in range(int(top / s) + 1):
        o.append('<path class="%s" d="M%d %.1fH%d"/><text x="%d" y="%.1f" text-anchor="end">%s</text>' % ("g" if k else "z", L, y(k * s), W - R, L - 6, y(k * s) + 4, _de(k * s, 0)))
    for i, (day, f, real, kept) in enumerate(rows):
        x, w, d = L + i * pw, min(30.0, (pw - 10) / 2), datetime.date(*map(int, day.split("-")))
        mid, name = x + pw / 2, "%s %d.%d." % (("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")[d.weekday()], d.day, d.month)
        o.append('<rect%s x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2" style="fill:#808086;stroke:none"/>' % ("" if kept else ' class="est"', mid - w - 1, y(f), w, y(0) - y(f)))
        o.append('<rect class="ba" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2"/>' % (mid + 1, y(real), w, y(0) - y(real)))
        o.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (mid, H - 8, name))
        diff = real - f
        o.append('<rect class="hit" x="%.1f" y="%d" width="%.1f" height="%d"><title>%s\nPrognose %s kWh%s\ngemessen %s kWh\n%s</title></rect>'
                 % (x, T, pw, H - T - B, name, _de(f), "" if kept else " (nachgerechnet)", _de(real), "genau getroffen" if abs(diff) < 0.05 else "%s kWh %s als erwartet" % (_de(abs(diff)), "mehr" if diff > 0 else "weniger")))
    return ('<div class="ch end"><div class="chl"><span><i style="background:#808086"></i>Prognose vom Morgen</span><span><i style="background:var(--ch-a)"></i>gemessen</span><span>kWh je Tag%s</span></div>%s</svg></div>'
            % ("" if all(r[3] for r in rows) else ", blass = nachgerechnet, weil für den Tag keine Prognose gespeichert ist", "".join(o)))


def newest(svg):
    """a chart of the past: a narrow screen starts at its end"""
    return svg.replace('<div class="ch">', '<div class="ch end">', 1) if svg else svg


def saving_rows(m):
    """kosten.month() as table rows"""
    return "".join("<tr><td>%s<small>%s kWh</small></td><td>%s €</td><td class='%s'>%s €</td></tr>" % (escape(r["name"]), _de(r["kwh"], 1), _de(r["eur"], 2), "ok" if r["spart"] >= 0.005 else "", _de(r["spart"], 2)) for r in m["zeilen"])


def saving_table(m):
    """what the devices cost this month and what they saved"""
    if not m:
        return ""
    return ('<table class="sv"><thead><tr><th>Geräte seit %s</th><th>Kosten</th><th>gespart</th></tr></thead><tbody>%s</tbody></table>'
            '<p class="svn">Gespart gegenüber denselben kWh aus dem Netz zum Durchschnittspreis des Tages. Sonne, Speicher und günstige Stunden zählen mit.</p>' % (escape(m["seit"]), saving_rows(m)))


def cost_chart(rows):
    """kosten.days() -> what the electricity cost per day, beside it the revenue of the feed-in"""
    if not rows:
        return ""
    lo, hi = min([0.0] + [r["erloes"] for r in rows]), max([0.5] + [x for r in rows for x in (r["kosten"], r["erloes"], r["plan"] or 0.0)])
    s = next((x for x in (0.5, 1, 2, 5, 10, 20, 50) if (hi - lo) / x <= 5), 100)
    lo, hi = s * (lo // s), s * -(-hi // s)
    pw = (W - L - R) / float(max(5, len(rows)))

    def y(v):
        return T + (hi - v) / (hi - lo) * (H - T - B)
    o, k = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Stromkosten und Einspeiseerlös je Tag">' % (W, H)], lo
    while k <= hi + 1e-9:
        o.append('<path class="%s" d="M%d %.1fH%d"/><text x="%d" y="%.1f" text-anchor="end">%s</text>' % ("z" if abs(k) < 1e-9 else "g", L, y(k), W - R, L - 6, y(k) + 4, _de(k, 1 if s < 1 else 0)))
        k += s
    for i, r in enumerate(rows):
        x, w, d = L + i * pw, min(30.0, (pw - 10) / 2), datetime.date(*map(int, r["tag"].split("-")))
        mid, name = x + pw / 2, "%s %d.%d." % (("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")[d.weekday()], d.day, d.month)
        for cls, v, a in (("ba", r["kosten"], mid - w - 1), ("bb", r["erloes"], mid + 1)):
            up, down = sorted((y(v), y(0)))
            o.append('<rect class="%s" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2"/>' % (cls, a, up, w, down - up))
        if r["plan"] is not None:
            o.append('<path d="M%.1f %.1fH%.1f" style="stroke:var(--ink);stroke-width:2;fill:none"/>' % (mid - w - 4, y(r["plan"]), mid + 2))
        o.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (mid, H - 8, name))
        tip = ["%s: %s €" % (name, _de(r["kosten"], 2)), "Netzbezug %s kWh%s" % (_de(r["bezug"]), ", im Schnitt %s ct" % _de(100 * r["kosten"] / r["bezug"]) if r["bezug"] > 0.05 else ""),
               "Einspeisung %s kWh, Erlös %s €" % (_de(r["lieferung"]), _de(r["erloes"], 2))]
        if r["plan"] is not None:
            tip.append("am Morgen erwartet: %s €" % _de(r["plan"], 2))
        o.append('<rect class="hit" x="%.1f" y="%d" width="%.1f" height="%d"><title>%s</title></rect>' % (x, T, pw, H - T - B, "\n".join(tip)))
    return ('<div class="ch end"><div class="chl"><span><i style="background:var(--ch-a)"></i>Stromkosten</span><span><i style="background:var(--ch-b)"></i>Einspeiseerlös</span>%s<span>€ je Tag, ohne Grundgebühr</span></div>%s</svg></div>'
            % ('<span><i style="background:var(--ink);height:2px"></i>am Morgen erwartet</span>' if any(r["plan"] is not None for r in rows) else "", "".join(o)))


def peaks_chart(peaks, limit, today, now):
    """highest quarter hour per day, last 30 days, with the power limit"""
    by = {d: kw for d, kw, _ in peaks}
    days = [today - datetime.timedelta(days=i) for i in range(30, 0, -1)]
    days = [d for d in days if d.isoformat() >= min(by)]
    rows = [(int(datetime.datetime(d.year, d.month, d.day).timestamp()), by.get(d.isoformat()), limit) for d in days]
    return chart("Bezugsspitzen der letzten Tage", rows, "Spitze am Tag", "Grenze", "kW", now, daily=True)


def heat_chart(curve, days):
    """electricity of the heat pump per day against the outside temperature: measured days, learned line, today and tomorrow"""
    pts = curve["punkte"]
    marks = [(n, t) for n, t in days if t is not None]
    lo = min([t for t, _, _ in pts] + [t for _, t in marks])
    lo, hi = 5 * math.floor(lo / 5.0), 5 * math.ceil(max([curve["g"], 15.0] + [t for t, _, _ in pts]) / 5.0)
    f = lambda t: curve["b"] + curve["k"] * max(0.0, curve["g"] - t)  # noqa: E731
    near_term = lambda t: curve["b"] + curve.get("faktor", 1.0) * (f(t) - curve["b"])  # noqa: E731
    top = max([5.0, f(lo)] + [near_term(t) for _, t in marks] + [y for _, y, _ in pts])
    s = next((x for x in (1, 2, 5, 10, 20, 50) if top / x <= 6), 100)
    top = s * math.ceil(top / s)
    x = lambda t: L + (t - lo) / float(hi - lo) * (W - L - R)  # noqa: E731
    y = lambda v: T + (top - v) / float(top) * (H - T - B)  # noqa: E731
    o = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Strombedarf der Heizung je Tag nach Außentemperatur">' % (W, H)]
    for i in range(0, int(top) + 1, s):
        o.append('<path class="%s" d="M%d %.1fH%d"/><text x="%d" y="%.1f" text-anchor="end">%d</text>' % ("g" if i else "z", L, y(i), W - R, L - 6, y(i) + 4, i))
    for t in range(int(lo), int(hi) + 1, 5):
        o.append('<text x="%.1f" y="%d" text-anchor="%s">%s °C</text>' % (x(t), H - 8, "start" if t == lo else "end" if t == hi else "middle", _de(t, 0)))
    for t, v, d in pts:
        o.append('<circle class="ba" cx="%.1f" cy="%.1f" r="4" style="fill-opacity:.7"><title>%s.%s.: %s °C, %s kWh</title></circle>' % (x(t), y(v), d[8:], d[5:7], _de(t, 1), _de(v, 1)))
    o.append('<path class="l" style="stroke:#fff" d="M%.1f %.1fL%.1f %.1fH%.1f"/>' % (x(lo), y(f(lo)), x(curve["g"]), y(f(curve["g"])), x(hi)))
    for n, t in marks:
        left = len(marks) > 1 and t < max(m for _, m in marks) and x(t) > 160          # two labels side by side
        o.append('<circle cx="%.1f" cy="%.1f" r="6" style="fill:#5fc043;stroke:#000;stroke-width:2"><title>%s: %s °C, erwartet %s kWh</title></circle>' % (x(t), y(near_term(t)), n, _de(t, 1), _de(near_term(t), 1)))
        o.append('<text x="%.1f" y="%.1f" text-anchor="%s" style="fill:var(--ink);font-size:12px;font-weight:600;paint-order:stroke;stroke:#000;stroke-width:3">%s %s kWh</text>'
                 % (x(t) + (-10 if left else 10), y(near_term(t)) - 9, "end" if left else "start", n, _de(near_term(t), 0)))
    return ('<div class="ch"><div class="chl"><span><i style="background:var(--ch-a)"></i>gemessener Tag</span><span><i style="background:#fff"></i>gelernte Kennlinie</span>'
            '<span><i style="background:#5fc043"></i>Prognose</span><span>kWh Strom je Tag</span></div>%s</svg></div>' % "".join(o))
