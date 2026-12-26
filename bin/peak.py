"""Peak Shaving: der Speicher deckt Leistungsspitzen über einer Bezugsgrenze und teure Stunden ab.

Die Grenze ist fest eingestellt oder kommt für jeden Monat aus peakmonat.py. Autos füllt der Speicher nicht, sie laden besser langsamer. Das Plugin schaltet nichts. Es rechnet alle
5 Minuten; das schnelle Nachregeln macht Loxone mit ps_grenze_kw.
"""
import consumption
import lastmanager

DEFAULTS = {"peak_enabled": False, "peak_kw": 0.0}
FLOATS = {"peak_kw": (0, 200)}
MERKLICH = 0.3                  # kWh; a smaller reserve is not worth a word
NUTZEN = 0.8                    # part of the usable energy the peaks of one day may need
MODES = {0: "Kein Einsatz", 1: "Reserve für Spitzen halten", 2: "Leistungsspitze abdecken", 3: "Teure Stunde abdecken"}

VALUES = [
    ("ps_modus", "Peak Shaving (0 normal/1 Reserve halten/2 Spitze abdecken/3 teure Stunde)", "", True),
    ("ps_text", "Peak Shaving", "", False),
    ("ps_grenze_kw", "Peak Shaving Bezugsgrenze", "kW", True),
    ("ps_entladen_kw", "Peak Shaving Entladeleistung Speicher (Vorschlag)", "kW", True),
    ("ps_reserve_kwh", "Peak Shaving Reserve im Speicher", "kWh", True),
    ("ps_reserve_proz", "Peak Shaving Reserve als Ladestand", "%", True),
    ("ps_bedarf_kwh", "Peak Shaving erwarteter Bedarf", "kWh", True),
    ("ps_ersparnis_monat_eur", "Peak Shaving Ersparnis beim Leistungspreis je Monat", "€", True),
]


def _kw(x):
    return ("%.1f kW" % x).replace(".", ",")


def above(mean, top, limit):
    """energy above the limit within one hour, kWh: the mean of the hour, at least one quarter hour at its highest value"""
    return max(0.0, mean - limit, 0.25 * (top - limit))


def house(history, today, limit=None):
    """[24 x kWh] per complete day without the cars. Without a meter at the wallbox charging is recognised by its power; the
    hours next to it are only partly charging and count as usual hours."""
    out = []
    for d, base, charge in consumption.usable(history, today.isoformat(), consumption.threshold(limit)):
        if consumption.measured(history[d]):
            out.append(base)
            continue
        usual = sorted(base)[len(base) // 2]
        near = [any(charge[max(0, i - 1):i + 2]) for i in range(24)]
        out.append([min(b, usual) if n and not c else b for b, n, c in zip(base, near, charge)])
    return out


def saving(top, limit, grid, mwst):
    """€ per month that a lower quarter-hour peak saves"""
    return max(0.0, lastmanager.power_cost(top, grid, mwst) - lastmanager.power_cost(min(top, limit), grid, mwst)) if grid else 0.0


def live(cfg, values, plan, size):
    """state of this moment from the measured power -> values; plan["ps"]["modus"] is set for steuerung.py"""
    ps, g = plan.get("ps"), values.get
    if not ps:
        return {"ps_modus": 0, "ps_text": "Kein Peak Shaving: es fehlen Preise, Verbrauchsprognose oder der Ladestand des Speichers."}
    low, soc, most = float(cfg.get("battery_min_soc", 20)), g("batterie_soc"), float(cfg.get("battery_kw", 5))
    v = {"ps_grenze_kw": round(ps["kw"], 1), "ps_reserve_kwh": round(ps["reserve"], 1), "ps_bedarf_kwh": round(ps["bedarf"], 1),
         "ps_reserve_proz": min(100, int(round(low + ps["reserve"] / size * 100)))}
    mode, out = 0, 0.0
    if g("daten_ok") and soc is not None and g("bezug_w") is not None:
        demand = max(0.0, (g("bezug_w") - (g("einspeisung_w") or 0) - min(0.0, g("batterie_w") or 0)) / 1000.0)      # what the battery delivers already counts too
        car = max(0.0, g("autos_kw") or 0.0)
        house, over = max(0.0, demand - car), demand - ps["kw"]
        full = soc > low + 0.5
        if over > 0.1 and full and house > 0.1:
            mode, out = 2, min(over, house, most)
        elif g("speicher_modus") in (1, 2):
            mode = int(ps["reserve"] >= MERKLICH)
        elif ps["reserve"] >= MERKLICH and soc <= v["ps_reserve_proz"] + 0.5:
            mode = 1
        elif full:
            mode, out = 3 if ps["teuer_jetzt"] and house > 0.1 else 0, min(house, most)
        ps["auto"] = over > 0.1 and over > house + 0.1
    else:
        over, full = 0.0, False
    v["ps_modus"], v["ps_entladen_kw"], ps["modus"] = mode, round(out, 1), mode
    text = {0: "Bezug unter %s." % _kw(ps["kw"]), 1: "%s bleiben für erwartete Leistungsspitzen im Speicher." % ("%.1f kWh" % ps["reserve"]).replace(".", ","),
            2: "Der Bedarf liegt %s über der Grenze von %s, der Speicher soll mit %s helfen." % (_kw(over), _kw(ps["kw"]), _kw(out)), 3: "Der Speicher ersetzt gerade teuren Netzstrom."}[mode]
    if over > 0.1 and mode != 2:
        text = "Der Bedarf liegt mit %s über der Grenze von %s%s." % (_kw(ps["kw"] + over), _kw(ps["kw"]), "" if full else ", der Speicher ist leer")
    if ps.get("auto"):
        text += " Zuerst das Laden der Autos drosseln, dafür ist der Speicher zu schade."
    if ps["kw"] > ps.get("ziel", ps["kw"]) + 0.1:
        text += " Heute sind bis %s geplant statt %s%s." % (_kw(ps["kw"]), _kw(ps["ziel"]), ", damit die Autos rechtzeitig voll werden" if ps.get("autos") else "")
    if ps["text"]:
        text += " Erwartet: " + ps["text"]
    if ps["teuer"]:
        text += " Teure Stunden aus dem Speicher: %s." % ps["teuer"]
    v["ps_text"] = text
    return v

