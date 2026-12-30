# Schichtwerk

Filamentverwaltung für einen Bambu Lab P1S mit AMS – ohne Fork von Bambu Studio. Läuft als Programm auf dem Windows-PC oder als Webserver im Heimnetz.

- **Bestand:** Rollen, Refills, Leerspulen, Lagerorte, AMS-Slots
- **Verbrauch:** Post-Processing-Skript in Bambu Studio liest beim Slicen den Verbrauch aus dem G-Code (inkl. Purge, Prime Tower, Support); der Druck wird in der App bestätigt oder als abgebrochen erfasst
- **AMS-Abgleich:** Hinweis, welche Rolle in welchen Slot gehört und ob der Rest reicht
- **Leergewichte:** alles optional – Vollgewicht beim Auspacken, leere Spule, Papprolle; Mittelwerte je Spulenart, Wiegungen rechnen live
- **Farben & Druckparameter:** Hex und RGB, AMS-Profil, Düse/Bett/Trocknung, CSV-Import

Daten in SQLite. Auf dem PC: Programmfenster mit pywebview, Windows, Python 3. Auf dem Server: `server.py`, nur Python-Standardbibliothek, siehe [SERVER.md](SERVER.md).

Einrichtung und Bedienung: siehe [LIESMICH.md](LIESMICH.md). Selbsttest: `python tests/selbsttest.py`.

`daten/Druckparameter.csv` ist die Druckparameter-Tabelle für den eigenen Bestand (Import über Filamente → „Druckparameter importieren“).

## Neue Version veröffentlichen

Die Nummer in der Datei `VERSION` erhöhen und nach `main` bringen. GitHub führt dann den Selbsttest aus und legt Release und Git-Tag (`v` + Nummer) selbst an. Bleibt die Nummer gleich, passiert nichts. Fehlerbehebung: letzte Stelle erhöhen, neue Funktion: mittlere Stelle.
