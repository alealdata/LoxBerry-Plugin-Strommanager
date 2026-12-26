"""Warmwasserspeicher als zweiter Energiespeicher.

Aus der Speichertemperatur wird der Wärmeinhalt über der Mindesttemperatur berechnet, aus den Temperaturverläufen der
letzten zwei Wochen der übliche Verbrauch gelernt. Damit wird der günstigste Heizfahrplan der Wärmepumpe bis zum Ende der
bekannten Preise gesucht (eigener PV-Überschuss kostet nur die entgangene Einspeisung). Die Mindesttemperatur geht immer vor.
Legionellenschutz und Sicherheitsabschaltung bleiben Sache der Heizung bzw. von Loxone.
"""
import datetime

import advisor
import fahrplan

DEFAULTS = {"ww_enabled": True, "ww_liter": 300.0, "ww_min": 45.0, "ww_max": 55.0, "ww_kw": 0.6, "ww_cop": 3.0, "ww_patrone_kw": 0.0}
FLOATS = {"ww_liter": (50, 5000), "ww_min": (20, 70), "ww_max": (25, 85), "ww_kw": (0.1, 30), "ww_cop": (1, 6), "ww_patrone_kw": (0, 30)}
WH_JE_LITER_K = 1.163
STEP = 0.1                       # K, grid of the optimisation
RATE_DEFAULT = 0.5               # K per hour until the real use is learned
MIN_TAGE = 3
KEEP = 21
KURZ_CT = 50.0                   # stopping before the minimum running time is over
KALT_CT = 200.0                  # one K below the minimum is worse than any price

VALUES = [
    ("ww_temp", "Warmwasser Temperatur", "°C", True),
    ("ww_fuellung_proz", "Warmwasser Speicherfüllung (Min. bis Max.)", "%", True),
    ("ww_kwh_je_grad", "Warmwasser Strom je °C Erwärmung", "kWh", True),
    ("ww_waerme_kwh", "Warmwasser nutzbare Wärme", "kWh", True),
    ("ww_aufnahme_kwh", "Warmwasser Strom bis voll (Wärmepumpe)", "kWh", True),
    ("ww_verbrauch_kwh", "Warmwasser Wärmebedarf pro Tag (gelernt)", "kWh", True),
    ("ww_prognose_24h_kwh", "Warmwasser Strombedarf nächste 24 h", "kWh", True),
    ("ww_prognose_morgen_kwh", "Warmwasser Strombedarf morgen", "kWh", True),
    ("ww_reicht_h", "Warmwasser reicht noch", "h", True),
    ("ww_leistung_kw", "Warmwasser Leistung jetzt", "kW", True),
    ("ww_heizen_jetzt", "Warmwasser jetzt aufheizen (1/0)", "", True),
    ("ww_solltemp", "Warmwasser Solltemperatur", "°C", True),
    ("ww_zeit", "Warmwasser beste Heizzeit", "", False),
    ("ww_strom_ct", "Warmwasser Strompreis im Plan", "ct/kWh", True),
    ("ww_patrone_freigabe", "E-Patrone lohnt sich mit Überschuss (1/0)", "", True),
]


def remember(store, temp, now):
    """one temperature per hour -> changed?"""
    if temp is None:
        return False
    dt = datetime.datetime.fromtimestamp(now)
    row = store.setdefault(dt.date().isoformat(), [None] * 24)
    if row[dt.hour] is not None:
        return False
    row[dt.hour] = round(temp, 1)
    for k in sorted(store)[:-KEEP]:
        store.pop(k)
    return True


def rate(store):
    """-> (K per hour lost by use and standby, days learned). Hours in which the temperature rises hide the use and are left out."""
    drops, hours, full = 0.0, 0, 0
    for _, row in sorted(store.items())[-14:]:
        if sum(t is not None for t in row) < 20:
            continue
        full += 1
        for a, b in zip(row, row[1:]):
            if a is not None and b is not None and b <= a + 0.2:
                drops, hours = drops + max(0.0, a - b), hours + 1
    if full < MIN_TAGE or not hours:
        return RATE_DEFAULT, full
    return min(5.0, max(0.05, drops / hours)), full


def per_degree(cfg):
    """kWh electric for 1 °C more in the tank: measured (cfg["ww_je_grad"], see wwtemp.py), otherwise from size and efficiency"""
    calc = float(cfg["ww_liter"]) * WH_JE_LITER_K / 1000 / float(cfg["ww_cop"])
    x = cfg.get("ww_je_grad")
    return x if x and calc / 3 <= x <= calc * 3 else calc


def plan(hours, temp, k_h, cfg, ran=None):
    """Heating starts only when the tank can take a whole run of the minimum length, except when the water gets too cold.
    k_h = °C lost per hour; a row with "ww_k" has its own forecast (see anwesenheit.py).
    ran = hours the heat pump is already heating by plan, None = off. -> ({hour start: kWh electric}, average ct/kWh or None)"""
    lo, hi, kw, m = float(cfg["ww_min"]), float(cfg["ww_max"]), float(cfg["ww_kw"]), fahrplan.least(cfg, "lauf_ww_h")
    per_k = per_degree(cfg)        # kWh electric per K
    n = max(10, int(round((hi - lo) / STEP)))
    price = [advisor._eff(h, kw) for h in hours]
    cheap = sorted(price)[:max(1, len(price) // 4)]
    later = advisor.AUTARK_CT if hours and "echt" in hours[0] else max(0.0, sum(cheap) / len(cheap))      # heat left over saves this price later
    m = min(m, max(1, int((hi - lo) / max(0.1, kw / per_k - k_h))))                   # a small tank is full before the minimum time is over

    def after(r, up, gain):
        """hours of the current run at the end of this hour (counted up to m); 0 = off"""
        return 0 if up <= 0 or up < gain - 1e-6 else min(m, r + 1)
    # state: hours of the current run, heat in the tank
    best = [[-later * per_k * STEP * s for s in range(n + 1)] for _ in range(m + 1)]
    choice = []
    for h, ct in zip(reversed(hours), reversed(price)):
        loss, gain = h.get("ww_k", k_h) * h["part"] / STEP, kw * h["part"] / per_k / STEP
        tight = h.get("platz") is not None and h["platz"] < kw - 0.05     # would raise the quarter-hour peak
        sunless = "echt" in h and h["pv"] <= h["load"]                  # self-sufficiency: the grid only keeps the minimum
        rows, acts = [], []
        for r in range(m + 1):
            row, act = [], []
            for s in range(n + 1):
                opts = []
                up_max = min(gain, n - s + loss)
                for up in (0.0, up_max) if up_max > 0 else (0.0,):
                    if up and r in (0, m) and (sunless or tight):
                        continue
                    if up and r == 0 and up < min(gain, 0.6 * n) - 1e-6:              # no start just to top up
                        continue
                    short = KURZ_CT if 0 < r < m and (not up or (up < gain - 1e-6 and r + 1 < m)) else 0.0
                    x = s + up - loss
                    miss = max(0.0, -x) * STEP
                    i = min(n, max(0.0, x))
                    a = int(i)
                    nxt = best[after(r, up, gain)]
                    rest = nxt[a] + (nxt[min(n, a + 1)] - nxt[a]) * (i - a)
                    opts.append((up * STEP * per_k * ct + miss * KALT_CT + short + rest, up))
                c, up = min(opts, key=lambda o: (round(o[0], 6), o[1]))
                row.append(c)
                act.append(up)
            rows.append(row)
            acts.append(act)
        best = rows
        choice.append(acts)
    choice.reverse()
    out, cost, s = {}, 0.0, (temp - lo) / STEP
    r = 0 if ran is None else min(m, max(1, int(round(ran))))
    for i, (h, ct, act) in enumerate(zip(hours, [advisor._eff(advisor.real(h), kw) for h in hours], choice)):
        gain, loss = kw * h["part"] / per_k / STEP, h.get("ww_k", k_h) * h["part"] / STEP
        up = act[r][int(round(min(n, max(0.0, s))))]
        if s < 0:                                                       # too cold: heat with everything until the minimum is reached
            up = gain
        elif i == 0 and ran is not None and ran < m:                    # just started: keep going
            up = max(0.0, min(gain, n - s + loss))
        if up > 0:
            out[h["ts"]] = up * STEP * per_k
            cost += out[h["ts"]] * ct
        r = after(r, up, gain)
        s = s + up - loss
    total = sum(out.values())
    return out, (cost / total if total > 0 else None)


def course(hours, temp, k_h, run, cfg):
    """expected temperature at the end of every hour -> [(ts, °C)]"""
    per_k = per_degree(cfg)
    out, t = [(hours[0]["ts"], temp)], temp
    for h in hours:
        t += run.get(h["ts"], 0.0) / per_k - h.get("ww_k", k_h) * h["part"]
        out.append((h["ts"] + 3600, round(t, 1)))
    return out


def later_ct(cfg, temp, store, hours):
    """price of the electricity for hot water when nothing is heated in this hour; None when full or not needed"""
    if temp is None or len(hours) < 4 or temp > float(cfg["ww_max"]) - 1:
        return None
    return plan(hours[1:], temp, rate(store)[0], cfg)[1]


def lasts(room, k_h, hours):
    """hours until the tank has fallen by `room` °C"""
    t = 0.0
    for h in hours:
        k = h.get("ww_k", k_h) * h["part"]
        if k >= room:
            return t + h["part"] * room / k if k > 0 else t
        room, t = room - k, t + h["part"]
    return t + room / max(0.05, k_h)


def compute(cfg, temp, power, store, hours, values, now, times=None, lauf=None, verlauf=None):
    """verlauf = list that takes the expected temperatures; hours = advisor.build_hours() or []; times = list that takes the planned hours. -> (values, tips)"""
    v, tips = {}, []
    if power is not None:
        v["ww_leistung_kw"] = round(power, 2)
    if temp is None:
        return v, tips
    lo, hi, cop = float(cfg["ww_min"]), float(cfg["ww_max"]), float(cfg["ww_cop"])
    kwh_k = float(cfg["ww_liter"]) * WH_JE_LITER_K / 1000
    k_h, learned = rate(store)
    v["ww_temp"] = round(temp, 1)
    v["ww_fuellung_proz"] = round(min(100.0, max(0.0, (temp - lo) / (hi - lo) * 100)))
    v["ww_waerme_kwh"] = round(max(0.0, temp - lo) * kwh_k, 1)
    v["ww_aufnahme_kwh"] = round(max(0.0, hi - temp) * per_degree(cfg), 1)
    v["ww_kwh_je_grad"] = round(per_degree(cfg), 3)
    v["ww_reicht_h"] = round(lasts(max(0.0, temp - lo), k_h, hours), 1)
    if learned >= MIN_TAGE:
        v["ww_verbrauch_kwh"] = round(k_h * 24 * kwh_k, 1)
    cold = temp < lo
    if len(hours) < 3:                                                  # no prices: only the minimum counts
        v["ww_heizen_jetzt"], v["ww_solltemp"] = int(cold), lo
        return v, tips
    run, ct = plan(hours, temp, k_h, cfg, fahrplan.running(lauf, "ww", now))
    if verlauf is not None:
        verlauf.extend(course(hours, temp, k_h, run, cfg))
    if times is not None:
        times.append(("Warmwasser heizen", list(run), {"kw": float(cfg["ww_kw"]), "kwh": sum(run.values()), "ct": ct}))
    on = hours[0]["ts"] in run and temp < hi
    full = values.get("last_stufe") == 2
    if on and full and not cold:
        on = False
    v["ww_heizen_jetzt"], v["ww_solltemp"] = int(on), hi if on else lo
    fahrplan.mark(lauf, "ww", on, now)
    v["ww_zeit"] = advisor.spans(run, now) if run else "voll genug"
    if ct is not None:
        v["ww_strom_ct"] = round(ct, 1)
    if cfg.get("ww_patrone_kw"):
        # heating element: 1 kWh of electricity = 1 kWh of heat, the heat pump needs only 1/COP of it at the best price
        v["ww_patrone_freigabe"] = int(temp < hi and not full and hours[0]["lieferung"] < min(h["bezug"] for h in hours) / cop and ("echt" not in hours[0] or hours[0]["pv"] > hours[0]["load"]))
    state = "Speicher %d °C, reicht noch rund %d h." % (round(temp), round(v["ww_reicht_h"]))
    if cold:
        tips.append({"titel": "Warmwasser: jetzt aufheizen", "aktiv": True, "art": "ww", "text": "Mit %d °C unter der Mindesttemperatur von %d °C." % (round(temp), lo)})
    elif on:
        tips.append({"titel": "Warmwasser: jetzt aufheizen", "aktiv": True, "art": "ww",
                     "text": "%s Heizzeit %s, im Schnitt %s/kWh Strom." % (state, v["ww_zeit"], advisor._ct(ct))})
    elif full and hours[0]["ts"] in run:
        tips.append({"titel": "Warmwasser: warten", "aktiv": False, "art": "ww", "text": state + " Die Bezugsgrenze ist gerade erreicht."})
    elif run:
        tips.append({"titel": "Warmwasser: später heizen", "aktiv": False, "art": "ww",
                     "text": "%s Heizzeit %s, im Schnitt %s/kWh Strom." % (state, v["ww_zeit"], advisor._ct(ct))})
    if v.get("ww_patrone_freigabe"):
        tips.append({"titel": "E-Patrone für PV-Überschuss freigeben", "aktiv": True, "art": "ww",
                     "text": "Einspeisen bringt gerade nur %s/kWh. Als Wärme im Speicher ist der Überschuss mehr wert." % advisor._ct(advisor.real(hours[0])["lieferung"])})
    return v, tips
