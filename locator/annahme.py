#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Annahme der HVB-Ortung auf map6 (Prototyp): POST /hvb/locate.

Legt jede gueltige Meldung ab, eine Datei je Meldung unter
<ablage>/<JJJJ-MM-TT>/, nur fuer den Dienstnutzer lesbar (0600). Seit
15.12.2026 sparsam (ortung.sparsam): ohne SSIDs, Koordinaten im
200-m-Raster. Nach 14 Tagen raeumt locator-aufraeumen.timer sie weg. Nichts wird ausgewertet oder
weitergegeben. Antwort 200 mit {"angenommen": true, "netze": n}; der Knoten
wertet sie nicht aus.

Hinter nginx (web/nginx-locator.conf), nur an der Loopback-Adresse.

Seit 20.12.2026 nur Meldungen vom Knoten selbst aus dem Mesh von 25_hvb
(ortung.absender_pruefen): nginx reicht den Absender in X-Locator-Absender
durch, von twin2 aus X-Real-IP, sonst die eigene Gegenstelle. Andere
Absender bekommen 403, nichts wird abgelegt. Das Netz wird vor dem
Zerlegen des JSON geprueft, die node_id danach.

Mengengrenze (20.12.2026): je UTC-Tag hoechstens MAX_JE_KNOTEN Meldungen
einer node_id und MAX_JE_TAG insgesamt, darueber 429. Ein Knoten meldet
nach dem Start und dann taeglich, nach einem Fehlschlag nach 6 h wieder.
Bei 64 KB je Meldung und 14 Tagen bleiben so hoechstens etwa 450 MB.
nginx begrenzt vorher je Absenderadresse (nginx-locator.conf).
"""
import datetime
import json
import os
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortung  # noqa: E402

ABLAGE = os.environ.get('LOCATOR_ABLAGE', '/var/lib/locator/eingang')
ADRESSE = os.environ.get('LOCATOR_ADRESSE', '127.0.0.1')
PORT = int(os.environ.get('LOCATOR_PORT', '8781'))
BLOECKE = os.environ.get('LOCATOR_BLOECKE', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bloecke.conf'))
ABSENDER = 'X-Locator-Absender'   # setzt nginx (nginx-locator.conf)
MAX_JE_KNOTEN = int(os.environ.get('LOCATOR_MAX_JE_KNOTEN', '24'))
MAX_JE_TAG = int(os.environ.get('LOCATOR_MAX_JE_TAG', '500'))
SPERRE = threading.Lock()   # Zaehlen und Ablegen ohne Wettlauf


class ZuViele(Exception):
    pass


def ablegen(meldung, absender, ua):
    """Legt die Meldung ab; ZuViele, wenn die Tagesgrenze erreicht ist.
    Erst fertig serialisieren, dann schreiben: keine halben Dateien."""
    jetzt = datetime.datetime.now(datetime.timezone.utc)
    nid = meldung['node_id']
    inhalt = json.dumps({'empfangen': jetzt.isoformat(timespec='seconds'),
                         'absender': absender, 'user_agent': ua[:200],
                         'meldung': ortung.sparsam(meldung)}, ensure_ascii=False, allow_nan=False)
    ordner = os.path.join(ABLAGE, jetzt.strftime('%Y-%m-%d'))
    with SPERRE:
        os.makedirs(ordner, mode=0o700, exist_ok=True)
        namen = os.listdir(ordner)
        # Dateiname <HHMMSS>-<node_id>-<zufall>.json
        if len(namen) >= MAX_JE_TAG or sum(n[7:19] == nid for n in namen) >= MAX_JE_KNOTEN:
            raise ZuViele()
        name = '%s-%s-%s.json' % (jetzt.strftime('%H%M%S'), nid, secrets.token_hex(3))
        fd = os.open(os.path.join(ordner, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(inhalt)


class Annahme(BaseHTTPRequestHandler):
    server_version = 'locator'
    sys_version = ''

    def antwort(self, status, daten):
        body = json.dumps(daten).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != '/hvb/locate':
            return self.antwort(404, {'fehler': 'unbekannter Pfad'})
        try:
            laenge = int(self.headers.get('Content-Length', ''))
        except ValueError:
            return self.antwort(411, {'fehler': 'Content-Length fehlt'})
        if laenge > ortung.MAX_BYTES:
            return self.antwort(413, {'fehler': 'zu gross'})
        # immer ganz lesen: wer ungelesene Daten liegen laesst und schliesst,
        # schickt ein RST, und nginx macht daraus 502
        roh = self.rfile.read(laenge)
        absender = self.headers.get(ABSENDER, '')
        try:
            bloecke = ortung.bloecke_lesen(BLOECKE)
            ortung.absender_pruefen(absender, None, bloecke)
        except ortung.Ungueltig as e:
            return self.antwort(403, {'fehler': str(e)})
        except (OSError, ValueError):
            return self.antwort(503, {'fehler': 'bloecke.conf nicht lesbar'})
        try:
            meldung = ortung.laden(roh)
            netze = ortung.pruefen(meldung)
        except (ValueError, RecursionError) as e:   # Ungueltig ist ein ValueError
            return self.antwort(400, {'fehler': str(e)[:200]})
        try:
            ortung.absender_pruefen(absender, meldung['node_id'], bloecke)
        except ortung.Ungueltig as e:
            return self.antwort(403, {'fehler': str(e)})
        try:
            ablegen(meldung, absender, self.headers.get('User-Agent', ''))
        except ZuViele:
            return self.antwort(429, {'fehler': 'zu viele Meldungen heute'})
        except (ValueError, RecursionError):
            return self.antwort(400, {'fehler': 'nicht ablegbar'})
        # 200, nicht 202: uclient-fetch und busybox-wget zaehlen nur 200 als
        # Erfolg (Packages-Session 20.11.2026)
        self.antwort(200, {'angenommen': True, 'netze': netze})

    def log_message(self, *a):
        # nginx loggt schon (ohne Inhalt); hier nichts doppelt
        pass


if __name__ == '__main__':
    ThreadingHTTPServer((ADRESSE, PORT), Annahme).serve_forever()
