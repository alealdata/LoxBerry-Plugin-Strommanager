"""Solarweb client: login and the two data requests of the overview page. Standard library only.

The requests are the ones the Solarweb page itself uses - not an official interface, Fronius can change them at any time.
Rules: the password only goes to login.fronius.com by https, the client identifies itself honestly as a script,
a captcha is never bypassed, and error texts never contain URLs (they can carry login tokens).
"""
import http.cookiejar
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

BASE = "https://www.solarweb.com"
PORTAL_HOST = "www.solarweb.com"
LOGIN_HOST = "login.fronius.com"
USER_AGENT = "LoxBerry-Plugin-Strommanager/0.8"
TIMEOUT = 30


class SolarwebError(Exception):
    """temporary problem (network, server, unexpected answer)"""


class LoginRejected(SolarwebError):
    """wrong e-mail/password or captcha: a retry without the user makes no sense (risk of a locked account)"""


class NotLoggedIn(SolarwebError):
    pass


class _Forms(HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms, self.captcha, self._form = [], False, None

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        cls = a.get("class", "").lower()
        if "captcha" in cls or "captcha" in a.get("name", "").lower():
            self.captcha = True
        if tag == "form":
            self._form = {"id": a.get("id", ""), "action": a.get("action", ""), "fields": {}}
            self.forms.append(self._form)
        elif tag == "input" and self._form is not None and a.get("name"):
            if a.get("type", "text").lower() not in ("checkbox", "radio", "submit", "button"):
                self._form["fields"][a["name"]] = a.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self._form = None


def parse_forms(html):
    p = _Forms()
    p.feed(html)
    return p


def check_url(url):
    u = urllib.parse.urlsplit(url)
    host = u.hostname or ""
    if u.scheme != "https" or not any(host == d or host.endswith("." + d) for d in ("solarweb.com", "fronius.com")):
        raise SolarwebError("Unerwartete Weiterleitung zu %s://%s" % (u.scheme, host))


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Client:
    def __init__(self, cookie_file=None):
        self.cookie_file = cookie_file
        self.jar = http.cookiejar.LWPCookieJar()
        if cookie_file and os.path.exists(cookie_file):
            try:
                self.jar.load(cookie_file, ignore_discard=True)
            except (OSError, http.cookiejar.LoadError):
                self.jar.clear()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), _Redirects())
        self.logged_in_now = False

    def request(self, url, fields=None):
        """-> (final URL, content type, text)"""
        check_url(url)
        data = urllib.parse.urlencode(fields).encode() if fields is not None else None
        req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, "Accept": "*/*",
                                                              "Accept-Language": "de-DE,de;q=0.9"})
        host = urllib.parse.urlsplit(url).hostname
        try:
            with self.opener.open(req, timeout=TIMEOUT) as r:
                raw = r.read(4 * 1024 * 1024)
                final, ctype = r.geturl(), r.headers.get("Content-Type", "").lower()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise NotLoggedIn("%s verweigert den Zugriff (HTTP %d)" % (host, e.code)) from None
            raise SolarwebError("%s antwortet mit HTTP %d" % (host, e.code)) from None
        except (urllib.error.URLError, OSError) as e:
            raise SolarwebError("%s nicht erreichbar (%s)" % (host, type(getattr(e, "reason", e)).__name__)) from None
        text = raw.decode("utf-8", "replace")
        if len(text) < 2000 and "Request Rejected" in text:
            raise SolarwebError("%s hat die Anfrage abgewiesen" % host)
        return final, ctype, text

    def _post(self, page_url, form, host):
        url = urllib.parse.urljoin(page_url, form["action"])
        u = urllib.parse.urlsplit(url)
        if u.scheme != "https" or u.hostname != host:
            raise SolarwebError("Unerwartetes Formularziel: %s://%s" % (u.scheme, u.hostname))
        return self.request(url, form["fields"])

    def login(self, user, password):
        """exactly one attempt"""
        url, _, html = self.request(BASE + "/Account/ExternalLogin?ReturnUrl=%2F")
        page = parse_forms(html)
        callback = self._callback(page)
        if callback is None:                                    # otherwise the Fronius session is still valid: no password needed
            form = next((f for f in page.forms if f["id"] == "loginForm"), None)
            if page.captcha:
                raise LoginRejected("Fronius verlangt ein Captcha. Bitte einmal im Browser bei Solarweb anmelden und es später erneut versuchen.")
            if form is None:
                raise SolarwebError("Anmeldeformular nicht gefunden – hat Fronius die Seite geändert?")
            form["fields"].update(usernameUserInput=user, username=user, password=password)
            url, _, html = self._post(url, form, LOGIN_HOST)
            page = parse_forms(html)
            callback = self._callback(page)
            if callback is None:
                if page.captcha:
                    raise LoginRejected("Fronius verlangt jetzt ein Captcha. Bitte einmal im Browser bei Solarweb anmelden.")
                if any(f["id"] == "loginForm" for f in page.forms):
                    raise LoginRejected("Fronius hat die Anmeldung abgelehnt – E-Mail und Passwort prüfen.")
                u = urllib.parse.urlsplit(url)
                raise SolarwebError("Unerwartete Seite nach der Anmeldung: %s%s" % (u.hostname, u.path))
        self._post(url, callback, PORTAL_HOST)
        self.logged_in_now = True
        self.save_cookies()

    @staticmethod
    def _callback(page):
        return next((f for f in page.forms if "id_token" in f["fields"]), None)

    def save_cookies(self):
        if not self.cookie_file:
            return
        for c in list(self.jar):
            if "nonce" in c.name.lower():                       # one-time cookies of the login would pile up
                self.jar.clear(c.domain, c.path, c.name)
        os.makedirs(os.path.dirname(self.cookie_file), exist_ok=True)
        tmp = self.cookie_file + ".tmp"
        os.close(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600))
        self.jar.save(tmp, ignore_discard=True)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.cookie_file)

    def get_json(self, path, name, pv_id, envelope=True):
        url, ctype, text = self.request("%s/%s/%s?pvSystemId=%s" % (BASE, path, name, urllib.parse.quote(pv_id)))
        if "json" not in ctype:
            raise NotLoggedIn("Solarweb verlangt eine Anmeldung")
        try:
            data = json.loads(text)
            data = data["data"] if envelope else data          # the power-flow answer has no "data" wrapper
            if not isinstance(data, dict):
                raise TypeError
            return data
        except (ValueError, KeyError, TypeError):
            raise SolarwebError("Solarweb liefert unerwartete Daten – stimmt die Anlagen-ID?") from None

    def day_chart(self, pv_id, day):
        """5-minute history of one day -> {"load": [24 x kWh], "pv": [24 x kWh], "n": number of points}"""
        url, ctype, text = self.request("%s/Chart/GetChartNew?pvSystemId=%s&year=%d&month=%d&day=%d&interval=day&view=consumption"
                                        % (BASE, urllib.parse.quote(pv_id), day.year, day.month, day.day))
        if "json" not in ctype and not text.lstrip().startswith("{"):
            raise NotLoggedIn("Solarweb verlangt eine Anmeldung")
        try:
            series = {s.get("id"): s.get("data") or [] for s in json.loads(text)["settings"]["series"]}
            load, pv, stamps = [0.0] * 24, [0.0] * 24, set()
            soc = [p for p in series.get("StateOfChargeAggregated", []) if p[1] is not None]
            out = {p[0]: p[1] or 0 for p in series.get("FromBattToConsumer", [])}
            # energy delivered while the level falls: gives the usable battery size
            falling = [(out[a[0]] / 12000.0, a[1] - b[1]) for a, b in zip(soc, soc[1:]) if b[1] < a[1] and out.get(a[0], 0) > 150]
            for name, target in (("FromGenToConsumer", load), ("FromBattToConsumer", load), ("FromGridToConsumer", load), ("FromGen", pv)):
                for ts, watt in series.get(name, []):
                    if watt is None:
                        continue
                    target[time.localtime(ts / 1000).tm_hour] += watt / 12000.0
                    if target is load:
                        stamps.add(ts)
        except (ValueError, KeyError, TypeError, AttributeError):
            raise SolarwebError("Solarweb liefert keinen lesbaren Tagesverlauf") from None
        return {"load": [round(x, 3) for x in load], "pv": [round(x, 3) for x in pv], "n": len(stamps),
                "batt": [round(sum(x[0] for x in falling), 2), round(sum(x[1] for x in falling), 1)]}

    def fetch(self, pv_id, user, password):
        """-> {"weather", "production" or None, "compare" or None}; logs in only when the saved session has ended"""
        try:
            weather = self.get_json("PvSystems", "GetWeatherWidgetData", pv_id)
        except NotLoggedIn:
            if not user or not password:
                raise LoginRejected("E-Mail und Passwort fehlen (Reiter Einstellungen)") from None
            self.login(user, password)
            try:
                weather = self.get_json("PvSystems", "GetWeatherWidgetData", pv_id)
            except NotLoggedIn:
                raise SolarwebError("Anmeldung angenommen, aber kein Zugriff auf die Anlage – stimmt die Anlagen-ID?") from None
        if not isinstance(weather.get("Forecast"), list):
            raise SolarwebError("Solarweb liefert keine Wettervorhersage")
        out = {"weather": weather, "production": None, "compare": None}
        try:
            out["production"] = self.get_json("PvSystems", "GetPvSystemProductionsAndEarnings", pv_id)
        except SolarwebError:
            pass                                               # the weather is still usable without it
        try:
            out["compare"] = self.get_json("ActualData", "GetCompareDataForPvSystem", pv_id, envelope=False)
        except SolarwebError:
            pass
        self.save_cookies()
        return out
