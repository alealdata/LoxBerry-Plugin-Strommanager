"""Einstellungen, deren Wert der Miniserver kennt: Wallbox, Warmwasser, Arbeitszahl, Jahresmengen.

Nur Vorschläge für die Einstellungsseite, mit Begründung. Was nicht eindeutig ist, bleibt weg.
"""
import datetime

import loxone

MIN_KWH = 300.0                  # a year of energy below this says nothing about the efficiency


def _de(x, d=0):
    return ("%.*f" % (d, x)).replace(".", ",")


def suggest(controls, cfg, read, now):
    """read(control) -> {output: value}, raises LoxoneError. -> [{"key", "label", "alt", "neu", "einheit", "grund"}]"""
    out, cache = [], {}

    def value(c, name=""):
        if c["u"] not in cache:
            try:
                cache[c["u"]] = dict(read(c))
            except loxone.Denied:                                # no further tries, the Miniserver would lock out the LoxBerry
                raise
            except loxone.LoxoneError:
                cache[c["u"]] = {}
        return cache[c["u"]].get(name)

    def has(c, *words):
        return any(w in c["n"].lower() for w in words)

    def put(key, label, new, unit, why, digits=0):
        old = float(cfg.get(key) or 0)
        new = round(new, digits)
        if abs(old - new) >= 0.5 * 10 ** -digits:
            out.append({"key": key, "label": label, "alt": old, "neu": new, "einheit": unit, "grund": why})

    def source(key):
        parts = ((cfg.get("quellen") or {}).get(key) or {}).get("teile") or []
        return next((c for c in controls if len(parts) == 1 and c["ms"] == str(parts[0]["ms"]) and c["u"] == parts[0]["uuid"]), None)

    def years(c, this, last):
        """(this year, last year) in kWh"""
        f = (c.get("z") or [0, 1.0])[1]
        return tuple((value(c, k) or 0.0) * f for k in (this, last))

    power = [(value(c, "Tp") or 0.0, c) for c in controls if c["t"] == "Wallbox2"]
    if power:
        x, c = max(power, key=lambda p: p[0])
        if 1.3 <= x <= 22:                                       # target power: only known while a car is connected
            put("car_kw", "Ladeleistung der Wallbox", x, "kW", "Zielleistung von „%s“" % c["n"], 1)
    # hot water: set temperature, accepted only if the tank really gets that warm
    tank = source("ww")
    is_now = value(tank) if tank else None
    for c in controls if is_now is not None else []:
        x = value(c) if c["t"] in ("ValueSelector", "Slider", "UpDownAnalog") and c["e"].startswith("°") and c["r"] == tank["r"] and has(c, "einstellung", "soll") and not has(c, "patrone", "heizstab", "notprogramm", "vorlauf", "raum") else None
        if x is not None and 45 <= x <= 65 and x - 8 <= is_now <= x + 2 and x > float(cfg.get("ww_min") or 0):
            put("ww_max", "Warmwasser Solltemperatur", x, "°C", "„%s“, Speicher gerade %s °C" % (c["n"], _de(is_now, 1)))
            break
    # efficiency = heat meter / electricity meter over this and last year
    for key, src, label, lo, hi, water in (("ww_cop", "wwpower", "Arbeitszahl Warmwasser", 1.0, 5.0, True), ("heiz_cop", "wp1", "Arbeitszahl Heizung", 1.5, 7.0, False)):
        strom = source(src)
        heat = next((c for c in controls if c["t"] == "Meter" and c["e"].lower().startswith("kw") and has(c, "wärmemenge", "wärmezähler") and has(c, "warmwasser", "heißwasser", "brauchwasser", "boiler") == water), None)
        if not strom or not heat:
            continue
        a, b = sum(years(strom, "Ry", "Rly")), sum(years(heat, "Ry", "Rly"))
        if a >= MIN_KWH and b >= MIN_KWH and lo <= b / a <= hi:
            put(key, label, b / a, "", "„%s“ %s kWh Wärme aus %s kWh Strom" % (heat["n"], _de(b), _de(a)), 1)
    # amounts of a year for the bill
    grid = next((c for c in controls if c["t"] == "Meter" and c["s"] == "bidirectional" and has(c, "netz")), None)
    if grid:
        day = datetime.date.fromtimestamp(now)
        gone = day.timetuple().tm_yday - 0.5
        for key, label, a, b in (("rechnung_bezug_kwh", "Netzbezug im Jahr", "Ryc", "Rlyc"), ("rechnung_lieferung_kwh", "Lieferung im Jahr", "Ryd", "Rlyd")):
            this, last = years(grid, a, b)
            full = this * 365.0 / gone if gone >= 330 else last   # part of a year is misleading: winter and summer differ
            if full >= MIN_KWH:
                put(key, label, round(full, -2), "kWh", "Zähler „%s“, %s" % (grid["n"], "dieses Jahr hochgerechnet" if gone >= 330 else "letztes Jahr"), 0)
    return out
