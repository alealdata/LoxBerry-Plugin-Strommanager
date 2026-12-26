"""Peak Shaving: wie weit lässt sich die höchste Viertelstunde eines Monats senken?

Der Leistungspreis zählt die höchste Viertelstunde des ganzen Monats. Eine Grenze, die an einem einzigen Tag nicht hält, bringt
wenig. Darum wird der Speicher Stunde für Stunde über alle Tage gerechnet und die kleinste Grenze gesucht, die überall hält:
- die nächsten Tage mit Temperaturvorhersage (Heizung laut Kennlinie) und PV-Prognose,
- danach die gemessenen Tage der letzten zwei Monate, umgerechnet auf Temperatur und Sonnenstand des Monats,
- dazu zwei kalte, trübe Tage, wie sie in diesem Monat üblich sind.
Kostenoptimiert lädt der Speicher unter der Grenze aus dem Netz nach. Bei max. Autarkie füllt ihn nur die Sonne, er versorgt
das Haus und hält nur zurück, was die Spitzen der nächsten 24 Stunden brauchen.
Einmal am Tag gerechnet; mit jedem Tag kommen neue Messwerte dazu.
"""
import datetime
import math
from html import escape

import anwesenheit
import consumption
import heizbedarf
import peak

MONATE = ("Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember")
VORAUS = 3                      # months shown
MIN_TAGE = 7
ETA = 0.88
ABENDS = 18                     # from then on until the departure the cars usually can charge
FENSTER = 4                     # days within which the cars must get what they used, fewer when they may wait for less
MIN_LADE_KW = 1.4
STEP = 0.1
BREITE = 47.5

VALUES = [
    ("ps_monat_kw", "Peak Shaving Ziel diesen Monat", "kW", True),
    ("ps_folgemonat_kw", "Peak Shaving Ziel nächster Monat", "kW", True),
    ("ps_ohne_kw", "Peak Shaving Spitze ohne Speicher (Haus)", "kW", True),
    ("ps_monat_text", "Peak Shaving Monatsziel Begründung", "", False),
    ("ps_gehalten_proz", "Peak Shaving Grenze eingehalten (letzte 30 Tage)", "%", True),
]


def sun(day):
    """daily sunshine outside the atmosphere on a flat surface, only used as ratio"""
    n = day.timetuple().tm_yday
    d = math.radians(23.45) * math.sin(2 * math.pi * (284 + n) / 365)
    f = math.radians(BREITE)
    w = math.acos(max(-1.0, min(1.0, -math.tan(f) * math.tan(d))))
    return (1 + 0.033 * math.cos(2 * math.pi * n / 365)) * (math.cos(f) * math.cos(d) * math.sin(w) + w * math.sin(f) * math.sin(d))


def climate(temps):
    """{date: daily mean} of some years -> {"01": [mean of the month, usual coldest day]}"""
    by = {}
    for d, t in temps.items():
        by.setdefault(d[5:7], {}).setdefault(d[:4], []).append(t)
    out = {}
    for m, years in by.items():
        full = [x for x in years.values() if len(x) >= 20]
        if full:
            out[m] = [round(sum(sum(x) / len(x) for x in full) / len(full), 1), round(sum(min(x) for x in full) / len(full), 1)]
    return out


def heat_day(row, kwh, most):
    """hourly profile of the heat pump brought to another daily amount, never above its power"""
    s = sum(row)
    if kwh <= s:
        return [x * kwh / s if s else 0.0 for x in row]
    most = max(most, max(row), kwh / 24 + 0.01)
    room = [most - x for x in row]
    return [x + (kwh - s) * r / sum(room) for x, r in zip(row, room)]


def learn(history, heat_h, today, limit=None):
    """-> [{"d", "rest" (24 x kWh without cars and heating), "heiz", "pv", "auto" (kWh)}]"""
    names = consumption.usable(history, today.isoformat(), consumption.threshold(limit))
    out = []
    for (d, _, charge), base in zip(names, peak.house(history, today, limit)):
        pv, heat = history[d].get("pv") or [], heat_h.get(d) or [0.0] * 24
        if len(pv) != 24:
            continue
        heat = [min(a, b or 0.0) for a, b in zip(base, heat)]
        out.append({"d": d, "rest": [a - b for a, b in zip(base, heat)], "heiz": heat, "pv": [x or 0.0 for x in pv], "auto": sum(charge)})
    return out


def _mid(rows, key):
    return sum(sum(r[key]) if isinstance(r[key], list) else r[key] for r in rows) / len(rows)


def hard_day(rows):
    """a day with much demand: the profile of the house with the highest hour among the usual ones (not the very worst)"""
    x = sorted(rows, key=lambda r: max(r["rest"]))
    return x[int(len(x) * 0.8)]


def days_for(first, last, rows, curve, temps, clima, ahead, pv48, most, today):
    """the days a month is tested with -> [{"rest", "heiz", "pv", "auto", "art", "temp"}]"""
    out, busy, dark = [], hard_day(rows), sorted(rows, key=lambda r: sum(r["pv"]))[:max(1, len(rows) // 3)]
    dark = dark[len(dark) // 2]
    need = lambda t: heizbedarf.expected(curve, t) * curve.get("faktor", 1.0) if curve and t is not None else None  # noqa: E731
    cars, day = _mid(rows, "auto"), first
    while day <= last and day.isoformat() in ahead:                        # forecast
        t, i = ahead[day.isoformat()], (day - today).days
        pv = pv48[24 * i:24 * i + 24] if pv48 and i < 2 else []
        known = len(pv) == 24 and None not in pv
        out.append({"rest": busy["rest"], "heiz": heat_day(busy["heiz"], need(t), most) if curve else busy["heiz"], "pv": pv if known else dark["pv"],
                    "auto": cars, "art": "%s laut Vorhersage" % day.strftime("%d.%m."), "temp": t, "frei": anwesenheit.frei(day)})
        day += datetime.timedelta(days=1)
    if day > last:
        return out
    norm = clima.get("%02d" % first.month)
    known = [temps[r["d"]] for r in rows if temps.get(r["d"]) is not None]
    shift = norm[0] - sum(known) / len(known) if norm and known else 0.0
    mid = first.replace(day=15)
    light = lambda r: min(3.0, sun(mid) / sun(datetime.date.fromisoformat(r["d"])))  # noqa: E731
    for r in rows:
        t, heat = temps.get(r["d"]), r["heiz"]
        if curve and t is not None:
            heat = heat_day(heat, max(0.0, sum(heat) + need(t + shift) - need(t)), most)
        out.append({"rest": r["rest"], "heiz": heat, "pv": [x * light(r) for x in r["pv"]], "auto": r["auto"], "art": "ein Tag wie der %s.%s." % (r["d"][8:], r["d"][5:7]),
                    "temp": None if t is None else t + shift, "frei": anwesenheit.frei(r["d"])})
    if curve and norm:
        for _ in range(2):
            out.append({"rest": busy["rest"], "heiz": heat_day(busy["heiz"], need(norm[1]), most), "pv": [x * light(dark) for x in dark["pv"]], "auto": cars, "art": "ein kalter, trüber Tag", "temp": norm[1]})
    return out


def run(days, limit, usable, kw, factor, grid=True, shift=False, bis=7):
    """battery hour by hour with this limit -> (highest quarter hour from the grid, index of that day, power left for the cars per day in kWh)"""
    b, worst, where, free, later = usable / 2, 0.0, 0, [], 0.0
    due = [0.0] * 25
    if not grid:                                                            # self-sufficiency: what is not needed for peaks supplies the house
        due = [peak.above(a + b_ - c, (a + b_) * factor - c, limit) for d in days for a, b_, c in zip(d["rest"], d["heiz"], d["pv"])] + due
    for i, d in enumerate(days):
        left = 0.0
        for h in range(24):
            heat = d["heiz"][h] + later
            later = 0.0
            if shift:                                                       # the screed bridges a short pause of the heating
                over = (d["rest"][h] + heat) * factor - d["pv"][h] - limit
                if over > 0:
                    later = min(heat, over / factor, 2 * max(d["heiz"]) or 0.0)
                    heat -= later
            house = d["rest"][h] + heat
            mean, top = house - d["pv"][h], house * factor - d["pv"][h]
            need = peak.above(mean, top, limit)
            if need > 0:
                give = min(need, kw, b)
                b -= give
                if not grid:
                    b -= max(0.0, min(mean - give, kw - give, b - sum(due[24 * i + h + 1:24 * i + h + 25])))
                got = max(top - kw, limit) if give >= need - 1e-9 else min(top, max(top - kw, limit + (need - give) / 0.25))
            else:
                room = max(0.0, limit - max(top, 0.0))
                take = min(kw, (usable - b) / ETA, max(0.0, -mean, room - max(0.0, -mean) if grid and mean > 0 else 0.0))
                b += take * ETA
                got = max(0.0, top) + min(room, max(0.0, take - max(0.0, -mean)))
                if not grid and mean > 0:
                    b -= max(0.0, min(mean, kw, b - sum(due[24 * i + h + 1:24 * i + h + 25])))
                spare = room - max(0.0, take - max(0.0, -mean))
                if (h < (bis[1 if d.get("frei") else 0] if isinstance(bis, (tuple, list)) else bis) or h >= ABENDS) and spare >= MIN_LADE_KW:
                    left += spare
            if got > worst + 1e-9:
                worst, where = got, i
        free.append(left)
    return worst, where, free


def _cars(days, free, window):
    """index of the day up to which the cars do not get enough, or None"""
    n = min(window, len(days))
    for i in range(n - 1, len(days)):
        if sum(free[i - n + 1:i + 1]) < sum(d["auto"] for d in days[i - n + 1:i + 1]):
            return i
    return None


def lowest(days, usable, kw, factor, grid=True, shift=False, cars=False, window=FENSTER, bis=7):
    """-> (lowest limit in kW that holds on all days, what stands in the way of a lower one)"""
    top = max(max((a + b) * factor - c for a, b, c in zip(d["rest"], d["heiz"], d["pv"])) for d in days)

    def ok(n):
        worst, where, free = run(days, n * STEP, usable, kw, factor, grid, shift, bis)
        if worst > n * STEP + 0.05:
            return False, days[where]["art"], days[where]
        i = _cars(days, free, window) if cars else None
        return i is None, "das Laden der Autos", days[i or 0]
    lo, hi = 4, max(5, int(math.ceil(top / STEP)))                          # lo does not hold, hi does
    while cars and not ok(hi)[0] and hi < 400:
        lo, hi = hi, int(hi * 1.3) + 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if ok(mid)[0] else (mid, hi)
    _, why, day = ok(lo)
    return hi * STEP, why, day, max(0.0, top)


def compute(history, heat_h, temps, curve, clima, ahead, pv48, usable, kw, factor, most, today, limit=None, grid=True, cheap=True, spare=1e9, bis=7):
    """spare = kWh the cars may do without for some days (from their target down to the minimum level), bis = hour of the first departure or (workday, free day); grid = mode of operation: kostenoptimiert (True) or max. Autarkie; cheap = grid charging allowed at all; "andere" = limit in the other mode
    -> [{"monat" ("2027-01"), "kw", "haus", "heiz", "ohne", "grund", "temp", "heiz_kwh", "pv_kwh"}] for this and the next months, [] while learning"""
    rows = learn(history, heat_h, today, limit)
    if len(rows) < MIN_TAGE or usable <= 0:
        return []
    out, first = [], today
    window = min(FENSTER, 1 + int(spare / max(0.1, _mid(rows, "auto"))))
    for _ in range(VORAUS):
        nxt = (first.replace(day=1) + datetime.timedelta(days=32)).replace(day=1)
        days = days_for(first, nxt - datetime.timedelta(days=1), rows, curve, temps, clima, ahead, pv48, most or 0.0, today)
        size = usable * peak.NUTZEN                                         # nobody knows the peaks exactly
        here, there = grid and cheap, not grid and cheap
        house, why, day, top = lowest(days, size, kw, factor, here)
        both, why2, day2, _ = lowest(days, size, kw, factor, here, cars=True, window=window, bis=bis)
        if both > house + STEP / 2:
            why, day = why2, day2
        out.append({"monat": first.isoformat()[:7], "kw": round(both, 1), "haus": round(house, 1), "ohne": round(top, 1), "grund": why, "temp": None if day["temp"] is None else round(day["temp"], 1),
                    "heiz_kwh": round(sum(day["heiz"]), 1), "pv_kwh": round(sum(day["pv"]), 1),
                    "heiz": round(lowest(days, size, kw, factor, here, True)[0], 1) if curve else None,
                    "andere": round(both if here == there else lowest(days, size, kw, factor, there, cars=True, window=window, bis=bis)[0], 1)})
        first = nxt
    return out


def name(month):
    return "%s %s" % (MONATE[int(month[5:7]) - 1], month[:4])


def _de(x, n=1):
    return ("%.*f" % (n, x)).replace(".", ",").replace("-", "−")


def reason(m):
    if m["grund"].startswith("das Laden"):
        return "Tiefer geht es nicht, sonst werden die Autos nicht rechtzeitig voll (das Haus allein: %s kW)." % _de(m["haus"])
    return "Bestimmend ist %s%s: Heizung %s kWh, Sonne %s kWh." % (m["grund"] if m["grund"].startswith("ein") else "der " + m["grund"],
                                                                  "" if m["temp"] is None else " mit %s °C" % _de(m["temp"], 0), _de(m["heiz_kwh"], 0), _de(m["pv_kwh"], 0))


def gain_text(m):
    return " Das spart rund %s € beim Leistungspreis." % _de(m["eur"], 2) if (m.get("eur") or 0) >= 0.05 else ""


def explain(rows, mode):
    """why this month's limit is what it is, and what the other mode of operation would bring"""
    m, now = rows[0], mode == "autarkie"
    text = "%s: %s kW." % (name(m["monat"]), _de(m["ziel"]))
    if m["ziel"] > m["kw"] + 0.05:
        text += " So hoch war die Spitze diesen Monat schon, tiefer bringt erst der nächste Monat etwas."
    else:
        text += " " + reason(m) + gain_text(m)
    n = rows[1]
    text += " %s: %s kW. %s" % (name(n["monat"]), _de(n["ziel"]), reason(n) + gain_text(n))
    if n.get("heiz") is not None and n["heiz"] <= n["haus"] - 0.2 and not n["grund"].startswith("das Laden"):
        text += " Pausiert die Heizung in Spitzen kurz, sind %s kW möglich." % _de(n["heiz"])
    if abs(n["andere"] - n["kw"]) >= 0.15:
        gain = n["eur_andere"] - n["eur"]
        text += " Im Modus %s wären es im %s %s kW%s." % ("Kostenoptimiert" if now else "Max. Autarkie", MONATE[int(n["monat"][5:7]) - 1], _de(n["andere"]),
                                                      ", das %s %s €" % ("spart weitere" if gain > 0 else "kostet", _de(abs(gain), 2)) if abs(gain) >= 0.05 else "")
        if now:
            text += " Bei max. Autarkie lädt der Speicher nur mit Sonnenstrom."
    return text


def note(book, today, limit, totals):
    """what was aimed at and what was reached, day by day and per month"""
    tage, monate = book.setdefault("tage", {}), book.setdefault("monate", {})
    if limit:
        tage[today.isoformat()] = round(limit, 1)
        monate[today.isoformat()[:7]] = round(limit, 1)
    for part, n in ((tage, 62), (monate, 24)):
        for k in sorted(part)[:-n]:
            part.pop(k)
    done = [(totals[d]["spitze"][0], x) for d, x in sorted(tage.items())[-31:] if d < today.isoformat() and (totals.get(d) or {}).get("spitze")]
    return round(100.0 * sum(1 for a, b in done if a <= b + 0.2) / len(done)) if len(done) >= 3 else None


def table(rows, text=""):
    """months() with "ziel", "eur" -> html"""
    line = "".join('<tr><td>%s%s</td><td>%s kW</td><td>%s kW</td><td class="ok">%s</td></tr>'
                   % (MONATE[int(m["monat"][5:7]) - 1], "<small>bisher %s kW</small>" % _de(m["erreicht"]) if m.get("erreicht") else "", _de(m["ziel"]), _de(m["ohne"]),
                      _de(m["eur"], 2) + " €" if m.get("eur") else "–") for m in rows)
    return ('<table class="sv"><thead><tr><th>Monat</th><th>Grenze</th><th>ohne</th><th>spart</th></tr></thead><tbody>%s</tbody></table>'
            '<p class="svn">%s Ohne = höchste Viertelstunde des Hauses ohne Speicher.</p>' % (line, escape(text)))
