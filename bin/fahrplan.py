"""Energiefahrplan: was läuft wann, wie voll sind Speicher, Autos und Warmwasser danach, wie hoch wird die Viertelstunde.

Dazu die Mindestlaufzeiten: Was einmal gestartet ist, bleibt mindestens so lange eingeplant, auch wenn sich der Plan ändert.
"""
import datetime
from html import escape

DEFAULTS = {"lauf_auto_h": 1.0, "lauf_ww_h": 1.0, "lauf_heiz_h": 1.0, "lauf_geraete_h": 2.0}
FLOATS = {k: (1, 6) for k in DEFAULTS}
FARBE = {1: "#5fc043", 2: "#a3cf8f", 3: "#f0cd97", 4: "#eba53c"}
W, L, R = 720, 8, 8
CSS = (".fp .s1{fill:#eba53c}.fp .s2{fill:#5fc043}.fp .s3{fill:#808086}.fp .tr{fill:var(--ch-grid)}.fp .nm{fill:var(--ink);font-size:13px;font-weight:600}.fp .in{fill:#000;font-weight:600}"
       ".fp .lv{fill:none;stroke:#fff;stroke-width:2;stroke-linejoin:round}.fp .lb{fill:none;stroke:#000;stroke-opacity:.45;stroke-width:5;stroke-linejoin:round}.fp .rd{stroke:#fff;stroke-width:1.5;stroke-dasharray:2 2;fill:none}"
       ".fp .pv{fill:#5fc043;fill-opacity:.35;stroke:none}.fp .pl{fill:none;stroke:#5fc043;stroke-width:2}.fp .hl{fill:none;stroke:#eba53c;stroke-width:1.5}"
       ".fp .top{stroke:#fff;stroke-width:1.5;stroke-dasharray:6 4;fill:none}")


CSS += ('.tl{position:relative;margin:4px 0 8px}.tl-ax{position:relative;height:18px;font-size:12px;color:var(--ch-ink)}.tl-ax span{position:absolute;transform:translateX(-50%);wh'
        'ite-space:nowrap}.tl-t{position:relative;height:16px;border-radius:5px;background:var(--ch-grid);overflow:hidden}.tl-t i{position:absolute;top:0;bottom:0;border-radius:4p'
        'x;min-width:3px}.tl-t .k1{background:#eba53c}.tl-t .k2{background:#5fc043}.tl-t .k3{background:#808086}.tl-t u{position:absolute;top:0;bottom:0;width:1px;background:var(-'
        '-ch-ink);opacity:.6}.tl-t .tl-f{width:2px;background:#fff;opacity:1}.tl-z{height:22px}.tl-z i{border-radius:0;color:#000;font-size:12px;font-style:normal;font-weight:600;'
        'line-height:22px;text-align:center;overflow:hidden;box-shadow:inset -1px 0 var(--card,#1c1c1e)}.tl-z .p1{background:#5fc043}.tl-z .p2{background:#a3cf8f}.tl-z .p3{backgro'
        'und:#f0cd97}.tl-z .p4{background:#eba53c}.tl-s{height:34px}.tl-s svg{position:absolute;inset:0;width:100%;height:100%}.tl-s polygon{fill:#5fc043;fill-opacity:.75;stroke:none}.tl-r{ma'
        'rgin-top:14px}.tl-h{display:flex;justify-content:space-between;gap:12px;font-size:15px;line-height:1.35;margin-bottom:5px}.tl-h b{font-weight:600}.tl-h small{display:bloc'
        'k;font-size:13px;color:var(--ch-ink)}.tl-h div:last-child{text-align:right;white-space:nowrap}.tl-on{color:#5fc043}.tl-n{font-size:13px;color:var(--ch-ink);margin:14px 0 '
        '0}')


def least(cfg, key):
    return max(1, int(round(float(cfg.get(key) or DEFAULTS[key]))))


def running(book, key, now):
    """hours since this load was started by the plan, None when it is off"""
    ts = (book or {}).get(key)
    return None if ts is None or not 0 <= now - ts < 2 * 86400 else (now - ts) / 3600.0


def mark(book, key, on, now):
    if book is None:
        return
    if not on:
        book.pop(key, None)
    elif running(book, key, now) is None:
        book[key] = int(now)


def blocks(stamps):
    """hour starts -> [[first, ...], ...] of neighbouring hours"""
    out = []
    for ts in sorted(stamps):
        if out and ts == out[-1][-1] + 3600:
            out[-1].append(ts)
        else:
            out.append([ts])
    return out


def _de(x, d=1):
    return ("%.*f" % (d, x)).replace(".", ",").replace("-", "−")


def build(hours, plan, values, cfg, names, battery, ready_ts, water, now):
    """-> lanes for the chart: [{"name", "info", "h": {hour start: (kW or None, kind)}, "pegel": [(ts, share 0..1, text)], "frist"}]
    kind 1 = grid, 2 = own sunshine, 3 = battery supplies the house. water = [(ts, °C)]"""
    by = {h["ts"]: h for h in hours}
    lanes = []

    def kind(ts):
        h = by[ts]
        return 2 if h["pv"] - h["load"] > 0.3 else 1
    if plan.get("speicher_pegel"):
        lv = plan["speicher_pegel"]
        lanes.append({"name": battery, "h": plan["speicher_h"], "pegel": [(ts, x / 100.0, "%d %%" % round(x)) for ts, x in lv], "info": "%d %% → %d %%" % (round(lv[0][1]), round(lv[-1][1])), "kurz": "%d %% → %d %%" % (round(lv[0][1]), round(lv[-1][1]))})
    times = {x[0]: x for x in plan.get("zeiten") or []}
    for i in (1, 2):
        name = names.get(i) or "Auto %d" % i
        soc, need = values.get("soc_auto%d_proz" % i), values.get("auto%d_bedarf_kwh" % i)
        run = (plan.get("auto_h") or {}).get(i) or {}
        target = float(values.get("auto%d_ziel_proz" % i) or cfg.get("recommend_soc_target") or 80)
        if soc is None and not run:
            continue
        lv, x = [(now, soc)], soc
        if soc is not None:
            for h in hours:
                if need and h["ts"] in run:
                    x = min(max(target, soc), x + run[h["ts"]] * h["part"] / need * (target - soc))
                lv.append((h["ts"] + 3600, x))
        away = values.get("auto%d_zuhause" % i) == 0
        lanes.append({"name": name, "kurz": "" if soc is None else "%d %%" % round(soc) + (" → %d %%" % round(lv[-1][1]) if run else ""), "h": {ts: (kw, kind(ts)) for ts, kw in run.items() if ts in by}, "frist": ready_ts if run else None,
                      "pegel": [(ts, y / 100.0, "%d %%" % round(y)) for ts, y in lv] if soc is not None else [],
                      "info": ("" if soc is None else "%d %% → %d %%" % (round(soc), round(lv[-1][1])) if run else "%d %%" % round(soc)) + (", unterwegs" if away else "")})
    if water:
        lo, hi = float(cfg["ww_min"]), float(cfg["ww_max"])
        run = (times.get("Warmwasser heizen") or ("", []))[1]
        low = min(t for _, t in water)
        lanes.append({"name": "Warmwasser", "kurz": "jetzt %s °C" % _de(water[0][1], 0), "h": {ts: (float(cfg["ww_kw"]), kind(ts)) for ts in run if ts in by}, "pegel": [(ts, (t - lo) / max(1.0, hi - lo), "%s °C" % _de(t, 0)) for ts, t in water],
                      "info": "%s °C, tiefster Wert %s °C (Mindestwert %s °C)" % (_de(water[0][1], 0), _de(low, 0), _de(lo, 0))})
    warm = plan.get("heizung") or {}
    if sum((warm.get("h") or {}).values()) > 0.1:
        full, lv = max(0.1, warm["voll"]), warm["pegel"]
        lanes.append({"name": names.get("heizung") or "Heizung", "h": {ts: (kw, kind(ts)) for ts, kw in warm["h"].items() if ts in by and kw > 0.02}, "saeulen": True, "mehr": warm["mehr"],
                      "pegel": [(ts, x / full, "Estrich +%s kWh" % _de(x)) for ts, x in lv],
                      "info": "%s kWh Strom, Estrich speichert bis +%s kWh Wärme" % (_de(warm["kwh"], 0), _de(max(x for _, x in lv)))})
        times.pop("Vorheizen", None)
    for key, name, info in (("Vorheizen", "Heizung", "vorheizen"), ("Geräte einschalten", "Geräte", "Waschmaschine, Trockner, Geschirrspüler")):
        if times.get(key) and times[key][1]:
            lanes.append({"name": name, "h": {ts: (None, kind(ts)) for ts in times[key][1] if ts in by}, "pegel": [], "info": info})
    return lanes


def sun(hours, now):
    """[(day, kWh from PV still to come)] for the days of the plan"""
    out, today = {}, datetime.date.fromtimestamp(now)
    for h in hours:
        d = "heute noch" if datetime.date.fromtimestamp(h["ts"]) == today else "morgen"
        out[d] = out.get(d, 0.0) + h["pv"] * h["part"]
    return list(out.items())


ACTION = {"Vorheizen": "", "Warmwasser heizen": "Warmwasser", "Geräte einschalten": "Geräte"}


def overview(hours, plan, rows, lanes, zones, now):
    """HTML: only what is planned, in the order it starts. One bar per device below its time, amount and price; fits a phone without scrolling."""
    if len(hours) < 3 or not lanes:
        return ""
    t0, t1 = max(now, hours[0]["ts"]), hours[-1]["ts"] + 3600
    pos = lambda ts: 100.0 * (min(t1, max(t0, ts)) - t0) / (t1 - t0)  # noqa: E731
    by, info, times = {h["ts"]: h for h in hours}, {la["name"]: la for la in lanes}, {x[0]: x[1] for x in plan.get("zeiten") or []}
    ticks = [h["ts"] for h in hours if datetime.datetime.fromtimestamp(h["ts"]).hour % 6 == 0 and h["ts"] > t0]
    night = "".join('<u style="left:%.2f%%"></u>' % pos(ts) for ts in ticks if datetime.datetime.fromtimestamp(ts).hour == 0)

    def track(stamps, kinds, tip, due=None):
        o = []
        for b in blocks(stamps):
            start = 0
            for j in range(1, len(b) + 1):
                if j < len(b) and kinds(b[j]) == kinds(b[start]):
                    continue
                a, e = pos(b[start]), pos(b[j - 1] + 3600)
                o.append('<i class="k%d" style="left:%.2f%%;width:%.2f%%" title="%s"></i>' % (kinds(b[start]), a, max(0.0, e - a), escape(tip)))
                start = j
        if due and t0 < due < t1:
            o.append('<u class="tl-f" style="left:%.2f%%" title="Abfahrt"></u>' % pos(due))
        return '<div class="tl-t" aria-hidden="true">%s%s</div>' % (night, "".join(o))

    def row(name, small, right, below, bar):
        return ('<div class="tl-r"><div class="tl-h"><div><b>%s</b><small>%s</small></div><div>%s<small>%s</small></div></div>%s</div>' % (escape(name), small, right, below, bar))
    out = ['<div class="tl"><div class="tl-ax" aria-hidden="true">']
    for ts in ticks:
        if 4 < pos(ts) < 95:
            d = datetime.datetime.fromtimestamp(ts)
            out.append('<span style="left:%.2f%%">%s</span>' % (pos(ts), "Mitternacht" if d.hour == 0 else "%d Uhr" % d.hour))
    out.append('</div>')
    shown = [z for z in (zones or {}).get("heute", []) + (zones or {}).get("morgen", []) if z["bis"] > t0 and z["von"] < t1]
    if shown:
        out.append('<div class="tl-t tl-z">%s</div>' % "".join('<i class="p%d" style="left:%.2f%%;width:%.2f%%">%s</i>' % (
            z["stufe"], pos(z["von"]), pos(z["bis"]) - pos(z["von"]), "%s ct" % _de(z["ct"], 0) if pos(z["bis"]) - pos(z["von"]) > 11 else "") for z in shown))
    most = max(h["pv"] for h in hours)
    if most > 0.3:
        line = " ".join("%.2f,%.1f %.2f,%.1f" % (pos(h["ts"]), 30 - 28 * h["pv"] / most, pos(h["ts"] + 3600), 30 - 28 * h["pv"] / most) for h in hours)
        spare = [h["ts"] for h in hours if h["pv"] - h["load"] > 0.3]
        out.append(row("Sonne", "Überschuss " + _once(_spans(spare, now)) if spare else "kein Überschuss, das Haus braucht alles selbst", "%s kWh" % _de(sum(e for _, e in sun(hours, now))), "bis %s kW" % _de(most),
                       '<div class="tl-t tl-s" aria-hidden="true">%s<svg viewBox="0 0 100 30" preserveAspectRatio="none"><polygon points="0,30 %s 100,30"/></svg></div>' % (night, line)))
    used, heat = set(), next((la["name"] for la in lanes if la.get("saeulen")), "Heizung")
    store = lanes[0]["name"] if plan.get("speicher_pegel") else None
    for r in rows:
        name = r["name"]
        dev = store if name.startswith("Speicher") else heat if name == "Vorheizen" else ACTION.get(name) or (name[:-6] if name.endswith(" laden") else name)
        la = info.get(dev) or {}
        used.add(dev)
        small = ('<span class="tl-on">läuft jetzt</span> · ' if r["jetzt"] else "") + escape(_once(r["zeit"]).replace("jetzt–", "bis ") + ("" if name == "Vorheizen" or not la.get("kurz") else " · " + la["kurz"]))
        title = name.replace("Speicher", store, 1) if dev == store and store else name
        out.append(row(title, small, "%s kWh" % _de(r["kwh"]) if r.get("kwh") else "", "%s ct" % _de(r["ct"]) if r.get("ct") is not None else "",
                       track([ts for ts in times.get(name) or [] if ts in by], lambda ts: 2 if by[ts]["pv"] - by[ts]["load"] > 0.3 else 1, r["zeit"], la.get("frist"))))
    if store and store not in used and info[store]["h"]:
        h = info[store]["h"]
        charge = any(k != 3 for _, k in h.values())
        out.append(row(store, escape("%s · %s" % ("lädt und versorgt das Haus" if charge else "versorgt das Haus", info[store]["kurz"])), "", "", track(h, lambda ts: h[ts][1], store)))
        used.add(store)
    idle = ["%s (%s)" % (la["name"], la["kurz"].split(" → ")[0]) if la.get("kurz") else la["name"] for la in lanes if la["name"] not in used and not la.get("saeulen")]
    if idle:
        out.append('<p class="tl-n">Nichts geplant: %s</p>' % escape(", ".join(idle)))
    return "".join(out) + "</div>"


def _once(text):
    """ "morgen 04:00–05:00, morgen 06:00–07:00" -> the day only once"""
    head, sep, tail = text.partition("morgen ")
    return head + sep + tail.replace("morgen ", "")


def _spans(stamps, now):
    import advisor                                                       # advisor imports this module
    return advisor.spans(stamps, now)


def chart(hours, lanes, plan, zones, now, limit=None):
    """SVG: price zones, PV forecast against the house, one lane per device with its level as line, highest quarter hour per hour at the bottom"""
    if len(hours) < 3 or not lanes:
        return ""
    t0, n = hours[0]["ts"], len(hours)
    pw = (W - L - R) / float(n)
    x = lambda ts: L + max(0.0, min(n, (ts - t0) / 3600.0)) * pw  # noqa: E731
    lane_h, track, y = 52, 26, 20
    total, house = plan.get("last_kw") or {}, plan.get("haus_kw") or {}
    pv_h = 56 if any(h["pv"] > 0.05 for h in hours) else 0               # panel only with a forecast
    y_lanes = y + 34 + (pv_h + 28 if pv_h else 0)
    y_bar = y_lanes + lane_h * len(lanes) + 20
    bar_h = 84
    height = y_bar + bar_h + 22
    o = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Energiefahrplan: %s">' % (W, height, escape(", ".join("%s %s" % (la["name"], la["info"]) for la in lanes)))]
    for h in hours:                                                      # time axis on top, lines through all lanes
        d = datetime.datetime.fromtimestamp(h["ts"])
        if d.hour % 3 == 0 and h["ts"] > t0:
            o.append('<path class="%s" d="M%.1f %dV%d"/>' % ("z" if d.hour == 0 else "g", x(h["ts"]), y - 4, y_bar + bar_h))
            o.append('<text x="%.1f" y="12" text-anchor="middle">%s</text>' % (x(h["ts"]), "Morgen" if d.hour == 0 else "%d h" % d.hour))
    for z in (zones or {}).get("heute", []) + (zones or {}).get("morgen", []):
        a, b = x(z["von"]), x(z["bis"])
        if b - a > 1 and z["bis"] > t0:
            o.append('<rect x="%.1f" y="%d" width="%.1f" height="20" rx="4" fill="%s"/>' % (a + 1, y, b - a - 2, FARBE[z["stufe"]]))
            if b - a > 34:
                o.append('<text class="in" x="%.1f" y="%d" text-anchor="middle">%s ct</text>' % ((a + b) / 2, y + 14, _de(z["ct"], 0)))
    if pv_h:
        foot = y_lanes - 8
        most = max(max(h["pv"], h["load"]) for h in hours)

        def steps(key):                                                  # power is constant within an hour
            return " ".join("%.1f,%.1f %.1f,%.1f" % (max(x(h["ts"]), x(now)), foot - h[key] / most * (pv_h - 3), x(h["ts"] + 3600), foot - h[key] / most * (pv_h - 3)) for h in hours)
        o.append('<text class="nm" x="%d" y="%d">PV-Prognose<tspan dx="8" style="fill:var(--ch-ink);font-size:12px;font-weight:400">%s, bis %s kW; Haus bis %s kW</tspan></text>'
                 % (L, foot - pv_h - 5, ", ".join("%s %s kWh" % (d, _de(e)) for d, e in sun(hours, now)), _de(max(h["pv"] for h in hours)), _de(max(h["load"] for h in hours))))
        o.append('<rect class="tr" x="%d" y="%d" width="%d" height="%d" rx="4" style="fill-opacity:.7"/>' % (L, foot - pv_h, W - L - R, pv_h))
        o.append('<polygon class="pv" points="%.1f,%d %s %.1f,%d"/><polyline class="hl" points="%s"/><polyline class="pl" points="%s"/>'
                 % (x(now), foot, steps("pv"), x(hours[-1]["ts"] + 3600), foot, steps("load"), steps("pv")))
    for i, la in enumerate(lanes):
        top = y_lanes + i * lane_h + 18
        o.append('<text class="nm" x="%d" y="%d">%s<tspan dx="8" style="fill:var(--ch-ink);font-size:12px;font-weight:400">%s</tspan></text>' % (L, top - 5, escape(la["name"]), escape(la["info"])))
        o.append('<rect class="tr" x="%d" y="%d" width="%d" height="%d" rx="4" style="fill-opacity:.7"/>' % (L, top, W - L - R, track))
        if la.get("saeulen"):                                            # power changes every hour: height = kW, pale = usual demand
            most = max(kw for kw, _ in la["h"].values())
            for ts, (kw, kind) in la["h"].items():
                a, b, hh = max(x(ts), x(now)), x(ts + 3600), max(1.5, kw / most * (track - 2))
                if b - a > 0.5:
                    o.append('<rect class="s%d" x="%.1f" y="%.1f" width="%.1f" height="%.1f"%s/>' % (kind, a + 1, top + track - hh, max(0.5, b - a - 2), hh, "" if la["mehr"].get(ts) else ' style="fill-opacity:.55"'))
        for bl in blocks(la["h"]) if not la.get("saeulen") else []:
            start = 0
            for j in range(1, len(bl) + 1):                              # one bar as long as source and power stay the same
                if j < len(bl) and la["h"][bl[j]] == la["h"][bl[start]]:
                    continue
                kw, kind = la["h"][bl[start]]
                a, b = max(x(bl[start]), x(now)), x(bl[j - 1] + 3600)
                o.append('<rect class="s%d" x="%.1f" y="%d" width="%.1f" height="%d" rx="4"/>' % (kind, a + 1, top, max(1.0, b - a - 2), track))
                if kw and b - a > 46 and not la["pegel"]:
                    o.append('<text class="in" x="%.1f" y="%d" text-anchor="middle">%s kW</text>' % ((a + b) / 2, top + 17, _de(kw)))
                start = j
        if la["pegel"]:
            pts = " ".join("%.1f,%.1f" % (x(ts), top + track - 3 - min(1.0, max(0.0, s)) * (track - 6)) for ts, s, _ in la["pegel"])
            o.append('<polyline class="lb" points="%s"/><polyline class="lv" points="%s"/>' % (pts, pts))
        if la.get("frist") and t0 < la["frist"] < t0 + n * 3600:
            o.append('<path class="rd" d="M%.1f %dV%d"><title>Abfahrt</title></path>' % (x(la["frist"]), top - 3, top + track + 3))
    peak = max([1.0, limit or 0.0] + list(total.values()))
    base = y_bar + bar_h
    yy = lambda kw: base - max(0.0, kw) / peak * (bar_h - 8)  # noqa: E731
    o.append('<text class="nm" x="%d" y="%d">Netzbezug<tspan dx="8" style="fill:var(--ch-ink);font-size:12px;font-weight:400">höchste Viertelstunde je Stunde, bis %s kW</tspan></text>' % (L, y_bar - 6, _de(max([0.0] + list(total.values())))))
    for h in hours:
        a, both = x(h["ts"]) + 1, max(0.0, total.get(h["ts"], 0.0))
        own = min(both, max(0.0, house.get(h["ts"], 0.0)))
        o.append('<rect class="s3" x="%.1f" y="%.1f" width="%.1f" height="%.1f"/>' % (a, yy(own), pw - 2, base - yy(own)))
        if both - own > 0.05:
            o.append('<rect class="s1" x="%.1f" y="%.1f" width="%.1f" height="%.1f"/>' % (a, yy(both), pw - 2, max(0.5, yy(own) - yy(both) - 1)))
    if limit:
        o.append('<path class="top" d="M%d %.1fH%d"/>' % (L, yy(limit), W - R))
    o.append('<path class="z" d="M%d %dH%d"/>' % (L, base, W - R))
    o.append('<path class="now" d="M%.1f %dV%d"/>' % (x(now), y - 4, base))
    for h in hours:
        d = datetime.datetime.fromtimestamp(h["ts"])
        tip = [d.strftime("%d.%m. %H:00"), "Bezug %s ct, höchstens %s kW" % (_de(h.get("echt", (h["bezug"],))[0]), _de(max(0.0, total.get(h["ts"], 0.0))))]
        if pv_h:
            tip.append("PV-Prognose %s kW, Haus %s kW" % (_de(h["pv"]), _de(h["load"])))
        for la in lanes:
            t = []
            if h["ts"] in la["h"]:
                kw, kind = la["h"][h["ts"]]
                t.append(("vorheizen mit " if (la.get("mehr") or {}).get(h["ts"]) else "") + ("versorgt das Haus" if kind == 3 else "Sonnenstrom" if kind == 2 else "Netzstrom" if kw is not None else "läuft") + (" %s kW" % _de(kw) if kw else ""))
            end = [s for ts, _, s in la["pegel"] if ts == h["ts"] + 3600]
            if end:
                t.append("danach " + end[0])
            if t:
                tip.append("%s: %s" % (la["name"], ", ".join(t)))
        o.append('<rect class="hit" x="%.1f" y="%d" width="%.2f" height="%d"><title>%s</title></rect>' % (x(h["ts"]), y, pw, base - y, escape("\n".join(tip))))
    legend = "".join('<span><i style="background:%s"></i>%s</span>' % c for c in (("#eba53c", "mit Netzstrom"), ("#5fc043", "mit Sonnenstrom"), ("#808086", "Haus bzw. Speicher versorgt das Haus"), ("#fff", "Füllstand")))
    if pv_h:
        legend += '<span><i style="background:#eba53c;height:2px"></i>Hausverbrauch (Linie bei PV-Prognose)</span>'
    if limit:
        legend += "<span>gestrichelt = Grenze %s kW</span>" % _de(limit)
    return '<div class="ch fp"><div class="chl">%s</div>%s</svg></div>' % (legend, "".join(o))
