"""Schickt Druckkandidaten vom PC an den Schichtwerk-Server.

Die Adresse steht in server.txt im Programmordner, zum Beispiel http://192.168.0.50:8080.
Ohne diese Datei arbeitet alles wie bisher mit der lokalen Datenbank. Jede Meldung wird
zuerst in die Warteschlange geschrieben und erst nach der Antwort des Servers gelöscht;
ist der Server aus, geht sie beim nächsten Slicen oder App-Start mit.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

from . import datenbank as dbm

WARTE = dbm.DB_PFAD.parent / "warteschlange"
TIMEOUT_S = 5


class NichtErreichbar(Exception):
    pass


def server_adresse() -> str:
    """Adresse ohne Schrägstrich am Ende oder "" für lokalen Betrieb. FV_SERVER hat Vorrang."""
    wert = os.environ.get("FV_SERVER")
    if wert is None:
        try:
            wert = (dbm.BASIS / "server.txt").read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            return ""
    zeilen = [z.strip() for z in wert.splitlines() if z.strip() and not z.strip().startswith("#")]
    if not zeilen:
        return ""
    adresse = zeilen[0].rstrip("/")
    return adresse if adresse.startswith(("http://", "https://")) else "http://" + adresse


def _aufruf(adresse: str, name: str, args: list) -> dict:
    anfrage = urllib.request.Request(f"{adresse}/api/{name}", data=json.dumps(args).encode(),
                                     headers={"Content-Type": "application/json"})
    # Ohne Proxy: Der Server steht im Heimnetz
    oeffner = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with oeffner.open(anfrage, timeout=TIMEOUT_S) as r:
            antwort = json.loads(r.read())
    except (OSError, ValueError) as e:  # URLError und HTTPError sind OSError
        raise NichtErreichbar(str(e)) from e
    if not isinstance(antwort, dict) or "ok" not in antwort:
        raise NichtErreichbar("Unter der Adresse antwortet kein Schichtwerk-Server")
    return antwort


def einreihen(daten: dict, datei: str) -> Path:
    jetzt = datetime.now()
    kennung = uuid.uuid4().hex
    WARTE.mkdir(parents=True, exist_ok=True)
    ziel = WARTE / f"{jetzt:%Y%m%d-%H%M%S-%f}-{kennung[:8]}.json"
    neu = ziel.with_suffix(".tmp")
    neu.write_text(json.dumps([daten, datei, f"{jetzt:%Y-%m-%d %H:%M:%S}", kennung], ensure_ascii=False), encoding="utf-8")
    neu.replace(ziel)
    return ziel


def senden(adresse: str) -> dict:
    """Schickt alle wartenden Meldungen, älteste zuerst. Liefert {Dateiname: Antwort}."""
    antworten = {}
    for p in sorted(WARTE.glob("*.json")) if WARTE.is_dir() else []:
        try:
            args = json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue  # ein gleichzeitig laufender Hook war schneller
        except ValueError:
            p.replace(p.with_suffix(".fehler"))
            continue
        r = _aufruf(adresse, "druck_melden", args)
        antworten[p.name] = r
        if r["ok"]:
            p.unlink(missing_ok=True)
        else:  # vom Server inhaltlich abgelehnt: aufheben, aber die anderen nicht blockieren
            logging.error("Server lehnt %s ab: %s", p.name, r.get("fehler"))
            p.replace(p.with_suffix(".fehler"))
    return antworten


def wartend() -> int:
    return len(list(WARTE.glob("*.json"))) if WARTE.is_dir() else 0
