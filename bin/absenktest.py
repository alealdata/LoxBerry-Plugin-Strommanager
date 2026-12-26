"""Absenktest: Spart eine Nachtabsenkung in diesem Haus Strom? Gemessen statt gerechnet.

Einzelne Nächte streuen zu stark. Verglichen werden deshalb Blöcke von vier Tagen (22 bis 22 Uhr) mit und ohne Absenkung,
je vier Stück, in wechselnder Reihenfolge. Je Block zählt der Heizungsstrom gegen den Bedarf laut Kennlinie bei der
Raumtemperatur zu Beginn; Wärme, die das Haus mehr oder weniger gespeichert hat, und die Sonne sind herausgerechnet.
Das Plugin schaltet nichts: `absenktest_jetzt` = 1 sagt Loxone, wann abgesenkt werden soll. Ob wirklich pausiert wurde,
zeigt der Stromzähler; Blöcke ohne echte Pause zählen nicht.
"""
import datetime
import math

import haus

TAGE, JE_GRUPPE = 4, 4
BEGINN, ENDE = 22, 5                     # the pause at night
KALT = 5.0                               # so much colder than the heating limit, otherwise there is too little to measure
RESERVE = 0.5                            # °C above the minimum when a block starts
PAUSE_H, NAECHTE = 5, 3                  # hours without heating that make a pause, nights of a block that need one
MAX_BLOECKE = 20
FOLGE = (1, 0, 0, 1, 0, 1, 1, 0)

DEFAULTS = {"absenktest_enabled": False}
VALUES = [
    ("absenktest_jetzt", "Absenktest: Heizung jetzt absenken (1/0)", "", True),
    ("absenktest_block", "Absenktest: laufender Block (1 mit, 0 ohne Absenkung, -1 keiner)", "", True),
    ("absenktest_fertig_proz", "Absenktest Fortschritt", "%", True),
    ("absenktest_text", "Absenktest Stand", "", False),
]


def _hour(dt):
    return dt.toordinal() * 24 + dt.hour


def _need(model, curve, dev, a, p):
    kh = curve["k"] / 24.0
    return kh * max(0.0, curve["g"] + dev - a) - (model["pv"] * p + model["rest"]) * model["tau"] * kh


def _smooth(t, h):
    x = [t[i] for i in (h - 1, h, h + 1) if i in t]
    return sum(x) / len(x) if x else None


def evaluate(start, kind, room, out, strom, pv, model, curve):
    """start = hour number. -> {"proz": electricity against the need, "naechte": nights with a pause, "ok"} or None while data is missing"""
    t, a, s, p = room, out, strom, pv
    span, end = range(start, start + TAGE * 24), start + TAGE * 24
    if not s or max(s) < end - 1 or not t or max(t) < end:
        return None
    first, last = _smooth(t, start), _smooth(t, end)
    if first is None or last is None or not all(i in s and i in a for i in span):
        return {"proz": None, "naechte": 0, "ok": False}
    base = curve["b"] / 24.0
    need = sum(_need(model, curve, first - model["ref"], a[i], p.get(i, 0.0)) for i in span)
    scale = sum(curve["k"] / 24.0 * max(0.0, curve["g"] - a[i]) for i in span)
    if scale < 10:
        return {"proz": None, "naechte": 0, "ok": False}
    x = (sum(s[i] - base for i in span) - curve["k"] / 24.0 * model["tau"] * (last - first) - need) / scale * 100
    nights = sum(sum(s[start + d * 24 + h] - base < 0.05 for h in range((ENDE - BEGINN) % 24)) >= PAUSE_H for d in range(TAGE))
    return {"proz": round(x, 1), "naechte": nights, "ok": nights >= NAECHTE if kind else nights < NAECHTE}


def result(blocks):
    """-> {"proz" difference with/without (negative = the setback saves), "genau" standard error, "n": (with, without)}"""
    g = [[b["proz"] for b in blocks if b.get("ok") and b["art"] == k] for k in (1, 0)]
    n = tuple(len(x) for x in g)
    if min(n) < 2:
        return {"proz": None, "genau": None, "n": n}
    m = [sum(x) / len(x) for x in g]
    var = [sum((y - q) ** 2 for y in x) / (len(x) - 1) / len(x) for x, q in zip(g, m)]
    return {"proz": round(m[0] - m[1], 1), "genau": round(math.sqrt(sum(var)), 1), "n": n}


def verdict(r):
    d, e = r["proz"], 2 * r["genau"]
    if d < -e:
        return "Die Absenkung hat %s %% Strom gespart (±%s %%)." % (haus._de(-d, 0), haus._de(e, 0))
    if d > e:
        return "Die Absenkung hat %s %% mehr Strom gebraucht (±%s %%)." % (haus._de(d, 0), haus._de(e, 0))
    return "Kein sicherer Unterschied: gemessen %s %% mit einer Unsicherheit von ±%s %%." % (("+" if d > 0 else "") + haus._de(d, 0), haus._de(e, 0))


def step(cfg, book, model, curve, raum, temps, data, now):
    """moves the test on; data = (room, out, strom, pv) as {hour number: value}. -> values"""
    blocks = book.setdefault("bloecke", [])
    if not cfg.get("absenktest_enabled"):
        blocks[:] = [b for b in blocks if "ok" in b]                 # an unfinished block is worthless
        book["aus"] = True
        return {}
    if book.pop("aus", None) and book.get("fertig"):                 # switched on again after a finished test: a new one
        blocks[:] = []
        book.pop("fertig")
    dt = datetime.datetime.fromtimestamp(now)
    hour = _hour(dt)
    if model and curve:
        for b in blocks:
            if "ok" not in b and hour >= b["start"] + TAGE * 24:
                r = evaluate(b["start"], b["art"], *data, model, curve)
                if r:
                    b.update(r)
                elif hour > b["start"] + (TAGE + 4) * 24:             # the record never came
                    b.update(proz=None, naechte=0, ok=False)
    r = result(blocks)
    done = min(r["n"]) >= JE_GRUPPE
    book["fertig"] = done
    running = next((b for b in blocks if b["start"] <= hour < b["start"] + TAGE * 24), None)
    v = {"absenktest_jetzt": 0, "absenktest_block": -1, "absenktest_fertig_proz": round(100.0 * sum(min(JE_GRUPPE, x) for x in r["n"]) / (2 * JE_GRUPPE))}
    if done:
        v["absenktest_text"] = "Fertig. " + verdict(r)
        return v
    if not model or not curve:
        v["absenktest_text"] = "Wartet: Das Plugin muss erst lernen, wie das Haus auskühlt."
        return v
    why = ""
    if not running and dt.hour == BEGINN:
        mean = sum(temps[:24]) / len(temps[:24]) if len(temps) >= 24 else None
        if len(blocks) >= MAX_BLOECKE:
            why = "abgebrochen, zu viele Blöcke waren nicht auswertbar"
        elif mean is None or mean > curve["g"] - KALT:
            why = "es ist zu mild"
        elif raum is not None and raum < float(cfg["raum_min"]) + RESERVE:
            why = "die Räume sind zu kühl"
        else:
            # blocks that are measured or still wait for their record count; the group that is behind comes next
            n = [sum(b["art"] == k and b.get("ok", True) for b in blocks) for k in (1, 0)]
            kind = FOLGE[sum(n) % len(FOLGE)]
            if n[1 - kind] >= JE_GRUPPE or n[1 - kind] > n[kind] + 1:
                kind = 1 - kind
            running = {"start": hour, "art": kind}
            blocks.append(running)
        book["grund"] = why
    progress = "%d von %d Blöcken mit und %d von %d ohne Absenkung gemessen." % (min(r["n"][0], JE_GRUPPE), JE_GRUPPE, min(r["n"][1], JE_GRUPPE), JE_GRUPPE)
    if running:
        v["absenktest_block"] = running["art"]
        night = dt.hour >= BEGINN or dt.hour < ENDE
        v["absenktest_jetzt"] = int(bool(running["art"] and night and (raum is None or raum >= float(cfg["raum_min"]))))
        day = (hour - running["start"]) // 24 + 1
        v["absenktest_text"] = "Tag %d von %d %s Absenkung. %s" % (day, TAGE, "mit" if running["art"] else "ohne", progress)
    else:
        v["absenktest_text"] = "Nächster Block frühestens heute um %d Uhr%s. %s" % (BEGINN, ", zuletzt verschoben: " + book["grund"] if book.get("grund") else "", progress)
    if r["proz"] is not None:
        v["absenktest_text"] += " Zwischenstand: %s" % verdict(r)
    return v
