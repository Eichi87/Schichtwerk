"""HTTP-Schicht: liefert die Oberfläche aus und reicht POST /api/<name> an die Api weiter.

Schutz ohne Anmeldung: Fremde Webseiten sollen über den Browser eines Geräts im Heimnetz
nichts auslösen können. Deshalb werden nur bekannte Rechnernamen (Host), nur Anfragen der
eigenen Seite (Origin) und bei /api nur JSON angenommen. Dateipfade vom Client werden nie
benutzt, sondern nur Kennungen vorher hochgeladener Dateien.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import bestand_import
from . import datenbank as dbm
from .api import Api

WEB = dbm.BASIS / "web"
STATISCH = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/symbol.ico": ("symbol.ico", "image/x-icon"),
}
# Nur im Programmfenster sinnvoll
GESPERRT = {"datei_waehlen", "bestand_vorlage", "beenden"}
METHODEN = {n for n in dir(Api) if not n.startswith("_") and callable(getattr(Api, n))} - GESPERRT
# Erstes Argument ist eine Datei
MIT_DATEI = {"datei_importieren", "bestand_import_pruefen", "bestand_import_ausfuehren",
             "druckparameter_pruefen", "druckparameter_ausfuehren"}
ENDUNGEN = (".gcode", ".3mf", ".csv")
MAX_JSON = 20 * 1024 * 1024
MAX_UPLOAD = 500 * 1024 * 1024
UPLOAD_ALTER_S = 24 * 3600
HEIMNETZ_ENDUNGEN = (".local", ".lan", ".home", ".internal", ".home.arpa", ".fritz.box", ".localhost")


class Abgelehnt(Exception):
    def __init__(self, code: int, text: str):
        super().__init__(text)
        self.code = code


def host_erlaubt(host: str, weitere=()) -> bool:
    """IP-Adressen, Namen ohne Punkt und typische Heimnetz-Endungen (gegen DNS-Rebinding)."""
    try:
        name = (urlsplit("//" + host).hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    if not name:
        return False
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        pass
    return "." not in name or name.endswith(HEIMNETZ_ENDUNGEN) or name in weitere


class Uploads:
    def __init__(self, ordner: Path):
        self.ordner = ordner

    def aufraeumen(self) -> None:
        if not self.ordner.is_dir():
            return
        for d in self.ordner.iterdir():
            try:
                if d.is_dir() and time.time() - d.stat().st_mtime > UPLOAD_ALTER_S:
                    shutil.rmtree(d)
            except OSError:
                logging.warning("Upload %s ließ sich nicht löschen", d)

    def speichern(self, name: str, strom, laenge: int) -> str:
        name = re.sub(r"[\x00-\x1f]", "", name.replace("\\", "/").split("/")[-1]).strip()
        endung = Path(name).suffix.lower()
        if endung not in ENDUNGEN:
            raise Abgelehnt(400, "Bitte eine .gcode-, .gcode.3mf- oder .csv-Datei wählen")
        # Dateinamen dürfen je nach Dateisystem höchstens 255 Byte lang sein
        name = Path(name).stem.encode()[:150].decode(errors="ignore") + endung
        self.aufraeumen()
        kennung = secrets.token_hex(16)
        ziel = self.ordner / kennung
        ziel.mkdir(parents=True)
        try:
            with open(ziel / name, "wb") as f:
                rest = laenge
                while rest:
                    block = strom.read(min(rest, 1 << 20))
                    if not block:
                        raise Abgelehnt(400, "Übertragung abgebrochen")
                    f.write(block)
                    rest -= len(block)
        except BaseException:
            shutil.rmtree(ziel, ignore_errors=True)
            raise
        return kennung

    def pfad(self, kennung) -> str:
        if isinstance(kennung, str) and re.fullmatch(r"[0-9a-f]{32}", kennung):
            dateien = list((self.ordner / kennung).glob("*"))
            if dateien:
                return str(dateien[0])
        raise Abgelehnt(400, "Datei nicht mehr vorhanden, bitte neu auswählen")


class Anfrage(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Schichtwerk"
    sys_version = ""
    timeout = 60

    # ---- Antworten -----------------------------------------------------
    def _senden(self, code: int, typ: str, inhalt: bytes, **kopf) -> None:
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(inhalt)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        for k, v in kopf.items():
            self.send_header(k.replace("_", "-"), v)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(inhalt)

    def _json(self, code: int, daten) -> None:
        self._senden(code, "application/json; charset=utf-8", json.dumps(daten, ensure_ascii=False).encode())

    def _ablehnen(self, e: Abgelehnt) -> None:
        self.close_connection = True  # der Rest der Anfrage wurde evtl. nicht gelesen
        self._json(e.code, {"ok": False, "fehler": str(e)})

    # ---- Prüfungen -----------------------------------------------------
    def _pruefe_herkunft(self) -> None:
        host = self.headers.get("Host", "")
        if not host_erlaubt(host, self.server.hostnamen):
            raise Abgelehnt(403, "Unbekannter Rechnername. Auf dem Server in FV_HOSTNAMEN eintragen.")
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc.lower() != host.lower():
            raise Abgelehnt(403, "Anfrage von einer fremden Seite abgelehnt")

    def _laenge(self, maximum: int) -> int:
        wert = self.headers.get("Content-Length", "")
        if self.headers.get("Transfer-Encoding") or not re.fullmatch(r"[0-9]{1,15}", wert):
            raise Abgelehnt(411, "Länge der Anfrage fehlt")
        if int(wert) > maximum:
            raise Abgelehnt(413, f"Zu groß (höchstens {maximum // (1024 * 1024)} MB)")
        return int(wert)

    # ---- Methoden ------------------------------------------------------
    def do_GET(self):
        try:
            self._pruefe_herkunft()
            pfad = urlsplit(self.path).path
            if pfad == "/healthcheck":
                try:
                    dbm.verbinden(self.server.api._db).close()
                except Exception as e:
                    logging.error("Healthcheck: Datenbank nicht nutzbar: %s", e)
                    return self._json(503, {"ok": False, "fehler": "Datenbank nicht nutzbar"})
                return self._json(200, {"ok": True})
            if pfad == "/Bestand_Vorlage.csv":
                return self._senden(200, "text/csv; charset=utf-8", bestand_import.vorlage_text().encode("utf-8-sig"),
                                    Content_Disposition='attachment; filename="Bestand_Vorlage.csv"')
            if pfad not in STATISCH:
                raise Abgelehnt(404, "Nicht gefunden")
            datei, typ = STATISCH[pfad]
            inhalt = (WEB / datei).read_bytes()
            if datei == "index.html":  # sagt der Oberfläche, dass sie am Server hängt
                inhalt = inhalt.replace(b"<head>", b'<head>\n<meta name="schichtwerk-server" content="1">', 1)
            self._senden(200, typ, inhalt)
        except Abgelehnt as e:
            self._ablehnen(e)

    do_HEAD = do_GET

    def do_POST(self):
        try:
            self._pruefe_herkunft()
            url = urlsplit(self.path)
            if url.path == "/hochladen":
                # Eigener Kopf: Fremde Seiten können ihn ohne Freigabe (CORS) nicht setzen
                if self.headers.get("X-Schichtwerk") != "1":
                    raise Abgelehnt(403, "Anfrage abgelehnt")
                name = parse_qs(url.query).get("name", [""])[0]
                kennung = self.server.uploads.speichern(name, self.rfile, self._laenge(MAX_UPLOAD))
                return self._json(200, {"ok": True, "daten": kennung})
            if not url.path.startswith("/api/"):
                raise Abgelehnt(404, "Nicht gefunden")
            name = url.path[len("/api/"):]
            if name not in METHODEN:
                raise Abgelehnt(404, "Unbekannter Aufruf")
            if self.headers.get_content_type() != "application/json":
                raise Abgelehnt(415, "Nur JSON erlaubt")
            roh = self.rfile.read(self._laenge(MAX_JSON))
            try:
                args = json.loads(roh)
            except (ValueError, RecursionError):
                raise Abgelehnt(400, "Ungültiges JSON")
            if not isinstance(args, list):
                raise Abgelehnt(400, "Liste mit Argumenten erwartet")
            if name in MIT_DATEI:
                args[:1] = [self.server.uploads.pfad(args[0] if args else None)]
            # Nacheinander: ein Haushalt, kurze Aufrufe, dafür keine Wettläufe beim Prüfen und Buchen
            with self.server.sperre:
                antwort = getattr(self.server.api, name)(*args)
            self._json(200, antwort)
        except Abgelehnt as e:
            self._ablehnen(e)

    def log_message(self, format, *args):
        logging.debug("%s %s", self.address_string(), format % args)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        logging.exception("Fehler bei Anfrage von %s", client_address[0])


def erstelle(host: str = "0.0.0.0", port: int = 8080, db_pfad=None) -> Server:
    srv = Server((host, port), Anfrage)
    srv.api = Api(db_pfad)
    srv.sperre = threading.Lock()
    srv.uploads = Uploads(Path(db_pfad or dbm.DB_PFAD).parent / "uploads")
    srv.uploads.aufraeumen()
    srv.hostnamen = {h.strip().lower() for h in os.environ.get("FV_HOSTNAMEN", "").split(",") if h.strip()}
    return srv
