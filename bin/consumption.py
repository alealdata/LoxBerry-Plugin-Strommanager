"""Anwesenheits-basierte Verbrauchsprognose für Strommanager.

Loxone schickt zwei Live-Werte an das Plugin (über api.php?ingest=…):
  presence  0/1   jemand zuhause (CentralPresence)
  load      kW    gesamte Hauslast (Energieflussmonitor, Ausgang Cpwr)
  persons   n     (optional) Anzahl anwesender Personen

Jeder cron-Lauf (alle 5 min) nimmt eine Stichprobe und hängt sie an eine
rollierende Historie (DATADIR/consumption.jsonl). Daraus wird ein Stundenprofil
je Tagestyp (Werktag/Wochenende) gelernt – getrennt für „jemand da" und
„niemand da" plus die Anwesenheitswahrscheinlichkeit je Stunde. Die Prognose
für den restlichen Tag und für morgen gewichtet die beiden Profile mit dieser
Wahrscheinlichkeit; für die laufende Stunde zählt die aktuell bekannte
Anwesenheit. Reine Standardbibliothek, kein I/O ausser den übergebenen Pfaden.
"""
import json
import os
import time

SAMPLE_MIN = 5                     # cron.05min -> eine Stichprobe alle 5 Minuten
RETAIN_DAYS = 70                   # so viel Historie behalten
DAYS_KEEP = 90                     # so viele Tages-Abgleiche behalten
FRESH_S = 20 * 60                  # Live-Wert gilt als aktuell, wenn jünger als 20 min
MIN_DAYS = 7                       # darunter: Lernphase (Werte trotzdem als Schätzung)
LEARN_ENOUGH = 3                   # unter so vielen Tagen keine Prognose ausgeben

# key, label, unit, is a number?
CONSUMPTION_VALUES = [
    ("verbrauch_jetzt_kw", "Hauslast jetzt", "kW", True),
    ("anwesend", "Jemand zuhause (1/0)", "", True),
    ("verbrauch_heute_kwh", "Verbrauch heute bisher", "kWh", True),
    ("verbrauch_prognose_rest_kwh", "Verbrauchsprognose Rest heute", "kWh", True),
    ("verbrauch_prognose_heute_kwh", "Verbrauchsprognose heute gesamt", "kWh", True),
    ("verbrauch_prognose_morgen_kwh", "Verbrauchsprognose morgen", "kWh", True),
    ("verbrauch_gestern_kwh", "Verbrauch gestern", "kWh", True),
    ("verbrauch_gestern_prognose_kwh", "Prognose gestern", "kWh", True),
    ("verbrauch_prognose_treffer", "Prognose-Treffer (letzte Tage)", "%", True),
    ("verbrauch_prognose_abw_kwh", "Prognose-Abweichung Ø", "kWh", True),
    ("soc_auto1_proz", "Ladestand Auto 1", "%", True),
    ("soc_auto2_proz", "Ladestand Auto 2", "%", True),
    ("verbrauch_tage", "Gelernte Tage", "", True),
    ("verbrauch_lernphase", "Lernphase (1/0)", "", True),
]


def read_live(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _fresh(entry, now):
    """entry = {"v":.., "ts":..} -> value if recent, else None"""
    if not isinstance(entry, dict):
        return None
    try:
        if now - float(entry.get("ts") or 0) <= FRESH_S:
            return float(entry.get("v"))
    except (TypeError, ValueError):
        return None
    return None


def load_history(path):
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and "ts" in r and "load" in r:
                    rows.append(r)
    except OSError:
        return []
    return rows


def _daytype(ts):
    return "we" if time.localtime(ts).tm_wday >= 5 else "wd"


def _date_str(ts):
    lt = time.localtime(ts)
    return "%04d-%02d-%02d" % (lt.tm_year, lt.tm_mon, lt.tm_mday)


def load_days(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def sample(live_path, hist_path, now, retain_days=RETAIN_DAYS):
    """Take one snapshot from the live values and append it. Returns the row or None."""
    live = read_live(live_path)
    load = _fresh(live.get("load"), now)
    if load is None:                                   # nothing to record yet
        return None
    pres = _fresh(live.get("presence"), now)
    pers = _fresh(live.get("persons"), now)
    lt = time.localtime(now)
    row = {"ts": int(now), "h": lt.tm_hour, "wd": lt.tm_wday, "load": round(load, 4)}
    if pres is not None:
        row["pres"] = 1 if pres else 0
    if pers is not None:
        row["pers"] = int(pers)
    rows = load_history(hist_path)
    rows.append(row)
    cutoff = now - retain_days * 86400
    rows = [r for r in rows if (r.get("ts") or 0) >= cutoff]
    os.makedirs(os.path.dirname(hist_path), exist_ok=True)
    tmp = "%s.%d.tmp" % (hist_path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, hist_path)
    return row


def build_model(rows):
    """rows -> {daytype: {hour: {"ekw":expected, "mp":mean present, "ma":mean absent, "pp":P(present), "n":count}}}
    plus global mean and the set of distinct local calendar days seen."""
    buckets = {}                                       # (dt,h) -> {"p":[loads present], "a":[loads absent], "all":[loads]}
    days = set()
    for r in rows:
        try:
            ts, load = int(r["ts"]), float(r["load"])
        except (KeyError, TypeError, ValueError):
            continue
        lt = time.localtime(ts)
        dt = "we" if lt.tm_wday >= 5 else "wd"
        key = (dt, lt.tm_hour)
        b = buckets.setdefault(key, {"p": [], "a": [], "all": []})
        b["all"].append(load)
        pres = r.get("pres")
        if pres == 1:
            b["p"].append(load)
        elif pres == 0:
            b["a"].append(load)
        days.add((lt.tm_year, lt.tm_yday))
    all_loads = [x for b in buckets.values() for x in b["all"]]
    gmean = sum(all_loads) / len(all_loads) if all_loads else 0.0

    def mean(xs):
        return sum(xs) / len(xs) if xs else None

    model = {}
    for (dt, h), b in buckets.items():
        mp, ma = mean(b["p"]), mean(b["a"])
        pp = len(b["p"]) / len(b["all"]) if b["all"] else None
        hour_mean = mean(b["all"])
        if mp is not None and ma is not None and pp is not None:
            ekw = pp * mp + (1 - pp) * ma
        else:
            ekw = hour_mean if hour_mean is not None else gmean
        model.setdefault(dt, {})[h] = {"ekw": round(ekw, 4), "mp": mp, "ma": ma,
                                       "pp": pp, "hm": hour_mean, "n": len(b["all"])}
    return {"profile": model, "gmean": round(gmean, 4), "days": len(days)}


def _expected(model, dt, h, present=None):
    """Expected load (kW) for a daytype/hour; if `present` is known (0/1), use the conditional mean."""
    prof = model["profile"].get(dt) or {}
    cell = prof.get(h)
    g = model["gmean"]
    if not cell:
        # fall back to the other daytype's hour, then global mean
        other = "we" if dt == "wd" else "wd"
        cell = (model["profile"].get(other) or {}).get(h)
        if not cell:
            return g
    if present is not None:
        if present and cell.get("mp") is not None:
            return cell["mp"]
        if not present and cell.get("ma") is not None:
            return cell["ma"]
    return cell["ekw"]


def day_total(model, dt):
    """Pure model prediction of the full-day consumption (kWh) for a daytype."""
    return sum(_expected(model, dt, h) for h in range(24))


def _actual_for_date(rows, date_str):
    tot, seen = 0.0, False
    for r in rows:
        try:
            if _date_str(int(r["ts"])) == date_str:
                tot += float(r["load"]) * (SAMPLE_MIN / 60.0)
                seen = True
        except (KeyError, TypeError, ValueError):
            continue
    return tot, seen


def accuracy(days_path, model, rows, now):
    """Capture today's model forecast once, record actuals, and score the forecast against past days."""
    store = load_days(days_path)
    today = _date_str(now)
    if model["days"] >= LEARN_ENOUGH:
        rec = store.setdefault(today, {})
        if "f" not in rec:                                     # morning forecast of today's total, captured once
            rec["f"] = round(day_total(model, _daytype(now)), 2)
    for ds in (today, _date_str(now - 86400)):                 # keep actuals of today and yesterday fresh
        a, seen = _actual_for_date(rows, ds)
        if seen:
            store.setdefault(ds, {})["a"] = round(a, 2)
    for k in sorted(store)[:-DAYS_KEEP]:                       # trim oldest
        store.pop(k, None)
    os.makedirs(os.path.dirname(days_path), exist_ok=True)
    tmp = "%s.%d.tmp" % (days_path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False)
    os.replace(tmp, days_path)
    errs, absd = [], []
    for ds, rec in store.items():
        if ds >= today:                                        # only completed days
            continue
        f, a = rec.get("f"), rec.get("a")
        if f is not None and a and a > 0:
            errs.append(abs(f - a) / a)
            absd.append(abs(f - a))
    out = {}
    if errs:
        mape = sum(errs) / len(errs) * 100
        out["verbrauch_prognose_treffer"] = round(max(0.0, 100.0 - mape), 1)
        out["verbrauch_prognose_abw_kwh"] = round(sum(absd) / len(absd), 2)
    yr = store.get(_date_str(now - 86400)) or {}
    if yr.get("a") is not None:
        out["verbrauch_gestern_kwh"] = yr["a"]
    if yr.get("f") is not None:
        out["verbrauch_gestern_prognose_kwh"] = yr["f"]
    return out


def forecast(model, rows, now, present_now=None):
    """Return the forecast value dict. `present_now` (0/1 or None) steers the current hour."""
    out = {"verbrauch_tage": model["days"], "verbrauch_lernphase": 1 if model["days"] < MIN_DAYS else 0}
    # consumed so far today (actual, from today's samples)
    lt = time.localtime(now)
    today = (lt.tm_year, lt.tm_yday)
    consumed = 0.0
    seen_today = False
    for r in rows:
        try:
            rt = time.localtime(int(r["ts"]))
            if (rt.tm_year, rt.tm_yday) == today:
                consumed += float(r["load"]) * (SAMPLE_MIN / 60.0)
                seen_today = True
        except (KeyError, TypeError, ValueError):
            continue
    if seen_today:
        out["verbrauch_heute_kwh"] = round(consumed, 2)
    if model["days"] < LEARN_ENOUGH:
        return out                                     # too little data for a trustworthy forecast
    dt_today = _daytype(now)
    tomorrow = now + 86400
    dt_tom = _daytype(tomorrow)
    hour = lt.tm_hour
    frac_left = 1.0 - (lt.tm_min * 60 + lt.tm_sec) / 3600.0   # remaining fraction of the current hour
    # rest of today: current hour uses known presence, later hours use the probabilistic blend
    rest = _expected(model, dt_today, hour, present_now) * frac_left
    for h in range(hour + 1, 24):
        rest += _expected(model, dt_today, h)
    heute = (consumed if seen_today else _past_hours(model, dt_today, hour, lt)) + rest
    morgen = sum(_expected(model, dt_tom, h) for h in range(24))
    out["verbrauch_prognose_rest_kwh"] = round(rest, 2)
    out["verbrauch_prognose_heute_kwh"] = round(heute, 2)
    out["verbrauch_prognose_morgen_kwh"] = round(morgen, 2)
    return out


def _past_hours(model, dt, hour, lt):
    """Model estimate of consumption for the hours already elapsed today (fallback when no samples yet)."""
    done = sum(_expected(model, dt, h) for h in range(hour))
    done += _expected(model, dt, hour) * ((lt.tm_min * 60 + lt.tm_sec) / 3600.0)
    return done


def update(live_path, hist_path, now, days_path=None):
    """One cron step: sample, learn, forecast, score. Returns (values, status)."""
    sample(live_path, hist_path, now)
    rows = load_history(hist_path)
    model = build_model(rows)
    live = read_live(live_path)
    present_now = _fresh(live.get("presence"), now)
    present_now = None if present_now is None else (1 if present_now else 0)
    values = forecast(model, rows, now, present_now)
    if days_path:
        values.update(accuracy(days_path, model, rows, now))
    load_now = _fresh(live.get("load"), now)
    if load_now is not None:
        values["verbrauch_jetzt_kw"] = round(load_now, 3)
    if present_now is not None:
        values["anwesend"] = present_now
    for slot in ("soc1", "soc2"):                              # car state of charge (passthrough, not learned)
        sv = _fresh(live.get(slot), now)
        if sv is not None:
            values["soc_auto%s_proz" % slot[-1]] = round(sv, 1)
    status = {"days": model["days"], "samples": len(rows),
              "have_live": load_now is not None, "lernphase": model["days"] < MIN_DAYS,
              "treffer": values.get("verbrauch_prognose_treffer")}
    return values, status
