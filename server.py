"""Schichtwerk als Webserver fürs Heimnetz (nur Python-Standardbibliothek).

Start:  python3 server.py [--host 0.0.0.0] [--port 8080]
Umgebung: FV_DB (Pfad zur Datenbank), FV_HOST, FV_PORT, FV_HOSTNAMEN (weitere erlaubte
Rechnernamen, mit Komma getrennt).

Es gibt keine Anmeldung: Jeder im Heimnetz darf alles. Den Port nicht ins Internet freigeben.
"""
import argparse
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fv import datenbank, webserver  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description="Schichtwerk-Webserver")
    p.add_argument("--host", default=os.environ.get("FV_HOST", "0.0.0.0"))
    p.add_argument("--port", type=int, default=int(os.environ.get("FV_PORT", "8080")))
    a = p.parse_args()
    logging.basicConfig(stream=sys.stdout, level=logging.INFO, format="%(levelname)s %(message)s")
    datenbank.verbinden().close()  # anlegen bzw. aktualisieren; bei Problemen gleich hier abbrechen
    srv = webserver.erstelle(a.host, a.port)
    logging.info("Schichtwerk läuft auf %s:%s, Datenbank %s", a.host, srv.server_address[1], datenbank.DB_PFAD)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
