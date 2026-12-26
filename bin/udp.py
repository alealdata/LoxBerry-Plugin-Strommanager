"""UDP to a Loxone Miniserver (virtual UDP input) and detection of UDP ports used twice.

Datagram per value: "<key>=<value>" (numbers only - Loxone UDP inputs take numbers via \\v),
always with the prefix ("strommanager pv_w=1200"): a virtual UDP input searches for text, and "pv_w=" alone would also match other names.

Known UDP ports ("Who else sends to this Miniserver port?"):
- Miniserver itself (7070/7071/7090/7091/7700/7777 are used by Loxone)
- LoxBerry MQTT Gateway: config/system/mqttgateway.json Main.udpport (to the Miniserver, default 11883)
  and general.json Mqtt.Udpinport (UDP-In on the LoxBerry, default 11884)
- Shelly Manager (shellymgr): device targets data/plugins/shellymgr/udp_ports.json ("ip:port") and the
  virtual UDP inputs read from the Loxone project (config shelly.json "loxone_ports")
- Stellantis (stellantis): udp_port (to the Miniserver), udp_cmd_port (UDP-In on the LoxBerry)
- the project stored on the Miniserver: virtual UDP inputs and outputs (projekt.py)
- every other plugin: keys containing "udp" and "port" in its config files (JSON, cfg/ini/conf)
"""
import json
import os
import re
import socket
import time

MINISERVER_PORTS = {7070: "Miniserver (Loxone Config)", 7071: "Miniserver (Loxone Config)", 7090: "Miniserver (Loxone-intern)",
                    7091: "Miniserver (Loxone-intern)", 7700: "Miniserver (Loxone-intern)", 7777: "Miniserver (Loxone Link/Air)"}
PLUGIN_NAMES = {"shellymgr": "Shelly Manager", "stellantis": "Stellantis Vehicles", "awtrixng": "AWTRIX Manager",
                "liveact": "Live Activities", "abfall": "Abfallkalender", "upsbridge": "USV-Bridge", "weather4lox": "Weather4Lox", "pvsolcast_ng": "PV Solcast NG", "mqttgateway": "MQTT Gateway"}
DEFAULTS = {"udp_enabled": False, "udp_ms": "1", "udp_port": 0, "udp_prefix": "strommanager", "udp_fast": True, "udp_keys": None}      # None = the recommended values
RESEND = 600                                  # everything again now and then: the Miniserver forgets after a restart, datagrams get lost
FLOW_KEYS = ("netz_w", "bezug_w", "einspeisung_w", "pv_w", "verbrauch_w", "batterie_w", "batterie_soc", "autark", "wp1_kw", "wp2_kw", "autos_kw", "waschen_kw", "ww_leistung_kw", "ww_temp", "daten_ok")
RECOMMENDED = ("netz_w", "pv_w", "verbrauch_w", "batterie_w", "batterie_soc", "daten_ok",
               "em_offset_kw", "em_min_soc_proz", "em_max_speicher_kw", "lm_max_kw", "last_stufe", "wb_eco_kw", "wb_max_kw", "lebenszeichen", "laden_jetzt", "laden_empfehlung", "auto1_laden_jetzt", "auto2_laden_jetzt",
               "ww_heizen_jetzt", "ww_solltemp", "ww_patrone_freigabe", "heiz_modus", "heiz_anhebung_k", "geraete_jetzt", "gesamt_ct", "lieferung_ct", "boerse_ct", "boerse_guenstig", "zone_stufe",
               "pv_prognose_heute_kwh", "pv_prognose_morgen_kwh", "leistung_15min_prognose_kw")


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _port(v):
    try:
        p = int(str(v).strip())
    except (TypeError, ValueError):
        return None
    return p if 0 < p < 65536 else None


def miniservers(lbhome):
    """{"1": {"name", "ip"}} from LoxBerry's general.json"""
    out = {}
    g = _read_json(os.path.join(lbhome, "config", "system", "general.json")) or {}
    for num, ms in (g.get("Miniserver") or {}).items():
        if isinstance(ms, dict):
            low = {k.lower(): v for k, v in ms.items()}
            out[str(num)] = {"name": low.get("name") or "Miniserver %s" % num,
                             "ip": str(low.get("ipaddress") or low.get("ip") or "").strip()}
    return out


def target_host(lbhome, value):
    """'1' -> address of LoxBerry Miniserver 1, otherwise the value itself (host[:port] -> host)"""
    value = str(value or "").strip()
    ms = miniservers(lbhome)
    host = ms[value]["ip"] if value in ms else value
    if host.count(":") == 1:
        host = host.split(":")[0]
    return host


def resolve(host):
    if not host or host.isdigit():
        return ""
    try:
        return socket.gethostbyname(host)
    except (OSError, UnicodeError):
        return ""


def clean(cfg, new):
    """take over the settings of the form; raises ValueError"""
    for k in ("udp_enabled", "udp_fast"):
        if k in new:
            cfg[k] = bool(new[k])
    if "udp_ms" in new:
        cfg["udp_ms"] = str(new["udp_ms"] or "").strip()
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,80}$", cfg["udp_ms"]):
            raise ValueError("UDP: Miniserver wählen oder eine Adresse wie 192.168.1.20 eintragen")
    if "udp_port" in new:
        cfg["udp_port"] = _port(new["udp_port"]) or 0
    if "udp_prefix" in new:
        cfg["udp_prefix"] = str(new["udp_prefix"] or "").strip() or DEFAULTS["udp_prefix"]
        if not re.match(r"^[A-Za-z0-9_\-]{1,20}$", cfg["udp_prefix"]):
            raise ValueError("UDP-Kennung: nur Buchstaben, Ziffern, _ und -")
    if "udp_keys" in new:
        k = new["udp_keys"]
        cfg["udp_keys"] = None if k is None else sorted({str(x) for x in k if re.match(r"^[a-z0-9_]{1,50}$", str(x))})
    if cfg["udp_enabled"] and not cfg["udp_port"]:
        raise ValueError("UDP: Bitte einen Port wählen (Knopf „Freien Port übernehmen“)")


def chosen(cfg):
    return set(RECOMMENDED if cfg.get("udp_keys") is None else cfg["udp_keys"])


def pattern(cfg, key):
    return "%s %s=" % (cfg["udp_prefix"], key)


def differs(key, old, new):
    """Worth sending in between? Noise of a few watts is not."""
    if old is None or new == old:
        return old is None
    if new == 0:
        return True
    step = 50 if key.endswith("_w") else 0.05 if key.endswith("_kw") else 0.3 if key == "ww_temp" else 1
    return abs(new - old) >= step - 1e-9


def due(cfg, book, values, now, live=False, force=False):
    """What has to go out -> (values to send, new book). live = only the energy flow, in between.
    The 5-minute run may have read the energy flow earlier than the live values already sent: those win."""
    target = "%s:%s:%s" % (cfg["udp_ms"], cfg["udp_port"], cfg["udp_prefix"])
    if book.get("target") != target:
        book = {"target": target}
    keep, recent = chosen(cfg), book.get("live") or {}
    vals = {k: int(v) if isinstance(v, bool) else v for k, v in values.items() if k in keep and isinstance(v, (int, float))}
    if live:
        vals = {k: v for k, v in vals.items() if k in FLOW_KEYS}
        book = dict(book, live={"ts": now, "values": vals})
    elif 0 <= now - (recent.get("ts") or 0) < 90:
        vals.update({k: v for k, v in (recent.get("values") or {}).items() if k in vals})
    old = book.get("values") or {}
    full = not live and (force or not 0 <= now - (book.get("full") or 0) < RESEND)
    out = {k: v for k, v in vals.items() if full or (differs(k, old.get(k), v) if live else old.get(k) != v)}
    return out, dict(book, values=dict(old, **out), full=now if full else book.get("full") or 0)


def send(host, port, payloads):
    """-> (ok, error)"""
    ip = resolve(host)
    if not ip:
        return False, "Miniserver-Adresse „%s“ nicht auflösbar" % host
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            for i, p in enumerate(payloads):
                if i and i % 10 == 0:
                    time.sleep(0.02)                  # a burst of 200 datagrams would overrun the Miniserver
                s.sendto(p.encode("utf-8")[:1000], (ip, int(port)))
        finally:
            s.close()
        return True, ""
    except OSError as e:
        return False, "UDP %s:%s – %s" % (ip, port, e)


# ---------------------------------------------------------------- known ports

def _scan_json(obj, path=""):
    """(key path, port) for keys containing udp+port (or a udp object with a port key)"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            kp = "%s.%s" % (path, k) if path else str(k)
            kl = kp.lower()
            if not isinstance(v, (dict, list)) and "udp" in kl and "port" in str(k).lower():
                p = _port(v)
                if p:
                    yield kp, p
            else:
                for x in _scan_json(v, kp):
                    yield x
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:500]):
            for x in _scan_json(v, "%s[%d]" % (path, i)):
                yield x


_KV = re.compile(r"^\s*([A-Za-z0-9_.\-]*udp[A-Za-z0-9_.\-]*port[A-Za-z0-9_.\-]*|[A-Za-z0-9_.\-]*port[A-Za-z0-9_.\-]*udp[A-Za-z0-9_.\-]*)\s*[=:]\s*\"?(\d{1,5})\"?\s*$", re.I | re.M)


def _scan_text(text):
    for k, v in _KV.findall(text):
        p = _port(v)
        if p:
            yield k, p


def known_ports(lbhome, own_folder):
    """[{"port", "ms": ip or "" (any Miniserver), "side": "miniserver"|"loxberry"|"ref" (only names the port of the MQTT gateway), "source", "what"}]"""
    out = []

    def add(port, source, what, ms="", side="miniserver"):
        p = _port(port)
        if p and not any(x["port"] == p and x["source"] == source and x["what"] == what and x["ms"] == ms for x in out):
            out.append({"port": p, "ms": ms, "side": side, "source": source, "what": what})

    for p, what in MINISERVER_PORTS.items():
        add(p, "Loxone", what)
    sysdir = os.path.join(lbhome, "config", "system")
    gw = (_read_json(os.path.join(sysdir, "mqttgateway.json")) or {}).get("Main") or {}
    gwport = _port(gw.get("udpport")) or 11883
    add(gwport, "MQTT-Gateway", "UDP an den Miniserver")
    gen = _read_json(os.path.join(sysdir, "general.json")) or {}
    add(((gen.get("Mqtt") or {}).get("Udpinport")) or gw.get("udpinport") or 11884, "MQTT-Gateway", "UDP-Eingang am LoxBerry", side="loxberry")

    cfgroot = os.path.join(lbhome, "config", "plugins")
    dataroot = os.path.join(lbhome, "data", "plugins")
    try:
        folders = sorted(os.listdir(cfgroot))
    except OSError:
        folders = []
    for folder in folders:
        if folder == own_folder or folder.startswith("."):
            continue
        name = PLUGIN_NAMES.get(folder, "Plugin " + folder)
        if folder == "shellymgr":
            for dev, dst in (_read_json(os.path.join(dataroot, folder, "udp_ports.json")) or {}).items():
                m = re.fullmatch(r"(?:udp://)?([^:/]+):(\d+)/?", str(dst or ""))
                if m:
                    add(m.group(2), name, "Shelly %s" % dev, ms=m.group(1))
            sc = _read_json(os.path.join(cfgroot, folder, "shelly.json")) or {}
            for ip, ports in (sc.get("loxone_ports") or {}).items() if isinstance(sc.get("loxone_ports"), dict) else []:
                for p, titles in (ports.items() if isinstance(ports, dict) else []):
                    t = ", ".join(str(x) for x in titles) if isinstance(titles, list) else ""
                    add(p, "Loxone-Projekt", "virtueller UDP-Eingang %s" % (t or "(ohne Namen)"), ms=ip)
        base = os.path.join(cfgroot, folder)
        for dirpath, _dirs, files in os.walk(base):
            if dirpath.count(os.sep) - base.count(os.sep) > 2:
                continue
            for fn in files:
                path = os.path.join(dirpath, fn)
                low = fn.lower()
                try:
                    if os.path.getsize(path) > 512 * 1024:
                        continue
                    if low.endswith(".json"):
                        found = _scan_json(_read_json(path) or {})
                    elif low.endswith((".cfg", ".ini", ".conf", ".txt")) or "." not in fn:
                        with open(path, encoding="utf-8", errors="replace") as f:
                            found = list(_scan_text(f.read()))
                    else:
                        continue
                    for key, p in found:
                        kl = key.lower()
                        side = "loxberry" if any(w in kl for w in ("cmd", "in_port", "inport", "listen", "receive", "local")) else "miniserver"
                        if folder == "shellymgr" and "loxone_ports" in kl:
                            continue
                        what = "%s (%s)" % (key, os.path.relpath(path, base).replace(os.sep, "/"))
                        if "mqtt" in kl and p == gwport:
                            # e.g. Stellantis "mqtt_udp_port": the port of the gateway written into its Loxone template, the plugin sends nothing itself
                            side, what = "ref", what + " – Port des MQTT-Gateways, sendet nicht selbst"
                        add(p, name, what, side=side)
                except (OSError, ValueError):
                    continue
    return out


def with_projects(known, projects):
    """add what the projects on the Miniservers contain: {address: {"ein": [[port, name]], "aus": [[address, port]]}}; replaces what the Shelly Manager read from a file"""
    out = [k for k in known if not (k["source"] == "Loxone-Projekt" and k["ms"] in projects)]
    for ip, p in projects.items():
        out += [{"port": port, "ms": ip, "side": "miniserver", "source": "Loxone-Projekt", "what": "UDP-Eingang „%s“" % name} for port, name in p.get("ein") or []]
        out += [{"port": port, "ms": host, "side": "ziel", "source": "Loxone-Projekt", "what": "UDP-Ausgang"} for host, port in p.get("aus") or []]
    return out


def own_input(k):
    """a virtual UDP input in the Loxone project that is obviously meant for this plugin"""
    return k["source"] == "Loxone-Projekt" and "strommanager" in k["what"].lower() and "mqtt" not in k["what"].lower()


def conflicts(known, port, ms_ip=""):
    """entries that send to the same Miniserver port (same or unknown Miniserver).
    Ports on the LoxBerry side (UDP-In of the MQTT Gateway, command ports) do not collide with a Miniserver port."""
    p = _port(port)
    if not p:
        return []
    return [k for k in known if k["port"] == p and k["side"] == "miniserver" and not own_input(k)
            and (not k["ms"] or not ms_ip or k["ms"] == ms_ip)]


def suggest(known, start=7060):
    used = {k["port"] for k in known if not own_input(k)}
    for p in range(start, 7999):
        if p not in used:
            return p
    return start
