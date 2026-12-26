"""Handlungsempfehlungen für Speicher, Autos und Geräte aus Preisen, PV-Prognose und Verbrauchsprognose.

Speicher: Für alle Stunden mit bekanntem Preis wird der günstigste Fahrplan berechnet (dynamische Programmierung über den
Ladestand) und mit dem normalen Eigenverbrauchsbetrieb verglichen. Nur wenn das mindestens MIN_VORTEIL_CT bringt, weicht
die Empfehlung vom Normalbetrieb ab. Das Plugin schaltet nichts, es liefert nur Werte.
Einheiten: kWh je Stunde und ct/kWh; Speicherinhalt = nutzbar abgegebene Energie.
"""
import datetime
import math

import fahrplan
import vehicles

DEFAULTS = {"advisor_enabled": True, "battery_kwh": 0.0, "battery_min_soc": 20.0, "battery_kw": 5.0, "battery_wear_ct": 3.0,
            "battery_grid_charge": True, "betriebsmodus": "kosten", "autarkie_min_soc": 40.0, "car_kw": 11.0, "car_ready": "07:00"}
FLOATS = {"battery_kwh": (0, 200), "battery_min_soc": (0, 90), "battery_kw": (0.5, 50), "battery_wear_ct": (0, 50), "car_kw": (1, 22), "autarkie_min_soc": (0, 100)}
AUTARK_CT = 100.0               # self-sufficiency: every kWh from the grid counts the same and is expensive, own sunshine is free
LADEN_ETA = 0.88                # grid -> battery -> house
STEP = 0.25                     # kWh grid of the optimisation
MIN_VORTEIL_CT = 10.0
GERAETE_KW = 2.0                # power kept free for the appliances
MIN_LADE_KW = 1.4               # 6 A, one phase
SPITZEN_H = 6                   # hours per day in which a peak quarter hour is expected
PEAK_CT = 100.0                 # peak shaving: a kWh above the limit is worse than any price difference
FEHLT_CT = 2000.0              # a kWh missing at the departure is worse than any price, also that of a higher peak
EINSPEISEN_AB_CT = 2.0          # feeding in first must pay at least this much more than storing, forecasts are never exact
RAT = {-1: "Kein Überschuss", 0: "Einspeisen", 1: "Speicher", 2: "Auto", 3: "Warmwasser"}
MODES = {0: "Normalbetrieb", 1: "Speicher halten", 2: "Speicher aus dem Netz laden", 3: "Zuerst einspeisen, Speicher später laden"}


def defs(names):
    out = [("speicher_modus", "Speicher-Empfehlung (0 normal/1 halten/2 Netzladen/3 zuerst einspeisen)", "", True),
           ("speicher_text", "Speicher-Empfehlung", "", False),
           ("speicher_netzladen_kwh", "Speicher Netzladen geplant", "kWh", True),
           ("speicher_vorteil_ct", "Speicher Vorteil gegenüber Normalbetrieb", "ct", True),
           ("geraete_jetzt", "Geräte jetzt einschalten (1/0)", "", True), ("geraete_zeit", "Beste Zeit für Geräte", "", False),
           ("eigenverbrauch_vorteil_ct", "Eigenverbrauch: Vorteil gegenüber Einspeisen", "ct/kWh", True),
           ("speicher_wert_ct", "Speicher: Wert von 1 kWh Überschuss", "ct/kWh", True),
           ("ueberschuss_rat", "Überschuss am besten in", "", False),
           ("ueberschuss_rat_nr", "Überschuss (-1 keiner/0 einspeisen/1 Speicher/2 Auto/3 Warmwasser)", "", True),
           ("spitze_plan_kw", "Geplante höchste Viertelstunde", "kW", True),
           ("laden_warnung", "Auto lädt teurer oder schneller als geplant (1/0)", "", True), ("laden_warnung_text", "Auto lädt teurer oder schneller: Hinweis", "", False)]
    for i in (1, 2):
        n = names.get(i) or "Auto %d" % i
        out += [("auto%d_laden_jetzt" % i, n + " jetzt laden (1/0)", "", True), ("auto%d_laden_zeit" % i, n + " beste Ladezeit", "", False),
                ("auto%d_laden_kw" % i, n + " Ladeleistung jetzt laut Plan", "kW", True), ("auto%d_laden_ct" % i, n + " Ladepreis im Plan", "ct/kWh", True),
                ("auto%d_abfahrt_proz" % i, n + " Ladestand zur Abfahrt laut Plan", "%", True)]
    return out


def build_hours(prices, pv, load, day_start, now):
    """Hours from now on with known price: [{"ts","part","bezug","lieferung","pv","load"}]. Stops at the first gap."""
    out = []
    for r in prices:
        i = (r["ts"] - day_start) // 3600
        if r["ts"] + 3600 <= now:
            continue
        if not 0 <= i < 48 or load is None or load[i] is None or (out and r["ts"] != out[-1]["ts"] + 3600):
            break
        out.append({"ts": r["ts"], "part": min(1.0, (r["ts"] + 3600 - now) / 3600.0), "bezug": r["bezug"], "lieferung": r["lieferung"],
                    "pv": (pv[i] if pv and pv[i] is not None else 0.0), "load": load[i]})
        out[-1].update({k: r[k] for k in ("netz", "abgaben") if k in r})
    return out


def autark(hours):
    """Hours for the mode "max. Autarkie": decisions follow the sunshine, the real prices stay in "echt" (they only break ties)"""
    return [dict(h, echt=(h["bezug"], h["lieferung"]), bezug=AUTARK_CT + 0.01 * h["bezug"], lieferung=0.0) for h in hours]


def real(h):
    return dict(h, bezug=h["echt"][0], lieferung=h["echt"][1]) if "echt" in h else h


def grid_need(need, soc, low, target):
    """the part of the need up to the minimum level `low`: this much has to be charged by the departure"""
    if soc is None or soc >= low or target <= soc:
        return 0.0 if soc is not None else need
    return need * (min(low, target) - soc) / (target - soc)


def _miss(h, out):
    """peak shaving: what is not covered in this hour"""
    return max(0.0, h.get("muss", 0.0) - out)


def _cost(grid, h):
    return grid * (h["bezug"] if grid > 0 else h["lieferung"])


def plan_battery(hours, stored, usable, kw, wear, grid_charge=True):
    """stored/usable in kWh above the reserve. -> (list of {"charge","discharge","grid_charge","wert"}, saving in ct)
    "wert" = what one kWh of surplus put into the battery in this hour saves later (ct), None when full"""
    n = max(1, int(round(usable / STEP)))
    step = usable / n
    start = min(n, max(0, int(round(stored / step))))
    # what is left at the end is worth a cheap purchase, otherwise the plan would always empty the battery
    cheap = sorted(h["bezug"] for h in hours)[:max(1, len(hours) // 4)]
    rest_value = max(0.0, sum(cheap) / len(cheap) * LADEN_ETA)

    def options(h, s):
        net = (h["load"] - h["pv"]) * h["part"]
        most = kw * h["part"]
        yield 0, _cost(net, h) + PEAK_CT * _miss(h, 0.0)
        room = min(n - s, int(most * LADEN_ETA / step + 1e-9))
        free = max(0.0, h["frei"] * h["part"]) + max(0.0, -net) if h.get("frei") is not None else None
        for k in range(1, room + 1):
            need = k * step / LADEN_ETA
            if free is not None and need > free + 1e-9:            # power limit of the grid connection
                break
            if not grid_charge and need > max(0.0, -net) + 1e-9:
                break
            yield k, _cost(net + need, h) + PEAK_CT * _miss(h, 0.0)
        if net > 0:
            for k in range(1, min(s, math.ceil(min(net, most) / step - 1e-9)) + 1):
                out = min(k * step, net, most)
                yield -k, _cost(net - out, h) + wear * out + PEAK_CT * _miss(h, out)

    best = [-rest_value * s * step for s in range(n + 1)]
    choice, later = [], []
    for h in reversed(hours):
        later.append(best)
        own = max(0.0, h["pv"] - h["load"]) * h["part"] + 1e-9
        now_best, now_choice = [], []
        for s in range(n + 1):
            # equal cost: as in normal operation, so use the battery or store the surplus; from the grid only when it pays
            c, k = min(((cost + best[s + k], k) for k, cost in options(h, s)), key=lambda x: (round(x[0], 6), -x[1] if 0 < x[1] * step / LADEN_ETA <= own else x[1]))
            now_best.append(c)
            now_choice.append(k)
        best = now_best
        choice.append(now_choice)
    choice.reverse()
    later.reverse()
    plan, s = [], start
    for h, ch, rest in zip(hours, choice, later):
        k, d = ch[s], min(4, n - s)
        net = (h["load"] - h["pv"]) * h["part"]
        need = k * step / LADEN_ETA if k > 0 else 0.0
        plan.append({"charge": need, "discharge": min(-k * step, max(net, 0.0)) if k < 0 else 0.0,
                     "grid_charge": max(0.0, need - max(0.0, -net)), "net": net, "soc": s * step,
                     "wert": (rest[s] - rest[s + d]) / (d * step) * LADEN_ETA if d else None})
        s += k
    # normal operation: surplus into the battery, demand out of the battery
    normal, b = 0.0, start * step
    for h in hours:
        net, most = (h["load"] - h["pv"]) * h["part"], kw * h["part"]
        if net < 0:
            x = min(-net, most, (usable - b) / LADEN_ETA)
            normal, b = normal + _cost(net + x, h) + PEAK_CT * _miss(h, 0.0), b + x * LADEN_ETA
        else:
            x = min(net, most, b)
            normal, b = normal + _cost(net - x, h) + wear * x + PEAK_CT * _miss(h, x), b - x
    normal -= rest_value * b
    return plan, normal - best[start]


def normal_run(hours, stored, usable, kw, hold=False):
    """battery in normal operation: surplus in, demand out -> same rows as plan_battery(); hold = keep what coming peaks need"""
    out, b, keep = [], min(stored, usable), [0.0]
    for h in reversed(hours[1:] if hold else []):
        sun = min(max(0.0, h["pv"] - h["load"]), kw) * h["part"] * LADEN_ETA
        keep.insert(0, min(usable, max(0.0, keep[0] + h.get("muss", 0.0) - sun)))
    for i, h in enumerate(hours):
        net, most, soc = (h["load"] - h["pv"]) * h["part"], kw * h["part"], b
        up = min(-net, most, (usable - b) / LADEN_ETA) if net < 0 else 0.0
        down = min(net, most, b) if net > 0 else 0.0
        if hold:
            down = min(down, max(h.get("muss", 0.0), b - keep[i]))
        b += up * LADEN_ETA - down
        out.append({"charge": up, "discharge": down, "grid_charge": 0.0, "soc": soc})
    return out

def reserve(hours, rows, usable):
    """energy the battery must keep after this hour for the coming peaks, less what the plan charges before them"""
    r = 0.0
    for h, p in list(zip(hours, rows))[:0:-1]:
        r = min(usable, max(0.0, r + h.get("muss", 0.0) - p["charge"] * LADEN_ETA))
    return r


def _follow(plan_out, hours, rows, soc, low, size):
    """level of the battery at the end of every hour and what it does meanwhile, for the timetable"""
    level = [(hours[0]["ts"], soc)]
    bars, b = {}, max(0.0, soc - low) / 100 * size
    for h, p in zip(hours, rows):
        b = max(0.0, b + p["charge"] * LADEN_ETA - p["discharge"])
        level.append((h["ts"] + 3600, min(100.0, min(soc, low) + b / size * 100 if b < 0.01 else low + b / size * 100)))
        part = max(0.05, h["part"])
        if p["charge"] > 0.1:
            bars[h["ts"]] = (round(p["charge"] / part, 1), 1 if p["grid_charge"] > p["charge"] / 2 else 2)
        elif p["discharge"] > 0.1:
            bars[h["ts"]] = (round(p["discharge"] / part, 1), 3)
    plan_out["speicher_h"], plan_out["speicher_pegel"] = bars, level


def _hm(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%H:%M")


def spans(stamps, now):
    """hour starts -> '22:00–02:00, 04:00–05:00' (tomorrow marked)"""
    out, stamps = [], sorted(stamps)
    today = datetime.date.fromtimestamp(now)
    i = 0
    while i < len(stamps):
        j = i
        while j + 1 < len(stamps) and stamps[j + 1] == stamps[j] + 3600:
            j += 1
        a = "jetzt" if stamps[i] <= now else _hm(stamps[i])
        if datetime.date.fromtimestamp(stamps[i]) > today:
            a = "morgen " + a
        out.append("%s–%s" % (a, _hm(stamps[j] + 3600)))
        i = j + 1
    return ", ".join(out)


def _eff(h, kw):
    """Average price of an extra load: own surplus only costs the lost feed-in"""
    own = min(kw, max(0.0, h["pv"] - h["load"]))
    return (own * h["lieferung"] + (kw - own) * h["bezug"]) / kw


def draw(h):
    """expected grid power of the house in the highest quarter of this hour, kW (negative = surplus)"""
    return min(max(h["load"], h.get("spitze", 0.0)) - h["pv"], h.get("kappe", 1e9))          # "kappe": peak shaving covers what is above


def plan_car(hours, need, kw, ready_ts, cap=None, used=None, least=1, ran=None, own=None):
    """cheapest hours before ready_ts within the power limit `cap`; `used` = {hour: kW} already planned; every run lasts at
    least `least` hours; own = {hour: kW} this car already gets (part of used); ran = hours the car is already charging by plan, None = off
    -> ({hour start: kW}, average ct, missing kWh)"""
    left, picked, cost, opts = need, {}, 0.0, {}
    for h in hours:
        if h["ts"] + 3600 > ready_ts or (h["part"] <= 0.2 and ran is None):
            continue
        x = dict(h, load=h["load"] + (used or {}).get(h["ts"], 0.0))
        mine = (own or {}).get(h["ts"], 0.0)
        p = kw - mine if cap is None else min(kw - mine, cap - draw(h) - (used or {}).get(h["ts"], 0.0))
        if p >= (0.2 if mine else MIN_LADE_KW):
            opts[h["ts"]] = (_eff(x, p), p, h["part"], _eff(real(x), p))
    first = hours[0]["ts"] if hours else None

    def take(seg):
        nonlocal left, cost
        full = sum(opts[t][1] * opts[t][2] for t in seg)
        share = min(1.0, left / full)                                   # less than a full run is needed: slower instead of shorter
        for t in seg:
            _, p, part, ct = opts[t]
            e = p * part * share
            picked[t] = max(0.0 if (own or {}).get(t) else MIN_LADE_KW, e / part)
            cost += e * ct
            left -= e
    if ran is not None and ran < least and first in opts:
        take([first])
    while left > 0.05:
        segs = []
        for t in opts:
            if t in picked:
                continue
            if least <= 1 or t - 3600 in picked or t + 3600 in picked or (t == first and ran is not None):
                segs.append([t])
            else:
                seg = [t + 3600 * m for m in range(least)]
                if all(m in opts and m not in picked for m in seg):
                    segs.append(seg)
        if not segs:
            if least <= 1:
                break
            least = 1                                                   # a full car matters more than the length of a run
            continue
        take(min(segs, key=lambda g: (round(sum(opts[t][0] * opts[t][1] * opts[t][2] for t in g) / sum(opts[t][1] * opts[t][2] for t in g), 6), g[0])))
    done = need - max(0.0, left)
    return picked, (cost / done if done > 0 else None), max(0.0, left)


def plan_cars(hours, needs, kw, ready_ts, cap, least=1, ran=None):
    """all cars one after the other, ready_ts = {car: departure} -> ({car: (picked, ct, left)}, {hour: kW}, cost in ct, highest grid draw)"""
    out, used, cost = {}, {}, 0.0
    for i, need in sorted(needs.items(), key=lambda x: x[1]):
        picked, ct, left = plan_car(hours, need, kw, ready_ts[i], cap, used, least, (ran or {}).get(i))
        out[i] = (picked, ct, left)
        for ts, p in picked.items():
            used[ts] = used.get(ts, 0.0) + p
        cost += (need - left) * (ct or 0.0) + left * FEHLT_CT
    top = max([max(0.0, draw(h) + used.get(h["ts"], 0.0)) for h in hours] or [0.0])
    return out, used, cost, top


def free_peak(hours, peak_now):
    """up to here the month costs nothing extra: peak already reached or needed by the house anyway"""
    return max([peak_now or 0.0, MIN_LADE_KW] + [draw(h) for h in hours])


def best_cap(hours, needs, kw, ready_ts, limit, peak_cost, peak_now, least=1, ran=None):
    """With a power price: is a higher monthly peak worth it? peak_cost(kW) = ct per month. -> power cap in kW (None = no limit)"""
    if not peak_cost or not needs:
        return limit
    free = free_peak(hours, peak_now)
    most = limit if limit else free + kw * len(needs)
    caps, c = [], free
    while c < most:
        caps.append(c)
        c += 1.0
    caps.append(most)

    def total(c):
        _, _, cost, top = plan_cars(hours, needs, kw, ready_ts, c, least, ran)
        return cost + peak_cost(max(free, min(c, top))) - peak_cost(free)
    return min((total(c), c) for c in caps)[1]


def _ct(x):
    return ("%.1f ct" % x).replace(".", ",").replace("-", "−")


def _kw(x):
    return ("%.1f kW" % x).replace(".", ",")


def _kwh(x):
    return ("%.1f kWh" % x).replace(".", ",")


def sun_in(hours, ts, k):
    return any(h["pv"] > h["load"] for h in hours if ts <= h["ts"] < ts + 3600 * k)


def compute(hours, soc, battery_kwh, cars, names, cfg, now, limit=None, peak_ct=0.0, peak_now=None, billed=True, lauf=None, shave=None):
    """shave = {"kw", "fest"}: grid power above this comes out of the battery; fest = set by the user, so the cars keep below it too.
    lauf = {load: time it was started by the plan}, for the minimum running times (is updated).
    billed = False: peak_ct is only used for planning, no limit for the load manager. limit = max. grid power in kW, peak_ct = price of the monthly peak (ct per kW, or a function kW -> ct), peak_now = peak already reached this month
    -> (values, [{"titel","text","aktiv"}], plan for steuerung.py)"""
    v, tips, plan_out = {}, [], {}
    if len(hours) < 3:
        return v, tips, plan_out
    ready = {i: vehicles.departure(cfg, i, now) for i in (1, 2)}
    target = {i: float(cars.get("auto%d_ziel_proz" % i) or cfg.get("recommend_soc_target") or 80) for i in (1, 2)}
    must = lambda i, x: grid_need(x, cars.get("soc_auto%d_proz" % i), vehicles.min_soc(cfg, i), target[i])  # noqa: E731
    kw = float(cfg.get("car_kw", 11))
    needs = {i: cars["auto%d_bedarf_kwh" % i] for i in (1, 2) if (cars.get("auto%d_bedarf_kwh" % i) or 0) >= 0.5 and cars.get("auto%d_zuhause" % i) != 0}
    whole, auto = dict(needs), cfg.get("betriebsmodus") == "autarkie"
    if auto:
        needs = {i: must(i, x) for i, x in needs.items()}
        needs = {i: x for i, x in needs.items() if x >= 0.5}
    if shave and (soc is None or not battery_kwh or battery_kwh <= 1):
        shave = None
    if shave:
        bkw = float(cfg.get("battery_kw", 5))
        hours = [dict(h, roh=draw(h), kappe=max(shave["kw"], draw(h) - bkw)) for h in hours]
        # once the peak costs money, what a car needs above its minimum level waits for the next nights instead of raising the peak
        waits = bool(billed and peak_ct and not shave["fest"])
        shave = dict(shave, haelt=shave["fest"] or waits)
        if shave["fest"]:
            limit = min(limit, shave["kw"]) if limit else shave["kw"]
        peak_now = max(peak_now or 0.0, shave["kw"])          # the month is planned with this limit anyway
    peak_cost = peak_ct if callable(peak_ct) else (lambda x: x * peak_ct) if peak_ct else None
    least = fahrplan.least(cfg, "lauf_auto_h")
    ran = {i: fahrplan.running(lauf, "auto%d" % i, now) for i in needs}
    if not billed or datetime.datetime.fromtimestamp(max(ready.values())).month != datetime.datetime.fromtimestamp(now).month:
        peak_now = shave["kw"] if shave else None            # nothing paid for the peak so far, or the night belongs to the next month
    rest = {}
    if shave and waits:
        rest = {i: x - must(i, x) for i, x in needs.items() if x - must(i, x) >= 0.5}
    first_need = {i: x - rest.get(i, 0.0) for i, x in needs.items() if x - rest.get(i, 0.0) >= 0.5}
    cap = best_cap(hours, first_need, kw, ready, limit, peak_cost, peak_now, least, ran)
    car_plan, used, _, top = plan_cars(hours, first_need, kw, ready, cap, least, ran)
    missing = {i: x[2] for i, x in car_plan.items()}                         # not even the minimum level can be reached
    if shave and waits:
        cap = max(shave["kw"], top)
        shave["kw"] = cap = limit = min(cap, limit) if limit else cap
        for i, x in sorted(rest.items(), key=lambda x: x[1]):
            a, ct_a, left_a = car_plan.get(i) or ({}, None, 0.0)
            b, ct_b, left_b = plan_car(hours, x, kw, ready[i], cap, used, least, ran.get(i), a)
            got_a, got_b = first_need.get(i, 0.0) - left_a, x - left_b
            for ts, p in b.items():
                used[ts] = used.get(ts, 0.0) + p
            car_plan[i] = ({ts: a.get(ts, 0.0) + b.get(ts, 0.0) for ts in {**a, **b}}, ((ct_a or 0.0) * got_a + (ct_b or 0.0) * got_b) / (got_a + got_b) if got_a + got_b > 0.05 else None, left_a + left_b)
        top = max([max(0.0, draw(h) + used.get(h["ts"], 0.0)) for h in hours])
    # power all other loads may use together with the house and the cars without a (dearer) higher peak
    room = limit
    if peak_cost:
        room = max(free_peak(hours, peak_now), top)
        room = min(room, limit) if limit else room
    if shave:
        top_kw = shave["kw"] if shave["haelt"] else max(shave["kw"], top, room if peak_cost else 0.0)
        high = {}                                                    # the highest quarter hour falls into one of the hours with much demand
        for h in sorted(hours, key=lambda h: -h["roh"]):
            high.setdefault(datetime.date.fromtimestamp(h["ts"]), []).append(h["ts"])
        high = {ts for x in high.values() for ts in x[:SPITZEN_H]}
        for h in hours:
            car, net = used.get(h["ts"], 0.0), h["load"] - h["pv"]
            over = h["roh"] + car - top_kw
            if over > 0.05:
                h["muss"] = min(max(0.0, net), bkw, max(0.0, net + car - top_kw, 0.25 * over if h["ts"] in high else 0.0)) * h["part"]
    k = min(len(hours), fahrplan.least(cfg, "lauf_geraete_h"))
    wins = [(sum(_eff(h, 1.0) for h in hours[a:a + k]) / k, hours[a]["ts"], all(room is None or room - draw(h) - used.get(h["ts"], 0.0) >= GERAETE_KW for h in hours[a:a + k]))
            for a in range(len(hours) - k + 1) if 6 <= datetime.datetime.fromtimestamp(hours[a]["ts"]).hour < 22]
    wins = [w for w in wins if w[2]] or wins
    dev = {min(wins)[1] + 3600 * a: GERAETE_KW for a in range(k)} if wins else {}
    busy = lambda h: draw(h) + used.get(h["ts"], 0.0) + dev.get(h["ts"], 0.0)  # noqa: E731
    charge = {}
    first = hours[0]
    plan_out["zeiten"] = []                                  # [(what to do, [hour starts])] for the price zones
    # what the cars would have to pay later when they do not get the surplus of this hour
    plan_out["auto_wert"] = {i: plan_car(hours[1:], x, kw, ready[i], cap)[1] for i, x in needs.items()}
    plan_out["auto_h"], plan_out["haus_kw"], plan_out["fertig"] = {i: x[0] for i, x in car_plan.items()}, {h["ts"]: draw(h) for h in hours}, ready
    plan_out.update(auto_kw=used, cap=cap if billed else limit, modus=0, netz_kw=max(0.0, used.get(first["ts"], 0.0) - max(0.0, first["pv"] - first["load"])))
    end = "bis " + ("Mitternacht" if _hm(hours[-1]["ts"] + 3600) == "00:00" else _hm(hours[-1]["ts"] + 3600))
    low = float(cfg.get("battery_min_soc", 20))
    done_rows, dear_h = [], []
    if auto and soc is not None and battery_kwh:
        v["speicher_modus"], v["speicher_vorteil_ct"], v["speicher_netzladen_kwh"] = 0, 0, 0.0
        plan_out["speicher_frei"] = soc < 98
        usable = max(1.0, battery_kwh * (100 - low) / 100)
        done_rows = normal_run(hours, battery_kwh * max(0.0, soc - low) / 100, usable, float(cfg.get("battery_kw", 5)), True)
        _follow(plan_out, hours, done_rows, soc, low, battery_kwh)
        v["speicher_text"] = "Der Speicher lädt nur mit Sonnenstrom und versorgt das Haus, solange er reicht."
        tips.append({"titel": MODES[0], "text": v["speicher_text"], "aktiv": False, "art": "speicher"})
    elif soc is not None and battery_kwh and battery_kwh > 1 and low < 100:
        usable, stored = battery_kwh * (100 - low) / 100, battery_kwh * max(0.0, soc - low) / 100
        bkw = float(cfg.get("battery_kw", 5))

        def battery(c):
            rows = hours if c is None else [dict(h, frei=c - max(0.0, busy(h))) for h in hours]
            return plan_battery(rows, stored, usable, bkw, float(cfg.get("battery_wear_ct", 3)), bool(cfg.get("battery_grid_charge", True)))
        plan, gain = battery(room)
        if peak_cost and cfg.get("battery_grid_charge", True):       # is a higher peak worth it for the battery?
            extra = lambda c: peak_cost(c) - peak_cost(room)  # noqa: E731
            most = min(room + bkw, limit) if limit else room + bkw
            tries = [room + bkw * x / 4 for x in (1, 2, 3)] + [most]
            if most > room + 0.1 and battery(most)[1] - gain > extra(min(most, room + 1)):
                c, (p2, g2) = max(((c, battery(c)) for c in tries if c <= most), key=lambda x: x[1][1] - extra(x[0]))
                if g2 - extra(c) > gain:
                    plan, gain, room = p2, g2 - extra(c), c
        if gain >= MIN_VORTEIL_CT:
            charge = {h["ts"]: p["charge"] / max(0.05, h["part"]) for h, p in zip(hours, plan) if p["grid_charge"] > 0}
        load_h = [h["ts"] for h, p in zip(hours, plan) if p["grid_charge"] > 0.2]
        hold_h = [h["ts"] for h, p in zip(hours, plan) if p["net"] > 0.1 and p["soc"] > 0.5 and p["discharge"] < 0.05 and p["charge"] == 0]
        feed_h = [h["ts"] for h, p in zip(hours, plan) if p["net"] < -0.3 and p["charge"] < 0.05 and usable - p["soc"] > 1 and p["wert"] is not None and h["lieferung"] >= p["wert"] + EINSPEISEN_AB_CT]
        plan_out["speicher_wert"] = plan[0]["wert"]
        usual = normal_run(hours, stored, usable, bkw)
        done_rows = plan if gain >= MIN_VORTEIL_CT else usual
        _follow(plan_out, hours, done_rows, soc, low, battery_kwh)
        gain_ct = gain - PEAK_CT * (sum(_miss(h, p["discharge"]) for h, p in zip(hours, usual)) - sum(_miss(h, p["discharge"]) for h, p in zip(hours, plan)))
        use_h = [(h["bezug"], h["ts"]) for h, p in zip(hours, plan) if p["discharge"] > 0.2]
        kwh = sum(p["grid_charge"] for p in plan)
        mode, worth = 0, gain >= MIN_VORTEIL_CT
        if worth:
            mode = 2 if hours[0]["ts"] in load_h else 1 if hours[0]["ts"] in hold_h else 3 if hours[0]["ts"] in feed_h else 0
        plan_out["modus"] = mode
        if mode == 1:
            plan_out["ziel_soc"] = soc
        elif mode == 2:
            m = 0
            while m + 1 < len(plan) and plan[m]["grid_charge"] > 0.2:
                m += 1
            plan_out["ziel_soc"] = low + plan[m]["soc"] / battery_kwh * 100
            plan_out["speicher_kw"] = plan[0]["charge"] / max(0.05, hours[0]["part"])
        if worth:
            plan_out["zeiten"] += [("Speicher aus dem Netz laden", load_h, {"kw": max(charge.values(), default=0.0), "kwh": kwh, "ct": sum(p["grid_charge"] * h["bezug"] for h, p in zip(hours, plan)) / kwh if kwh else None}), ("Speicher halten", hold_h), ("Überschuss einspeisen", feed_h), ("Speicher entladen", [t for _, t in use_h] if load_h or hold_h else [])]
        v["speicher_modus"], v["speicher_vorteil_ct"] = mode, round(gain_ct if worth else 0)
        v["speicher_netzladen_kwh"] = round(kwh if worth else 0, 1)
        parts = []
        if worth and load_h:
            parts.append("Aus dem Netz laden: %s (%s)." % (spans(load_h, now), _kwh(kwh)))
        if worth and hold_h:
            parts.append("Halten: %s." % spans(hold_h, now))
        if worth and feed_h:
            parts.append("Überschuss zuerst einspeisen: %s, danach den Speicher laden." % spans(feed_h, now))
        if worth and use_h and (load_h or hold_h):
            parts.append("Entladen zu den teuren Stunden: %s." % spans([t for _, t in use_h], now))
        if worth and parts:
            if gain_ct >= 1:
                parts.append("Vorteil %s rund %s." % (end, _ct(gain_ct) if gain_ct < 100 else ("%.2f €" % (gain_ct / 100)).replace(".", ",")))
            if gain - gain_ct > 1:
                parts.append("Damit reicht der Speicher für die erwarteten Leistungsspitzen.")
            dear_h = [t for _, t in use_h] if load_h or hold_h else []
        elif stored < 0.5 and not any(h["pv"] > h["load"] for h in hours):
            parts = ["Der Speicher ist leer und Netzladen lohnt sich %s nicht." % end]
        else:
            parts = ["Normalbetrieb ist %s am günstigsten." % end]
        v["speicher_text"] = " ".join(parts)
        tips.append({"titel": MODES[mode], "text": v["speicher_text"], "aktiv": mode > 0, "art": "speicher"})
    if shave and done_rows:
        due = [h["ts"] for h in hours if h.get("muss", 0.0) > 0.05]
        gone = {h["ts"]: _miss(h, p["discharge"]) for h, p in zip(hours, done_rows)}
        open_kwh, total_kwh, text = sum(gone.values()), sum(h.get("muss", 0.0) for h in hours), ""
        if due:
            text = "%s: ohne Speicher bis %s Bezug, mit Speicher höchstens %s." % (spans(due, now), _kw(max(h["roh"] + used.get(h["ts"], 0.0) for h in hours if h["ts"] in due)), _kw(top_kw))
            if open_kwh > 0.2:
                text = "%s: bis %s Bezug. Dem Speicher fehlen %s, um überall unter %s zu bleiben." % (spans(due, now), _kw(max(h["roh"] + used.get(h["ts"], 0.0) for h in hours if h["ts"] in due)), _kwh(open_kwh), _kw(top_kw))
            tips.append({"titel": "Leistungsspitzen %s" % ("abdecken" if open_kwh <= 0.2 else "nur teilweise gedeckt"), "text": text, "aktiv": due[0] <= now, "art": "peak"})
        for h in hours:                                              # not covered: the peak stays as high as it is
            if gone[h["ts"]] > 0.13:
                h.pop("kappe")
        plan_out["haus_kw"] = {h["ts"]: draw(h) for h in hours}
        plan_out["ps"] = {"ziel": shave["kw"], "autos": bool(used), "kw": top_kw, "fest": shave["fest"], "bedarf": total_kwh, "fehlt": open_kwh, "text": text, "stunden": due,
                          "reserve": reserve(hours, done_rows, battery_kwh * (100 - low) / 100), "teuer": spans(dear_h, now) if dear_h else "", "teuer_jetzt": hours[0]["ts"] in dear_h}
    for i in (1, 2):
        need, name = cars.get("auto%d_bedarf_kwh" % i), names.get(i) or "Auto %d" % i
        if need is None:
            continue
        away = cars.get("auto%d_zuhause" % i) == 0
        if need < 0.5 or away:
            v["auto%d_laden_jetzt" % i], v["auto%d_laden_kw" % i] = 0, 0.0
            v["auto%d_laden_zeit" % i] = "unterwegs" if away else "voll genug"
            tips.append({"titel": name + (": unterwegs" if away else ": kein Laden nötig"), "aktiv": False, "art": "auto",
                         "text": "Ladestand %d %%%s." % (cars.get("soc_auto%d_proz" % i, 0), ", Bedarf bis zum Ziel %s" % _kwh(need) if need >= 0.5 else "")})
            continue
        if i in whole and i not in needs:                             # self-sufficiency: full enough for the way, the rest waits for the sun
            v["auto%d_laden_jetzt" % i], v["auto%d_laden_kw" % i], v["auto%d_laden_zeit" % i] = 0, 0.0, "bei PV-Überschuss"
            tips.append({"titel": name + ": auf Sonnenstrom warten", "aktiv": False, "art": "auto",
                         "text": "Ladestand %d %%, Bedarf bis zum Ziel %s. Netzstrom gibt es erst unter %d %%." % (cars.get("soc_auto%d_proz" % i, 0), _kwh(need), vehicles.min_soc(cfg, i))})
            continue
        need = needs[i]
        picked, ct, left = car_plan[i]
        soc_i = cars.get("soc_auto%d_proz" % i)
        v["auto%d_abfahrt" % i] = _hm(ready[i])
        if soc_i is not None and whole[i] > 0:
            v["auto%d_abfahrt_proz" % i] = round(soc_i + (need - left) / whole[i] * max(0.0, target[i] - soc_i))
        if not picked:
            v["auto%d_laden_jetzt" % i], v["auto%d_laden_kw" % i] = 0, 0.0
            if cap is not None:
                tips.append({"titel": name + ": keine Leistung frei", "aktiv": False, "art": "auto", "text": "Die Bezugsgrenze von %s lässt bis %s kein Laden zu." % (_kw(cap), _hm(ready[i]))})
            continue
        on = min(picked) <= now
        plan_out["zeiten"].append((name + " laden", list(picked), {"kw": max(picked.values()), "kwh": need - left, "ct": ct}))
        v["auto%d_laden_jetzt" % i], v["auto%d_laden_zeit" % i], v["auto%d_laden_ct" % i] = int(on), spans(picked, now), round(ct, 1)
        v["auto%d_laden_kw" % i] = round(picked.get(first["ts"], 0.0), 1) if on else 0.0
        text = "%s: %s laden, im Schnitt %s/kWh." % (spans(picked, now), _kwh(need - left), _ct(ct))
        if cap is not None and need - left > 1 and max(picked.values()) < min(kw, need) - 0.3:
            text += (" Höchstens %s, damit die Viertelstundenspitze klein bleibt." if peak_cost and (not limit or cap < limit - 0.05) else " Höchstens %s wegen der Bezugsgrenze.") % _kw(max(picked.values()))
        if left > 0.5:
            late = missing.get(i, 0.0) if rest else left
            if late > 0.5:
                text += " Es fehlen noch %s%s – die Zeit bis %s reicht dafür nicht." % (_kwh(late), " bis %d %%" % vehicles.min_soc(cfg, i) if rest else "", _hm(ready[i]))
            else:
                text += " Bis zur Abfahrt um %s sind es rund %d %%, die übrigen %s folgen in den nächsten Nächten, damit die Monatsspitze bei %s bleibt." % (_hm(ready[i]), v.get("auto%d_abfahrt_proz" % i, 0), _kwh(left), _kw(shave["kw"]))
        if hours[-1]["ts"] + 3600 < ready[i]:
            text += " Die Preise für morgen fehlen noch (kommen am frühen Nachmittag)."
        tips.append({"titel": name + (": jetzt laden" if on else ": später laden"), "text": text, "aktiv": on, "art": "auto"})
    if wins:
        ts = min(wins)[1]
        ct = sum(_eff(real(h), 1.0) for h in hours if ts <= h["ts"] < ts + 3600 * k) / k
        plan_out["zeiten"].append(("Geräte einschalten", [ts + 3600 * a for a in range(k)], {"ct": ct}))
        v["geraete_zeit"], v["geraete_jetzt"] = spans([ts + 3600 * a for a in range(k)], now), int(ts <= now)
        tips.append({"titel": "Geräte: jetzt einschalten" if ts <= now else "Geräte: später einschalten", "aktiv": ts <= now, "art": "geraete",
                     "text": "Waschmaschine, Trockner und Geschirrspüler %s %s (%s/kWh)." % ("mit dem meisten Sonnenstrom" if auto and sun_in(hours, ts, k) else "am günstigsten", v["geraete_zeit"], _ct(ct))})
    sun = [(h["ts"], (h["pv"] - h["load"]) * h["part"]) for h in hours if h["pv"] - h["load"] > 0.3]
    if sun:
        tips.append({"titel": "PV-Überschuss erwartet", "aktiv": sun[0][0] <= now, "art": "ueberschuss",
                     "text": "%s rund %s. Der Energiemanager verteilt ihn auf Speicher, Autos und Geräte." % (spans([t for t, _ in sun], now), _kwh(sum(x for _, x in sun)))})
    neg = [h["ts"] for h in hours if real(h)["lieferung"] < 0 and h["pv"] > h["load"]]
    if neg:
        tips.append({"titel": "Einspeisen kostet Geld", "text": "%s ist der Lieferpreis negativ: Überschuss selbst verbrauchen oder speichern." % spans(neg, now).capitalize(),
                     "aktiv": neg[0] <= now, "art": "einspeisung"})
    for i in (1, 2):
        fahrplan.mark(lauf, "auto%d" % i, v.get("auto%d_laden_jetzt" % i) == 1, now)
    total = {h["ts"]: busy(h) + charge.get(h["ts"], 0.0) for h in hours}
    if room is not None:
        plan_out["grenze"] = room
        plan_out["platz"] = {ts: room - x for ts, x in total.items()}
    plan_out["last_kw"] = total
    return v, tips, plan_out


def charge_warning(values, names, hours, plan, now):
    """The cars draw expensive grid power outside the plan, or more than planned -> (values, tip or None)"""
    g, kw = values.get, values.get("autos_kw")
    v, none = {"laden_warnung": 0, "laden_warnung_text": "–"}, None
    if kw is None or not g("daten_ok") or not hours:
        return v, none
    house = (g("verbrauch_w") or 0) / 1000.0 - kw
    if kw < 1.0 or (g("pv_w") or 0) / 1000.0 - house > kw / 2:            # not charging, or mostly with own sunshine
        return v, none
    home = [i for i in (1, 2) if g("auto%d_zuhause" % i) != 0 and g("auto%d_laden_jetzt" % i) is not None]
    who = [2] if g("auto2_laedt") == 1 else [i for i in home if not (i == 2 and g("auto2_laedt") == 0)]
    name = (names.get(who[0]) or "Auto %d" % who[0]) if len(who) == 1 else "Ein Auto"
    price, room, grid = real(hours[0])["bezug"], plan.get("grenze"), (g("bezug_w") or 0) / 1000.0
    if any(g("auto%d_laden_jetzt" % i) for i in who):
        if room is None or grid <= room + 0.5:
            return v, none
        title, text = name + ": lädt schneller als geplant", "%s Netzbezug, geplant sind höchstens %s. Das treibt die höchste Viertelstunde nach oben." % (_kw(grid), _kw(room))
    else:
        later = [(g("auto%d_laden_ct" % i), i) for i in who if g("auto%d_laden_ct" % i) is not None]
        if later:
            ct, i = min(later)
            if price - ct < EINSPEISEN_AB_CT:
                return v, none
            save = (price - ct) * (g("auto%d_bedarf_kwh" % i) or 0) / 100
            title, text = name + ": lädt gerade zu teuer", "%s bei %s/kWh. Geplant ist %s um %s%s." % (_kw(kw), _ct(price), g("auto%d_laden_zeit" % i), _ct(ct), (", das spart rund %.2f €" % save).replace(".", ",") if save >= 0.05 else "")
        elif any(g("auto%d_laden_zeit" % i) == "bei PV-Überschuss" for i in who):
            title, text = name + ": lädt mit Netzstrom", "%s, obwohl der Plan auf Sonnenstrom wartet." % _kw(kw)
        else:
            return v, none
        if room is not None and grid > room + 0.5:
            text += " Der Netzbezug liegt mit %s über den geplanten %s." % (_kw(grid), _kw(room))
    return {"laden_warnung": 1, "laden_warnung_text": "%s. %s" % (title, text)}, {"titel": title, "text": text, "aktiv": True, "art": "warnung"}


def timetable(hours, plan, now):
    """The plan as list for the web page: what draws power from the grid when, and the highest quarter hour that results from it"""
    rows = []
    for x in plan.get("zeiten") or []:
        if len(x) > 2 and x[1]:
            rows.append(dict({"name": x[0], "von": min(x[1]), "zeit": spans(x[1], now), "jetzt": int(min(x[1]) <= now)},
                             **{k: round(y, 1) for k, y in x[2].items() if y is not None}))
    sun = [h["ts"] for h in hours if h["pv"] - h["load"] > 0.3]
    end = hours[-1]["ts"] + 3600
    return {"zeilen": sorted(rows, key=lambda r: r["von"]), "sonne": spans(sun, now) if sun else "", "bis": ("morgen " if datetime.date.fromtimestamp(end - 1) > datetime.date.fromtimestamp(now) else "") + _hm(end).replace("00:00", "24:00"),
            "spitze": round(max([0.0] + list((plan.get("last_kw") or {}).values())), 1)}


def weigh(hours, plan, names, water_ct, cfg, surplus=None):
    """surplus = is there any at the moment (measured)? None = as forecast. One kWh of surplus in this hour: where is it worth most? water_ct = price the hot water would cost later.
    -> (values, {"bezug", "lieferung", "vorteil", "zeilen": [{"name", "ct", "text", "art"}]})"""
    h, auto = real(hours[0]), cfg.get("betriebsmodus") == "autarkie"
    buy = [real(x)["bezug"] for x in hours[:24] if x["load"] > x["pv"]] or [h["bezug"]]
    mean = sum(buy) / len(buy)
    store = plan.get("speicher_wert")
    if auto and plan.get("speicher_frei"):
        store = mean * LADEN_ETA - float(cfg.get("battery_wear_ct", 3))
    rows = [{"nr": 0, "name": "Einspeisen", "ct": h["lieferung"], "text": "Erlös", "art": "einspeisung"}]
    if store is not None:
        rows.append({"nr": 1, "name": "Speicher laden", "ct": store, "text": "ersetzt später Netzstrom, nach Verlust und Abnutzung", "art": "speicher"})
    for i, ct in sorted((plan.get("auto_wert") or {}).items()):
        if ct is not None:
            rows.append({"nr": 2, "name": "%s laden" % (names.get(i) or "Auto %d" % i), "ct": ct, "text": "sonst später zu diesem Preis", "art": "auto"})
    if water_ct is not None:
        rows.append({"nr": 3, "name": "Warmwasser heizen", "ct": water_ct, "text": "sonst später zu diesem Preis", "art": "ww"})
    # feeding in must be clearly better, as in the plan of the battery
    best = max(rows, key=lambda r: ((r["nr"] > 0) if auto else 0, r["ct"] - (0 if r["nr"] else EINSPEISEN_AB_CT), r["nr"] > 0))
    if surplus is None:
        surplus = hours[0]["pv"] - hours[0]["load"] > 0.3
    nr = best["nr"] if surplus else -1
    rows.append({"nr": -1, "name": "Geräte jetzt einschalten", "ct": mean, "text": "spart Netzstrom der nächsten 24 Stunden", "art": "geraete"})
    v = {"eigenverbrauch_vorteil_ct": round(h["bezug"] - h["lieferung"], 1), "ueberschuss_rat": RAT[nr], "ueberschuss_rat_nr": nr}
    if store is not None:
        v["speicher_wert_ct"] = round(store, 1)
    rows = [dict(r, ct=round(r["ct"], 1), beste=int(r is best)) for r in sorted(rows, key=lambda r: (r["nr"] < 0, -r["ct"]))]     # appliances last: somebody has to switch them on
    return v, {"bezug": h["bezug"], "lieferung": h["lieferung"], "vorteil": v["eigenverbrauch_vorteil_ct"], "zeilen": rows, "ueberschuss": int(surplus)}
