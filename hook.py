"""Post-Processing-Skript für Bambu Studio.

Bambu Studio ruft es nach jedem Slicen mit dem Pfad zur G-Code-Datei auf.
Das Skript liest die Datei nur, legt einen Druckkandidaten an, prüft die
AMS-Belegung und zeigt eine Benachrichtigung. Steht in server.txt eine Adresse,
geht der Kandidat an den Schichtwerk-Server, sonst in die lokale Datenbank. Es verändert den G-Code nie
und beendet sich immer mit Exitcode 0, damit das Slicen nie scheitert.
"""
import logging
import sys
import time
from pathlib import Path

BASIS = Path(__file__).resolve().parent
sys.path.insert(0, str(BASIS))
(BASIS / "logs").mkdir(exist_ok=True)
logging.basicConfig(
    filename=str(BASIS / "logs" / "hook.log"), level=logging.INFO, encoding="utf-8",
    format="%(asctime)s %(levelname)s %(message)s")


def _lokal(daten, datei):
    from fv import datenbank, logik, meldung
    con = datenbank.verbinden()
    try:
        abgleich = logik.ams_abgleich(con, daten)
        daten["ams_abgleich"] = abgleich
        k = logik.kandidat_anlegen(con, daten, quelle="slicer", datei=datei)
    finally:
        con.close()
    for m in abgleich:
        logging.info("   %s: %s", m["art"], m["text"])
    return (_kandidat_text(k), *meldung.text_aus_abgleich(abgleich, daten["gramm_gesamt"]))


def _an_server(adresse, daten, datei):
    from fv import fernmeldung
    eigene = fernmeldung.einreihen(daten, datei)
    try:
        antwort = fernmeldung.senden(adresse).get(eigene.name)
    except fernmeldung.NichtErreichbar as e:
        logging.warning("Server %s nicht erreichbar: %s", adresse, e)
        return (f"Server nicht erreichbar, {fernmeldung.wartend()} in der Warteschlange", "Schichtwerk-Server nicht erreichbar",
                ["Der Druck ist auf dem PC gespeichert und wird beim nächsten Slicen übertragen.", "AMS wurde nicht geprüft."])
    if antwort is None:
        return "Meldung wurde parallel übertragen", "Druck übertragen", ["Details in Schichtwerk"]
    if not antwort["ok"]:
        return "Vom Server abgelehnt", "Schichtwerk hat den Druck abgelehnt", [str(antwort.get("fehler", ""))]
    d = antwort["daten"]
    return "Server: " + _kandidat_text(d["kandidat"]), d["titel"], d["zeilen"]


def _kandidat_text(k):
    return f"Kandidat {k['id']} ({'neu' if k['neu'] else 'aktualisiert'}, ersetzt {k['ersetzt']})"


def main(argv) -> int:
    start = time.perf_counter()
    try:
        if len(argv) < 2:
            logging.error("Kein Dateipfad übergeben")
            return 0
        pfad = Path(argv[-1])
        from fv import fernmeldung, meldung
        from fv.gcode_parser import lese_gcode_datei

        daten = lese_gcode_datei(pfad)
        adresse = fernmeldung.server_adresse()
        ergebnis, titel, zeilen = (_an_server(adresse, daten, pfad.name) if adresse else _lokal(daten, pfad.name))
        gezeigt = meldung.zeige(titel, zeilen)
        logging.info("%s, %.2f g, %d Layer, Toast=%s, %.2fs | %s | %s",
                     ergebnis,
                     daten["gramm_gesamt"], daten["layer_gesamt"], gezeigt, time.perf_counter() - start,
                     titel, " / ".join(zeilen))
        for f in daten["filamente"]:
            logging.info("   Filament %d: %s | ID %s | %s | %.2f g", f["index"] + 1, f["profil"], f["filament_id"],
                         f["farbe"], f["gramm"])
    except Exception as e:  # niemals das Slicen stören
        logging.exception("Fehler bei %s: %s", argv[1:] if len(argv) > 1 else "-", e)
    return 0


if __name__ == "__main__":
    code = main(sys.argv)
    logging.shutdown()
    sys.exit(code)
