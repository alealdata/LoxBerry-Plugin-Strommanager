"""Heizung absenken oder durchheizen: Was spart die Pause, was kostet das Wiederaufheizen?

Berechnung mit der gelernten Trägheit des Hauses (haus.py) und dem Strombedarf je °C (heizbedarf.py). Verglichen wird immer
bis zu dem Zeitpunkt, an dem das Haus wieder gleich warm ist. Eine Pause spart Wärmeverlust, weil das Haus kühler ist.
Beim Aufheizen muss die Wärmepumpe mehr leisten, der Vorlauf wird wärmer und die Arbeitszahl schlechter (COP_K je °C).
Wie stark der Vorlauf steigt, wird aus Vorlauf, Raum und Leistung gelernt; bis dahin gilt die Spanne VORLAUF.
Dazu kommen die Außentemperatur zur jeweiligen Stunde (nachts arbeitet eine Luft-Wärmepumpe schlechter) und der Strompreis.

Erfahrung: gemessene Tage mit langer Heizpause gegen Tage ohne, bei ähnlichem Wetter.
"""
import datetime
import math
from html import escape

import advisor
import haus
import heizung

COP_K = 0.025                            # efficiency lost per °C warmer flow, usual for heat pumps
VORLAUF = (0.1, 0.4)                     # flow above room temperature per °C the heating makes up for
MIN_VL = 60                              # samples of the flow temperature
KAUM = 0.03                              # less than this share of the electricity is no difference
AUFHEIZEN = (3, 6, 9, 12, 15, 24, 48, 72, 120)
MAX_H = 240
LANG, KURZ, MIN_TAGE = 6, 3, 8           # hours of a long and a short pause, days needed

VALUES = [
    ("absenkung_nacht", "Nachtabsenkung (1 spart, 0 unsicher, -1 lohnt sich nicht)", "", True),
    ("absenkung_nacht_kwh", "Nachtabsenkung Ersparnis je Nacht", "kWh", True),
    ("absenkung_ab_h", "Absenkung lohnt sich ab (0 = nicht absehbar)", "h", True),
    ("absenkung_text", "Absenkung Ergebnis", "", False),
]


def _de(x, d=1):
    return haus._de(x, d)


def remember(book, kw, flow, raum):
    """samples while the heat pump heats the house: [kW, flow above room]"""
    if kw is None or flow is None or raum is None or kw < 0.5 or not 0.5 <= flow - raum <= 30:
        return
    book.setdefault("vorlauf", []).append([round(kw, 2), round(flow - raum, 1)])
    del book["vorlauf"][:-600]


def slope(book, kh):
    """-> (low, high) flow above room per °C"""
    x = sorted(d / (kw / kh) for kw, d in book.get("vorlauf") or [])
    if len(x) < MIN_VL:
        return VORLAUF
    m = min(0.6, max(0.02, x[len(x) // 2]))
    return m, 1.5 * m


def compare(model, curve, hours, off, again, flow, luft, cap=None):
    """hours = [(°C outside, kWh PV, price row or None)] from the start of the pause; off, again = hours without heating and of reheating.
    -> {"kwh" saved, "basis" kWh the pause would have needed, "ct" saved or None, "k" cooler, "satt" warm again in time}"""
    kh, tau = curve["k"] / 24.0, model["tau"]
    rel = [heizung.cop_rel(a, luft) for a, _, _ in hours[:off + again]]
    mean = sum(rel) / len(rel)

    def need(dev, a, p):
        return max(0.0, kh * (curve["g"] + dev - a) - (model["pv"] * p + model["rest"]) * tau * kh)

    def electricity(kw, normal, r):
        return kw * (1 + COP_K * flow * max(0.0, kw - normal) / kh) * mean / r
    dev, low, a_kwh, b_kwh, a_ct, b_ct, basis = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
    priced = all(h[2] is not None for h in hours[:off + again])
    for i, (a, p, row) in enumerate(hours[:off + again]):
        normal, now = need(0.0, a, p), need(dev, a, p)
        kw = 0.0 if i < off else now + max(0.0, -dev) * kh * tau / (off + again - i)
        if cap:
            kw = min(kw, max(cap, now))
        dev += (kw - now) / (kh * tau)
        low = min(low, dev)
        x, y = electricity(normal, normal, rel[i]), electricity(kw, normal, rel[i])
        a_kwh, b_kwh, basis = a_kwh + x, b_kwh + y, basis + (x if i < off else 0.0)
        if priced:
            a_ct += x * advisor._eff(row, max(0.1, x))
            b_ct += y * advisor._eff(row, max(0.1, y))
    return {"kwh": a_kwh - b_kwh, "basis": basis, "ct": a_ct - b_ct if priced else None, "k": -low, "satt": dev > -0.05}


def best(model, curve, hours, off, flows, luft, cap=None, most=max(AUFHEIZEN)):
    """the best way to warm up again, with both ends of the flow temperature -> {"kwh": (least, most), "basis", "ct", "k", "again"} or None"""
    out = None
    for again in AUFHEIZEN:
        if off + again > len(hours) or again > most:
            break
        lo, hi = (compare(model, curve, hours, off, again, f, luft, cap) for f in (max(flows), min(flows)))
        if lo["satt"] and lo["basis"] > 0.5 and (out is None or lo["kwh"] + hi["kwh"] > sum(out["kwh"])):
            out = {"kwh": (lo["kwh"], hi["kwh"]), "basis": lo["basis"], "ct": None if lo["ct"] is None else (lo["ct"] + hi["ct"]) / 2, "k": lo["k"], "again": again}
    return out


def verdict(r):
    """1 saves for certain, -1 saves nothing worth mentioning or needs more, 0 not certain"""
    least, most = (x / r["basis"] for x in r["kwh"])
    return 1 if least > KAUM else -1 if most <= KAUM else 0


def _span(least, most):
    if most < 0.05:
        return "%s bis %s kWh mehr Strom" % (_de(abs(min(0.0, most))), _de(-least)) if least < -0.05 else "kein Unterschied beim Strom"
    if least > -0.05:
        return "%s bis %s kWh weniger Strom" % (_de(abs(max(0.0, least))), _de(most))
    return "zwischen %s kWh mehr und %s kWh weniger Strom" % (_de(-least), _de(most))


def experience(room, out, strom, model, curve):
    """measured days (noon to noon): electricity against the need, corrected for the heat the house took up or gave away.
    -> {"n" days with a long pause, "proz" difference to similar days, "genau" standard error} or None"""
    if not model or not curve:
        return None
    t, a, s, kh, days = haus._line(room), haus._line(out), haus._line(strom), curve["k"] / 24.0, []
    for start in range(min(s) // 24 * 24 + 12, max(s), 24) if s else []:
        span = range(start, start + 24)
        if start + 24 not in t or not all(i in t and i in a and i in s for i in span):
            continue
        need = sum(kh * max(0.0, curve["g"] + t[i] - model["ref"] - a[i]) for i in span)
        if need < 3:
            continue
        run = longest = 0
        for i in span:
            run = run + 1 if s[i] < 0.05 else 0
            longest = max(longest, run)
        days.append((longest, sum(a[i] for i in span) / 24, (sum(s[i] for i in span) - kh * model["tau"] * (t[start + 24] - t[start]) - need) / need * 100))
    diff = []
    for longest, temp, x in days:
        like = [y for n, b, y in days if n <= KURZ and abs(b - temp) <= 2]
        if longest >= LANG and len(like) >= 3:
            diff.append(x - sum(like) / len(like))
    if not diff:
        return {"n": 0, "proz": 0.0, "genau": 0.0}
    m = sum(diff) / len(diff)
    return {"n": len(diff), "proz": round(m, 1), "genau": round(math.sqrt(sum((x - m) ** 2 for x in diff) / max(1, len(diff) - 1) / len(diff)), 1)}


def compute(cfg, model, curve, temps, pv, rows, book, kw, now):
    """temps, pv = forecast from the current hour on; rows = {hour start: price row}. -> (values, [rows of the card], note)"""
    if not model or not curve or len(temps) < 24:
        return {}, [], ""
    first, luft = int(now // 3600) * 3600, bool(cfg.get("heiz_luft"))
    pv = (list(pv) + [0.0] * len(temps))[:len(temps)]
    hours = [(t, p, rows.get(first + i * 3600)) for i, (t, p) in enumerate(zip(temps, pv))]
    mean = sum(temps[:24]) / 24
    if curve["g"] - mean < 3:                                    # hardly any heating
        return {}, [], ""
    kh = curve["k"] / 24.0
    flows, cap = slope(book, kh), max(kw or 0.0, 1.5 * kh * (curve["g"] - min(temps))) or None
    v, out = {}, []

    def add(name, r, off):
        code, mid = verdict(r), sum(r["kwh"]) / 2
        text = "Kühlt um %s °C ab, danach %d Stunden aufheizen. " % (_de(r["k"]), r["again"])
        text += "Ergibt %s als Durchheizen; die Pause selbst spart zunächst %s kWh." % (_span(*r["kwh"]), _de(r["basis"])) if min(r["kwh"]) < -0.05 or max(r["kwh"]) >= 0.05 else "Kein Unterschied beim Strom."
        if r["ct"] is not None and abs(r["ct"]) >= 1:
            text += " Mit den aktuellen Preisen %s ct %s." % (_de(abs(r["ct"]), 0), "günstiger" if r["ct"] > 0 else "teurer")
        out.append({"name": name, "code": code, "kwh": mid, "text": text})
        return code, mid
    for name, begin, end in (("Nachts 22 bis 5 Uhr", 22, 5), ("Tagsüber 8 bis 16 Uhr", 8, 16)):
        start = next(i for i in range(24) if datetime.datetime.fromtimestamp(first + i * 3600).hour == begin)
        off = (end - begin) % 24
        r = best(model, curve, hours[start:], off, flows, luft, cap, 24 - off)       # warm again before the next pause
        if r:
            code, mid = add(name, r, off)
            if begin == 22:
                v["absenkung_nacht"], v["absenkung_nacht_kwh"] = code, round(mid, 1)
    steady = [(mean, 0.0, None)] * (MAX_H + max(AUFHEIZEN))       # longer absence: the weather stays as it is
    r = best(model, curve, steady, 48, flows, luft, cap, 24)
    if r:
        add("Zwei Tage weg", r, 48)
    v["absenkung_ab_h"] = next((n for n in list(range(6, 49, 6)) + list(range(72, MAX_H + 1, 24)) for r in [best(model, curve, steady, n, flows, luft, cap, max(24, n // 2))] if r and verdict(r) == 1), 0)
    if not out:
        return {}, [], ""
    n = v["absenkung_ab_h"]
    v["absenkung_text"] = {1: "Nachts absenken spart Strom.", 0: "Ob sich Absenken in der Nacht lohnt, ist noch unsicher.", -1: "Nachts absenken lohnt sich nicht."}.get(v.get("absenkung_nacht"), "")
    if v.get("absenkung_nacht") != 1:                              # otherwise the night itself is already a pause that saves
        v["absenkung_text"] = (v["absenkung_text"] + (" Sicher spart eine Pause erst ab etwa %s." % ("%d Stunden" % n if n <= 48 else "%d Tagen" % (n // 24)) if n else " Ab wann eine Pause sicher spart, lässt sich noch nicht sagen.")).strip()
    e, note = book.get("erfahrung") or {}, ""
    if e.get("n", 0) >= MIN_TAGE and abs(e["proz"]) > 2 * e["genau"]:
        note = "Gemessen: %d Tage mit langer Heizpause brauchten %s %% %s Strom als ähnliche Tage ohne." % (e["n"], _de(abs(e["proz"]), 0), "weniger" if e["proz"] < 0 else "mehr")
    else:
        note = "Die Messwerte allein sind noch nicht eindeutig (%d vergleichbare Tage mit langer Heizpause)." % e.get("n", 0)
    if len(book.get("vorlauf") or []) < MIN_VL:
        note += " Wie warm der Vorlauf beim Aufheizen wird, lernt das Plugin noch; daher die Spanne."
    return v, out, note


def html(items, text, note):
    if not items:
        return ""
    word = {1: "spart", 0: "unsicher", -1: "lohnt sich nicht"}
    return "".join('<div class="ab-r%s"><b>%s</b><span>%s</span><small>%s</small></div>' % (" good" if r["code"] == 1 else " bad" if r["code"] == -1 else "", escape(r["name"]), word[r["code"]], escape(r["text"])) for r in items) + '<p class="ab-p">%s %s</p>' % (escape(text), escape(note))


CSS = (".ab-r{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 12px;padding:12px 0;border-top:1px solid #3a3a3c}.ab-r:first-child{border-top:0;padding-top:0}.ab-r b{font-size:16px;font-weight:600}.ab-r span{color:#a5a5aa;white-space:nowrap}"
       ".ab-r.good span{color:#5fc043}.ab-r.bad span{color:#eba53c}.ab-r small{grid-column:1/3;font-size:13px;line-height:1.4;color:#a5a5aa}.ab-p{margin:6px 0 0;font-size:14px;line-height:1.45;color:#a5a5aa}")
