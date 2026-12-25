"""Online-Update des Plugins: neue Version auf GitHub suchen und über den LoxBerry-Installer einspielen.

Es werden nur Pakete aus dem eigenen Repository angenommen, und nur, wenn die plugin.cfg im Paket zum Plugin und zur
angekündigten Version passt. Installiert wird genau so, wie es LoxBerry bei automatischen Updates selbst tut.
"""
import configparser
import io
import json
import os
import re
import secrets
import subprocess
import urllib.error
import urllib.request
import zipfile

REPO = "alealdata/LoxBerry-Plugin-Strommanager"
RELEASE_CFG = "https://raw.githubusercontent.com/%s/main/release.cfg" % REPO
ARCHIVE_PREFIX = "https://github.com/%s/releases/download/" % REPO
INFO_PREFIX = "https://github.com/%s/" % REPO
NAME = "strommanager"
MAX_ZIP = 20 * 1024 * 1024


class UpdateError(Exception):
    pass


def ver(s):
    m = re.match(r"^\s*v?(\d+)\.(\d+)\.(\d+)\s*$", str(s or ""))
    return tuple(int(x) for x in m.groups()) if m else None


def _get(url, limit, timeout):
    if not url.startswith("https://"):
        raise UpdateError("Update: nur https erlaubt")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "LoxBerry-Plugin-Strommanager"}), timeout=timeout) as r:
            if not r.geturl().startswith("https://"):
                raise UpdateError("Update: unsichere Weiterleitung")
            raw = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        raise UpdateError("Update: GitHub antwortet mit HTTP %d" % e.code) from None
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError("Update: GitHub nicht erreichbar (%s)" % type(getattr(e, "reason", e)).__name__) from None
    if len(raw) > limit:
        raise UpdateError("Update: Datei zu groß")
    return raw


def parse_release(text):
    c = configparser.ConfigParser(interpolation=None)
    try:
        c.read_string(text)
        version, archive, info = (c.get("AUTOUPDATE", k, fallback="").strip().strip('"') for k in ("VERSION", "ARCHIVEURL", "INFOURL"))
    except configparser.Error:
        raise UpdateError("Update: release.cfg nicht lesbar") from None
    if not ver(version) or not archive.startswith(ARCHIVE_PREFIX):
        raise UpdateError("Update: release.cfg ist unvollständig")
    return {"version": version, "archive": archive, "info": info if info.startswith(INFO_PREFIX) else ""}


def installed(lbhome, folder):
    """-> (version, plugin id) from the LoxBerry plugin database"""
    try:
        with open(os.path.join(lbhome, "data", "system", "plugindatabase.json"), encoding="utf-8") as f:
            plugins = json.load(f)["plugins"]
    except (OSError, ValueError, KeyError):
        return "", ""
    for pid, p in plugins.items():
        if isinstance(p, dict) and p.get("folder") == folder:
            return str(p.get("version") or ""), pid
    return "", ""


def check(timeout=15):
    return parse_release(_get(RELEASE_CFG, 64 * 1024, timeout).decode("utf-8", "replace"))


def check_zip(raw, version):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            name = next((n for n in z.namelist() if n.count("/") <= 1 and n.split("/")[-1] == "plugin.cfg"), None)
            c = configparser.ConfigParser(interpolation=None)
            c.read_string(z.read(name).decode("utf-8", "replace") if name else "")
            ok = c.get("PLUGIN", "NAME", fallback="") == NAME and c.get("PLUGIN", "VERSION", fallback="") == version
    except (zipfile.BadZipFile, configparser.Error, KeyError):
        ok = False
    if not ok:
        raise UpdateError("Update: das Paket passt nicht zur angekündigten Version")


def install(lbhome, folder, start=None):
    """Download, check and start the installer in the background (it replaces this very script). -> version"""
    current, pid = installed(lbhome, folder)
    if not re.match(r"^[0-9a-f]{32}$", pid):
        raise UpdateError("Update: Plugin nicht in der LoxBerry-Datenbank gefunden")
    rel = check()
    if ver(current) and ver(rel["version"]) <= ver(current):
        raise UpdateError("Version %s ist bereits die neueste" % current)
    raw = _get(rel["archive"], MAX_ZIP, 60)
    check_zip(raw, rel["version"])
    tmp = "sm" + secrets.token_hex(5)
    path = "/tmp/%s.zip" % tmp
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644), "wb") as f:
        f.write(raw)
    args = ["sudo", "-n", os.path.join(lbhome, "sbin", "plugininstall.pl"), "action=autoupdate", "pid=" + pid, "file=" + path, "cgi=1", "tempfile=" + tmp]
    (start or _start)(args, "/tmp/%s.log" % tmp, path)
    return rel["version"]


def _start(args, log, path):
    script = '"$@" > "$0" 2>&1; rm -f "$ZIP"'
    subprocess.Popen(["sh", "-c", script, log] + args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     cwd="/tmp", env=dict(os.environ, ZIP=path), start_new_session=True)
