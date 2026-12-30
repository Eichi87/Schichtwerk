# Schichtwerk auf dem Homeserver

Webserver fürs Heimnetz. **Es gibt keine Anmeldung:** Jeder im Heimnetz kann alles sehen und ändern. Den Port nicht ins Internet freigeben.

| Punkt | Wert |
|---|---|
| Voraussetzung | Python 3.11 oder neuer, getestet mit 3.13. Keine weiteren Pakete. |
| Startbefehl | `/usr/bin/python3 /opt/schichtwerk/server.py` |
| Adresse | `0.0.0.0:8080` (änderbar mit `FV_HOST`, `FV_PORT`) |
| Datenbank | `/var/lib/schichtwerk/filament.db` (`FV_DB`) |
| Eigene Einstellungen | `/etc/schichtwerk/schichtwerk.env` (optional) |
| Prüfadresse | `GET /healthcheck`: 200, bei Datenbankproblemen 503 |
| Protokoll | stdout, also `journalctl -u schichtwerk` |

Die Uhrzeit der Buchungen kommt vom Server. Die Zeitzone muss stimmen: `timedatectl set-timezone Europe/Vienna` oder `Europe/Berlin`.

Im Browser funktionieren IP-Adresse, Namen ohne Punkt und Endungen wie `.fritz.box`, `.local` und `.lan`. Andere Namen trägt man in `FV_HOSTNAMEN` ein (mit Komma getrennt).

## Installieren (als root im Container)

`VERSION` durch den gewünschten [Git-Tag](https://github.com/Eichi87/Schichtwerk/tags) ersetzen.

```bash
apt install -y python3 git
adduser --system --group --home /var/lib/schichtwerk --no-create-home schichtwerk
git clone --branch VERSION https://github.com/Eichi87/Schichtwerk.git /opt/schichtwerk
cp /opt/schichtwerk/deploy/schichtwerk.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now schichtwerk
curl http://127.0.0.1:8080/healthcheck
```

## Datenbank vom PC übernehmen

1. Auf dem PC die App schließen und `daten\filament.db` kopieren. Das Original als Sicherung behalten.
2. Die Kopie auf den Server bringen, zum Beispiel nach `/tmp/filament.db`.
3. Im Container einspielen. **Das ersetzt den Bestand auf dem Server.**

```bash
systemctl stop schichtwerk
rm -f /var/lib/schichtwerk/filament.db-wal /var/lib/schichtwerk/filament.db-shm
install -o schichtwerk -g schichtwerk -m 640 /tmp/filament.db /var/lib/schichtwerk/filament.db
systemctl start schichtwerk
```

4. Im Browser prüfen, ob Bestand und Historie stimmen. Erst danach auf dem PC `server.txt` anlegen (siehe [LIESMICH.md](LIESMICH.md)).

## Aktualisieren

```bash
cd /opt/schichtwerk
git fetch --tags && git checkout VERSION
cp deploy/schichtwerk.service /etc/systemd/system/ && systemctl daemon-reload
systemctl restart schichtwerk
```

Die Datenbank liegt außerhalb des Programmordners und bleibt erhalten.
