#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Auswertung der abgelegten HVB-Ortungsmeldungen je node_id (Prototyp).

  sudo locator-auswertung [--json]

Je Knoten die letzte Meldung: Zeit, Domain, Release, Zahl der Netze,
exit_ip neben der Absenderadresse (von nginx geprueft), je gesehener
Mesh-ID staerkster Pegel und Zahl der BSSIDs, dazu die Domain, in die die
Regel E11 verschieben wuerde (-75 dBm, adorfer 20.11.2026), und ob er nach
Regel E12 gehen darf (aus den Meldungen, ohne Kartendaten). Nach aussen
geht hier nichts.

Ohne E11-Ziel kommt in 25_hvb die Position dazu (Teil 2, adorfer
21.11.2026): eingetragene Koordinaten des Knotens, sonst das Ergebnis von
locator-orten. Genauigkeitsradius ueber 5000 m oder keiner: Klaerung von
Hand. Sonst entscheidet das Feld der Domainflaechen (locator-flaechen),
ohne Feld bis zur 20-km-Stufe 21_dias.

Meldet ein Knoten lan_switch, schaltet er selbst per LAN-Mesh um (adorfer
20.11.2026): dann keine E11/E12-Auswertung, nur der Hinweis. Taucht seine
letzte Meldung danach aus der Zieldomain auf, gilt er als umgeschaltet.

Der Absender ist oft nicht die Exit-IP: Ein Knoten schickt eigenen Verkehr
per IPv6 ueber das Mesh (Freifunk-Prefix am Supernode), die exit_ip meldet
dagegen den WAN-Uplink. Verglichen wird deshalb nur bei gleicher
Adressfamilie.

Absturzschutz (20.12.2026): Jede abgelegte Meldung wird beim Lesen noch
einmal geprueft (ortung.pruefen); was nicht passt, wird uebersprungen und
auf stderr genannt. Scheitert die Auswertung eines Knotens trotzdem, fehlt
nur dieser Knoten, nicht der ganze Lauf. Steuerzeichen aus den Meldungen
kommen im Text als ? heraus, --json ist reines ASCII.
"""
import datetime
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortung  # noqa: E402

ABLAGE = os.environ.get('LOCATOR_ABLAGE', '/var/lib/locator/eingang')
POSITIONEN = os.environ.get('LOCATOR_POSITIONEN', '/var/lib/locator/position')
# Monatszaehler von locator-orten; eigenes Verzeichnis, damit
# locator-aufraeumen ihn nicht nach 14 Tagen loescht und locator-orten.service
# es beschreiben darf (ReadWritePaths)
ZAEHLER = os.environ.get('LOCATOR_ZAEHLER', '/var/lib/locator/zaehler/monate.json')
ZAEHLER_NAMEN = (('treffer', 'Treffer'), ('zu_ungenau', 'zu ungenau'),
                 ('unbekannt', 'unbekannt'), ('zu_wenige', 'zu wenige WLANs'),
                 ('fehler', 'nicht erreichbar'))
KARTE = os.environ.get('LOCATOR_KARTE', '/var/www/karte-en/sites/neander/alle/data/meshviewer.json')
MESHIDS = os.environ.get('LOCATOR_MESHIDS', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'meshids.conf'))
SCHWELLE = -75  # E11, adorfer 20.11.2026
# Letzter automatischer Weg (adorfer 15.12.2026): ein einzelner Mesh-Punkt bis
# einschliesslich -88 dBm, aber nur wenn sonst nichts kommt, also weder E11
# noch eine brauchbare Position (Wizard-Koordinaten oder beaconDB). Solange
# die Ortung aussteht, wird gewartet.
SCHWELLE_SCHWACH = -88


STEUERZEICHEN = re.compile(r'[\x00-\x1f\x7f-\x9f]')


def eintrag_lesen(pfad):
    """Abgelegte Meldung; Ungueltig, wenn sie nicht (mehr) zum Format passt."""
    with open(pfad, encoding='utf-8') as f:
        e = ortung.laden(f.read())
    if not isinstance(e, dict) or not isinstance(e.get('empfangen'), str):
        raise ortung.Ungueltig('kein Eintrag der Annahme')
    datetime.datetime.fromisoformat(e['empfangen'])   # sonst ValueError; das Manifest rechnet damit
    ortung.pruefen(e.get('meldung'))
    return e


def lesen(ablage):
    je_knoten = {}
    for pfad in sorted(glob.glob(os.path.join(ablage, '*', '*.json'))):
        try:
            e = eintrag_lesen(pfad)
        except FileNotFoundError:
            continue   # dazwischen aufgeraeumt
        except (OSError, ValueError, RecursionError) as x:
            print('%s uebersprungen: %s' % (os.path.basename(pfad), STEUERZEICHEN.sub('?', str(x))[:200]),
                  file=sys.stderr)
            continue
        nid = e['meldung']['node_id']
        e['datei'] = os.path.basename(pfad)
        k = je_knoten.setdefault(nid, {'meldungen': 0, 'letzte': None, 'lan_switch': None})
        k['meldungen'] += 1
        if e['meldung'].get('lan_switch') and (
                k['lan_switch'] is None or e['empfangen'] >= k['lan_switch']['zeit']):
            k['lan_switch'] = {'ziel': e['meldung']['lan_switch'], 'zeit': e['empfangen']}
        if k['letzte'] is None or e['empfangen'] >= k['letzte']['empfangen']:
            k['letzte'] = e
    return je_knoten


def position_lesen(ordner, nid):
    try:
        return json.load(open(os.path.join(ordner, nid + '.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return None


def position(e, nid, flaechen, positionen):
    """Schritte 2 bis 4 fuer einen Knoten ohne E11-Ziel: (position,
    position_ziel, klaerung). Genau eins von position_ziel und klaerung ist
    gesetzt."""
    m = e['meldung']
    c = m.get('coordinates')
    pos = None
    if c:
        if not (isinstance(c, dict) and ortung.ort_gueltig(c.get('lat'), c.get('lon'))):
            return None, None, 'eingetragene Koordinaten ungueltig'
        lat, lon = ortung.vergroebern(c['lat'], c['lon'])
        pos = {'quelle': 'Knoten', 'lat': lat, 'lon': lon, 'genauigkeit': 0}
    elif positionen:
        p = position_lesen(positionen, nid)
        if p and p.get('datei') == e.get('datei'):
            pos = p
    if pos is None:
        return None, None, 'noch nicht geortet'
    if pos.get('lat') is None:
        return pos, None, 'keine Position (%s)' % pos.get('grund', '?')
    g = pos.get('genauigkeit')
    if not ortung.zahl(g) or g > ortung.MAX_GENAUIGKEIT:
        return pos, None, 'Genauigkeit %s m (Grenze %d m)' % (g, ortung.MAX_GENAUIGKEIT)
    if not flaechen:
        return pos, None, 'Domainflaechen noch nicht berechnet'
    return pos, ortung.position_ziel((pos['lat'], pos['lon']), g, flaechen), None


def absender_passt(xff, exit_ip):
    """True/False bei gleicher Adressfamilie, sonst None."""
    if not xff:
        return None
    familie = 'ipv6' if ':' in xff else 'ipv4'
    if familie not in exit_ip:
        return None
    return exit_ip[familie] == xff


def karte_lesen(pfad=KARTE):
    """{node_id: domain} aus der Gesamtausgabe von yanic."""
    d = json.load(open(pfad, encoding='utf-8'))
    return {n['node_id']: ortung.karten_domain(n) for n in d['nodes'] if n.get('node_id')}


def auswerten(je_knoten, meshids, flaechen=None, positionen=None, karte=None):
    """flaechen/positionen: fuer den Weg ueber die Position (Teil 2); ohne
    beides wie Teil 1, nur E11. karte: {node_id: domain}; damit gilt ein
    Knoten mit lan_switch als umgeschaltet, sobald er in der Zieldomain auf
    der Karte steht (dort meldet er nicht mehr)."""
    aus = []
    letzte = [k['letzte']['meldung'] for k in je_knoten.values()]
    for nid, k in sorted(je_knoten.items()):
        try:
            aus.append(_knoten(nid, k, letzte, meshids, flaechen, positionen, karte))
        except Exception as x:   # ein Knoten haelt die anderen nicht auf
            print('%s nicht auswertbar (%s), uebersprungen' % (nid, type(x).__name__), file=sys.stderr)
    return aus


def _knoten(nid, k, letzte, meshids, flaechen, positionen, karte):
    e = k['letzte']
    m = e['meldung']
    exit_ip = m.get('exit_ip') or {}
    # 'absender' seit 20.12.2026 (von nginx geprueft), vorher der erste
    # Eintrag aus X-Forwarded-For, den der Absender selbst setzen konnte
    xff = e.get('absender') or (e.get('x_forwarded_for') or '').split(',')[0].strip()
    wifi = m.get('wifi') if isinstance(m.get('wifi'), list) else []
    partner = ortung.mesh_partner(wifi, meshids)
    ls = k.get('lan_switch')
    if ls and not m.get('lan_switch') and m.get('domain') == '25_hvb' and e['empfangen'] > ls['zeit']:
        ls = None   # spaeter wieder aus 25_hvb ohne lan_switch: ueberholt
    selbst = bool(m.get('lan_switch'))
    e11 = None if selbst else ortung.zieldomain(partner, SCHWELLE)
    pos = pz = klaerung = schwach = None
    if not selbst and not e11 and m.get('domain') == '25_hvb' and (flaechen is not None or positionen):
        pos, pz, klaerung = position(e, nid, flaechen, positionen)
        # Die Position ergibt endgueltig nichts: geortet ohne Ergebnis, zu
        # ungenau oder ungueltige Koordinaten. Nicht bei "noch nicht
        # geortet" und nicht ohne Domainflaechen.
        if klaerung and flaechen and (pos is not None or m.get('coordinates')):
            schwach = ortung.zieldomain(partner, SCHWELLE_SCHWACH)
            if schwach:
                klaerung = None
    return {
        'node_id': nid,
        'meldungen': k['meldungen'],
        'letzte': e['empfangen'],
        'domain': m.get('domain'),
        'release': m.get('release'),
        'netze': len(wifi),
        'scan': m.get('scan'),
        'koordinaten': bool(m.get('coordinates')),
        'exit_ip': exit_ip,
        'absender': xff,
        'absender_passt': absender_passt(xff, exit_ip),
        'mesh': {mid: p for mid, p in sorted(partner.items(), key=lambda x: -x[1]['staerkster'])},
        'lan_mesh': ortung.lan_mesh(m),
        'lan_switch': ls,
        'karte': (karte or {}).get(nid),
        'lan_umgeschaltet': bool(ls) and ls['ziel'] in (m.get('domain'), (karte or {}).get(nid)),
        'wuerde_verschieben': e11,
        'position': pos,
        'position_ziel': pz,
        'schwach': schwach,
        'ziel': e11 or (pz['ziel'] if pz else None) or schwach,
        'weg': 'E11' if e11 else ('Position' if pz else ('Mesh schwach' if schwach else None)),
        'klaerung': klaerung,
        'uplink': m.get('uplink'),
        'darf_gehen': None if selbst else ortung.darf_gehen(m, letzte),
    }


def zeigen(s=''):
    """Eine Zeile Text; Steuerzeichen aus den Meldungen als ?, damit keine
    Escape-Folge das Terminal umstellt."""
    print(STEUERZEICHEN.sub('?', s))


def text(aus):
    for a in aus:
        zeigen('%s  %d Meldung(en), letzte %s' % (a['node_id'], a['meldungen'], a['letzte']))
        zeigen('  Domain %s (Karte: %s), Release %s, %d Netze, Koordinaten %s' % (
            a['domain'], a['karte'] or '-', a['release'], a['netze'], 'ja' if a['koordinaten'] else 'nein'))
        zeigen('  exit_ip %s, Absender %s (%s)' % (
            a['exit_ip'] or '-', a['absender'] or '-',
            {True: 'passt', False: 'passt NICHT', None: 'nicht vergleichbar'}[a['absender_passt']]))
        for mid, p in a['mesh'].items():
            zeigen('  Mesh %-12s %-10s staerkster %4s dBm, %d BSSID(s)' % (
                mid, p['domain'] or 'unbekannt', p['staerkster'], p['bssids']))
        for n in a['lan_mesh']:
            if n.get('node_id'):
                wer = '%s %s' % (n['node_id'], n.get('domain') or 'Domain unbekannt')
            else:
                wer = 'schweigt (keine respondd-Antwort in 60 s)'
            zeigen('  LAN-Mesh %-14s %-17s %s' % (n.get('iface', '?'), n.get('mac', '?'), wer))
        ls = a['lan_switch']
        if ls:
            zeigen('  schaltet selbst um nach %s (LAN-Mesh, gemeldet %s): %s' % (
                ls['ziel'], ls['zeit'],
                'umgeschaltet, steht in der Zieldomain' if a['lan_umgeschaltet'] else 'noch nicht in der Zieldomain'))
        if a['darf_gehen'] is None:
            zeigen('  E11/E12: entfaellt, Umschaltung per LAN-Mesh')
        else:
            zeigen('  wuerde verschieben nach (E11, %d dBm): %s' % (SCHWELLE, a['wuerde_verschieben'] or '-'))
            p, pz = a.get('position'), a.get('position_ziel')
            if p and p.get('lat') is not None:
                zeigen('  Position (%s, 200-m-Raster) %s,%s, Genauigkeit %s m' % (
                    p['quelle'], p['lat'], p['lon'], p['genauigkeit']))
            if pz:
                zeigen('  Position ergibt: %s (%s)%s' % (
                    pz['ziel'], 'Stufe %d km, Feld %s' % (pz['stufe_km'], pz['feld'])
                    if pz['stufe_km'] else 'ausserhalb unseres Gebiets',
                    ', unklar neben %s' % pz['unklar'] if pz['unklar'] else ''))
            if a.get('schwach'):
                zeigen('  sonst nichts, schwacher Mesh-Punkt (bis %d dBm) ergibt: %s' % (
                    SCHWELLE_SCHWACH, a['schwach']))
            if a.get('klaerung'):
                zeigen('  Klaerung von Hand: ' + a['klaerung'])
            ok, grund = a['darf_gehen']
            zeigen('  darf gehen (E12): %s (%s)' % ({True: 'ja', False: 'nein', None: 'unklar'}[ok], grund))
        zeigen()


def zaehler_text(pfad=ZAEHLER):
    """Die Monatszaehler von locator-orten als Text."""
    try:
        z = json.load(open(pfad, encoding='utf-8'))
    except (OSError, ValueError):
        z = {}
    zeilen = ['beaconDB je Monat (seit 15.12.2026; unbekannt = mindestens 2 fremde '
              'BSSIDs, beaconDB weiss nichts):']
    for monat in sorted(z):
        zeilen.append('  %s: %s' % (monat, ', '.join(
            '%s %d' % (name, z[monat].get(k, 0)) for k, name in ZAEHLER_NAMEN)))
    if not z:
        zeilen.append('  noch keine Ortung')
    return '\n'.join(zeilen)


if __name__ == '__main__':
    import flaechen
    aus = auswerten(lesen(ABLAGE), ortung.meshids_lesen(MESHIDS), flaechen.lesen(), POSITIONEN, karte_lesen())
    if '--json' in sys.argv:
        json.dump(aus, sys.stdout, indent=1)
        print()
    else:
        if not aus:
            print('keine Meldungen in ' + ABLAGE)
        else:
            text(aus)
        print(zaehler_text())
