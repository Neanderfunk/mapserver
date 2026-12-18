#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""HVB-Manifest fuer den nodeplacer erzeugen und signieren (Teil 1).

  sudo locator-manifest [--trocken]
  sudo locator-manifest --hand <node_id> <ziel> [<stunden>]   (Vorgabe 72)
  sudo locator-manifest --hand-weg <node_id>
  sudo locator-manifest --halten <node_id> [<stunden>]          (Vorgabe 72)
  sudo locator-manifest --hand-liste

Aus den abgelegten Ortungsmeldungen (je Knoten die letzte) kommt ein Knoten
ins Manifest, wenn
  - seine letzte Meldung aus 25_hvb stammt und hoechstens MAX_ALTER alt ist,
  - er laut Karte gerade in 25_hvb ist (Konzept 4.4 Punkt 1),
  - er nicht selbst per LAN-Mesh umschaltet (lan_switch),
  - Regel E11 eine Zieldomain liefert (Mesh-Partner, -75 dBm oder zwei
    Mesh-Punkte), sonst die Position ohne Klaerungsfall (Teil 2,
    auswertung.position), sonst ein einzelner Mesh-Punkt bis -88 dBm
    (adorfer 15.12.2026), und das Ziel nicht 25_hvb ist,
  - Regel E12 "darf gehen: ja" sagt.
Automatisch aus E11/E12: adorfer 20.11.2026, Position: adorfer 21.11.2026.

Handeintraege (Konzept 4.4 Punkt 5, Klaerung von Hand) stehen in HAND, eine
Zeile "<node_id> <ziel> <bis>" je Knoten. Sie gehen ohne weitere Pruefung
ins Manifest, bis sie ablaufen, und haben Vorrang vor der Automatik. Ziel
"halten" (--halten) haelt einen Knoten bis dahin ganz aus dem Manifest,
etwa fuer einen Test in 25_hvb (adorfer 15.12.2026); Ortung und Auswertung
laufen fuer ihn weiter. Aufheben mit --hand-weg.

Format: Neanderfunk/packages neanderfunk-nodeplacer/docs/MANIFEST-FORMAT.md,
FORMAT=1, nur Methode domain (D-045). Signiert wird der Teil vor "---" mit
ecdsasign und dem HVB-Schluessel (nur root lesbar); der Knoten prueft gegen
den Pubkey in der Domain-Datei von 25_hvb. Ausgeliefert per http unter
<mirror>/nodeplacer.manifest, Mirror http://locator.ffnef.de/hvb/nodeplacer.

--trocken: Manifest nur ausgeben, nicht signieren, nicht schreiben.
"""
import datetime
import os
import subprocess
import sys
import tempfile
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import auswertung  # noqa: E402
import flaechen  # noqa: E402
import ortung  # noqa: E402

QUELLDOMAIN = '25_hvb'
HALTEN = 'halten'
MAX_ALTER = datetime.timedelta(days=3)   # Knoten melden taeglich
GUELTIG = datetime.timedelta(days=3)     # EXPIRES; laeuft der Timer nicht, verfaellt es
SCHLUESSEL = os.environ.get('LOCATOR_SCHLUESSEL', '/etc/locator/nodeplacer.secret')
HAND = os.environ.get('LOCATOR_HAND', '/etc/locator/hand.conf')
ZIEL = os.environ.get('LOCATOR_MANIFEST', '/var/www/locator/hvb/nodeplacer/nodeplacer.manifest')
# Jeder Manifest-Eintrag als Reihe nf_locator_ziel{nodeid, ziel, weg}, Wert
# der Zeitpunkt der Meldung, auf der die Entscheidung beruht (Unix-Sekunden).
# Damit zeigt Grafana auch Knoten, die nach dem Verschieben nie wieder
# gemeldet haben (Panel "Wohin sind Knoten umgezogen?", adorfer 18.12.2026).
ZEITREIHE = os.environ.get('LOCATOR_ZEITREIHE', 'http://127.0.0.1:8428/api/v1/import/prometheus')
WEGE = {'E11': 'Mesh in Reichweite', 'Mesh schwach': 'schwaches Mesh (E14)'}


def zeitformat(t):
    """'YYYY-MM-DD HH:MM:SS+HH:MM' wie im Autoupdater-Manifest."""
    s = t.strftime('%Y-%m-%d %H:%M:%S%z')
    return s[:-2] + ':' + s[-2:]


def auswahl(aus, jetzt, karte=None, hand=None):
    """Zeilen (node_id, ziel) aus dem Ergebnis von auswertung.auswerten.
    karte: {node_id: domain} laut Kartendaten (None: nicht pruefen), hand:
    gueltige Handeintraege {node_id: ziel}, die vorgehen."""
    hand = hand or {}
    zeilen = {n: z for n, z in hand.items() if z != HALTEN}
    for a in aus:
        if a['node_id'] in hand:
            continue
        if a['domain'] != QUELLDOMAIN or a['darf_gehen'] is None:
            continue   # andere Domain, oder lan_switch (schaltet selbst)
        if karte is not None and karte.get(a['node_id']) != QUELLDOMAIN:
            continue
        if jetzt - datetime.datetime.fromisoformat(a['letzte']) > MAX_ALTER:
            continue
        ziel = a.get('ziel', a['wuerde_verschieben'])
        if not ziel or ziel == QUELLDOMAIN or a.get('klaerung'):
            continue
        if a['darf_gehen'][0] is not True:
            continue
        zeilen[a['node_id']] = ziel
    return sorted(zeilen.items())


def hand_lesen(pfad=None):
    """{node_id: (ziel, bis)} aller Zeilen; abgelaufene inbegriffen."""
    h = {}
    try:
        f = open(pfad or HAND, encoding='utf-8')
    except FileNotFoundError:
        return h
    for zeile in f:
        t = zeile.split('#', 1)[0].split()
        if len(t) == 3 and ortung.NODE_ID.match(t[0]):
            h[t[0]] = (t[1], datetime.datetime.fromisoformat(t[2]))
    return h


def hand_gueltig(h, jetzt):
    return {nid: z for nid, (z, bis) in h.items() if bis > jetzt}


def hand_schreiben(h):
    t = '# Handeintraege fuer das HVB-Manifest (locator-manifest --hand), node_id ziel bis\n'
    t += ''.join('%s %s %s\n' % (nid, z, bis.isoformat()) for nid, (z, bis) in sorted(h.items()))
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(HAND), prefix='.hand-')
    with os.fdopen(fd, 'w') as f:
        f.write(t)
    os.replace(tmp, HAND)


def koerper(zeilen, jetzt):
    t = ['FORMAT=1',
         'DATE=' + zeitformat(jetzt),
         'EXPIRES=' + zeitformat(jetzt + GUELTIG),
         'COMMENT=HVB-Locator, automatisch aus E11/E12/Position und von Hand, %d Knoten' % len(zeilen)]
    t += ['%s domain target=%s' % z for z in zeilen]
    return ''.join(z + '\n' for z in t)


def signieren(text):
    with tempfile.NamedTemporaryFile('w', delete=False) as f:
        f.write(text)
    try:
        with open(SCHLUESSEL) as s:
            sig = subprocess.run(['ecdsasign', f.name], stdin=s, capture_output=True,
                                 text=True, check=True).stdout.strip()
    finally:
        os.unlink(f.name)
    if len(sig) != 128 or any(c not in '0123456789abcdef' for c in sig):
        raise RuntimeError('ecdsasign lieferte keine Signatur')
    return sig


def schreiben(inhalt):
    d = os.path.dirname(ZIEL)
    fd, tmp = tempfile.mkstemp(dir=d, prefix='.manifest-')
    with os.fdopen(fd, 'w') as f:
        f.write(inhalt)
    os.chmod(tmp, 0o644)
    os.replace(tmp, ZIEL)


def hand_befehl(args, jetzt):
    h = hand_lesen()
    if args[0] == '--hand-liste':
        for nid, (z, bis) in sorted(h.items()):
            print('%s -> %s bis %s%s' % (nid, z, bis.isoformat(), '' if bis > jetzt else ' (abgelaufen)'))
        return 0
    if len(args) < 2 or not ortung.NODE_ID.match(args[1]):
        print('node_id: 12 Hexziffern, klein', file=sys.stderr)
        return 2
    if args[0] == '--hand-weg':
        h.pop(args[1], None)
    elif args[0] == '--halten':
        stunden = float(args[2]) if len(args) > 2 else 72
        h[args[1]] = (HALTEN, jetzt + datetime.timedelta(hours=stunden))
    else:
        domains = set(ortung.meshids_lesen(auswertung.MESHIDS).values()) - {QUELLDOMAIN}
        if len(args) < 3 or args[2] not in domains:
            print('Ziel: eine unserer Domains ausser %s' % QUELLDOMAIN, file=sys.stderr)
            return 2
        stunden = float(args[3]) if len(args) > 3 else 72
        h[args[1]] = (args[2], jetzt + datetime.timedelta(hours=stunden))
    hand_schreiben(h)
    return erzeugen(jetzt)


def weg(a, hand):
    """Wie der Mapserver auf das Ziel kam, fuer Menschen lesbar."""
    if hand:
        return 'von Hand'
    if a.get('weg') == 'Position':
        q = (a.get('position') or {}).get('quelle')
        return 'Koordinaten' if q == 'Knoten' else 'WLAN-Ortung (%s)' % q
    return WEGE.get(a.get('weg'), a.get('weg') or '?')


def reihen(zeilen, aus, hand, jetzt):
    """Zeilen im Prometheus-Textformat fuer den Import."""
    je = {a['node_id']: a for a in aus}
    ms = int(jetzt.timestamp() * 1000)
    t = []
    for n, z in zeilen:
        a = je.get(n, {})
        seit = a.get('letzte')
        seit = datetime.datetime.fromisoformat(seit).timestamp() if seit else jetzt.timestamp()
        w = weg(a, n in hand).replace('\\', '').replace('"', '')
        t.append('nf_locator_ziel{nodeid="%s",ziel="%s",weg="%s"} %d %d' % (n, z, w, int(seit), ms))
    return ''.join(z + '\n' for z in t)


def melden(zeilen, aus, hand, jetzt):
    """In die Zeitreihen; scheitert das, bleibt das Manifest trotzdem."""
    if not zeilen:
        return
    try:
        urllib.request.urlopen(urllib.request.Request(
            ZEITREIHE, data=reihen(zeilen, aus, hand, jetzt).encode(), method='POST'), timeout=10)
    except OSError as e:
        print('Zeitreihe nicht erreichbar: %s' % e, file=sys.stderr)


def erzeugen(jetzt, trocken=False):
    utc = jetzt.astimezone(datetime.timezone.utc)
    karte = auswertung.karte_lesen()
    aus = auswertung.auswerten(auswertung.lesen(auswertung.ABLAGE),
                               ortung.meshids_lesen(auswertung.MESHIDS),
                               flaechen.lesen(), auswertung.POSITIONEN, karte)
    hand = hand_gueltig(hand_lesen(), utc)
    zeilen = auswahl(aus, utc, karte, hand)
    text = koerper(zeilen, jetzt)
    if trocken:
        sys.stdout.write(text)
        return 0
    schreiben(text + '---\n' + signieren(text) + '\n')
    melden(zeilen, aus, hand, utc)
    print('nodeplacer.manifest: %d Knoten%s%s' % (len(zeilen), ''.join(
        '\n  %s -> %s%s' % (n, z, ' (von Hand)' if n in hand else '') for n, z in zeilen), ''.join(
        '\n  %s gehalten, nicht im Manifest' % n for n, z in sorted(hand.items()) if z == HALTEN)))
    return 0


def main():
    jetzt = datetime.datetime.now().astimezone().replace(microsecond=0)
    a = sys.argv[1:]
    if a and a[0] in ('--hand', '--hand-weg', '--hand-liste', '--halten'):
        return hand_befehl(a, jetzt)
    return erzeugen(jetzt, '--trocken' in a)


if __name__ == '__main__':
    sys.exit(main())
