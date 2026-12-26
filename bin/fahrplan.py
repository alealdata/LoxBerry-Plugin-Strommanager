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
CSS += ('.tl-p{position:relative;height:250px;margin:2px 0 4px;border-radius:5px;background:var(--ch-grid);overflow:hidden}.tl-p>*{position:absolute}.tl-p .q{top:0;bottom:0}.tl-p '
        '.q1{background:#5fc043;opacity:.2}.tl-p .q2{background:#5fc043;opacity:.09}.tl-p .y{left:0;right:0;height:1px;background:var(--ch-ink);opacity:.55}.tl-p .yl{left:5px;font'
        '-size:12px;line-height:1;color:var(--ch-ink);transform:translateY(4px);text-shadow:0 0 3px #000,0 0 3px #000}.tl-p .n{top:0;bottom:0;width:1px;background:var(--ch-ink);op'
        'acity:.6}.tl-p .b{border:solid var(--card,#1c1c1e);border-width:1px 1px 0 0;border-radius:3px 3px 0 0;min-width:2px;color:#000;font-size:12px;font-style:normal;font-weigh'
        't:600;line-height:1.2;text-align:center;overflow:hidden;white-space:nowrap}.tl-p .f{top:0;bottom:0;border-left:2px dashed #fff}.tl-p svg{inset:0;width:100%;height:100%;fi'
        'll:none;stroke-linejoin:round}.tl-p .o{stroke:#000;stroke-opacity:.6;stroke-width:5}.tl-p .v{stroke:#5fc043;stroke-width:2.5}.tl-p .hit{top:0;bottom:0}.tl-p .hit:hover{ba'
        'ckground:rgba(255,255,255,.1)}.c0{background:#808086}.c1{background:#e76624}.c2{background:#338ced}.c3{background:#d28e05}.c4{background:#e24d8b}.c5{background:#9887ef}.c'
        '6{background:#00a888}.cs{background:#5fc043}.tl-l{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:0 28px}.tl-l .tl-r{display:flex;gap:10px;margi'
        'n-top:12px}.tl-l .tl-r>i{flex:none;width:12px;height:12px;margin-top:5px;border-radius:3px}.tl-l .tl-r>.cs{height:3px;margin-top:9px}.tl-l .tl-h{flex:1;margin:0;min-width'
        ':0}')
CSS += ('.tl-p .d{background:repeating-linear-gradient(135deg,#9887ef 0 3px,rgba(20,20,22,.55) 3px 8px);border-top:2px solid #9887ef;opacity:.9}.tl-l .tl-r>.c5d{background:repeati'
        'ng-linear-gradient(135deg,#9887ef 0 3px,#2c2c2e 3px 6px)}'
        '.tl-ax{height:34px;line-height:17px;margin-top:3px;font-variant-numeric:tabular-nums}.tl-ax span.l{transform:none}.tl-ax span.r{transform:translateX(-100%)}.tl-ax b{color:var(--ink,#fff);font-weight:600}'
        '.tl-ax .d{top:17px}.tl-p .h{top:0;bottom:0;width:1px;background:#fff;opacity:.22}'
        '.tl-g{position:relative;padding-left:32px}.tl-y{position:absolute;left:0;bottom:41px;width:32px;height:250px;font-size:14px;line-height:16px;text-align:right;color:var(--'
        'ink,#fff);font-variant-numeric:tabular-nums}.tl-y b{position:absolute;right:8px;font-weight:600;transform:translateY(50%)}.tl-y b:after{content:\'\';position:absolute;rig'
        'ht:-8px;top:7px;width:5px;height:2px;background:var(--ch-ink)}.tl-y b:first-child{top:-18px;color:var(--ch-ink);font-weight:400;transform:none}.tl-y b:first-child:after{c'
        'ontent:none}.tl-p .g{left:0;right:0;border-top:2px dashed #ff6b5e}.tl-p .gt{right:6px;font-size:13px;font-style:normal;font-weight:600;line-height:18px;padding:0 6px;bord'
        'er-radius:4px;background:rgba(0,0,0,.75);color:#ff8a80}.tl-e{height:16px}.hit{cursor'
        ':pointer}.tl-p .hit.on{background:rgba(255,255,255,.16);box-shadow:inset 0 0 0 2px #fff}.ch .hit.on{fill:var(--ch-ink);fill-opacity:.25}.tl-i{display:flex;flex-wrap:wrap;'
        'gap:2px 18px;margin:8px 0;padding:10px 14px;border-radius:10px;background:var(--surface-2,#2c2c2e);font-size:14px;line-height:1.45}.tl-i b{flex:1 1 100%;font-weight:600}')
WASCH_H = range(8, 22)            # hours in which washing is assumed to happen without a plan
GERAETE_KW = 1.0                 # washing machine etc. are not measured: assumed only for drawing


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


def build(hours, plan, values, cfg, names, battery, ready_ts, water, now, wash=None, tank=None):
    """-> lanes for the chart: [{"name", "info", "h": {hour start: (kW or None, kind)}, "pegel": [(ts, share 0..1, text)], "frist"}]
    kind 1 = grid, 2 = own sunshine, 3 = battery supplies the house. water = [(ts, °C)], wash = usual kWh per day of washing machine, dryer and dishwasher,
    tank = usual kWh of the hot water per hour of the day: part of the forecast of the house and taken out there"""
    by = {h["ts"]: h for h in hours}
    lanes = []

    def kind(ts):
        h = by[ts]
        return 2 if h["pv"] - h["load"] > 0.3 else 1
    if plan.get("speicher_pegel"):
        lv = plan["speicher_pegel"]
        lanes.append({"name": battery, "art": 5, "h": plan["speicher_h"], "pegel": [(ts, x / 100.0, "%d %%" % round(x)) for ts, x in lv], "info": "%d %% → %d %%" % (round(lv[0][1]), round(lv[-1][1])), "kurz": "%d %% → %d %%" % (round(lv[0][1]), round(lv[-1][1]))})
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
        lanes.append({"name": name, "art": 2 + i, "kurz": "" if soc is None else "%d %%" % round(soc) + (" → %d %%" % round(lv[-1][1]) if run else ""), "h": {ts: (kw, kind(ts)) for ts, kw in run.items() if ts in by}, "frist": (ready_ts.get(i) if isinstance(ready_ts, dict) else ready_ts) if run else None,
                      "pegel": [(ts, y / 100.0, "%d %%" % round(y)) for ts, y in lv] if soc is not None else [],
                      "info": ("" if soc is None else "%d %% → %d %%" % (round(soc), round(lv[-1][1])) if run else "%d %%" % round(soc)) + (", unterwegs" if away else "")})
    if water:
        lo, hi = float(cfg["ww_min"]), float(cfg["ww_max"])
        run = (times.get("Warmwasser heizen") or ("", []))[1]
        low = min(t for _, t in water)
        lanes.append({"name": "Warmwasser", "art": 2, "sonst": {ts: tank[datetime.datetime.fromtimestamp(ts).hour] for ts in by} if tank else {}, "kurz": "jetzt %s °C" % _de(water[0][1], 0), "h": {ts: (float(cfg["ww_kw"]), kind(ts)) for ts in run if ts in by}, "pegel": [(ts, (t - lo) / max(1.0, hi - lo), "%s °C" % _de(t, 0)) for ts, t in water],
                      "info": "%s °C, tiefster Wert %s °C (Mindestwert %s °C)" % (_de(water[0][1], 0), _de(low, 0), _de(lo, 0))})
    warm = plan.get("heizung") or {}
    if sum((warm.get("h") or {}).values()) > 0.1:
        full, lv = max(0.1, warm["voll"]), warm["pegel"]
        lanes.append({"name": names.get("heizung") or "Heizung", "art": 1, "h": {ts: (kw, kind(ts)) for ts, kw in warm["h"].items() if ts in by and kw > 0.02}, "saeulen": True, "mehr": warm["mehr"],
                      "pegel": [(ts, x / full, "Estrich +%s kWh" % _de(x)) for ts, x in lv],
                      "info": "%s kWh Strom, Estrich speichert bis +%s kWh Wärme" % (_de(warm["kwh"], 0), _de(max(x for _, x in lv)))})
        times.pop("Vorheizen", None)
    for key, name, info in (("Vorheizen", "Heizung", "vorheizen"), ("Geräte einschalten", "Geräte", "Waschmaschine, Trockner, Geschirrspüler")):
        if times.get(key) and times[key][1]:
            if key != "Vorheizen" and wash is not None:                  # what usually spreads over the day moves into the window
                run, usual = [ts for ts in times[key][1] if ts in by], {}
                for ts in by:
                    d = datetime.datetime.fromtimestamp(ts)
                    if d.hour in WASCH_H and any(datetime.datetime.fromtimestamp(b).date() == d.date() for b in run):
                        usual[ts] = wash / len(WASCH_H)
                kwh, long = sum(x * by[ts]["part"] for ts, x in usual.items()), sum(by[ts]["part"] for ts in run)
                lanes.append({"name": name, "art": 6, "h": {ts: (kwh / max(0.1, long), kind(ts)) for ts in run}, "sonst": usual, "pegel": [], "info": info, "kurz": "im Schnitt %s kWh am Tag" % _de(wash)})
                continue
            lanes.append({"name": name, "art": 1 if key == "Vorheizen" else 6, "h": {ts: (None, kind(ts)) for ts in times[key][1] if ts in by}, "pegel": [], "info": info})
    return lanes


def sun(hours, now):
    """[(day, kWh from PV still to come)] for the days of the plan"""
    out, today = {}, datetime.date.fromtimestamp(now)
    for h in hours:
        d = "heute noch" if datetime.date.fromtimestamp(h["ts"]) == today else "morgen"
        out[d] = out.get(d, 0.0) + h["pv"] * h["part"]
    return list(out.items())


ACTION = {"Vorheizen": "", "Warmwasser heizen": "Warmwasser", "Geräte einschalten": "Geräte"}


def layers(hours, lanes):
    """What the house and every device draw in each hour, from bottom to top: [(colour, name, {hour: kW})]. The normal heating is part of the forecast of the house and is taken out there."""
    by = {h["ts"]: h for h in hours}
    house, out = {ts: h["load"] for ts, h in by.items()}, []
    for la in sorted(lanes, key=lambda la: la.get("art", 9)):
        kw = {ts: GERAETE_KW if x is None else x for ts, (x, kind) in la["h"].items() if ts in by and kind != 3 and (x is None or x > 0.02)}
        for ts, x in (la.get("sonst") or {}).items():
            house[ts] = max(0.0, house[ts] - x)
        if la.get("saeulen"):
            for ts, x in kw.items():
                usual = min(max(0.0, x - (la.get("mehr") or {}).get(ts, 0.0)), house[ts])
                house[ts] -= usual
        if kw:
            out.append((la.get("art", 0), la["name"], kw))
    return [(0, "übriges Haus", {ts: x for ts, x in house.items() if x > 0.02})] + out


def supply(hours, lanes, stack):
    """{hour: kW} the battery gives to the house: at most what the sun leaves open"""
    need = {h["ts"]: max(0.0, sum(kw.get(h["ts"], 0.0) for _, _, kw in stack) - h["pv"]) for h in hours}
    return {ts: min(kw, need[ts]) for la in lanes for ts, (kw, kind) in la["h"].items() if kind == 3 and kw and ts in need}


def _scale(top):
    """distance of the lines, kW"""
    return next((s for s in (0.5, 1, 2, 5, 10, 20) if top / s <= 6.5), 50)


def _axis(t0, t1):
    """labelled hours between two times: every 1 to 6 hours, never more than six, so that a phone has room for all of them"""
    step = next((s for s in (1, 2, 3, 4) if (t1 - t0) / 3600.0 / s <= 6.5), 6)
    first = int(t0 // 3600 + 1) * 3600
    return [ts for ts in range(first, int(t1) + 1, 3600) if datetime.datetime.fromtimestamp(ts).hour % step == 0]


def overview(hours, plan, rows, lanes, zones, now, limit=None, saves=None, dear="", fixed=0.0, gap=""):
    """HTML: one picture for all devices. Blocks stacked per hour (height = kW), above them the PV curve, behind them the cheap hours; below it the list with times and prices. Fits a phone without scrolling.
    limit = highest power allowed from the grid, kW; saves = {device: € against starting it at once}; dear = why the timetable may cost more than that; fixed = basic charges, € per day; gap = what is still missing in the price"""
    if len(hours) < 3 or not lanes:
        return ""
    import kosten                                                        # kosten imports this module
    import advisor
    import prices
    allin = all("netz" in h for h in hours)
    t0, t1 = max(now, hours[0]["ts"]), hours[-1]["ts"] + 3600
    pos = lambda ts: 100.0 * (min(t1, max(t0, ts)) - t0) / (t1 - t0)  # noqa: E731
    wide = lambda a, b: "left:%.2f%%;width:%.2f%%" % (pos(a), max(0.0, pos(b) - pos(a)))  # noqa: E731
    info = {la["name"]: la for la in lanes}
    ticks = _axis(t0, t1)
    out = ['<div class="tl"><div class="tl-g">']
    shown = [z for z in (zones or {}).get("heute", []) + (zones or {}).get("morgen", []) if z["bis"] > t0 and z["von"] < t1]
    if shown:
        out.append('<div class="tl-t tl-z">%s</div>' % "".join('<i class="p%d" style="%s">%s</i>' % (
            z["stufe"], wide(z["von"], z["bis"]), "" if pos(z["bis"]) - pos(z["von"]) < 5.5 else _de(z["ct"], 0) + (" ct" if pos(z["bis"]) - pos(z["von"]) > 11 else "")) for z in shown))
    else:
        out.append('<div class="tl-e"></div>')                           # room for the unit of the axis
    # the picture
    stack = layers(hours, lanes)
    high = {h["ts"]: sum(kw.get(h["ts"], 0.0) for _, _, kw in stack) for h in hours}
    most = max(h["pv"] for h in hours)
    top = max(1.0, most, max(high.values())) * 1.08
    drawn = bool(limit) and limit <= 4 * top                             # a limit far above would leave nothing of the blocks
    if drawn:
        top = max(top, limit * 1.1)
    step = _scale(top)
    pct = lambda kw: 100.0 * kw / top  # noqa: E731
    out.append('<div class="tl-p" role="img" aria-label="%s">' % escape("Energiefahrplan, höchste Leistung %s kW: %s" % (_de(max(high.values())), ", ".join(n for _, n, _ in stack))))
    out += ['<i class="q q%d" style="%s"></i>' % (z["stufe"], wide(z["von"], z["bis"])) for z in shown if z["stufe"] <= 2]
    lines = [step * i for i in range(1, int(top / step) + 1) if pct(step * i) < 98]
    out += ['<i class="y" style="bottom:%.2f%%"></i>' % pct(kw) for kw in lines]
    foot, by_pv = dict.fromkeys(high, 0.0), {h["ts"]: h["pv"] for h in hours}
    for art, name, kws in stack:
        for b in blocks(kws):
            i = 0
            for j in range(1, len(b) + 1):                               # one block as long as it neither changes its height nor its place
                if j < len(b) and abs(kws[b[j]] - kws[b[i]]) < 0.02 and abs(foot[b[j]] - foot[b[i]]) < 0.02:
                    continue
                kw = kws[b[i]]
                text = escape(name) if art and pct(kw) > 8 and pos(b[j - 1] + 3600) - pos(b[i]) > 1.1 + 1.7 * len(name) else ""
                out.append('<i class="b c%d" style="%s;bottom:%.2f%%;height:%.2f%%">%s</i>' % (art, wide(b[i], b[j - 1] + 3600), pct(foot[b[i]]), pct(kw), text))
                i = j
        for ts, kw in kws.items():
            foot[ts] += kw
    gives, money = supply(hours, lanes, stack), kosten.per_hour(hours, lanes, stack)
    for ts, kw in gives.items():                                         # what the battery covers, on top of the sun
        if kw > 0.05:
            out.append('<i class="d" style="%s;bottom:%.2f%%;height:%.2f%%"></i>' % (wide(ts, ts + 3600), pct(by_pv[ts]), pct(kw)))
    if drawn:                                                            # name above the line, below it when there is no room
        out.append('<i class="g" style="bottom:%.2f%%"></i><i class="gt" style="bottom:%.2f%%">Grenze %s kW</i>' % (pct(limit), pct(limit) + 1.2 if pct(limit) < 90.5 else pct(limit) - 9, _de(limit, 0 if limit == int(limit) else 1)))
    out += ['<i class="%s" style="left:%.2f%%"></i>' % ("h" if datetime.datetime.fromtimestamp(ts).hour else "n", pos(ts)) for ts in ticks if ts < t1]
    if most > 0.05:
        pts = " ".join("%.2f,%.2f %.2f,%.2f" % (pos(h["ts"]), 100 - pct(h["pv"]), pos(h["ts"] + 3600), 100 - pct(h["pv"])) for h in hours)
        out.append('<svg viewBox="0 0 100 100" preserveAspectRatio="none"><polyline class="o" vector-effect="non-scaling-stroke" points="%s"/><polyline class="v" vector-effect="non-scaling-stroke" points="%s"/></svg>' % (pts, pts))
    for due in sorted({la["frist"] for la in lanes if la.get("frist") and t0 < la["frist"] < t1}):
        out.append('<i class="f" style="left:%.2f%%"></i>' % pos(due))
    measured = any(la.get("sonst") is not None for la in lanes if la.get("art") == 6)
    for h in hours:
        m = money[h["ts"]]
        r = advisor.real(h)
        tip = ["%s, %s ct%s" % (datetime.datetime.fromtimestamp(h["ts"]).strftime("%d.%m. %H:00"), _de(r["bezug"]), " all-in" if allin else "")] + ([prices.parts([r])] if allin else []) + [
               "Netzbezug %s kWh kostet %s €" % (_de(m["bezug"]), _de(m["kosten"], 2)) if m["bezug"] > 0.05 else "kein Netzbezug, kostet nichts"]
        if m["lieferung"] > 0.05:
            tip.append("Einspeisung %s kWh bringt %s €" % (_de(m["lieferung"]), _de(m["erloes"], 2)))
        kw = max(0.0, high[h["ts"]] - h["pv"] - gives.get(h["ts"], 0.0))
        tip.append("Zusammen %s kW, aus dem Netz %s kW%s" % (_de(high[h["ts"]]), _de(kw), " von höchstens %s kW" % _de(limit) if limit else ""))
        if most > 0.05:
            tip.append("Sonne: %s kW" % _de(h["pv"]))
        tip += ["%s: %s kW%s%s" % (n, _de(kw[h["ts"]]), " (angenommen)" if a == 6 and not measured else "", ", %s €" % _de(m["teile"][(a, n)], 2) if m["teile"][(a, n)] >= 0.005 else "") for a, n, kw in reversed(stack) if h["ts"] in kw]
        tip += ["%s liefert %s kW" % (la["name"], _de(gives[h["ts"]])) for la in lanes if la.get("art") == 5 and gives.get(h["ts"])]
        out.append('<i class="hit" style="%s" title="%s"></i>' % (wide(h["ts"], h["ts"] + 3600), escape("\n".join(tip))))
    out.append('</div><div class="tl-y" aria-hidden="true"><b>kW</b>%s</div>' % "".join('<b style="bottom:%.2f%%">%s</b>' % (pct(kw), _de(kw, 0 if step >= 1 or not kw else 1)) for kw in [0] + lines))
    out.append('<div class="tl-ax" aria-hidden="true"><span class="l" style="left:0%%"><b>%s</b></span><span class="l d" style="left:0%%"><b>jetzt</b></span>' % datetime.datetime.fromtimestamp(t0).strftime("%H:%M"))
    for i, ts in enumerate(ticks):
        d, p = datetime.datetime.fromtimestamp(ts), pos(ts)
        if p > 94 and i and p - pos(ticks[i - 1]) < 20:                  # no room for the last one at the edge
            continue
        if p >= 20:                                                      # left of it stands the current time
            out.append('<span%s style="left:%.2f%%">%s</span>' % (' class="r"' if p > 94 else "", p, "24:00" if p > 94 and not d.hour else d.strftime("%H:00")))
        if not d.hour and p <= 94:
            out.append('<span class="%s" style="left:%.2f%%"><b>morgen</b></span>' % ("d" if p >= 20 else "l d", p if p >= 20 else max(14.0, p)))
    if allin:
        now_ = advisor.real(hours[0])
        note = "Strompreis all-in, mit Netz, Abgaben und USt. Jetzt %s ct = %s." % (_de(now_["bezug"]), prices.parts([now_]).replace(" ct", ""))
    else:
        note = "Strompreis ohne Netzgebühren und Abgaben. Netzgebiet wählen: Einstellungen, Strompreis."
    out.append('</div></div><p class="tl-n"><b>' + note + '</b>' + (" " + escape(gap) if allin and gap else "") + '</p>')
    out.append('<p class="tl-n">Stunde antippen zeigt ihre Werte. Höhe = Leistung.%s%s%s%s</p><div class="tl-l">' % (" Was unter der grünen Linie liegt, deckt die Sonne." if most > 0.05 else "", " Schraffiert: versorgt der Speicher." if gives else "", " Grün hinterlegt: günstige Zeiten." if any(z["stufe"] <= 2 for z in shown) else "", " Senkrecht gestrichelt: Abfahrt." if any(la.get("frist") for la in lanes) else ""))
    if limit:
        out[-1] = out[-1].replace("</p>", (" Rot gestrichelt: Leistungsgrenze für den Netzbezug%s." % ("; mit Sonne oder Speicher dürfen die Blöcke darüber liegen" if most > 0.05 or gives else "") if drawn else " Die Leistungsgrenze von %s kW liegt weit über dem Plan." % _de(limit, 0)) + "</p>", 1)

    # the list: what is planned, in the order it starts
    def row(art, name, small, right="", below=""):
        return ('<div class="tl-r"><i class="c%s"></i><div class="tl-h"><div><b>%s</b><small>%s</small></div><div>%s<small>%s</small></div></div></div>' % (art, escape(name), small, right, below))
    if most > 0.05:
        spare = [h["ts"] for h in hours if h["pv"] - h["load"] > 0.3]
        out.append(row("s", "Sonne", "Überschuss " + _once(_spans(spare, now)) if spare else "kein Überschuss, das Haus braucht alles selbst", "%s kWh" % _de(sum(e for _, e in sun(hours, now))), "bis %s kW" % _de(most)))
    part = {h["ts"]: h["part"] for h in hours}
    amount = lambda art: sum(x * part[ts] for a, _, kw in stack if a == art for ts, x in kw.items())  # noqa: E731
    price = lambda art: "%s €" % _de(sum(x for m in money.values() for (a, _), x in m["teile"].items() if a == art), 2)  # noqa: E731
    used, heat = set(), next((la["name"] for la in lanes if la.get("saeulen")), "Heizung")
    store = lanes[0]["name"] if plan.get("speicher_pegel") else None
    for r in rows:
        name = r["name"]
        dev = store if name.startswith("Speicher") else heat if name == "Vorheizen" else ACTION.get(name) or (name[:-6] if name.endswith(" laden") else name)
        la = info.get(dev) or {}
        used.add(dev)
        small = ('<span class="tl-on">läuft jetzt</span> · ' if r["jetzt"] else "") + escape(_once(r["zeit"]).replace("jetzt–", "bis ") + ("" if name == "Vorheizen" or not la.get("kurz") else " · " + la["kurz"]))
        if (saves or {}).get(dev, 0.0) >= 0.05:
            small += ' · <span class="tl-on">spart %s €</span>' % _de(saves[dev], 2)
        if name == "Vorheizen" and la.get("saeulen"):                    # the blocks show all of the heating
            extra = " (%s kWh%s)" % (_de(r["kwh"]), " zu %s ct" % _de(r["ct"]) if r.get("ct") is not None else "") if r.get("kwh") else ""
            out.append(row(1, dev, (small.replace("</span> · ", "</span> · vorheizen ") if r["jetzt"] else "vorheizen " + small) + extra, price(1), "%s kWh" % _de(amount(1))))
            continue
        title = name.replace("Speicher", store, 1) if dev == store and store else name
        kwh = (r.get("kwh") or 0) if dev == store or not la.get("art") else amount(la["art"]) if la["art"] != 6 or la.get("sonst") else 0
        out.append(row(la.get("art", 0), title, small, price(la["art"]) if kwh > 0.05 and la.get("art") else "", "%s kWh" % _de(kwh) if kwh > 0.05 else ""))
    if store and store not in used and info[store]["h"]:
        charge = any(k != 3 for _, k in info[store]["h"].values())
        out.append(row(5, store, escape("%s%s" % ("lädt · " if charge else "", info[store]["kurz"])), price(5) if charge else "", "%s kWh" % _de(amount(5)) if charge else ""))
        used.add(store)
    if sum(kw * part[ts] for ts, kw in gives.items()) > 0.05:
        out.append(row("5d", "%s versorgt das Haus" % store, escape(_once(_spans(sorted(gives), now))), "%s kWh" % _de(sum(kw * part[ts] for ts, kw in gives.items()))))
    if heat in info and info[heat].get("saeulen") and heat not in used:
        out.append(row(1, heat, "läuft nach Außentemperatur", price(1), "%s kWh" % _de(amount(1))))
    out.append(row(0, "übriges Haus", "laut Verbrauchsprognose", price(0), "%s kWh" % _de(amount(0))))
    buy, cost, sell, gain = (kosten.total(money, k) for k in ("bezug", "kosten", "lieferung", "erloes"))
    out.append(row("g", "Netzbezug gesamt", "im Schnitt %s ct je kWh" % _de(100 * cost / buy) if buy > 0.05 else "nicht nötig", "<b>%s €</b>" % _de(cost, 2), "%s kWh" % _de(buy)))
    if fixed > 0:
        share = fixed * (t1 - t0) / 86400
        out.append(row("g", "Grundgebühren", "anteilig für %d Stunden, auch ohne Verbrauch" % round((t1 - t0) / 3600), "%s €" % _de(share, 2)))
        out.append(row("g", "Kosten all-in", "Netzbezug und Grundgebühren, inkl. USt", "<b>%s €</b>" % _de(round(cost, 2) + round(share, 2), 2)))
    if sell > 0.05:
        out.append(row("s", "Einspeisung", "Erlös, geht von den Kosten ab", "%s €" % _de(gain, 2), "%s kWh" % _de(sell)))
    out.append('</div><p class="tl-n">Kosten je Gerät = Netzbezug zum %s der jeweiligen Stunde%s. %sLaufen mehrere Geräte zugleich, teilen sie sich den Netzbezug.%s</p>' % ("All-in-Preis" if allin else "Preis", "" if fixed > 0 else ", ohne Grundgebühr", "Was die Sonne oder der Speicher deckt, kostet hier nichts. " if most > 0.05 else "",
                                                                                                    " „Spart“ vergleicht mit sofortigem Einschalten, beim Warmwasser mit den üblichen Heizzeiten." if any(x >= 0.05 for x in (saves or {}).values()) else ""))
    total = sum((saves or {}).values())
    if total <= -0.05 and dear:
        out.append('<p class="tl-n"><b>Dieser Plan kostet %s € mehr als sofortiges Einschalten.</b> %s</p>' % (_de(-total, 2), escape(dear)))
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
            for yt in (12, height - 6) if x(h["ts"]) > x(now) + 50 else ():
                o.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (x(h["ts"]), yt, "morgen" if d.hour == 0 else d.strftime("%H:00")))
    for yt in (12, height - 6):
        o.append('<text x="%.1f" y="%d" style="fill:var(--ink)">%s</text>' % (x(now), yt, datetime.datetime.fromtimestamp(now).strftime("%H:%M")))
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
