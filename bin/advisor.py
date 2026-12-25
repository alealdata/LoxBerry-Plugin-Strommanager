"""Handlungsempfehlungen für Speicher, Autos und Geräte aus Preisen, PV-Prognose und Verbrauchsprognose.

Speicher: Für alle Stunden mit bekanntem Preis wird der günstigste Fahrplan berechnet (dynamische Programmierung über den
Ladestand) und mit dem normalen Eigenverbrauchsbetrieb verglichen. Nur wenn das mindestens MIN_VORTEIL_CT bringt, weicht
die Empfehlung vom Normalbetrieb ab. Das Plugin schaltet nichts, es liefert nur Werte.
Einheiten: kWh je Stunde und ct/kWh; Speicherinhalt = nutzbar abgegebene Energie.
"""
import datetime
import math

DEFAULTS = {"advisor_enabled": True, "battery_kwh": 0.0, "battery_min_soc": 20.0, "battery_kw": 5.0, "battery_wear_ct": 3.0,
            "battery_grid_charge": True, "betriebsmodus": "kosten", "autarkie_min_soc": 40.0, "car_kw": 11.0, "car_ready": "07:00"}
FLOATS = {"battery_kwh": (0, 200), "battery_min_soc": (0, 90), "battery_kw": (0.5, 50), "battery_wear_ct": (0, 50), "car_kw": (1, 22), "autarkie_min_soc": (0, 100)}
AUTARK_CT = 100.0               # self-sufficiency: every kWh from the grid counts the same and is expensive, own sunshine is free
LADEN_ETA = 0.88                # grid -> battery -> house
STEP = 0.25                     # kWh grid of the optimisation
MIN_VORTEIL_CT = 10.0
GERAETE_STUNDEN = 2
MIN_LADE_KW = 1.4               # 6 A, one phase
FEHLT_CT = 200.0                # a missing kWh in the morning is worse than any price
EINSPEISEN_AB_CT = 2.0          # feeding in first must pay at least this much more than storing, forecasts are never exact
RAT = {0: "Einspeisen", 1: "Speicher", 2: "Auto", 3: "Warmwasser"}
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
           ("ueberschuss_rat_nr", "Überschuss (0 einspeisen/1 Speicher/2 Auto/3 Warmwasser)", "", True)]
    for i in (1, 2):
        n = names.get(i) or "Auto %d" % i
        out += [("auto%d_laden_jetzt" % i, n + " jetzt laden (1/0)", "", True), ("auto%d_laden_zeit" % i, n + " beste Ladezeit", "", False),
                ("auto%d_laden_kw" % i, n + " Ladeleistung jetzt laut Plan", "kW", True), ("auto%d_laden_ct" % i, n + " Ladepreis im Plan", "ct/kWh", True)]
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
    return out


def autark(hours):
    """Hours for the mode "max. Autarkie": decisions follow the sunshine, the real prices stay in "echt" (they only break ties)"""
    return [dict(h, echt=(h["bezug"], h["lieferung"]), bezug=AUTARK_CT + 0.01 * h["bezug"], lieferung=0.0) for h in hours]


def real(h):
    return dict(h, bezug=h["echt"][0], lieferung=h["echt"][1]) if "echt" in h else h


def grid_need(need, soc, cfg):
    """Self-sufficiency: only the part up to the minimum level may come from the grid"""
    low, target = float(cfg.get("autarkie_min_soc", 40)), float(cfg.get("recommend_soc_target") or 80)
    if soc is None or soc >= low or target <= soc:
        return 0.0 if soc is not None else need
    return need * (min(low, target) - soc) / (target - soc)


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
        yield 0, _cost(net, h)
        room = min(n - s, int(most * LADEN_ETA / step + 1e-9))
        free = max(0.0, h["frei"] * h["part"]) + max(0.0, -net) if h.get("frei") is not None else None
        for k in range(1, room + 1):
            need = k * step / LADEN_ETA
            if free is not None and need > free + 1e-9:            # power limit of the grid connection
                break
            if not grid_charge and need > max(0.0, -net) + 1e-9:
                break
            yield k, _cost(net + need, h)
        if net > 0:
            for k in range(1, min(s, math.ceil(min(net, most) / step - 1e-9)) + 1):
                out = min(k * step, net, most)
                yield -k, _cost(net - out, h) + wear * out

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
            normal, b = normal + _cost(net + x, h), b + x * LADEN_ETA
        else:
            x = min(net, most, b)
            normal, b = normal + _cost(net - x, h) + wear * x, b - x
    normal -= rest_value * b
    return plan, normal - best[start]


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


def plan_car(hours, need, kw, ready_ts, cap=None, used=None):
    """cheapest hours before ready_ts within the power limit `cap`; `used` = {hour: kW} already planned
    -> ({hour start: kW}, average ct, missing kWh)"""
    left, picked, cost, opts = need, {}, 0.0, []
    for h in hours:
        if h["ts"] + 3600 > ready_ts or h["part"] <= 0.2:
            continue
        x = dict(h, load=h["load"] + (used or {}).get(h["ts"], 0.0))
        p = kw if cap is None else min(kw, cap - (x["load"] - x["pv"]))
        if p >= MIN_LADE_KW:
            opts.append((_eff(x, p), h["ts"], p, h["part"], _eff(real(x), p)))
    for _, ts, p, part, ct in sorted(opts):
        if left <= 0.05:
            break
        e = min(left, p * part)
        picked[ts] = e / part
        cost += e * ct
        left -= e
    done = need - max(0.0, left)
    return picked, (cost / done if done > 0 else None), max(0.0, left)


def plan_cars(hours, needs, kw, ready_ts, cap):
    """all cars one after the other -> ({car: (picked, ct, left)}, {hour: kW}, cost in ct, highest grid draw)"""
    out, used, cost = {}, {}, 0.0
    for i, need in sorted(needs.items(), key=lambda x: x[1]):
        picked, ct, left = plan_car(hours, need, kw, ready_ts, cap, used)
        out[i] = (picked, ct, left)
        for ts, p in picked.items():
            used[ts] = used.get(ts, 0.0) + p
        cost += (need - left) * (ct or 0.0) + left * FEHLT_CT
    top = max([max(0.0, h["load"] - h["pv"] + used.get(h["ts"], 0.0)) for h in hours] or [0.0])
    return out, used, cost, top


def best_cap(hours, needs, kw, ready_ts, limit, peak_cost, peak_now):
    """With a power price: is a higher monthly peak worth it? peak_cost(kW) = ct per month. -> power cap in kW (None = no limit)"""
    if not peak_cost or not needs:
        return limit
    base = max([max(0.0, h["load"] - h["pv"]) for h in hours] or [0.0])
    free = max(peak_now or 0.0, base, MIN_LADE_KW)                   # up to here the month costs nothing extra
    most = limit if limit else base + kw * len(needs)
    caps, c = [], free
    while c < most:
        caps.append(c)
        c += 1.0
    caps.append(most)

    def total(c):
        _, _, cost, top = plan_cars(hours, needs, kw, ready_ts, c)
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


def compute(hours, soc, battery_kwh, cars, names, cfg, now, limit=None, peak_ct=0.0, peak_now=None):
    """limit = max. grid power in kW, peak_ct = price of the monthly peak (ct per kW, or a function kW -> ct), peak_now = peak already reached this month
    -> (values, [{"titel","text","aktiv"}], plan for steuerung.py)"""
    v, tips, plan_out = {}, [], {}
    if len(hours) < 3:
        return v, tips, plan_out
    try:
        hh, mm = (int(x) for x in str(cfg.get("car_ready") or "07:00").split(":"))
    except ValueError:
        hh, mm = 7, 0
    ready = datetime.datetime.fromtimestamp(now).replace(hour=hh, minute=mm, second=0, microsecond=0)
    if ready.timestamp() <= now + 3600:
        ready += datetime.timedelta(days=1)
    kw = float(cfg.get("car_kw", 11))
    needs = {i: cars["auto%d_bedarf_kwh" % i] for i in (1, 2) if (cars.get("auto%d_bedarf_kwh" % i) or 0) >= 0.5 and cars.get("auto%d_zuhause" % i) != 0}
    whole, auto = dict(needs), cfg.get("betriebsmodus") == "autarkie"
    if auto:
        needs = {i: grid_need(x, cars.get("soc_auto%d_proz" % i), cfg) for i, x in needs.items()}
        needs = {i: x for i, x in needs.items() if x >= 0.5}
    peak_cost = peak_ct if callable(peak_ct) else (lambda x: x * peak_ct) if peak_ct else None
    cap = best_cap(hours, needs, kw, ready.timestamp(), limit, peak_cost, peak_now)
    car_plan, used, _, _ = plan_cars(hours, needs, kw, ready.timestamp(), cap)
    if cap is not None:
        hours = [dict(h, frei=cap - max(0.0, h["load"] - h["pv"]) - used.get(h["ts"], 0.0)) for h in hours]
    first = hours[0]
    plan_out["zeiten"] = []                                  # [(what to do, [hour starts])] for the price zones
    # what the cars would have to pay later when they do not get the surplus of this hour
    plan_out["auto_wert"] = {i: plan_car(hours[1:], x, kw, ready.timestamp(), cap)[1] for i, x in needs.items()}
    plan_out.update(auto_kw=used, cap=cap, modus=0, netz_kw=max(0.0, used.get(first["ts"], 0.0) - max(0.0, first["pv"] - first["load"])))
    end = "bis " + ("Mitternacht" if _hm(hours[-1]["ts"] + 3600) == "00:00" else _hm(hours[-1]["ts"] + 3600))
    low = float(cfg.get("battery_min_soc", 20))
    if auto and soc is not None and battery_kwh:
        v["speicher_modus"], v["speicher_vorteil_ct"], v["speicher_netzladen_kwh"] = 0, 0, 0.0
        plan_out["speicher_frei"] = soc < 98
        v["speicher_text"] = "Der Speicher lädt nur mit Sonnenstrom und versorgt das Haus, solange er reicht."
        tips.append({"titel": MODES[0], "text": v["speicher_text"], "aktiv": False, "art": "speicher"})
    elif soc is not None and battery_kwh and battery_kwh > 1 and low < 100:
        usable, stored = battery_kwh * (100 - low) / 100, battery_kwh * max(0.0, soc - low) / 100
        plan, gain = plan_battery(hours, stored, usable, float(cfg.get("battery_kw", 5)), float(cfg.get("battery_wear_ct", 3)),
                                  bool(cfg.get("battery_grid_charge", True)))
        load_h = [h["ts"] for h, p in zip(hours, plan) if p["grid_charge"] > 0.2]
        hold_h = [h["ts"] for h, p in zip(hours, plan) if p["net"] > 0.1 and p["soc"] > 0.5 and p["discharge"] < 0.05 and p["charge"] == 0]
        feed_h = [h["ts"] for h, p in zip(hours, plan) if p["net"] < -0.3 and p["charge"] < 0.05 and usable - p["soc"] > 1 and p["wert"] is not None and h["lieferung"] >= p["wert"] + EINSPEISEN_AB_CT]
        plan_out["speicher_wert"] = plan[0]["wert"]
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
            plan_out["zeiten"] += [("Speicher aus dem Netz laden", load_h), ("Speicher halten", hold_h), ("Überschuss einspeisen", feed_h), ("Speicher entladen", [t for _, t in use_h] if load_h or hold_h else [])]
        v["speicher_modus"], v["speicher_vorteil_ct"] = mode, round(gain if worth else 0)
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
            parts.append("Vorteil %s rund %s." % (end, _ct(gain) if gain < 100 else ("%.2f €" % (gain / 100)).replace(".", ",")))
        elif stored < 0.5 and not any(h["pv"] > h["load"] for h in hours):
            parts = ["Der Speicher ist leer und Netzladen lohnt sich %s nicht." % end]
        else:
            parts = ["Normalbetrieb ist %s am günstigsten." % end]
        v["speicher_text"] = " ".join(parts)
        tips.append({"titel": MODES[mode], "text": v["speicher_text"], "aktiv": mode > 0, "art": "speicher"})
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
                         "text": "Ladestand %d %%, Bedarf bis zum Ziel %s. Netzstrom gibt es erst unter %d %%." % (cars.get("soc_auto%d_proz" % i, 0), _kwh(need), cfg.get("autarkie_min_soc", 40))})
            continue
        need = needs[i]
        picked, ct, left = car_plan[i]
        if not picked:
            v["auto%d_laden_jetzt" % i], v["auto%d_laden_kw" % i] = 0, 0.0
            if cap is not None:
                tips.append({"titel": name + ": keine Leistung frei", "aktiv": False, "art": "auto", "text": "Die Bezugsgrenze von %s lässt bis %s kein Laden zu." % (_kw(cap), _hm(ready.timestamp()))})
            continue
        on = min(picked) <= now
        plan_out["zeiten"].append((name + " laden", list(picked)))
        v["auto%d_laden_jetzt" % i], v["auto%d_laden_zeit" % i], v["auto%d_laden_ct" % i] = int(on), spans(picked, now), round(ct, 1)
        v["auto%d_laden_kw" % i] = round(picked.get(first["ts"], 0.0), 1) if on else 0.0
        text = "%s: %s laden, im Schnitt %s/kWh." % (spans(picked, now), _kwh(need - left), _ct(ct))
        if cap is not None and need - left > 1 and max(picked.values()) < min(kw, need) - 0.3:
            text += " Höchstens %s wegen der Bezugsgrenze." % _kw(max(picked.values()))
        if left > 0.5:
            text += " Es fehlen noch %s – die Zeit bis %s reicht dafür nicht." % (_kwh(left), _hm(ready.timestamp()))
        if hours[-1]["ts"] + 3600 < ready.timestamp():
            text += " Die Preise für morgen fehlen noch (kommen am frühen Nachmittag)."
        tips.append({"titel": name + (": jetzt laden" if on else ": später laden"), "text": text, "aktiv": on, "art": "auto"})
    k = GERAETE_STUNDEN
    wins = [(sum(_eff(h, 1.0) for h in hours[a:a + k]) / k, hours[a]["ts"]) for a in range(len(hours) - k + 1) if 6 <= datetime.datetime.fromtimestamp(hours[a]["ts"]).hour < 22]
    if wins:
        ts = min(wins)[1]
        ct = sum(_eff(real(h), 1.0) for h in hours if ts <= h["ts"] < ts + 3600 * k) / k
        plan_out["zeiten"].append(("Geräte einschalten", [ts + 3600 * a for a in range(k)]))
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
    return v, tips, plan_out


def weigh(hours, plan, names, water_ct, cfg):
    """One kWh of surplus in this hour: where is it worth most? water_ct = price the hot water would cost later.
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
    # equal value: rather use it at home than feed it in
    best = max(rows, key=lambda r: ((r["nr"] > 0) if auto else 0, round(r["ct"], 1), r["nr"] > 0))
    rows.append({"nr": -1, "name": "Geräte jetzt einschalten", "ct": mean, "text": "spart Netzstrom der nächsten 24 Stunden", "art": "geraete"})
    v = {"eigenverbrauch_vorteil_ct": round(h["bezug"] - h["lieferung"], 1), "ueberschuss_rat": RAT[best["nr"]], "ueberschuss_rat_nr": best["nr"]}
    if store is not None:
        v["speicher_wert_ct"] = round(store, 1)
    rows = [dict(r, ct=round(r["ct"], 1), beste=int(r is best)) for r in sorted(rows, key=lambda r: (r["nr"] < 0, -r["ct"]))]     # appliances last: somebody has to switch them on
    return v, {"bezug": h["bezug"], "lieferung": h["lieferung"], "vorteil": v["eigenverbrauch_vorteil_ct"], "zeilen": rows, "ueberschuss": int(hours[0]["pv"] - hours[0]["load"] > 0.3)}
