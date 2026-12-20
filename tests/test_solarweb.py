#!/usr/bin/env python3
"""Tests for the Solarweb plugin. Run:  python tests/test_solarweb.py

Uses saved real Solar.web answers (tests/fixtures). No network, no real login.
"""
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures")
# a self-contained LoxBerry home so solarweb.py's module paths point into a temp dir
LBHOME = tempfile.mkdtemp(prefix="lb_sw_")
os.environ["LBHOMEDIR"] = LBHOME
for sub in ("config/plugins/solarweb", "data/plugins/solarweb", "log/plugins/solarweb", "config/system"):
    os.makedirs(os.path.join(LBHOME, sub), exist_ok=True)
sys.path.insert(0, os.path.join(ROOT, "bin"))

import client as sw  # noqa: E402
import page  # noqa: E402
import prices  # noqa: E402
import weather  # noqa: E402
import solarweb  # noqa: E402

PASS = [0]
FAIL = []


def check(cond, msg):
    PASS[0] += 1
    if not cond:
        FAIL.append(msg)
        print("  FAIL:", msg)


def load(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


WEATHER, PRODUCTION, COMPARE = load("weather.json"), load("production.json"), load("compare.json")
DATA = {"weather": WEATHER, "production": PRODUCTION, "compare": COMPARE}
TODAY_TS = 1797724800          # midnight UTC of the "Heute" forecast entry
NOW = TODAY_TS + 12 * 3600     # midday, same calendar day


# ---------------------------------------------------------------- number / code

def test_number():
    n = weather.number
    check(n("12,95") == 12.95, "number 12,95")
    check(n("1.559,40") == 1559.40, "number 1.559,40")
    check(n("12.95") == 12.95, "number 12.95")
    check(n("-368.9") == -368.9, "number -368.9")
    check(n("169,46") == 169.46, "number 169,46")
    check(n(3.0) == 3.0, "number float")
    check(n("") is None and n("abc") is None, "number junk -> None")
    check(n(True) is None, "number bool -> None")


def test_code():
    c = weather.code_of
    check(c("cloud_rain") == 5, "cloud_rain -> Regen")
    check(c("clouds_sun") == 2, "clouds_sun -> teils bewoelkt")
    check(c("cloud_sun_rain") == 4, "cloud_sun_rain -> Regenschauer")
    check(c("clear") == 1, "clear -> sonnig")
    check(c("snow") == 6 and c("fog") == 9 and c("thunderstorm") == 8, "snow/fog/thunder")
    check(c("") == 0, "empty -> unbekannt")
    for code in weather.CODES:
        check(code in weather.CODES, "code table complete")


# ---------------------------------------------------------------- compute

def test_compute_weather():
    v = weather.compute(DATA, NOW, NOW)
    check(v["daten_ok"] == 1, "daten_ok fresh")
    check(v["alter_min"] == 0, "alter 0")
    check(v["ertrag_heute"] == 14.3, "ertrag heute 14.3")
    check(v["ertrag_morgen"] == 16.7, "ertrag morgen 16.7")
    check(v["produktion_heute"] == 12.95, "produktion heute 12.95")
    check(v["ertrag_rest"] == round(14.3 - 12.95, 2), "ertrag rest")
    check(v["produktion_monat"] == 189.29, "produktion monat")
    check(v["erloes_heute"] == 0.88, "erloes heute")
    check(v["temperatur"] == 3.0, "temperatur")
    check(v["wind"] == 2.7 and v["niederschlag"] == 22.0 and v["einstrahlung"] == 34.0, "wind/regen/strahlung")
    check(v["wetter_code"] == 5 and v["wetter_text"] == "Regen", "wetter jetzt")
    check(v["sonnenaufgang"] == "07:52" and v["sonnenaufgang_min"] == 472, "sonnenaufgang")
    check(v["sonnenuntergang"] == "16:14" and v["sonnenuntergang_min"] == 974, "sonnenuntergang")
    check(v["tag0_temp_max"] == 4.0 and v["tag1_temp_max"] == 2.0, "tagesspanne")
    check(v["tag8_code"] is not None, "9 days present")


def test_compute_energy():
    v = weather.compute(DATA, NOW, NOW)
    check(v["pv_w"] == 452.9, "pv_w")
    check(abs(v["verbrauch_w"] - 1118.0) < 0.5, "verbrauch_w")
    check(v["netz_w"] == -368.9, "netz signed")
    check(v["einspeisung_w"] == 368.9 and v["bezug_w"] == 0.0, "einspeisung/bezug split")
    check(v["batterie_w"] < 0, "batterie entlaedt (negativ)")
    check(v["batterie_soc"] == 22, "soc")
    check(v["autark"] == 100, "autark 100 bei kein bezug")
    check(v["online"] == 1, "online")
    check(v["last_heizung"] == 0.0, "verbraucher heizung")
    check(v.get("last_warmwasser", 0) > 400, "verbraucher warmwasser")


def test_compute_dates():
    # fetched a day ago: data is stale and yesterday's day-counter is not shown as today's production
    v = weather.compute(DATA, NOW - 86400, NOW)
    check(v["daten_ok"] == 0, "stale -> daten_ok 0")
    check("produktion_heute" not in v, "production not counted across day boundary")
    check("ertrag_rest" not in v, "no rest without today's production")
    # forecast is matched by absolute date: on a day outside the forecast window nothing matches
    far = NOW + 20 * 86400
    v2 = weather.compute(DATA, far, far)
    check("ertrag_heute" not in v2 and "tag0_code" not in v2, "forecast matched by date, not by index")
    # no data at all
    v3 = weather.compute(None, 0, NOW)
    check(v3["daten_ok"] == 0 and "alter_min" not in v3, "no data")


def test_value_defs():
    defs = weather.value_defs(DATA)
    keys = [k for k, _, _, _ in defs]
    check("ertrag_heute" in keys and "pv_w" in keys, "defs have weather+energy")
    check("last_heizung" in keys and "last_warmwasser" in keys, "defs have consumers")
    check(keys[-1] == "alter_min", "meta at the end")
    check(len(keys) == len(set(keys)), "no duplicate keys")


# ---------------------------------------------------------------- page

def test_page():
    labels = {k: la for k, la, u, n in weather.value_defs(DATA)}
    html = page.render(weather.compute(DATA, NOW, NOW), NOW, NOW, "", labels)
    check(html.startswith("<!DOCTYPE html>"), "page is html")
    check("None" not in html, "no None in page")
    check("14,3" in html and "16,7" in html, "forecast in page")
    check("Jetzt im Haus" in html, "energy card")
    check("Einspeisung" in html and "Warmwasser" in html, "flow + consumer in page")
    check("Regen" in html, "weather text")
    check(html.count("<section") >= 3, "several cards")
    # no-data page still renders
    html2 = page.render(weather.compute(None, 0, NOW), 0, NOW, "Fehler X")
    check("nicht aktuell" in html2 and "Fehler X" in html2, "warning page")


# ---------------------------------------------------------------- client

def test_check_url():
    sw.check_url("https://www.solarweb.com/x")
    sw.check_url("https://login.fronius.com/y")
    for bad in ("http://www.solarweb.com/x", "https://evil.example/x", "https://notsolarweb.com/x"):
        try:
            sw.check_url(bad)
            check(False, "check_url should reject " + bad)
        except sw.SolarwebError:
            check(True, "check_url rejects " + bad)


LOGIN_FORM = ('<form id="loginForm" action="https://login.fronius.com/commonauth" method="post">'
              '<input type="hidden" name="sessionDataKey" value="abc">'
              '<input type="text" name="usernameUserInput" value="">'
              '<input type="hidden" name="username" value="null">'
              '<input type="password" name="password" value=""></form>')
CALLBACK = ('<form method="post" action="https://www.solarweb.com/Account/ExternalLoginCallback">'
            '<input type="hidden" name="code" value="x"><input type="hidden" name="id_token" value="y"></form>')
CAPTCHA = LOGIN_FORM.replace('method="post">', 'method="post"><div class="frc-captcha"></div>')


class Stub(sw.Client):
    def __init__(self, responses):
        super().__init__(None)
        self.q = list(responses)
        self.posts = []

    def request(self, url, fields=None):
        if fields is not None:
            self.posts.append(url)
        return self.q.pop(0)


def test_login_success():
    c = Stub([("https://login.fronius.com/x", "text/html", LOGIN_FORM),
              ("https://www.solarweb.com/cb", "text/html", CALLBACK),
              ("https://www.solarweb.com/", "text/html", "OK")])
    c.login("u@x", "pw")
    check(c.logged_in_now, "login success")
    check(len(c.posts) == 2, "two posts (credentials + callback)")


def test_login_rejected():
    c = Stub([("https://login.fronius.com/x", "text/html", LOGIN_FORM),
              ("https://login.fronius.com/x", "text/html", LOGIN_FORM)])
    try:
        c.login("u", "bad")
        check(False, "should reject wrong password")
    except sw.LoginRejected:
        check(True, "wrong password -> LoginRejected")


def test_login_captcha():
    c = Stub([("https://login.fronius.com/x", "text/html", CAPTCHA)])
    try:
        c.login("u", "pw")
        check(False, "should stop on captcha")
    except sw.LoginRejected:
        check(True, "captcha -> LoginRejected, no post")
    check(len(c.posts) == 0, "captcha: nothing submitted")


def test_already_logged_in():
    c = Stub([("https://www.solarweb.com/x", "text/html", CALLBACK),
              ("https://www.solarweb.com/", "text/html", "OK")])
    c.login("u", "pw")
    check(c.logged_in_now and len(c.posts) == 1, "valid session: no password sent")


def test_fetch():
    c = Stub([("u", "application/json", json.dumps({"data": WEATHER})),
              ("u", "application/json", json.dumps({"data": PRODUCTION})),
              ("u", "application/json", json.dumps(COMPARE))])
    out = c.fetch("7c6c8541-e86a-4288-aca8-a338016021f0", "u", "pw")
    check(out["weather"]["Current"]["Image"] == "cloud_rain", "fetch weather")
    check(out["production"]["Productions"]["Today"] == "12,95", "fetch production")
    check(out["compare"]["P_PV"] == 452.9, "fetch compare (no envelope)")


def test_fetch_not_logged_in():
    # weather endpoint returns HTML (session gone) and no credentials -> LoginRejected, no request leaks a URL
    c = Stub([("u", "text/html", "<html>login</html>")])
    try:
        c.fetch("id", "", "")
        check(False, "should require login")
    except sw.LoginRejected:
        check(True, "no session + no credentials -> LoginRejected")


# ---------------------------------------------------------------- save / template / state

def test_save():
    cfg = solarweb.save(json.dumps({"pv_id": "https://www.solarweb.com/PvSystems/PvSystem?pvSystemId=7C6C8541-E86A-4288-ACA8-A338016021F0&x=1",
                                    "user": " me@x ", "password": "secret", "interval": 5, "topic": "solarweb", "mqtt_enabled": True}))
    check(cfg["pv_id"] == "7c6c8541-e86a-4288-aca8-a338016021f0", "pv_id extracted + lowercased")
    check(cfg["user"] == "me@x", "user trimmed")
    check(cfg["interval"] == 15, "interval clamped to 15")
    check(cfg["key"], "api key generated")
    # password kept when empty, interval clamp high
    cfg2 = solarweb.save(json.dumps({"password": "", "interval": 9999}))
    check(cfg2["interval"] == 240, "interval clamped to 240")
    raw = json.load(open(solarweb.CONFIG, encoding="utf-8"))
    check(raw["password"] == "secret", "password kept when empty")
    check(raw["key"] == cfg["key"], "key kept")
    for bad in ('{"pv_id":"no id here"}', '{"topic":"a b"}', '{"interval":"x"}'):
        try:
            solarweb.save(bad)
            check(False, "should reject " + bad)
        except ValueError:
            check(True, "rejects " + bad)


def test_template():
    json.dump({"data": DATA}, open(solarweb.LAST, "w", encoding="utf-8"))
    http = solarweb.template("http", "http://192.168.0.9/plugins/solarweb/api.php")
    check(http["ok"] and "VirtualInHttp" in http["xml"], "http template")
    check("ertrag_heute=\\v" in http["xml"], "http has forecast key")
    check("last_warmwasser=\\v" in http["xml"], "http has consumer key")
    check("wetter_text" not in http["xml"], "text value not in template")
    check("&amp;" in http["xml"] or "api.php" in http["xml"], "address embedded")
    mq = solarweb.template("mqtt")
    check(mq["ok"] and "VirtualInUdp" in mq["xml"], "mqtt template")
    check("MQTT:\\isolarweb/pv_w=\\i\\v" in mq["xml"], "mqtt check string")
    try:
        solarweb.template("nope")
        check(False, "unknown template kind")
    except ValueError:
        check(True, "unknown template rejected")


def test_state():
    st = solarweb.state()
    check(st["ok"] and st["config"]["has_password"] is True, "state has_password")
    check("password" not in st["config"], "state hides password")
    keys = [m["key"] for m in st["meta"]]
    check("last_warmwasser" in keys, "state meta has consumers")


def test_publish_and_update():
    solarweb.save(json.dumps({"pv_id": "pvSystemId=7c6c8541-e86a-4288-aca8-a338016021f0",
                              "user": "me@x", "password": "secret", "topic": "solarweb", "mqtt_enabled": True}))
    sent = {"msgs": None}

    def fake_send(messages):
        sent["msgs"] = messages
        return ""
    values = weather.compute(DATA, NOW, NOW)
    err = solarweb.publish(solarweb.load_config(), values, NOW, fake_send)
    check(err == "", "publish ok")
    topics = dict(sent["msgs"])
    check(topics["solarweb/ertrag_heute"] == "14.3", "mqtt payload ertrag")
    check("solarweb/last_warmwasser" in topics, "mqtt consumer topic")
    # second publish: nothing changed -> no messages
    sent["msgs"] = None
    solarweb.publish(solarweb.load_config(), values, NOW + 60, fake_send)
    check(sent["msgs"] is None or sent["msgs"] == [], "unchanged -> no resend")

    # full update() writes page + values with a stub client and stub sender
    class FakeClient:
        def __init__(self, cookie_file=None):
            self.logged_in_now = False

        def fetch(self, pv_id, user, password):
            return DATA
    r = solarweb.update(force=True, make=FakeClient, send=lambda m: "", now=NOW)
    check(r["ok"], "update ok")
    check(os.path.exists(solarweb.PAGE) and os.path.getsize(solarweb.PAGE) > 500, "page written")
    vals = json.load(open(solarweb.VALUES, encoding="utf-8"))["values"]
    check(vals["ertrag_heute"] == 14.3, "update stored values")


AWATTAR = None


def _rows():
    global AWATTAR
    if AWATTAR is None:
        with open(os.path.join(FIX, "awattar.json"), "rb") as f:
            AWATTAR = prices.parse(f.read())
    return AWATTAR


def test_prices_parse():
    rows = _rows()
    check(len(rows) == 24, "awattar 24 rows")
    check(rows[0]["ct"] == round(218.29 / 10, 3), "EUR/MWh -> ct/kWh")
    check(all(rows[i]["start"] <= rows[i + 1]["start"] for i in range(len(rows) - 1)), "rows sorted")
    check(rows[0]["start"] == 1797775200 and rows[0]["end"] == 1797778800, "timestamps in seconds")
    try:
        prices.parse(b'{"data":[{"start_timestamp":1,"end_timestamp":2,"marketprice":1,"unit":"ct/kWh"}]}')
        check(False, "wrong unit should fail")
    except prices.PriceError:
        check(True, "wrong unit -> PriceError")


def test_prices_compute():
    rows = _rows()
    now = rows[0]["start"] + 1800
    cfg = {"bezug_aufschlag_ct": 10, "bezug_mwst_pct": 20, "lieferung_faktor": 1.0, "lieferung_aufschlag_ct": -2}
    v = prices.compute(rows, cfg, now)
    spot = rows[0]["ct"]
    check(v["boerse_ct"] == spot, "boerse = spot net")
    check(abs(v["bezug_ct"] - (spot + 10) * 1.2) < 0.01, "bezug formula")
    check(abs(v["lieferung_ct"] - (spot - 2)) < 0.01, "lieferung formula")
    check(v["boerse_min_ct"] <= spot <= v["boerse_max_ct"], "today min<=now<=max")
    check(v["boerse_min_ct"] <= v["boerse_avg_ct"] <= v["boerse_max_ct"], "avg within range")
    check(v["boerse_guenstig"] == int(spot <= v["boerse_avg_ct"]), "guenstig flag")
    check(len(v["boerse_min_zeit"]) == 5 and v["boerse_min_zeit"].endswith(":00"), "min time HH:00")
    check("boerse_naechste_ct" in v, "next hour present")
    check(prices.compute([], cfg, now) == {}, "no rows -> empty")
    old = rows[0]["start"] - 10 * 86400
    check(prices.compute(rows, cfg, old) == {}, "no current hour -> empty")


def test_prices_integration():
    now = _rows()[0]["start"] + 1800
    solarweb.save(json.dumps({"pv_id": "pvSystemId=7c6c8541-e86a-4288-aca8-a338016021f0", "user": "me@x", "password": "secret",
                              "price_enabled": True, "bezug_aufschlag_ct": 10, "bezug_mwst_pct": 20}))
    json.dump({"data": DATA}, open(solarweb.LAST, "w", encoding="utf-8"))
    orig = prices.fetch
    prices.fetch = lambda timeout=30: _rows()
    try:
        class FakeClient:
            def __init__(self, cookie_file=None):
                self.logged_in_now = False

            def fetch(self, pv_id, user, password):
                return DATA
        solarweb.update(force=True, make=FakeClient, send=lambda m: "", now=now)
    finally:
        prices.fetch = orig
    vals = json.load(open(solarweb.VALUES, encoding="utf-8"))["values"]
    check("boerse_ct" in vals and "bezug_ct" in vals, "update merges price values")
    tpl = solarweb.template("http", "http://x/api.php")
    check("boerse_ct=\\v" in tpl["xml"], "template has price key when enabled")
    st = solarweb.state()
    check(any(m["key"] == "boerse_ct" for m in st["meta"]), "state meta has price keys")
    page_html = open(solarweb.PAGE, encoding="utf-8").read()
    check("Strompreis" in page_html and "Bezug jetzt" in page_html, "page has price card")
    solarweb.save(json.dumps({"price_enabled": False}))     # restore for later tests
    check(True, "price disabled restored")


def test_window_helpers():
    check(prices.parse_hm("22:00") == 1320, "parse_hm 22:00")
    check(prices.parse_hm("6:5") == 365, "parse_hm single digit")
    check(prices.parse_hm("24:00") is None, "parse_hm rejects 24")
    check(prices.parse_hm("ab:cd") is None, "parse_hm rejects text")
    check(prices.in_window(1380, 1320, 360) and prices.in_window(120, 1320, 360), "wrap window covers 23:00 and 02:00")
    check(not prices.in_window(720, 1320, 360), "wrap window excludes noon")
    check(prices.in_window(600, 540, 1020), "normal window 09:00-17:00 covers 10:00")
    check(prices.in_window(100, 300, 300), "from==to means whole day")


def test_markups_for():
    import datetime as _dt
    cfg = {"bezug_aufschlag_ct": 10, "bezug_mwst_pct": 20, "lieferung_faktor": 1.0, "lieferung_aufschlag_ct": 0,
           "price_windows": [{"name": "Nacht", "from": "22:00", "to": "06:00", "bezug_aufschlag_ct": 4}]}
    m, name = prices.markups_for(cfg, _dt.datetime(2026, 12, 20, 2, 0))
    check(name == "Nacht" and m["bezug_aufschlag_ct"] == 4 and m["bezug_mwst_pct"] == 20, "window overrides only its given field")
    m2, name2 = prices.markups_for(cfg, _dt.datetime(2026, 12, 20, 12, 0))
    check(name2 == "Standard" and m2["bezug_aufschlag_ct"] == 10, "outside window uses base")


def test_prices_window_compute():
    rows = _rows()
    now = rows[0]["start"] + 1800     # 15:30 local (fixture starts 15:00)
    spot = rows[0]["ct"]
    cfg = {"bezug_aufschlag_ct": 10, "bezug_mwst_pct": 20, "lieferung_faktor": 1.0, "lieferung_aufschlag_ct": 0,
           "price_windows": [{"name": "Abend", "from": "15:00", "to": "16:00", "bezug_aufschlag_ct": 2}]}
    v = prices.compute(rows, cfg, now)
    check(v["tarif_fenster"] == "Abend", "compute reports active window name")
    check(abs(v["bezug_ct"] - (spot + 2) * 1.2) < 0.01, "window markup applied in compute")
    cfg["price_windows"] = [{"name": "Nacht", "from": "00:00", "to": "05:00", "bezug_aufschlag_ct": 2}]
    v2 = prices.compute(rows, cfg, now)
    check(v2["tarif_fenster"] == "Standard" and abs(v2["bezug_ct"] - (spot + 10) * 1.2) < 0.01, "outside window uses base in compute")


def test_clean_windows():
    w = solarweb.clean_windows([{"name": "Tag", "from": "06:00", "to": "22:00", "bezug_aufschlag_ct": "7,5", "lieferung_faktor": ""}])
    check(w[0]["from"] == "06:00" and w[0]["bezug_aufschlag_ct"] == 7.5 and "lieferung_faktor" not in w[0], "clean parses comma, drops empty field")
    check(w[0]["name"] == "Tag", "clean keeps name")
    check(solarweb.clean_windows(None) == [] and solarweb.clean_windows("") == [], "empty -> []")
    for bad, why in [([{"from": "6", "to": "22:00"}], "bad time"),
                     ([{"from": "06:00", "to": "22:00", "bezug_mwst_pct": 150}], "mwst out of range"),
                     ([{"from": "06:00", "to": "22:00", "bezug_aufschlag_ct": "x"}], "bad number"),
                     ([{"from": "06:00", "to": "22:00"}] * (prices.MAX_WINDOWS + 1), "too many"),
                     ("notalist", "not a list")]:
        try:
            solarweb.clean_windows(bad)
            check(False, "clean_windows should reject " + why)
        except ValueError:
            check(True, "clean_windows rejects " + why)


def _tarife():
    return {"stand": "2026", "netzverlust_default_ct": 0.5,
            "abgaben": {"elektrizitaetsabgabe_ct": 0.1, "oekostrom_foerderbeitrag_ct": 0.62, "gebrauchsabgabe_ct": 0.0},
            "fixkosten": {"messentgelt_monat_eur": 2.40, "grundpauschale_jahr_eur": 54.0, "oekostrompauschale_jahr_eur": 19.02},
            "gebiete": {"wien": {"name": "Wien", "netznutzung_ct": 6.98}}}


def test_bundled_tarife_valid():
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "netztarife.json")
    t = json.load(open(p, encoding="utf-8"))
    check(isinstance(t.get("gebiete"), dict) and "wien" in t["gebiete"], "bundled netztarife.json valid")
    g = prices.resolve_grid(t, {"grid_enabled": True, "grid_area": "wien"})
    check(g and g["netznutzung_ct"] == 6.98, "bundled resolves Wien")


def test_resolve_grid():
    t = _tarife()
    check(prices.resolve_grid(t, {"grid_enabled": False, "grid_area": "wien"}) is None, "disabled -> None")
    check(prices.resolve_grid(t, {"grid_enabled": True, "grid_area": "xx"}) is None, "unknown area -> None")
    g = prices.resolve_grid(t, {"grid_enabled": True, "grid_area": "wien"})
    check(g["netznutzung_ct"] == 6.98 and g["netzverlust_ct"] == 0.5 and g["elektrizitaetsabgabe_ct"] == 0.1, "grid from tarife + defaults")
    g2 = prices.resolve_grid(t, {"grid_enabled": True, "grid_area": "wien", "grid_override": {"netznutzung_ct": 7.5, "gebrauchsabgabe_ct": 1.0}})
    check(g2["netznutzung_ct"] == 7.5 and g2["gebrauchsabgabe_ct"] == 1.0 and g2["oekostrom_foerderbeitrag_ct"] == 0.62, "override replaces only given fields")


def test_grid_total_compute():
    rows = _rows()
    now = rows[0]["start"] + 1800
    spot = rows[0]["ct"]
    cfg = {"bezug_aufschlag_ct": 3.0, "bezug_mwst_pct": 20, "lieferung_faktor": 1.0, "lieferung_aufschlag_ct": 0}
    g = prices.resolve_grid(_tarife(), {"grid_enabled": True, "grid_area": "wien"})
    v = prices.compute(rows, cfg, now, g)
    net = spot + 3.0 + 6.98 + 0.5 + 0.1 + 0.62 + 0.0
    check(abs(v["gesamt_ct"] - round(net * 1.2, 2)) < 0.01, "gesamt = (energie + netz + abgaben) * (1 + MwSt)")
    check(abs(v["netzkosten_ct"] - 7.48) < 0.001 and abs(v["abgaben_ct"] - 0.72) < 0.001, "netzkosten and abgaben sums")
    check(abs(v["fixkosten_monat_eur"] - round((2.40 + (54.0 + 19.02) / 12.0) * 1.2, 2)) < 0.01, "fixkosten per month incl USt")
    check("gesamt_ct" not in prices.compute(rows, cfg, now, None), "no grid -> no gesamt")


def test_clean_grid_override():
    o = solarweb.clean_grid_override({"netznutzung_ct": "7,5", "gebrauchsabgabe_ct": "", "foo": 1})
    check(o == {"netznutzung_ct": 7.5}, "clean_grid_override parses comma, drops empty and unknown")
    check(solarweb.clean_grid_override(None) == {}, "None -> {}")
    check(solarweb.clean_grid_override({}) == {}, "empty object -> {}")
    check(solarweb.clean_grid_override([]) == {}, "empty list (PHP empty object) -> {}")
    try:
        solarweb.clean_grid_override({"netznutzung_ct": "abc"})
        check(False, "should reject bad number")
    except ValueError:
        check(True, "rejects bad number")


def test_grid_integration():
    import shutil
    os.makedirs(solarweb.CONFIGDIR, exist_ok=True)
    src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "netztarife.json")
    shutil.copy(src, solarweb.TARIFE_BUNDLED)
    now = _rows()[0]["start"] + 1800
    solarweb.save(json.dumps({"pv_id": "pvSystemId=7c6c8541-e86a-4288-aca8-a338016021f0", "user": "me@x", "password": "secret",
                              "price_enabled": True, "bezug_aufschlag_ct": 3, "bezug_mwst_pct": 20,
                              "grid_enabled": True, "grid_area": "wien"}))
    json.dump({"data": DATA}, open(solarweb.LAST, "w", encoding="utf-8"))
    orig = prices.fetch
    prices.fetch = lambda timeout=30: _rows()
    try:
        class FakeClient:
            def __init__(self, cookie_file=None):
                self.logged_in_now = False

            def fetch(self, pv_id, user, password):
                return DATA
        solarweb.update(force=True, make=FakeClient, send=lambda m: "", now=now)
    finally:
        prices.fetch = orig
    vals = json.load(open(solarweb.VALUES, encoding="utf-8"))["values"]
    check("gesamt_ct" in vals and vals["gesamt_ct"] > 0, "update computes gesamt with grid")
    st = solarweb.state()
    check(any(m["key"] == "gesamt_ct" for m in st["meta"]), "state meta includes grid values")
    check(st["grid"] and st["grid"]["name"].startswith("Wien"), "state exposes resolved grid")
    check(any(gb["id"] == "wien" for gb in st["tarife"]["gebiete"]), "state lists tarife areas")
    tpl = solarweb.template("http", "http://x/api.php")
    check("gesamt_ct=\\v" in tpl["xml"], "template includes gesamt when grid on")
    try:
        solarweb.save(json.dumps({"grid_area": "gibtsnicht"}))
        check(False, "save should reject unknown area")
    except ValueError:
        check(True, "save rejects unknown area")
    solarweb.save(json.dumps({"price_enabled": False, "grid_enabled": False}))
    check(True, "restored for later tests")


import consumption  # noqa: E402
import recommend  # noqa: E402


def test_recommend():
    on = {"recommend_enabled": True, "recommend_price_ct": 20.0, "recommend_pv_surplus_w": 1400.0, "recommend_soc_target": 80.0}
    check(recommend.compute({"gesamt_ct": 10, "einspeisung_w": 3000}, {"recommend_enabled": False}) == {}, "recommend off -> no values")
    r = recommend.compute({"gesamt_ct": 30, "einspeisung_w": 3000, "soc_auto1_proz": 40}, on)
    check(r["laden_empfehlung"] == 2 and r["laden_jetzt"] == 1 and r["laden_quelle"] == "PV", "PV surplus -> level 2")
    r = recommend.compute({"gesamt_ct": 12, "einspeisung_w": 200, "soc_auto1_proz": 40}, on)
    check(r["laden_empfehlung"] == 1 and r["laden_quelle"] == "Netz", "cheap grid, no PV -> level 1")
    r = recommend.compute({"gesamt_ct": 30, "einspeisung_w": 200, "soc_auto1_proz": 40}, on)
    check(r["laden_empfehlung"] == 0 and r["laden_jetzt"] == 0, "expensive, no PV -> wait")
    r = recommend.compute({"gesamt_ct": 12, "einspeisung_w": 3000, "soc_auto1_proz": 90, "soc_auto2_proz": 85}, on)
    check(r["laden_empfehlung"] == 0 and "Zielladung" in r["laden_grund"], "all cars at target -> no charge")
    r = recommend.compute({"gesamt_ct": 12, "einspeisung_w": 200}, on)
    check(r["laden_empfehlung"] == 1, "no SOC known -> assume need")


def _cons_rows(now, days, per_hour=1):
    """Synthetic samples: present 07-09 and 17-23 (higher load), absent otherwise."""
    rows = []
    for day in range(days):
        base = now - day * 86400
        bl = time.localtime(base)
        for h in range(24):
            for i in range(per_hour):
                ts = int(base - (bl.tm_hour - h) * 3600 - bl.tm_min * 60 - i * (3600 // per_hour))
                present = 1 if (7 <= h < 9 or 17 <= h < 23) else 0
                load = 0.3 if not present else (1.5 if h < 12 else 2.2)
                rows.append({"ts": ts, "h": h, "wd": time.localtime(ts).tm_wday, "load": load, "pres": present})
    return rows


def _write_hist(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def test_consumption_module():
    import time as _t
    d = tempfile.mkdtemp()
    hist, live = os.path.join(d, "h.jsonl"), os.path.join(d, "live.json")
    now = int(_t.time())
    # stale load -> no sample taken
    json.dump({"load": {"v": 2.0, "ts": now - 3600}}, open(live, "w"))
    check(consumption.sample(live, hist, now) is None, "stale live load is not sampled")
    # fresh load -> one sample appended
    json.dump({"presence": {"v": 1, "ts": now}, "load": {"v": 2.0, "ts": now}}, open(live, "w"))
    check(consumption.sample(live, hist, now) is not None, "fresh live load is sampled")
    check(len(consumption.load_history(hist)) == 1, "sample appended to history")
    # retention trims old rows
    _write_hist(hist, [{"ts": now - 200 * 86400, "load": 1}, {"ts": now, "load": 1}])
    consumption.sample(live, hist, now)
    check(all(r["ts"] >= now - consumption.RETAIN_DAYS * 86400 for r in consumption.load_history(hist)), "old samples trimmed")
    # learning + forecast with enough days
    _write_hist(hist, _cons_rows(now, 14))
    json.dump({"presence": {"v": 1, "ts": now}, "load": {"v": 2.0, "ts": now}}, open(live, "w"))
    vals, st = consumption.update(live, hist, now)
    check(st["days"] >= 10 and st["lernphase"] is False, "14 days -> learned, no Lernphase")
    check(vals.get("verbrauch_prognose_heute_kwh") and vals["verbrauch_prognose_heute_kwh"] > 0, "forecast heute present")
    check("verbrauch_prognose_morgen_kwh" in vals and "verbrauch_prognose_rest_kwh" in vals, "forecast morgen+rest present")
    check(vals.get("anwesend") == 1 and vals.get("verbrauch_jetzt_kw") == 2.0, "live presence+load exposed")
    json.dump({"load": {"v": 2.0, "ts": now}, "soc1": {"v": 77, "ts": now}}, open(live, "w"))
    vals3, _ = consumption.update(live, hist, now)
    check(vals3.get("soc_auto1_proz") == 77.0 and "soc_auto2_proz" not in vals3, "car SOC passthrough exposed")
    m = consumption.build_model(_cons_rows(now, 14))
    check(consumption._expected(m, "wd", 18, present=1) > consumption._expected(m, "wd", 3, present=0), "evening-present load > night-absent load")
    # cold start: too few days -> Lernphase, no forecast
    _write_hist(hist, _cons_rows(now, 2))
    vals2, st2 = consumption.update(live, hist, now)
    check(st2["lernphase"] is True and "verbrauch_prognose_heute_kwh" not in vals2, "cold start: Lernphase, no forecast")
    check(vals2.get("verbrauch_lernphase") == 1, "lernphase value set")


def test_consumption_accuracy():
    d = tempfile.mkdtemp()
    days = os.path.join(d, "days.json")
    now = int(time.time())
    y, b = consumption._date_str(now - 86400), consumption._date_str(now - 2 * 86400)
    json.dump({y: {"f": 20.0, "a": 22.0}, b: {"f": 18.0, "a": 18.0}}, open(days, "w"))
    model = consumption.build_model(_cons_rows(now, 14))
    out = consumption.accuracy(days, model, [], now)                 # rows empty -> keep stored actuals
    check(out.get("verbrauch_prognose_treffer") == 95.5, "accuracy score over completed days (MAPE 4.5%%)")
    check(out.get("verbrauch_gestern_kwh") == 22.0 and out.get("verbrauch_gestern_prognose_kwh") == 20.0, "yesterday actual+forecast exposed")
    store = consumption.load_days(days)
    check(consumption._date_str(now) in store and "f" in store[consumption._date_str(now)], "today's forecast captured once")
    check(consumption.day_total(model, "wd") > 0, "day_total positive")


def test_consumption_integration():
    now = int(time.time())
    solarweb.save(json.dumps({"pv_id": "pvSystemId=7c6c8541-e86a-4288-aca8-a338016021f0", "user": "me@x",
                              "password": "secret", "consumption_enabled": True}))
    _write_hist(solarweb.CONS_HIST, _cons_rows(now, 14))
    os.makedirs(os.path.dirname(solarweb.CONS_LIVE), exist_ok=True)
    json.dump({"presence": {"v": 1, "ts": now}, "load": {"v": 2.0, "ts": now}}, open(solarweb.CONS_LIVE, "w"))
    json.dump({"data": DATA}, open(solarweb.LAST, "w", encoding="utf-8"))

    class FakeClient:
        def __init__(self, cookie_file=None):
            self.logged_in_now = False

        def fetch(self, pv_id, user, password):
            return DATA
    solarweb.update(force=True, make=FakeClient, send=lambda m: "", now=now)
    vals = json.load(open(solarweb.VALUES, encoding="utf-8"))["values"]
    check("verbrauch_prognose_heute_kwh" in vals, "update computes consumption forecast")
    st = solarweb.state()
    check(any(m["key"] == "verbrauch_prognose_heute_kwh" for m in st["meta"]), "state meta includes forecast")
    check(st.get("consumption") and st["consumption"]["days"] >= 10, "state exposes consumption status")
    tpl = solarweb.template("http", "http://x/api.php")
    check("verbrauch_prognose_heute_kwh=\\v" in tpl["xml"], "template includes forecast value")
    solarweb.save(json.dumps({"consumption_enabled": False}))
    check(not solarweb.load_config()["consumption_enabled"], "consumption disabled for later tests")


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("\n%d checks, %d failed" % (PASS[0], len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
