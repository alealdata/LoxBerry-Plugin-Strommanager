"""Zwei Diagramme als SVG (ohne Skript): Preise und Strombilanz je Stunde. Farben kommen als CSS-Variablen von der Seite."""
import datetime

W, H, L, R, T, B = 720, 240, 40, 12, 12, 28
CSS = (".ch{overflow-x:auto}.ch svg{display:block;width:100%;min-width:600px;height:auto;stroke:none;font:11px system-ui,sans-serif}.ch text{fill:var(--ch-ink);stroke:none}"
       ".ch .g{stroke:var(--ch-grid);stroke-width:1;fill:none}.ch .z{stroke:var(--ch-ink);stroke-width:1;fill:none}.ch .l{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:butt}"
       ".ch .a{stroke:var(--ch-a)}.ch .b{stroke:var(--ch-b)}.ch .now{stroke:var(--ch-ink);stroke-width:1;stroke-dasharray:3 3}.ch .hit{fill:transparent;stroke:none}"
       ".ch .hit:hover{fill:var(--ch-ink);fill-opacity:.12}.chl{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:13px;margin:0 0 6px}"
       ".chl i{display:inline-block;width:16px;height:3px;border-radius:2px;vertical-align:middle;margin-right:6px}")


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


def energy_chart(start, pv, load, now):
    pv, load = pv or [None] * 48, load or [None] * 48
    n = 48 if any(x is not None for x in pv[24:] + load[24:]) else 24
    return chart("PV und Verbrauch je Stunde", [(start + i * 3600, pv[i], load[i]) for i in range(n)], "PV-Prognose", "Verbrauch", "kWh", now)


def peaks_chart(peaks, limit, today, now):
    """highest quarter hour per day, last 30 days, with the power limit"""
    by = {d: kw for d, kw, _ in peaks}
    days = [today - datetime.timedelta(days=i) for i in range(30, 0, -1)]
    days = [d for d in days if d.isoformat() >= min(by)]
    rows = [(int(datetime.datetime(d.year, d.month, d.day).timestamp()), by.get(d.isoformat()), limit) for d in days]
    return chart("Bezugsspitzen der letzten Tage", rows, "Spitze am Tag", "Grenze", "kW", now, daily=True)
