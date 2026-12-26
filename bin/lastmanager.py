"""Lastmanager: Bezugsgrenze, Viertelstunden-Spitzen und Leistungspreis.

Abgerechnet wird die höchste Viertelstunde im Monat. Das Plugin rechnet alle 5 Minuten und plant voraus (wieviel Leistung
haben die Autos und der Speicher in welcher Stunde); das schnelle Abschalten macht der Lastmanager-Baustein in Loxone.
"""
import datetime

DEFAULTS = {"limit_kw": 0.0, "power_tariff": False, "spitze_planen": True, "power_price_eur": 0.0}
FLOATS = {"limit_kw": (0, 200), "power_price_eur": (0, 100)}
WARN = 0.9
TAGE = 14

VALUES = [
    ("leistung_grenze_kw", "Max. Bezugsleistung", "kW", True),
    ("leistung_15min_kw", "Bezug laufende Viertelstunde (Mittel)", "kW", True),
    ("leistung_15min_prognose_kw", "Bezug laufende Viertelstunde (Erwartung)", "kW", True),
    ("leistung_frei_kw", "Freie Leistung bis zur Grenze", "kW", True),
    ("last_stufe", "Lastmanager (0 frei/1 knapp/2 reduzieren)", "", True),
    ("spitze_heute_kw", "Bezugsspitze heute", "kW", True),
    ("spitze_monat_kw", "Bezugsspitze Monat", "kW", True),
    ("spitze_monat_zeit", "Bezugsspitze Monat Zeitpunkt", "", False),
    ("spitze_prognose_heute_kw", "Erwartete Bezugsspitze Rest heute", "kW", True),
    ("spitze_prognose_morgen_kw", "Erwartete Bezugsspitze morgen", "kW", True),
    ("leistungspreis_eur_kw", "Leistungspreis je kW und Monat", "€", True),
    ("leistungskosten_monat_eur", "Leistungskosten Monat (Spitze × Preis)", "€", True),
]


def limit_of(cfg, sent):
    """own setting first, then the value sent by Loxone; None = no limit"""
    x = float(cfg.get("limit_kw") or 0) or (sent or 0)
    return x if x > 0 else None


def power_cost(kw, grid, mwst):
    """monthly cost of a peak in € incl. VAT. The new grid tariff bills at least leistung_min_kw and has a higher price above 10 kW."""
    kw = max(kw, float(grid.get("leistung_min_kw") or 0))
    a, b = grid.get("leistung_eur_kw") or 0, grid.get("leistung_ueber10_eur_kw")
    net = kw * a if not b else min(kw, 10) * a + max(0.0, kw - 10) * b
    return net * (1 + mwst / 100.0)


def quarter(state, grid_now, now):
    """running quarter hour -> (mean so far, expected mean at its end, kW that may be added for the rest at limit L as function)"""
    q = state.get("q")
    start = int(now) // 900 * 900
    if grid_now is None:
        return None
    kwh, sek = (q["kwh"], q["sek"]) if q and q["start"] == start else (0.0, 0.0)
    rest = max(30.0, start + 900 - now) / 3600.0
    done = max(0.0, 0.25 - rest)
    if sek > 0 and done > 0:
        kwh = kwh / (sek / 3600.0) * done                 # fill unmeasured seconds with the mean
    else:
        kwh = max(0.0, grid_now) * done
    return {"mittel": kwh / done if done > 0.01 else max(0.0, grid_now), "erwartet": (kwh + max(0.0, grid_now) * rest) / 0.25,
            "frei": lambda limit: (limit * 0.25 - kwh) / rest - grid_now}


def peaks(history, totals, today):
    """[(date, kW, measured?)] of the last 30 days; before the measurement started: highest hour of consumption minus PV"""
    out = []
    for i in range(30, 0, -1):
        d = (today - datetime.timedelta(days=i)).isoformat()
        s = (totals.get(d) or {}).get("spitze")
        if s:
            out.append((d, float(s[0]), True))
            continue
        e = history.get(d) or {}
        if len(e.get("load") or []) == 24 and (e.get("n") or 0) >= 200:
            pv = e.get("pv") or [0.0] * 24
            out.append((d, round(max(max(0.0, x - y) for x, y in zip(e["load"], pv)), 2), False))
    return out


def quarter_factor(history, totals):
    """How much higher the quarter-hour peak is than the best full hour (learned from measured days)"""
    r = []
    for d, t in sorted(totals.items())[-TAGE - 1:]:
        b = (history.get(d) or {}).get("bezug")
        if t.get("spitze") and b and max(b) > 0.3:
            r.append(t["spitze"][0] / max(b))
    return min(2.0, max(1.0, sum(r) / len(r))) if len(r) >= 5 else 1.15


def expected_peak(base, pv, cars, peak_ratio, factor, limit=None):
    """base/pv = hourly kWh of the part of the day still to come, cars = planned charging kW per hour.
    peak_ratio: the mean hourly profile is flatter than a real day; this lifts it to a typical daily maximum.
    Charging gives way when the limit is reached (Loxone reduces it), the rest of the house does not."""
    best = 0.0
    for i, b in enumerate(base):
        net = max(0.0, b * peak_ratio - ((pv[i] or 0.0) if pv else 0.0))
        house = net * factor
        both = house + (cars[i] if cars else 0.0)
        best = max(best, house, both if limit is None else min(both, limit))
    return best


def compute(cfg, limit, state, grid_now, history, totals, hours, pv_hours, car_kw, peak_ratio, grid, now):
    """hours = consumption result with 48 "base" values or None; car_kw = {hour start: kW}. -> (values, tips, peaks)"""
    v, tips = {}, []
    dt = datetime.datetime.fromtimestamp(now)
    today, h = dt.date(), dt.hour
    q = quarter(state, grid_now, now)
    if limit:
        v["leistung_grenze_kw"] = round(limit, 2)
    if q:
        v["leistung_15min_kw"], v["leistung_15min_prognose_kw"] = round(q["mittel"], 2), round(q["erwartet"], 2)
        if limit:
            v["leistung_frei_kw"] = round(q["frei"](limit), 2)
            v["last_stufe"] = 2 if q["erwartet"] > limit else 1 if q["erwartet"] > limit * WARN else 0
    t = totals.get(today.isoformat()) or {}
    if t.get("spitze"):
        v["spitze_heute_kw"] = t["spitze"][0]
    month = [(x["spitze"][0], d, x["spitze"][1]) for d, x in totals.items() if d[:7] == today.isoformat()[:7] and x.get("spitze")]
    if month:
        kw, d, hm = max(month)
        v["spitze_monat_kw"], v["spitze_monat_zeit"] = kw, "%s.%s. %s" % (d[8:], d[5:7], hm)
    if grid and (grid.get("leistung_eur_kw") or 0) > 0:
        v["leistungspreis_eur_kw"] = round(grid["leistung_eur_kw"], 2)
        if month:
            v["leistungskosten_monat_eur"] = round(power_cost(v["spitze_monat_kw"], grid, float(cfg.get("bezug_mwst_pct") or 0)), 2)
    if hours:
        f = quarter_factor(history, totals)
        t0 = int(datetime.datetime(today.year, today.month, today.day).timestamp())
        cars = [float(car_kw.get(t0 + i * 3600, 0.0)) for i in range(48)]
        pv = pv_hours or [0.0] * 48
        v["spitze_prognose_heute_kw"] = round(expected_peak(hours["base"][h:24], pv[h:24], cars[h:24], peak_ratio, f, limit), 1)
        v["spitze_prognose_morgen_kw"] = round(expected_peak(hours["base"][24:], pv[24:], cars[24:], peak_ratio, f, limit), 1)

    def kw(x):
        return ("%.1f kW" % x).replace(".", ",").replace("-", "−")
    if limit and q and v["last_stufe"] == 2:
        tips.append({"titel": "Jetzt Leistung reduzieren", "aktiv": True, "art": "warnung",
                     "text": "Diese Viertelstunde läuft auf %s hinaus, erlaubt sind %s. %s" % (kw(q["erwartet"]), kw(limit), "Rund %s weniger halten die Grenze." % kw(max(0.1, -v["leistung_frei_kw"])) if -v["leistung_frei_kw"] <= max(0.0, grid_now or 0.0)
                                                                                                    else "Sie ist nicht mehr zu halten; weniger Bezug hilft der nächsten Viertelstunde.")})
    elif limit and q and v["last_stufe"] == 1:
        tips.append({"titel": "Bezugsgrenze fast erreicht", "aktiv": True, "art": "last",
                     "text": "Erwartet %s von %s. Jetzt nichts Großes dazuschalten." % (kw(q["erwartet"]), kw(limit))})
    elif limit and max(v.get("spitze_prognose_heute_kw", 0), v.get("spitze_prognose_morgen_kw", 0)) > limit:
        when = "heute" if v["spitze_prognose_heute_kw"] > limit else "morgen"
        tips.append({"titel": "Spitze %s über der Grenze möglich" % when, "aktiv": False, "art": "last",
                     "text": "Erwartet bis zu %s, erlaubt sind %s. Große Verbraucher nicht gleichzeitig laufen lassen." % (kw(v["spitze_prognose_%s_kw" % when]), kw(limit))})
    return v, tips, peaks(history, totals, today)
