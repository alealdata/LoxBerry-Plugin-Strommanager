"""UDP-Ports aus dem Loxone-Projekt, das auf dem Miniserver liegt.

Es wird nur gelesen. Aus dem Projekt bleiben nur Name und Port der virtuellen UDP-Eingänge und die Ziele von
UDP-Ausgängen übrig; das Projekt selbst wird nie gespeichert. Der Miniserver-Benutzer braucht dafür Vollzugriff.
"""
import html
import io
import re
import struct
import zipfile
import zlib

import loxone

MAX = 80 * 1024 * 1024
NAME = re.compile(r"\bsps_\d+_(\d{14})\.zip\b", re.I)


def newest(listing):
    """file list of /prog -> name of the project saved last"""
    found = {m.group(0): m.group(1) for m in NAME.finditer(listing)}
    return max(found, key=found.get) if found else ""


def unpack(raw):
    """LoxCC (header with sizes and checksum, then LZ4 blocks) -> bytes"""
    try:
        magic, size, full, crc = struct.unpack("<LLLL", raw[:16])
        if magic != 0xAABBCCEE or full > MAX:
            raise ValueError
        data, out, i = raw[16:16 + size], bytearray(), 0
        while i < len(data):
            token = data[i]
            i += 1
            n = token >> 4
            if n == 15:
                while True:
                    n += data[i]
                    i += 1
                    if data[i - 1] != 255:
                        break
            out += data[i:i + n]
            i += n
            if i >= len(data):
                break
            back = data[i] | data[i + 1] << 8
            i += 2
            n = (token & 15) + 4
            if n == 19:
                while True:
                    n += data[i]
                    i += 1
                    if data[i - 1] != 255:
                        break
            if not back or back > len(out) or len(out) + n > full:
                raise ValueError
            start = len(out) - back
            out += out[start:start + n] if back >= n else (out[start:] * (n // back + 1))[:n]
    except (struct.error, IndexError, ValueError):
        raise loxone.LoxoneError("Das Loxone-Projekt ist nicht lesbar") from None
    if zlib.crc32(out) != crc:
        raise loxone.LoxoneError("Das Loxone-Projekt ist nicht lesbar (Prüfsumme)")
    return bytes(out)


def ports(xml):
    """-> {"ein": [[port, name]], "aus": [[address, port]]}"""
    ein, aus = set(), set()
    for tag in re.findall(r'<C Type="VirtualUdpIn"[^>]*>', xml):
        a = {k: html.unescape(v) for k, v in re.findall(r'(\w+)="([^"]*)"', tag)}
        if a.get("Port", "").isdigit() and 0 < int(a["Port"]) < 65536:
            ein.add((int(a["Port"]), a.get("Title") or a.get("IName") or "ohne Namen"))
    for host, port in re.findall(r"/dev/udp/([^/\"\s]{1,80})/(\d{1,5})", xml):
        if 0 < int(port) < 65536:
            aus.add((host, int(port)))
    return {"ein": [list(x) for x in sorted(ein)], "aus": [list(x) for x in sorted(aus)]}


def read(ms, old=None, get=loxone.get, get_raw=loxone.get_raw):
    """-> {"datei","ein","aus"}; the project is only fetched when a newer one was saved"""
    name = newest(get(ms, "/dev/fslist/prog"))
    if not name:
        raise loxone.LoxoneError("Kein Loxone-Projekt auf dem Miniserver gefunden")
    if old and old.get("datei") == name:
        return old
    try:
        with zipfile.ZipFile(io.BytesIO(get_raw(ms, "/dev/fsget/prog/" + name, 60))) as z:
            f = next(i for i in z.infolist() if i.filename.lower() == "sps0.loxcc")
            if f.file_size > MAX:
                raise ValueError
            raw = z.read(f)
    except (zipfile.BadZipFile, StopIteration, ValueError):
        raise loxone.LoxoneError("Das Loxone-Projekt ist nicht lesbar") from None
    return dict(ports(unpack(raw).decode("utf-8", "replace")), datei=name)
