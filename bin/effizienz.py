"""Laufen Warmwasser und Heizung schlechter als sonst?

Mit Wärmezähler: Arbeitszahl der letzten 7 Tage (Wärme / Strom) gegen die eingestellte.
Ohne: Warmwasser gegen den eigenen Verbrauch der Wochen davor, Heizung gegen die Kennlinie nach Außentemperatur.
Die Zählerwerte kommen einmal am Tag aus der Aufzeichnung in Loxone. Es zählen nur ganze Tage.
"""
import datetime

TAGE, MIN_TAGE = 7, 5
SCHLECHT = 0.7                   # below this share of the usual efficiency
MEHR_WW, MEHR_WW_KWH = 1.5, 2.0    # hot water without heat meter: times the usual and at least this much more per day
MEHR_HEIZ = 25                   # % above the line
MIN_KWH = {"ww": 10.0, "heiz": 20.0}   # electricity of the week, below that nothing can be said

VALUES = [
    ("ww_cop_7t", "Warmwasser Arbeitszahl letzte 7 Tage", "", True),
    ("heiz_cop_7t", "Heizung Arbeitszahl letzte 7 Tage", "", True),
    ("effizienz_warnung", "Effizienz auffällig (0 nein, 1 Warmwasser, 2 Heizung, 3 beide)", "", True),
    ("effizienz_text", "Effizienz Hinweis", "", False),
]


def _de(x, d=1):
    return ("%.*f" % (d, x)).replace(".", ",")


def week(tage, today):
    """complete days of the last week -> {date: kWh}"""
    first = (today - datetime.timedelta(days=TAGE)).isoformat()
    return {d: x for d, x in (tage or {}).items() if first <= d < today.isoformat()}


def cop(strom, waerme, today, least):
    """-> (heat / electricity, kWh heat, kWh electricity) of the days both meters know, or None"""
    a, b = week(strom, today), week(waerme, today)
    days = [d for d in a if d in b]
    s, w = sum(a[d] for d in days), sum(b[d] for d in days)
    return (w / s, w, s) if len(days) >= MIN_TAGE and s >= least else None


def usual(tage, today):
    """median per day of the weeks before the last one"""
    a, b = (today - datetime.timedelta(days=60)).isoformat(), (today - datetime.timedelta(days=TAGE)).isoformat()
    x = sorted(y for d, y in (tage or {}).items() if a <= d < b)
    return x[len(x) // 2] if len(x) >= 21 else None


def compute(cfg, books, abw, today, names):
    """books = {"ww_strom", "ww_waerme", "heiz_strom", "heiz_waerme": {date: kWh}}; abw = % above the heating line, last week. -> (values, tips)"""
    v, tips, code = {}, [], 0
    for bit, kind, label, field in ((1, "ww", names["ww"], "ww_cop"), (2, "heiz", names["heiz"], "heiz_cop")):
        if not cfg.get("%s_enabled" % kind):
            continue
        strom, text = books.get(kind + "_strom") or {}, ""
        got = cop(strom, books.get(kind + "_waerme"), today, MIN_KWH[kind])
        if got:
            x, w, s = got
            v[kind + "_cop_7t"] = round(x, 2)
            if x < SCHLECHT * float(cfg.get(field) or 0):
                text = "In 7 Tagen %s kWh Wärme aus %s kWh Strom, das ist eine Arbeitszahl von %s statt %s." % (_de(w, 0), _de(s, 0), _de(x), _de(float(cfg[field])))
                text += " Weniger Wärme als Strom ist bei einer Wärmepumpe nicht möglich: Heizstab, Zirkulation und Wärmezähler prüfen." if x < 1 and float(cfg[field]) >= 1.5 else " Heizstab, Zirkulation und Einstellungen prüfen."
        elif kind == "ww":
            a, b = week(strom, today), usual(strom, today)
            mean = sum(a.values()) / len(a) if len(a) >= MIN_TAGE else None
            if mean is not None and b and mean > MEHR_WW * b and mean - b >= MEHR_WW_KWH:
                text = "In den letzten 7 Tagen %s kWh Strom am Tag, üblich sind %s kWh. Heizstab, Zirkulation und Solltemperatur prüfen." % (_de(mean), _de(b))
        if kind == "heiz" and not text and abw is not None and abw >= MEHR_HEIZ:
            text = "In den letzten 7 Tagen %d %% mehr Strom als bei diesem Wetter üblich. Vorlauftemperatur, Raumsollwerte und Lüften prüfen." % round(abw)
        if text:
            code += bit
            tips.append({"titel": "%s: läuft ineffizient" % label if got else "%s: braucht mehr Strom als sonst" % label, "text": text, "aktiv": True, "art": "warnung"})
    v["effizienz_warnung"], v["effizienz_text"] = code, " ".join("%s. %s" % (t["titel"], t["text"]) for t in tips)
    return v, tips
