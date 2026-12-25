"""Gerätesuche im Heimnetz: Shelly, go-e, Fronius, OpenDTU, Tasmota, my-PV und HeishaMon samt ihren Messwerten.

Es wird nur gelesen (HTTP GET). Miniserver und der LoxBerry selbst werden ausgelassen.
Jeder Messwert bringt Adresse, Feld und Faktor mit und lässt sich in den Einstellungen als HTTP-Quelle übernehmen.
"""
import concurrent.futures
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.request

CONNECT_S = 0.7
HTTP_S = 2.5
LEISTUNG = ["grid", "load", "pv", "wwpower", "wp1", "wp2", "autos"]


class Stop(Exception):
    """a device that wants a login: no further questions"""


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))                      # sends nothing, only picks the network card
        return s.getsockname()[0]
    except OSError:
        return ""
    finally:
        s.close()


def is_open(ip, port):
    try:
        socket.create_connection((ip, port), CONNECT_S).close()
        return True
    except OSError:
        return False


def get(url):
    """-> JSON or None"""
    try:
        with urllib.request.build_opener(_Stay).open(urllib.request.Request(url, headers={"User-Agent": "LoxBerry-Strommanager"}), timeout=HTTP_S) as r:
            return json.loads(r.read(256 * 1024).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403) or "loxone" in str(e.headers.get("Server") or "").lower():
            raise Stop() from None
        return None
    except (OSError, ValueError, urllib.error.URLError):
        return None
    except Exception:  # noqa: BLE001 - broken answers of unknown devices
        return None


def number(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e7 else None


def dig(d, path):
    for p in path.split("."):
        if isinstance(d, list) and p.isdigit() and int(p) < len(d):
            d = d[int(p)]
        elif isinstance(d, dict):
            d = d.get(p)
        else:
            return None
    return d


class Fund:
    def __init__(self, ip, art, name="", modell=""):
        self.d = {"ip": ip, "art": art, "name": str(name or "")[:60], "modell": str(modell or "")[:60], "werte": []}

    def add(self, name, raw, url, feld, unit="kW", faktor=0.001, passt=None):
        x = number(raw)
        if x is not None:
            self.d["werte"].append({"n": name, "v": round(x * faktor, 3), "e": unit, "adresse": url, "feld": feld, "faktor": faktor,
                                    "passt": passt or (LEISTUNG if unit == "kW" else ["ww"] if unit == "°C" else ["soc", "soc1", "soc2"])})


def shelly(ip, ask):
    s = ask("http://%s/shelly" % ip)
    if not isinstance(s, dict) or not (s.get("type") or s.get("gen")):
        return None
    if s.get("gen"):
        f = Fund(ip, "Shelly", s.get("name") or s.get("id"), "%s Gen%s" % (s.get("app") or s.get("model") or "", s["gen"]))
        if s.get("auth_en"):
            f.d["hinweis"] = "Mit Passwort geschützt, Werte sind nicht lesbar."
            return f.d
        url = "http://%s/rpc/Shelly.GetStatus" % ip
        st = ask(url)
        for key, e in sorted(st.items()) if isinstance(st, dict) else []:
            if not isinstance(e, dict):
                continue
            kind, _, nr = key.partition(":")
            n = " %d" % (int(nr) + 1) if nr.isdigit() and int(nr) < 50 else ""
            if kind == "em":
                f.add("Leistung gesamt", e.get("total_act_power"), url, key + ".total_act_power")
            elif kind == "em1":
                f.add("Leistung Kanal" + n, e.get("act_power"), url, key + ".act_power")
            elif kind in ("switch", "pm1", "cover", "light"):
                f.add("Leistung" + (n if kind != "pm1" else ""), e.get("apower"), url, key + ".apower")
            elif kind == "temperature":
                f.add("Temperatur" + (" (Fühler)" if nr.isdigit() and int(nr) >= 100 else ""), e.get("tC"), url, key + ".tC", "°C", 1)
        return f.d
    f = Fund(ip, "Shelly", s.get("name") or s.get("hostname") or s.get("mac"), "%s Gen1" % s["type"])
    if s.get("auth"):
        f.d["hinweis"] = "Mit Passwort geschützt, Werte sind nicht lesbar."
        return f.d
    url = "http://%s/status" % ip
    st = ask(url)
    if isinstance(st, dict):
        f.add("Leistung gesamt", st.get("total_power"), url, "total_power")
        for kind in ("emeters", "meters"):
            for i, e in enumerate(st.get(kind) or []):
                f.add("Leistung %d" % (i + 1), dig(e, "power"), url, "%s.%d.power" % (kind, i))
        for i in sorted(st.get("ext_temperature") or {}):
            f.add("Temperatur Fühler %d" % (int(i) + 1 if i.isdigit() else 1), dig(st, "ext_temperature.%s.tC" % i), url, "ext_temperature.%s.tC" % i, "°C", 1)
    return f.d


def goe(ip, ask):
    url = "http://%s/api/status?filter=nrg" % ip
    s = ask("http://%s/api/status?filter=sse,fna,typ,nrg" % ip)
    if not isinstance(s, dict) or not s.get("sse"):
        return None
    f = Fund(ip, "go-e Charger", s.get("fna"), s.get("typ"))
    f.add("Ladeleistung", dig(s, "nrg.11"), url, "nrg.11", passt=["autos"])
    return f.d


def fronius(ip, ask):
    if not isinstance(ask("http://%s/solar_api/GetAPIVersion.cgi" % ip), dict):
        return None
    url = "http://%s/solar_api/v1/GetPowerFlowRealtimeData.fcgi" % ip
    d = ask(url)
    site, f = dig(d, "Body.Data.Site"), Fund(ip, "Fronius", "Wechselrichter")
    if not isinstance(site, dict):
        f.d["hinweis"] = "Die Solar API ist am Wechselrichter ausgeschaltet."
        return f.d
    f.add("PV-Leistung", site.get("P_PV") or 0, url, "Body.Data.Site.P_PV", passt=["pv"])
    f.add("Netz (+ Bezug)", site.get("P_Grid"), url, "Body.Data.Site.P_Grid", passt=["grid"])
    f.add("Hausverbrauch", site.get("P_Load"), url, "Body.Data.Site.P_Load", faktor=-0.001, passt=["load"])
    inv = dig(d, "Body.Data.Inverters")
    for i in sorted(inv) if isinstance(inv, dict) else []:
        f.add("Ladestand Speicher", dig(inv[i], "SOC"), url, "Body.Data.Inverters.%s.SOC" % i, "%", 1, ["soc"])
    return f.d


def opendtu(ip, ask):
    url = "http://%s/api/livedata/status" % ip
    d = ask(url)
    if not isinstance(d, dict) or "inverters" not in d or not isinstance(d.get("total"), dict):
        return None
    f = Fund(ip, "OpenDTU", "Hoymiles-Wechselrichter")
    f.add("PV-Leistung", dig(d, "total.Power.v"), url, "total.Power.v", passt=["pv"])
    return f.d


def tasmota(ip, ask):
    url = "http://%s/cm?cmnd=Status%%2010" % ip
    sns = dig(ask(url), "StatusSNS")
    if not isinstance(sns, dict):
        return None
    f = Fund(ip, "Tasmota", "")
    for sensor, e in sns.items():
        for k, x in e.items() if isinstance(e, dict) and "." not in sensor else []:
            if re.match(r"^(power(_(curr|cur|total|in))?|p_?(ges|total|akt)|watt)$", k, re.I):
                f.add("%s %s" % (sensor, k), x, url, "StatusSNS.%s.%s" % (sensor, k))
            elif k == "Temperature":
                f.add("%s Temperatur" % sensor, x, url, "StatusSNS.%s.%s" % (sensor, k), "°C", 1)
    return f.d


def mypv(ip, ask):
    url = "http://%s/data.jsn" % ip
    d = ask(url)
    if not isinstance(d, dict) or "device" not in d:
        return None
    f = Fund(ip, "my-PV", d.get("device"))
    for k in ("power_elwa2", "power"):
        if number(d.get(k)) is not None:
            f.add("Heizleistung", d[k], url, k, passt=["wwpower"])
            break
    f.add("Temperatur 1", d.get("temp1"), url, "temp1", "°C", 0.1)
    return f.d


def heishamon(ip, ask):
    url = "http://%s/json" % ip
    rows = dig(ask(url), "heatpump")
    if not isinstance(rows, list):
        return None
    f = Fund(ip, "HeishaMon", "Panasonic Aquarea")
    for i, e in enumerate(rows):
        name = str(dig(e, "Name") or "")
        try:
            x = float(dig(e, "Value"))
        except (TypeError, ValueError):
            continue
        if name == "DHW_Temp":
            f.add("Warmwasser", x, url, "heatpump.%d.Value" % i, "°C", 1)
        elif name in ("Heat_Power_Consumption", "DHW_Power_Consumption"):
            f.add("Strom Heizung" if name[0] == "H" else "Strom Warmwasser", x, url, "heatpump.%d.Value" % i, passt=["wp1", "wp2"] if name[0] == "H" else ["wwpower"])
    return f.d


ARTEN = (shelly, goe, fronius, opendtu, tasmota, mypv, heishamon)


def probe(ip, ask=get, reach=is_open):
    if reach(ip, 80):
        try:
            for art in ARTEN:
                d = art(ip, ask)
                if d:
                    return d
        except Stop:
            return None
        except (AttributeError, TypeError, KeyError, ValueError):        # looks similar, but is something else
            return None
    if reach(ip, 502):
        return dict(Fund(ip, "Modbus TCP", "Wechselrichter, Zähler oder Wärmepumpe").d, hinweis="Wird nicht direkt gelesen. Am einfachsten in Loxone einbinden und dann den Baustein auswählen.")
    return None


def scan(host="", skip=(), own=None, ask=get, reach=is_open):
    """-> found devices of the own network (/24) or of a single address. Raises ValueError."""
    if host:
        try:
            ip = ipaddress.IPv4Address(host)
        except ValueError:
            raise ValueError("Bitte eine Adresse wie 192.168.1.50 eingeben") from None
        if not ip.is_private or ip.is_loopback or ip.is_link_local:
            raise ValueError("Nur Adressen im Heimnetz sind möglich")
        if str(ip) in skip:
            raise ValueError("Das ist der Miniserver. Seine Werte über „Baustein auswählen“ übernehmen.")
        todo = [str(ip)]
    else:
        own = own or local_ip()
        if not own or not ipaddress.IPv4Address(own).is_private or ipaddress.IPv4Address(own).is_loopback:
            raise ValueError("Das Heimnetz wurde nicht erkannt")
        todo = [str(x) for x in ipaddress.ip_network(own + "/24", strict=False).hosts() if str(x) != own and str(x) not in skip]
    with concurrent.futures.ThreadPoolExecutor(max_workers=64) as pool:
        return [d for d in pool.map(lambda ip: probe(ip, ask, reach), todo) if d]
