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
Absender bekommen 403, nichts wird abgelegt.
"""
import datetime
import json
import os
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortung  # noqa: E402

ABLAGE = os.environ.get('LOCATOR_ABLAGE', '/var/lib/locator/eingang')
ADRESSE = os.environ.get('LOCATOR_ADRESSE', '127.0.0.1')
PORT = int(os.environ.get('LOCATOR_PORT', '8781'))
INET6 = os.environ.get('LOCATOR_INET6', '/proc/net/if_inet6')
ABSENDER = 'X-Locator-Absender'   # setzt nginx (nginx-locator.conf)


def ablegen(meldung, absender, ua):
    jetzt = datetime.datetime.now(datetime.timezone.utc)
    ordner = os.path.join(ABLAGE, jetzt.strftime('%Y-%m-%d'))
    os.makedirs(ordner, mode=0o700, exist_ok=True)
    name = '%s-%s-%s.json' % (jetzt.strftime('%H%M%S'), meldung['node_id'], secrets.token_hex(3))
    inhalt = {'empfangen': jetzt.isoformat(timespec='seconds'),
              'absender': absender, 'user_agent': ua, 'meldung': ortung.sparsam(meldung)}
    fd = os.open(os.path.join(ordner, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(inhalt, f, ensure_ascii=False)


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
        try:
            meldung = json.loads(self.rfile.read(laenge))
            netze = ortung.pruefen(meldung)
        except (ValueError, ortung.Ungueltig) as e:
            return self.antwort(400, {'fehler': str(e)[:200]})
        absender = self.headers.get(ABSENDER, '')
        try:
            ortung.absender_pruefen(absender, meldung['node_id'], ortung.bat_praefixe(INET6))
        except ortung.Ungueltig as e:
            return self.antwort(403, {'fehler': str(e)})
        except OSError:
            return self.antwort(503, {'fehler': 'Praefixe nicht lesbar'})
        ablegen(meldung, absender, self.headers.get('User-Agent', ''))
        # 200, nicht 202: uclient-fetch und busybox-wget zaehlen nur 200 als
        # Erfolg (Packages-Session 20.11.2026)
        self.antwort(200, {'angenommen': True, 'netze': netze})

    def log_message(self, *a):
        # nginx loggt schon (ohne Inhalt); hier nichts doppelt
        pass


if __name__ == '__main__':
    ThreadingHTTPServer((ADRESSE, PORT), Annahme).serve_forever()
