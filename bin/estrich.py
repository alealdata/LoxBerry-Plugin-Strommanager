"""Füllstand des Estrichs aus Vorlauf- und Rücklauftemperatur der Fußbodenheizung.

Der Rücklauf hat den Boden durchströmt und kommt fast mit dessen Temperatur zurück: Estrich ≈ Rücklauf − 0,3 · (Vorlauf − Rücklauf).
Wie warm der Estrich bei welchem Wetter normal ist, lernt das Plugin aus den eigenen Messwerten. Was darüber liegt, ist gespeicherte Wärme.
Nicht gezählt werden Zeiten der Warmwasserbereitung (Vorlauf zu heiß). Bei stehender Umwälzpumpe misst der Fühler nur die Luft im Technikraum.
"""
SPREIZUNG = 0.3                  # water leaves the floor this share of the spread above the screed (about 1.5 transfer units)
RL_MIN, RL_MAX, VL_MAX, SPREAD = 15.0, 45.0, 45.0, (-3.0, 12.0)
KEEP_H = 21 * 24                 # hours to learn from
MIN_H = 48
STEIL0, RUHE = -0.3, 4.0         # usual slope (K screed per K outside) and how much weather spread is needed to replace it
SMOOTH_S = 3600                  # the heat pump cycles: mean of the last hour

VALUES = [
    ("heiz_vorlauf_temp", "Heizung Vorlauf", "°C", True),
    ("heiz_ruecklauf_temp", "Heizung Rücklauf", "°C", True),
    ("estrich_temp", "Estrich Temperatur (aus Vorlauf und Rücklauf)", "°C", True),
    ("estrich_gemessen", "Estrich Füllstand gemessen (1) oder berechnet (0)", "", True),
]


def screed(vl, rl):
    """°C of the screed or None when the water does not tell"""
    if rl is None or not RL_MIN <= rl <= RL_MAX:
        return None
    if vl is None:
        return rl
    if vl > VL_MAX or not SPREAD[0] <= vl - rl <= SPREAD[1]:
        return None
    return rl - SPREIZUNG * max(0.0, vl - rl)


def remember(book, temp, outside, charged, now):
    """keeps the last hour and one mean per hour; charged = preheated, such hours do not show the normal temperature"""
    book["jetzt"] = [x for x in book.get("jetzt") or [] if 0 <= now - x[0] < SMOOTH_S]
    if temp is None:
        return
    book["jetzt"].append([int(now), round(temp, 2)])
    if outside is None:
        return
    hours, key = book.setdefault("h", {}), str(int(now // 3600) * 3600)
    t, o, n, c = hours.get(key) or [0.0, 0.0, 0, 0]
    hours[key] = [round((t * n + temp) / (n + 1), 3), round((o * n + outside) / (n + 1), 3), n + 1, int(c or charged)]
    for k in sorted(hours, key=int)[:-KEEP_H]:
        hours.pop(k)


def _points(book, limit):
    """[(mean outside temperature of the last 24 hours, screed)] of the normal heating hours; the screed follows the weather slowly"""
    rows = sorted((int(k), x) for k, x in (book.get("h") or {}).items())
    out = []
    for i, (ts, x) in enumerate(rows):
        day = [y[1] for t, y in rows[max(0, i - 23):i + 1] if ts - t < 86400]
        o = sum(day) / len(day)
        if not x[3] and o < limit:
            out.append((o, x[0]))
    return out


def learn(book, limit):
    """-> {"a", "b": normal screed = a + b · outside, "hub": K above it when full, "n"} or None; limit = no heating above this temperature"""
    pts = _points(book, limit)
    if len(pts) < MIN_H:
        return None
    mo, mt = sum(o for o, _ in pts) / len(pts), sum(t for _, t in pts) / len(pts)
    sxx = sum((o - mo) ** 2 for o, _ in pts)
    b = (sum((o - mo) * (t - mt) for o, t in pts) + STEIL0 * RUHE * len(pts)) / (sxx + RUHE * len(pts))
    b = min(0.0, max(-1.5, b))
    rest = sorted(t - b * o for o, t in pts)
    a = rest[len(rest) // 2]
    return {"a": a, "b": b, "hub": rest[int(len(rest) * 0.9)] - a, "n": len(pts)}


def compute(book, vl, rl, outside, limit, hub, now):
    """-> (values, None or {"anteil": 0..1 above normal, "hub": K when full}, hours learned)"""
    v = {}
    if vl is not None:
        v["heiz_vorlauf_temp"] = round(vl, 1)
    if rl is not None:
        v["heiz_ruecklauf_temp"] = round(rl, 1)
    last = [t for ts, t in book.get("jetzt") or [] if 0 <= now - ts < SMOOTH_S]
    have = min(MIN_H, len(_points(book, limit)))
    if not last:
        return v, None, have
    temp = sum(last) / len(last)
    v["estrich_temp"] = round(temp, 1)
    line = learn(book, limit)
    if not line:
        return v, None, have
    rows = [x[1] for k, x in (book.get("h") or {}).items() if 0 <= now - int(k) < 86400]
    mean = sum(rows) / len(rows) if rows else outside
    if mean is None:
        return v, None, have
    full = max(0.5, float(hub), line["hub"])
    return v, {"anteil": min(1.0, max(0.0, (temp - line["a"] - line["b"] * mean) / full)), "hub": full}, have
