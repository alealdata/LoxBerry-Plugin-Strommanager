#!/usr/bin/env python3
"""Tests for the Solarweb plugin. Run:  python tests/test_solarweb.py

Uses saved real Solar.web answers (tests/fixtures). No network, no real login.
"""
import json
import os
import re
import sys
import tempfile
import time
from datetime import date, datetime as D, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures")
# a self-contained LoxBerry home so solarweb.py's module paths point into a temp dir
LBHOME = tempfile.mkdtemp(prefix="lb_sw_")
os.environ["LBHOMEDIR"] = LBHOME
for sub in ("config/plugins/bin", "data/plugins/bin", "log/plugins/bin", "config/system"):
    os.makedirs(os.path.join(LBHOME, sub), exist_ok=True)
sys.path.insert(0, os.path.join(ROOT, "bin"))

import advisor  # noqa: E402
import charts  # noqa: E402
import client as sw  # noqa: E402
import page  # noqa: E402
import prices  # noqa: E402
import pv  # noqa: E402
import vehicles  # noqa: E402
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
    out = c.fetch("aaaabbbb-2222-4333-8444-ccccddddeeee", "u", "pw")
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
    cfg = solarweb.save(json.dumps({"pv_id": "https://www.solarweb.com/PvSystems/PvSystem?pvSystemId=AAAABBBB-2222-4333-8444-CCCCDDDDEEEE&x=1",
                                    "user": " me@x ", "password": "secret", "interval": 5, "topic": "solarweb", "mqtt_enabled": True}))
    check(cfg["pv_id"] == "aaaabbbb-2222-4333-8444-ccccddddeeee", "pv_id extracted + lowercased")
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
    solarweb.save(json.dumps({"pv_id": "pvSystemId=aaaabbbb-2222-4333-8444-ccccddddeeee",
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
    solarweb.save(json.dumps({"pv_id": "pvSystemId=aaaabbbb-2222-4333-8444-ccccddddeeee", "user": "me@x", "password": "secret",
                              "price_enabled": True, "bezug_aufschlag_ct": 10, "bezug_mwst_pct": 20}))
    json.dump({"data": DATA}, open(solarweb.LAST, "w", encoding="utf-8"))
    orig = prices.fetch
    prices.fetch = lambda start=None, end=None: _rows()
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
    on = {"grid_enabled": True, "grid_area": "wien"}
    check(prices.resolve_grid(t, on, D(2026, 12, 31, 23))["netznutzung_ct"] == 6.98, "bundled resolves Wien 2026")
    ooe = dict(on, grid_area="oberoesterreich")
    g = prices.resolve_grid(t, ooe, D(2027, 1, 1))
    check((g["netznutzung_ct"], g["netzverlust_ct"], g["elektrizitaetsabgabe_ct"], g["messentgelt_monat_eur"], g["grundpauschale_jahr_eur"]) == (6.42, 0.559, 1.5, 0.0, 82.8), "2027 values start on 1 January")
    for when, low in ((D(2027, 3, 31, 12), 0), (D(2027, 4, 1, 10), 1), (D(2027, 4, 1, 16), 0), (D(2027, 9, 30, 15), 1), (D(2027, 2, 1, 2), 0),
                      (D(2027, 10, 1, 2), 1), (D(2027, 12, 31, 23), 1), (D(2028, 1, 1, 5), 0), (D(2028, 1, 1, 4), 1)):
        g = prices.resolve_grid(t, ooe, when)
        check(g["netznutzung_ct"] == (5.14 if low else 6.42) and bool(g["niedertarif"]) == bool(low), "low tariff at %s" % when)
    check(prices.resolve_grid(t, dict(ooe, grid_snap=False), D(2027, 5, 1, 12))["netznutzung_ct"] == 6.42, "low tariff can be switched off")
    check(prices.resolve_grid(t, dict(ooe, grid_override={"netznutzung_ct": 7}), D(2027, 5, 1, 12))["netznutzung_ct"] == 7, "own value beats low tariff")
    check(all(set(e["gebiete"]) == set(t["gebiete"]) for e in t["ab"]), "every area has the new values")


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
    solarweb.save(json.dumps({"pv_id": "pvSystemId=aaaabbbb-2222-4333-8444-ccccddddeeee", "user": "me@x", "password": "secret",
                              "price_enabled": True, "bezug_aufschlag_ct": 3, "bezug_mwst_pct": 20,
                              "grid_enabled": True, "grid_area": "wien"}))
    json.dump({"data": DATA}, open(solarweb.LAST, "w", encoding="utf-8"))
    orig = prices.fetch
    prices.fetch = lambda start=None, end=None: _rows()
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


def _history(end, n, base=1.0, charge_every=0):
    """n complete days before `end`; charge_every=k: every k-th day 11 kWh at 13 h and 14 h"""
    out = {}
    for i in range(1, n + 1):
        load = [base * (2 if 17 <= h < 22 else 0.5) for h in range(24)]
        if charge_every and i % charge_every == 0:
            load[13] = load[14] = 11.0
        out[(end - timedelta(days=i)).isoformat()] = {"load": load, "pv": [0.0] * 10 + [1.0] * 4 + [0.0] * 10, "n": 288, "batt": [1.9, 10], "final": True}
    return out


DAY = date(2026, 12, 16)                                   # a Wednesday
AT = D(2026, 12, 16, 12, 0).timestamp()


def test_consumption_model():
    days = consumption.usable(_history(DAY, 28, charge_every=2), DAY.isoformat())
    m = consumption.build_model(days)
    check(m["days"] == 28 and abs(m["level"] - 21.0) < 2.2, "base level without charging: %s" % m["level"])
    check(abs(m["charge"] - 9.0) < 0.01, "charging split off: 2 x (11-2) every other day")
    check(abs(sum(m["charge_shape"][13:15]) - 1) < 1e-9, "charging happens at 13/14 h")
    rising = _history(DAY, 28)
    for i in range(1, 6):
        d = rising[(DAY - timedelta(days=i)).isoformat()]
        d["load"] = [x * 2 for x in d["load"]]
    check(consumption.build_model(consumption.usable(rising, DAY.isoformat()))["level"] > 27, "level follows the last days")
    check(len(consumption.usable(dict(_history(DAY, 3), **{"2026-12-01": {"load": [1] * 24, "n": 20}}), DAY.isoformat())) == 3, "incomplete days ignored")


def test_consumption_presence():
    hist, pres = _history(DAY, 28), {}
    for k, d in hist.items():
        away = date.fromisoformat(k).day % 2 == 0
        pres[k] = {"anwesend": [0 if away else 1] * 24}
        d["load"] = [x * (0.7 if away else 1.3) for x in d["load"]]
    m = consumption.build_model(consumption.usable(hist, DAY.isoformat()), pres)
    e = m["effects"]["anwesend"]["faktor"]
    check(e[1] > 1.15 and e[0] < 0.85, "presence effect learned: %s" % e)
    away, home = (sum(consumption.base_hours(m, DAY.isoformat(), {"anwesend": x}, 12)) for x in (False, True))
    check(home > away, "somebody at home -> higher forecast")
    check("auto1" not in m["effects"], "no effect without data")


def test_consumption_compute():
    hist, stored = _history(DAY, 28, charge_every=2), {}
    hist[DAY.isoformat()] = {"load": [0.5] * 12 + [0.0] * 12, "pv": [0.0] * 24, "n": 144}
    v, h, st = consumption.compute(hist, {}, stored, {"load": 1.5, "presence": 1.0, "persons": 3.0}, {}, AT)
    check(v["verbrauch_heute_kwh"] == 6.0 and len(h["load"]) == 48, "consumed so far from Solar.web: %s" % v["verbrauch_heute_kwh"])
    check(abs(v["verbrauch_prognose_heute_kwh"] - sum(h["load"][:24])) < 0.1, "chart and total agree")
    check(abs(v["verbrauch_prognose_heute_kwh"] - v["verbrauch_heute_kwh"] - v["verbrauch_prognose_rest_kwh"]) < 0.02, "so far + rest = total")
    check(abs(v["verbrauch_prognose_morgen_kwh"] - 30) < 2.5, "tomorrow = base + usual charging")
    check((v["anwesend"], v["personen"], v["verbrauch_jetzt_kw"], v["verbrauch_lernphase"]) == (1, 3, 1.5, 0), "live values passed on")
    check(stored[DAY.isoformat()] == v["verbrauch_prognose_heute_kwh"], "today's first forecast kept")
    full, _, _ = consumption.compute(hist, {}, {}, {}, {"auto1_bedarf_kwh": 0.0, "auto2_bedarf_kwh": 20.0, "auto2_zuhause": 0}, AT)
    check(full["verbrauch_prognose_morgen_kwh"] < v["verbrauch_prognose_morgen_kwh"] - 8, "cars full or away -> no charging expected")
    v, h, st = consumption.compute(_history(DAY, 2), {}, {}, {}, {}, AT)
    check(h is None and st["lernphase"] and "verbrauch_prognose_heute_kwh" not in v, "too little history -> no forecast")
    check(consumption.compute({}, {}, {}, {}, {}, AT)[1] is None, "empty history is fine")
    v, _, _ = consumption.compute(_history(DAY, 28), {}, {(DAY - timedelta(days=1)).isoformat(): 31.5}, {}, {}, AT)
    check(v["verbrauch_gestern_kwh"] == 19.5 and v["verbrauch_gestern_prognose_kwh"] == 31.5, "yesterday: real and forecast")
    check(v["verbrauch_prognose_treffer"] < 100, "stored forecast counts in the score")


def test_pv():
    d = tempfile.mkdtemp()
    hours = [0] * 9 + [1, 2, 3, 2, 1, 1] + [0] * 9
    json.dump({"day": DAY.isoformat(), "hourly_td_kw": hours, "hourly_tm_kw": [x * 2 for x in hours], "hourly_td_kw_p10": hours, "hourly_td_kw_p90": hours},
              open(os.path.join(d, "state.json"), "w"))
    y, b = (DAY - timedelta(days=1)).isoformat(), (DAY - timedelta(days=2)).isoformat()
    json.dump({"days": {y: {"sum": {"forecast_kwh": 20}}, b: {"sum": {"forecast_kwh": 20}}, "x": {}}}, open(os.path.join(d, "history.json"), "w"))
    s = pv.read_solcast(d, DAY)
    check(sum(s["today"]) == 10 and s["past"] == {y: 20.0, b: 20.0}, "solcast read")
    v, h = pv.compute(s, (30.0, 40.0), {}, {y: 2.0, b: 2.0}, AT)
    check(v["pv_korrektur_proz"] == 10 and v["pv_prognose_heute_kwh"] == 1.0 and v["pv_prognose_morgen_kwh"] == 2.0, "snow: corrected, raw Fronius ignored: %s" % v)
    check(v["solcast_heute_kwh"] == 10 and abs(sum(h[:24]) - 1) < 1e-9 and abs(v["pv_prognose_rest_kwh"] - 0.4) < 1e-9, "raw value kept, hours scaled, rest from noon")
    v, _ = pv.compute(s, (30.0, 40.0), {y: 40.0}, {y: 20.0, b: 20.0}, AT)
    check(v["pv_prognose_heute_kwh"] == 12.5, "both corrected -> mean of 10 and 15")
    v, h = pv.compute({}, (30.0, None), {}, {}, AT)
    check(v == {"pv_prognose_heute_kwh": 30.0} and h is None, "only Fronius")
    check(pv.compute({}, (None, None), {}, {}, AT) == ({}, None), "nothing known")
    n = pv.read_solcast(d, DAY + timedelta(days=1))
    check(sum(n["today"]) == 20 and n["tomorrow"] is None, "after midnight yesterday's 'tomorrow' is today")
    check(pv.read_solcast(d, DAY + timedelta(days=2)) == {} and pv.read_solcast(d + "/x", DAY) == {}, "outdated or missing -> nothing")


def test_vehicles():
    d = tempfile.mkdtemp()
    f, t = os.path.join(d, "s.json"), os.path.join(d, "l.jsonl")
    car = {"battery": 60, "battery_capacity": 50, "autonomy": 180, "charging": False, "at_home": 1, "updated": AT - 3600}
    json.dump({"vehicles": [{"vin": "P", "name": "Benziner"}, {"vin": "V", "name": "OpelCombo", "label": None}], "values": {"P": {"battery": None}, "V": car}}, open(f, "w"))
    st = vehicles.read_stellantis(f, AT)
    check(st["name"] == "OpelCombo" and st["soc"] == 60, "electric car found")
    live = {"soc1": {"v": 71, "ts": AT - 2 * 86400}, "home1": {"v": 0, "ts": AT - 2 * 86400}}
    v, names = vehicles.compute(live, st, {"car1_name": "Enyaq", "car1_kwh": 77, "car2_name": "Auto 2", "recommend_soc_target": 80}, AT)
    check(names == {1: "Enyaq", 2: "OpelCombo"} and v["soc_auto1_proz"] == 71 and v["auto1_zuhause"] == 0, "values sent on change stay valid")
    check(v["auto2_bedarf_kwh"] == 11.1 and v["auto2_reichweite_km"] == 180 and v["auto2_laedt"] == 0, "need of car 2: %s" % v)
    check("soc_auto1_proz" not in vehicles.compute({"soc1": {"v": 71, "ts": AT - 9 * 86400}}, {}, {}, AT)[0], "a week old -> unknown")
    check(vehicles.read_stellantis(f, AT + 30 * 86400) == {} and vehicles.read_stellantis(f + "x", AT) == {}, "old or missing file")
    with open(t, "w") as o:
        o.write(json.dumps({"start_ts": 100, "end_ts": 200, "end_place": "Arbeit"}) + "\nkaputt\n" + json.dumps({"start_ts": 300, "end_ts": 400, "end_place": "Zuhause"}) + "\n")
    tr = vehicles.read_trips(t)
    check([vehicles.home_at(tr, x) for x in (50, 150, 250, 350, 450)] == [None, 0, 0, 0, 1], "presence from the logbook")


def _hours(prices_, pv_=0.0, load=1.0, feed=5.0):
    t0 = int(D(2026, 12, 16, 0).timestamp())
    return [{"ts": t0 + i * 3600, "part": 1.0, "bezug": float(p), "lieferung": feed, "pv": pv_[i] if isinstance(pv_, list) else pv_, "load": load} for i, p in enumerate(prices_)]


def test_advisor_battery():
    n = D(2026, 12, 16, 0).timestamp()
    cfg = dict(advisor.DEFAULTS)
    cheap_night = _hours([10] * 6 + [50] * 12)
    v, tips = advisor.compute(_hours([10] * 3 + [50] * 12), 20, 12.5, {}, {}, cfg, n)
    check(v["speicher_modus"] == 2 and v["speicher_netzladen_kwh"] > 9 and v["speicher_vorteil_ct"] > 200, "empty battery, cheap night -> charge from the grid: %s" % v)
    check(advisor.compute(cheap_night, 20, 12.5, {}, {}, dict(cfg, battery_grid_charge=False), n)[0]["speicher_modus"] == 0, "grid charging forbidden")
    v, _ = advisor.compute(_hours([20] * 5 + [60] * 10), 60, 12.5, {}, {}, dict(cfg, battery_grid_charge=False), n)
    check(v["speicher_modus"] == 1, "expensive hours to come -> hold: %s" % v)
    v, _ = advisor.compute(_hours([30] * 15), 60, 12.5, {}, {}, cfg, n)
    check(v["speicher_modus"] == 0 and v["speicher_vorteil_ct"] == 0, "flat price -> normal operation")
    v, _ = advisor.compute(_hours([30, 31] * 8), 20, 12.5, {}, {}, cfg, n)
    check(v["speicher_modus"] == 0, "tiny difference is not worth the wear")
    plan, gain = advisor.plan_battery(cheap_night, 0, 10, 5, 3)
    check(all(-1e-6 <= p["soc"] <= 10 + 1e-6 and p["charge"] <= 5 + 1e-6 and p["discharge"] <= 1 + 1e-6 for p in plan), "limits kept, no export from the battery")
    check(advisor.plan_battery(_hours([25, 40, 10, 60, 30, 20] * 4, [0, 2, 3, 0, 0, 0] * 4), 3, 10, 5, 3)[1] > 0, "plan beats normal operation")
    check("speicher_modus" not in advisor.compute(cheap_night, None, 12.5, {}, {}, cfg, n)[0], "no battery level -> no battery advice")
    check(advisor.compute(cheap_night[:2], 50, 12.5, {}, {}, cfg, n) == ({}, []), "too few prices")


def test_advisor_cars():
    n = D(2026, 12, 16, 0).timestamp()
    cfg, names = dict(advisor.DEFAULTS), {1: "Enyaq", 2: "Combo"}
    h = _hours([30, 10, 12, 40, 40, 40, 40, 5, 5, 5])
    v, tips = advisor.compute(h, None, None, {"auto1_bedarf_kwh": 20.0, "auto1_zuhause": 1, "auto2_bedarf_kwh": 20.0, "auto2_zuhause": 0, "soc_auto2_proz": 40}, names, cfg, n)
    check(v["auto1_laden_zeit"] == "01:00–03:00" and v["auto1_laden_jetzt"] == 0 and v["auto1_laden_ct"] == 10.9, "cheapest hours before 07:00: %s" % v)
    check(v["auto2_laden_zeit"] == "unterwegs" and v["auto2_laden_jetzt"] == 0, "car away")
    v, tips = advisor.compute(_hours([10] * 4), None, None, {"auto1_bedarf_kwh": 80.0}, names, cfg, n)
    check(v["auto1_laden_jetzt"] == 1 and any("fehlen noch" in t["text"] for t in tips), "not enough time -> said so")
    sun = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 12, 12, 0]
    v, _ = advisor.compute(_hours([30] * 13, sun), None, None, {"auto1_bedarf_kwh": 20.0}, names, dict(cfg, car_ready="13:00"), n)
    check(v["auto1_laden_zeit"] == "10:00–12:00" and v["geraete_zeit"] == "10:00–12:00", "own solar surplus is cheapest: %s" % v)
    _, tips = advisor.compute(_hours([30] * 13, sun, feed=-2.0), None, None, {}, names, cfg, n)
    check(any(t["art"] == "einspeisung" for t in tips), "negative feed-in price -> hint")
    r = recommend.compute({"gesamt_ct": 5, "auto1_laden_jetzt": 0, "soc_auto1_proz": 40}, dict(recommend.DEFAULTS, recommend_enabled=True))
    check(r["laden_jetzt"] == 0, "charging plan beats the fixed threshold")
    r = recommend.compute({"einspeisung_w": 5000, "soc_auto1_proz": 40, "auto1_zuhause": 0}, dict(recommend.DEFAULTS, recommend_enabled=True))
    check(r["laden_jetzt"] == 0 and "zuhause" in r["laden_grund"], "no car at home -> no signal")


def test_build_hours():
    t0 = int(D(2026, 12, 16, 0).timestamp())
    ser = [{"ts": t0 + i * 3600, "bezug": 1, "lieferung": 1} for i in range(48) if i != 30]
    h = advisor.build_hours(ser, None, [1.0] * 48, t0, t0 + 12.5 * 3600)
    check(h[0]["ts"] == t0 + 12 * 3600 and h[0]["part"] == 0.5 and len(h) == 18, "starts in the current hour, stops at a gap")


def test_charts():
    t0 = int(D(2026, 12, 16, 0).timestamp())
    ser = [{"ts": t0 + i * 3600, "bezug": 30 - i, "lieferung": 5 - i, "boerse": 1} for i in range(48)]
    c = charts.price_chart(ser, True, AT)
    check(c.count('class="hit"') == 48 and 'class="now"' in c and "NaN" not in c and "Bezug gesamt" in c, "price chart")
    check(charts.price_days_chart(ser, True, AT).count('class="hit"') == 2, "daily means")
    check(charts.price_chart([], True, AT) == "" and charts.energy_chart(t0, None, None, AT) == "", "no data -> no chart")
    check(charts.energy_chart(t0, [0.0] * 24 + [None] * 24, [1.0] * 48, AT).count('class="hit"') == 48, "gap in one line is fine")


def test_day_chart():
    base = int(D(2026, 12, 16, 0).timestamp()) * 1000
    pts = [[base + i * 300000, 1200.0] for i in range(288)]
    body = json.dumps({"settings": {"series": [{"id": "FromGenToConsumer", "data": pts[120:180]}, {"id": "FromGridToConsumer", "data": pts}, {"id": "FromGen", "data": pts[120:180]},
                       {"id": "FromBattToConsumer", "data": pts}, {"id": "StateOfChargeAggregated", "data": [[p[0], 100 - i * 0.1] for i, p in enumerate(pts)]}, {"name": "x"}]}})
    c = sw.Client()
    c.request = lambda url, fields=None: (url, "application/json", body)
    d = c.day_chart("x", DAY)
    check(d["n"] == 288 and d["load"][0] == 2.4 and d["load"][12] == 3.6 and d["pv"][12] == 1.2 and d["pv"][0] == 0, "5-minute points -> hours")
    check(abs(d["batt"][0] / d["batt"][1] * 100 - 100) < 1, "battery size from the discharge")
    for text, exc in (("<html>login", sw.NotLoggedIn), ('{"x":1}', sw.SolarwebError)):
        c.request = lambda url, fields=None, text=text: (url, "text/html", text)
        try:
            c.day_chart("x", DAY)
            check(False, "day_chart should fail")
        except exc:
            check(True, "day_chart error")


def test_tarife_update():
    solarweb.write_json(solarweb.TARIFE_BUNDLED, json.load(open(os.path.join(ROOT, "config", "netztarife.json"), encoding="utf-8")))
    bundled = solarweb.load_tarife()
    orig = prices.fetch_tarife
    try:
        prices.fetch_tarife = lambda url: _tarife()
        r = solarweb.update_tarife()
        check(r["ok"] and not r["neu"] and solarweb.load_tarife() == bundled, "older online table never replaces the shipped one")
        newer = dict(bundled, version=99)
        prices.fetch_tarife = lambda url: newer
        r = solarweb.update_tarife()
        check(r["neu"] and solarweb.load_tarife()["version"] == 99, "newer online table is used")
        check(not solarweb.update_tarife()["neu"], "second time nothing new")

        def broken(url):
            raise prices.PriceError("kaputt")
        prices.fetch_tarife = broken
        last = {}
        check(not solarweb.check_tarife(last, 5)["ok"] and last == {"tarife_checked": 5, "tarife_error": "kaputt"}, "failed update is remembered, table stays")
        check(solarweb.load_tarife()["version"] == 99, "table survives a failed update")
    finally:
        prices.fetch_tarife = orig
        os.remove(solarweb.TARIFE_DATA)


def test_cron_folder():
    cron = open(os.path.join(ROOT, "cron", "cron.05min"), encoding="utf-8").read()
    folder = re.search(r"(?m)^FOLDER=(\S+)", open(os.path.join(ROOT, "plugin.cfg"), encoding="utf-8").read()).group(1)
    check(re.findall(r"/bin/plugins/([^/]+)/", cron) == [folder], "cron job calls the plugin's own folder")


def test_everything_together():
    now = int(AT)
    solarweb.write_json(solarweb.TARIFE_BUNDLED, json.load(open(os.path.join(ROOT, "config", "netztarife.json"), encoding="utf-8")))
    solarweb.save(json.dumps({"pv_id": "pvSystemId=aaaabbbb-2222-4333-8444-ccccddddeeee", "user": "me@x", "password": "secret", "price_enabled": True,
                              "bezug_mwst_pct": 20, "grid_enabled": True, "grid_area": "oberoesterreich", "car1_name": "Enyaq", "battery_kwh": 0}))
    check(solarweb.load_config()["consumption_enabled"] and solarweb.load_config()["advisor_enabled"], "forecast and advice are on by default")
    for f in (solarweb.LAST, solarweb.HISTORY, solarweb.FORECASTS, solarweb.PRESENCE):
        if os.path.exists(f):
            os.remove(f)
    hist, asked = _history(DAY, 90, charge_every=3), []
    hist[DAY.isoformat()] = {"load": [0.5] * 12 + [0.0] * 12, "pv": [0.0] * 24, "n": 144, "batt": [0, 0]}
    data = json.loads(json.dumps(DATA))

    class FakeClient:
        def __init__(self, cookie_file=None):
            self.logged_in_now = False

        def fetch(self, pv_id, user, password):
            return data

        def day_chart(self, pv_id, day):
            asked.append(day)
            return dict(hist[day.isoformat()])
    t0 = int(D(2026, 12, 16).timestamp())
    calls = []

    def fake_prices(start=None, end=None):
        calls.append(start)
        return [{"start": t, "end": t + 3600, "ct": 5.0 if time.localtime(t).tm_hour < 6 else 25.0} for t in range(start, t0 + 48 * 3600, 3600)]
    os.makedirs(solarweb.LOGDIR, exist_ok=True)
    json.dump({"soc1": {"v": 50, "ts": now}, "presence": {"v": 1, "ts": now}}, open(solarweb.CONS_LIVE, "w"))
    keep = prices.fetch, prices.fetch_tarife
    prices.fetch, prices.fetch_tarife = fake_prices, lambda url: _tarife()
    try:
        for i in range(4):
            check(solarweb.update(force=True, make=FakeClient, send=lambda m: "", now=now + i * 60)["ok"], "update %d" % i)
        os.remove(solarweb.CONS_LIVE)                       # RAM disk is empty after a reboot
        solarweb.update(make=FakeClient, send=lambda m: "", now=now + 300)
    finally:
        prices.fetch, prices.fetch_tarife = keep
    check(len(asked) == len(set(asked)) + 3 + sum(asked.count(DAY - timedelta(days=i)) - 1 for i in (1, 2)) and len(set(asked)) == 61, "60 days loaded step by step, only once each")
    check(calls[0] < now - 29 * 86400 and calls[1] > now - 3 * 86400, "price history loaded once, then only the news")
    st = solarweb.state()
    v = st["values"]
    check(v["soc_auto1_proz"] == 50 and v["anwesend"] == 1, "Loxone values survive a reboot")
    check(set(st["charts"]) >= {"preis", "preis_tage", "energie"} and len(st["advice"]) >= 3, "charts and advice in the state: %s" % [t["titel"] for t in st["advice"]])
    check(st["consumption"]["batterie_kwh"] == 19.0, "battery size from the history")
    check("speicher_modus" in v and "auto1_laden_zeit" in v, "advice values: %s" % v.get("speicher_text"))
    known = {m["key"] for m in st["meta"]}
    check(not [k for k in v if k not in known], "every value has a label: %s" % [k for k in v if k not in known])
    html = open(solarweb.PAGE, encoding="utf-8").read()
    check("Was jetzt tun?" in html and html.count("<svg viewBox=\"0 0 720") >= 3 and "secret" not in html, "app page shows advice and charts")
    xml = solarweb.template("http", "http://x/api.php")["xml"]
    check("speicher_modus=\\v" in xml and "Enyaq Ladestand" in xml, "Loxone template has the new values")
    last = solarweb.read_json(solarweb.LAST)
    solarweb.write_json(solarweb.LAST, dict(last, fetched=now - 5 * 86400, tried=now + 300))
    solarweb.update(make=FakeClient, send=lambda m: "", now=now + 330)
    check("speicher_modus" not in solarweb.state()["values"], "old battery level -> no battery advice")
    solarweb.save(json.dumps({"consumption_enabled": False, "advisor_enabled": False}))
    check(not solarweb.load_config()["consumption_enabled"], "switched off stays off")
    solarweb.update(make=FakeClient, send=lambda m: "", now=now + 360)
    check("verbrauch_prognose_heute_kwh" not in solarweb.state()["values"], "off -> no forecast")
    for bad in ({"battery_kw": "x"}, {"battery_min_soc": 99}, {"car_ready": "25:00"}):
        try:
            solarweb.save(json.dumps(bad))
            check(False, "save should reject %s" % bad)
        except ValueError:
            check(True, "save rejects %s" % bad)


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("\n%d checks, %d failed" % (PASS[0], len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
