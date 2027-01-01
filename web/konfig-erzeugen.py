#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Erzeugt aus der Domaintabelle die neun meshviewer-Konfigurationen und die
nginx-Site.

Ein gemeinsamer meshviewer-Build wird neunmal ausgeliefert, jeder Vhost
bekommt nur seine eigene config.json und sein eigenes data/. Das spart neun
Kopien desselben Javascript.

Kacheln kommen vom Cache in Duesseldorf, nicht direkt von OSM oder CARTO:
sonst erfuehre ein fremder Server die Adresse jeder Besucherin. Geraetebilder
liefern wir ebenfalls selbst aus statt von github.io.
"""
import functools
import json
import re
import shutil
from html import escape as html_escape
import math
import os
import sys
import urllib.request
from urllib.parse import urlsplit

KONF = '/etc/karte-en/domains.conf'
WEB = '/var/www/karte-en'
# Eine Community je Ebene unter map.freifunk.space, darunter ihre Orte.
# Kommt eine zweite dazu, aendert sich hier ein Wort, und der Vorgabe-Vhost
# listet sie mit auf (adorfer 20.09.2026: Platz fuer weitere Communities).
SUFFIX = 'map.freifunk.space'
# Klarname je Community, fuer den Titel der Gesamtkarte.
NAMEN = {'en': 'Freifunk EN', 'neander': 'Neanderfunk', 'essen': 'Freifunk Essen',
         'hildesheim': 'Freifunk Hildesheim', 'wupper': 'Freifunk Wuppertal',
         'hamburg': 'Freifunk Hamburg', 'ffnord': 'Freifunk Nord',
         'troisdorf': 'Freifunk Troisdorf Umland'}
EIGEN = 'map6.freifunk.space'
# Communities ohne Ortskarten: nur die Gesamtkarte und Sammelkarten, die
# Daten je Domain liegen ohne Karte unter data/<code>/ der Gesamtkarte, die
# Namen der Ortskarten leiten um (namen.conf). adorfer 04.11.2026: "Ich
# moechte keine Ortskarten zum Ansehen. Alles soll auf die Hauptkarte gehen."
ORTSKARTEN_AUS = {'neander', 'wupper', 'hamburg', 'ffnord', 'troisdorf'}

# Startausschnitt, wenn die Daten keine Koordinaten hergeben, je Community;
# sonst das EN-Gebiet (rahmen()). Hamburger Knoten melden per respondd keine
# Koordinaten (100 von 100 Antworten ohne location, 21.12.2026), die
# Not-Karte stuende sonst leer ueber dem Ruhrgebiet.
RAHMEN_VORGABE = {'hamburg': [[53.74, 9.73], [53.39, 10.33]]}
# Diese Karten starten im Mesh-Graphen statt auf der Landkarte (Fork,
# startView), Links mit Ansicht bleiben (adorfer 21.12.2026: Not-Karte Hamburg)
START_GRAPH = {'hamburg'}
INDEX = '/var/www/karte-index'
# Linkvorschau (Mastodon, Messenger): die lesen kein Javascript, also stehen
# Titel und og:-Angaben je Karte schon in der ausgelieferten index.html
# (Bitte adorfer ueber die Content-Session, 07.11.2026). Schluessel ist der
# Pfad unter sites/; ohne Eintrag "Karte <Titel>" und ein allgemeiner Text.
VORSCHAU = {
    'neander/alle': ('Neanderfunk-Karte',
                     'Live-Karte der Freifunk-Router im Neanderland: wo sie stehen, '
                     'wie sie verbunden sind, wie viele Geräte gerade im Netz sind.'),
    'neander/lvr': ('Freifunk-Karte LVR-HPH',
                    'Live-Karte der Freifunk-Router in den Einrichtungen der '
                    'LVR-HPH: wo sie stehen, wie sie verbunden sind, wie viele '
                    'Geräte gerade im Netz sind.'),
}
# Vorschaubild je Karte: <community>-<ort>.png, sonst <community>.png, sonst
# keins. Quelle web/vorschau/ im Repo, einrichten.sh legt sie hierher.
# Querformat, 1200x630 passt ueberall; kein SVG, Mastodon nimmt es nicht.
VORSCHAU_BILDER = '/etc/karte-en/vorschau'
KACHEL = 'https://tiles.ffdus.de'
OSM_ATTR = ('&copy; <a href="https://www.openstreetmap.org/copyright">'
            'OpenStreetMap</a>-Mitwirkende')


FELDER = ('community', 'code', 'ordner', 'port', 'id', 'host', 'mtu', 'broker',
          'prefix6', 'prefix4', 'name')


def domains():
    for z in open(KONF, encoding='utf-8'):
        z = z.strip()
        if not z or z.startswith('#'):
            continue
        t = z.split(None, len(FELDER) - 1)
        if len(t) == len(FELDER):
            yield dict(zip(FELDER, t))


STANDBY_KONF = '/etc/karte-en/standby.conf'


def standby():
    """Community -> Umleitungsziel, fuer Communities, die wir nicht mehr messen."""
    z = {}
    try:
        for zeile in open(STANDBY_KONF, encoding='utf-8'):
            zeile = zeile.strip()
            if zeile and not zeile.startswith('#'):
                t = zeile.split(None, 2)
                if len(t) >= 2:
                    z[t[0]] = t[1]
    except OSError:
        pass
    return z


GRUPPEN_KONF = '/etc/karte-en/gruppen.conf'


def gruppen(pfad=GRUPPEN_KONF):
    """Sammelkarten aus gruppen.conf: (Community, Ort, [Domaincodes], Name)."""
    z = []
    try:
        for zeile in open(pfad, encoding='utf-8'):
            t = zeile.split('#', 1)[0].split(None, 3)
            if len(t) == 4:
                z.append((t[0], t[1], [c for c in t[2].split(',') if c], t[3].strip()))
    except OSError:
        pass
    return z


NAMEN_KONF = '/etc/karte-en/namen.conf'


def weitere_namen(pfad=NAMEN_KONF):
    """(Namen, Umleitungen) aus namen.conf, beide Pfad unter sites/ -> Namen.

    Namen bekommt der Vhost in server_name. Umleitungen (Zeilen mit
    "umleiten" an zweiter Stelle) gehen per 301 auf den ersten Namen dieses
    Pfads: dieselbe Karte unter vielen Namen wertet Google als doppelten
    Inhalt (adorfer 04.11.2026).
    """
    namen, um = {}, {}
    try:
        for zeile in open(pfad, encoding='utf-8'):
            t = zeile.split('#', 1)[0].split()
            if len(t) >= 3 and t[1] == 'umleiten':
                um.setdefault(t[0], []).extend(t[2:])
            elif len(t) >= 2:
                namen.setdefault(t[0], []).extend(t[1:])
    except OSError:
        pass
    return namen, um


def kern(orte, abstand_km=25, anteil=0.10):
    """Die Knoten, die den Ausschnitt bestimmen: ohne Ausreisser.

    Knoten, die hoechstens abstand_km auseinander liegen, gehoeren zu einer
    Gruppe, auch ueber Ketten hinweg (einfache Verkettung). Es zaehlen die
    groesste Gruppe und jede, die mindestens anteil aller Knoten hat. Ein
    Einzelner auf Mallorca oder ein Paar in Lille zieht den Ausschnitt dann
    nicht mehr ueber halb Europa, das Siegerland (rund ein Achtel) bleibt drin.
    Gemessen 28.09.2026 an neander: 977 von 1002 Knoten, Emmerich bis
    Bad Berleburg, statt Mallorca bis Brandenburg.
    """
    n = len(orte)
    if n < 3:
        return orte
    # Gitter mit Zellen von mindestens abstand_km, verglichen wird nur mit den
    # Nachbarzellen; die Laengengrade sind fuer 60 Grad Breite bemessen, also
    # eher zu breit als zu schmal
    dlat = abstand_km / 111.2
    dlon = abstand_km / (111.2 * 0.5)
    zellen = {}
    for i, (la, lo) in enumerate(orte):
        zellen.setdefault((int(la // dlat), int(lo // dlon)), []).append(i)
    eltern = list(range(n))

    def wurzel(i):
        while eltern[i] != i:
            eltern[i] = eltern[eltern[i]]
            i = eltern[i]
        return i

    for (zy, zx), drin in zellen.items():
        nachbarn = [j for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                    for j in zellen.get((zy + dy, zx + dx), [])]
        for i in drin:
            la, lo = orte[i]
            for j in nachbarn:
                if j <= i:
                    continue
                dy = (la - orte[j][0]) * 111.2
                dx = (lo - orte[j][1]) * 111.2 * math.cos(math.radians((la + orte[j][0]) / 2))
                if dy * dy + dx * dx <= abstand_km * abstand_km:
                    eltern[wurzel(i)] = wurzel(j)
    gruppen = {}
    for i in range(n):
        gruppen.setdefault(wurzel(i), []).append(orte[i])
    groesste = max(len(g) for g in gruppen.values())
    return [o for g in gruppen.values()
            if len(g) == groesste or len(g) >= anteil * n for o in g]


def rahmen(datei, rand=0.02, vorgabe=None):
    """Eckpunkte des Startausschnitts aus den Knotenkoordinaten, sonst
    vorgabe (ohne: das EN-Gebiet). Ausreisser zaehlen nicht, siehe kern()."""
    vorgabe = vorgabe or [[51.52, 7.05], [51.20, 7.55]]
    try:
        with open(datei, encoding='utf-8') as f:
            knoten = json.load(f).get('nodes', [])
    except (OSError, ValueError):
        return vorgabe
    # Punkte bei 0/0 zaehlen nicht: das ist kein Ort, sondern ein fehlender
    # oder falsch eingetragener ("Null Island"). Ein einziger solcher Punkt
    # zoege den Ausschnitt bis in den Golf von Guinea auf.
    orte = [k['location'] for k in knoten if k.get('location')]
    orte = [(o.get('latitude', 0), o.get('longitude', 0)) for o in orte]
    orte = [(la, lo) for la, lo in orte
            if -90 < la < 90 and -180 < lo < 180
            and not (abs(la) < 0.5 and abs(lo) < 0.5)]
    if len(orte) < 3:
        return vorgabe
    orte = kern(orte)
    lat = [la for la, _ in orte]
    lon = [lo for _, lo in orte]
    return [[round(max(lat) + rand, 4), round(min(lon) - rand, 4)],
            [round(min(lat) - rand, 4), round(max(lon) + rand, 4)]]


# Geraete mit 4 MB Flash und 32 MB RAM; bei uns laufen sie auf den
# _EOL-Domains. Bis 22.12.2026 ergaenzte altgeraete() die Liste um jedes
# Modell, das in den Daten auf einer _EOL-Domain auftauchte. Domain und Modell
# meldet aber der Knoten selbst: eine einzige gefaelschte Antwort haette ein
# aktuelles Modell auf der ganzen Karte als Altgeraet markiert. Jetzt zaehlt
# nur die Liste; am 22.12.2026 standen genau diese 19 Modelle auf
# _EOL-Domains. Taucht dort ein weiteres auf, nennt es der Lauf im Journal
# (karte-konfig), eingetragen wird es von Hand.
#
# meshviewer bringt eine eigene Liste mit (config_default.ts, eol), die 18
# dieser 19 Modelle kennt, aber nicht "Ubiquiti UniFi".
ALTGERAETE = [
    'TP-Link TL-WA801N/ND v2', 'TP-Link TL-WA850RE v1', 'TP-Link TL-WA860RE v1',
    'TP-Link TL-WA901N/ND v3', 'TP-Link TL-WR1043N/ND v1',
    'TP-Link TL-WR740N/ND v4', 'TP-Link TL-WR741N/ND v1',
    'TP-Link TL-WR741N/ND v4', 'TP-Link TL-WR841N/ND v8',
    'TP-Link TL-WR841N/ND v9', 'TP-Link TL-WR841N/ND v10',
    'TP-Link TL-WR841N/ND v11', 'TP-Link TL-WR940N v4', 'TP-Link TL-WR940N v6',
    'TP-Link TL-WR941N/ND v6', 'Ubiquiti NanoStation M2',
    'Ubiquiti NanoStation loco M2', 'Ubiquiti PicoStation M2', 'Ubiquiti UniFi',
]

# Steht im Infofenster eines solchen Knotens. Vorerst nur ein Hinweis mit
# Link, keine Abschaltung (adorfer 23.09.2026).
ALTGERAETE_TEXT = (
    'Dieses Gerät hat nur 4 MB Flash und 32 MB RAM. Es bekommt keine neuen '
    'Funktionen mehr und sollte ersetzt werden. '
    '<a href="https://neanderfunk.de/freifunk-router-austausch-aktion/" '
    'target="_blank" rel="noopener">Zur Router-Austauschaktion</a>'
)

# Geraete, deren Firmware wegen wenig RAM oder Flash Pakete fehlen, die sonst
# jeder Router bekommt (adorfer 11.12.2026). Die Listen pflegt das
# Buildsystem in den FirmwareConfigs; die Karte liest sie bei jedem Lauf von
# dort (taeglich per karte-konfig.timer), damit sie zeigt, was kuenftige
# Builds koennen (adorfer, 11.12.2026: bis zum naechsten Release darf die
# Karte dem Feld voraus sein).
#
#   lowmem_dualradio    64 MB RAM, zwei Funkteile: ohne TLS, WPA3,
#                       Band-Steering, SQM, sftp, USB
#   lowmem_singleradio  64 MB RAM, ein Funkteil: ohne WPA3, Band-Steering,
#                       USB (USB seit FirmwareConfigs b907915 fuer alle mit
#                       64 MB, auch bei Port und genug Flash)
#   lowflash            knappe Factory-Partition: ohne SQM und USB
#   usb_wenig_flash     USB-Port, aber IMAGE_SIZE unter 10 MB: ohne USB
#
# Die ersten drei stehen in image-customization.lua, die letzte erzeugt
# scripts/usb-geraete.py in usb-geraete.lua. Die Namen sind Gluon-Imagenamen;
# gekuerzt() sucht dazu die Modellnamen, die die Knoten wirklich melden.
# Beim naechsten Release-Zweig der Firmware FIRMWARE_ROH umstellen.
FIRMWARE_ROH = ('https://raw.githubusercontent.com/Neanderfunk/FirmwareConfigs/'
                'v2025.1.x/templates/common/')
FIRMWARE_LISTEN = {
    'image-customization.lua': ('lowmem_dualradio', 'lowmem_singleradio', 'lowflash'),
    'usb-geraete.lua': ('usb_wenig_flash',),
}
# Letzter gelesener Stand, falls GitHub nicht antwortet
FIRMWARE_CACHE = '/var/lib/karte/firmware-listen.json'
# Rueckfall fuer den allerersten Lauf ohne Netz und ohne Cache: Stand
# FirmwareConfigs v2025.1.x 937cfcc (11.12.2026). Muss nicht nachgezogen
# werden, solange der Abruf klappt.
FIRMWARE_RUECKFALL = {
    'lowmem_dualradio': [
        'avm-fritz-wlan-repeater-1750e', 'avm-fritz-wlan-repeater-300e',
        'cudy-wr1000', 'd-link-dir825b1', 'netgear-r6120', 'netgear-wndr3700',
        'netgear-wndr3700-v2', 'openmesh-om5p', 'tp-link-archer-c2-v3',
        'tp-link-archer-c20i', 'tp-link-archer-c25-v1', 'tp-link-archer-c50-v3',
        'tp-link-archer-c58-v1', 'tp-link-archer-c60-v1',
        'tp-link-archer-d50-v1', 'tp-link-cpe510-v2', 'tp-link-tl-wr902ac-v1',
    ],
    'lowmem_singleradio': [
        'alfa-network-ap121f', 'avm-fritz-wlan-repeater-450e',
        'd-link-dap-1330-a1', 'd-link-dir-505', 'gl.inet-gl-ar150',
        'gl.inet-gl-usb150', 'netgear-wnr2200-16m', 'netgear-wnr2200-8m',
        'onion-omega', 'openmesh-om2p-hs-v1', 'openmesh-om2p-hs-v2',
        'openmesh-om2p-hs-v3', 'openmesh-om2p-hs-v4', 'openmesh-om2p-lc',
        'openmesh-om2p-v2', 'openmesh-om2p-v4', 'plasma-cloud-pa300',
        'teltonika-rut230-v1', 'tp-link-cpe210-v1', 'tp-link-cpe210-v2',
        'tp-link-cpe210-v3', 'tp-link-cpe220-v3', 'tp-link-tl-wr1043n-v5',
        'tp-link-tl-wr1043nd-v2', 'tp-link-tl-wr1043nd-v3',
        'tp-link-tl-wr1043nd-v4', 'tp-link-wbs210-v1', 'tp-link-wbs210-v2',
        'ubiquiti-nanostation-loco-m-xw', 'ubiquiti-unifi-ap-outdoor+',
    ],
    'lowflash': ['tp-link-archer-c6-v2-eu-ru-jp', 'tp-link-archer-c7-v4'],
    'usb_wenig_flash': [
        'd-link-dir-505', 'd-link-dir825b1', 'librerouter-v1',
        'netgear-wndr3700', 'netgear-wnr2200-8m', 'nexx-wt3020-8m',
        'openmesh-a40', 'openmesh-a60', 'tp-link-archer-c2-v1',
        'tp-link-archer-c20-v1', 'tp-link-archer-c20i', 'tp-link-archer-c50-v1',
        'tp-link-archer-d50-v1', 'tp-link-td-w8970', 'tp-link-td-w8980',
        'tp-link-tl-mr3020-v3', 'tp-link-tl-mr3420-v5', 'tp-link-tl-mr6400-v5',
        'tp-link-tl-wdr3500-v1', 'tp-link-tl-wdr3600-v1',
        'tp-link-tl-wdr4300-v1', 'tp-link-tl-wr1043nd-v2',
        'tp-link-tl-wr1043nd-v3', 'tp-link-tl-wr2543n-nd',
        'tp-link-tl-wr810n-v1', 'tp-link-tl-wr902ac-v1',
        'tp-link-tl-wr902ac-v3', 'tp-link-tl-wr902ac-v4', 'ubiquiti-rocket-m-xm',
    ],
}


def lua_listen(text):
    """Alle 'local <name> = device({ ... })' einer Lua-Datei als
    {name: [imagename, ...]}; Kommentare (--) zaehlen nicht."""
    ohne = '\n'.join(z.split('--', 1)[0] for z in text.splitlines())
    return {m.group(1): re.findall(r"'([^']+)'", m.group(2))
            for m in re.finditer(r'local\s+(\w+)\s*=\s*device\(\{(.*?)\}\)', ohne, re.S)}


def firmware_abrufen(roh=FIRMWARE_ROH, timeout=20):
    """Die Listen aus FIRMWARE_LISTEN frisch aus den FirmwareConfigs.
    Fehlt eine oder ist leer, ValueError: lieber der alte Stand als eine
    halbe Liste."""
    listen = {}
    for datei, namen in FIRMWARE_LISTEN.items():
        with urllib.request.urlopen(roh + datei, timeout=timeout) as r:
            gefunden = lua_listen(r.read().decode('utf-8'))
        for n in namen:
            if not gefunden.get(n):
                raise ValueError(f'{datei}: Liste {n} fehlt oder ist leer')
            listen[n] = sorted(set(gefunden[n]))
    return listen


@functools.lru_cache(maxsize=None)
def firmware_listen(cache=FIRMWARE_CACHE):
    """Frisch abrufen und im Cache ablegen; geht das nicht, der Cache, und
    ohne Cache der eingebaute Rueckfall."""
    try:
        listen = firmware_abrufen()
    except (OSError, ValueError, UnicodeDecodeError) as e:
        try:
            with open(cache, encoding='utf-8') as f:
                listen = json.load(f)
            print(f'Firmware-Listen aus {cache} ({e})', file=sys.stderr)
        except (OSError, ValueError):
            listen = FIRMWARE_RUECKFALL
            print(f'Firmware-Listen eingebaut, kein Abruf, kein Cache ({e})', file=sys.stderr)
        return listen
    try:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache + '.neu', 'w', encoding='utf-8') as f:
            json.dump(listen, f, indent=1)
        os.replace(cache + '.neu', cache)
    except OSError as e:
        print(f'Firmware-Listen: Cache nicht geschrieben ({e})', file=sys.stderr)
    print(f'  Firmware-Listen: {sum(map(len, listen.values()))} Eintraege aus FirmwareConfigs')
    return listen


# Gelber Kasten im Infofenster (meshviewer: deprecated/deprecation_text).
# Vorerst nur ein Hinweis, kein Abschaltdatum (adorfer 10.12.2026: "schonmal
# anzaehlen"). Ein Text fuer alle Gruppen, daher "je nach Geraet".
GEKUERZT_TEXT = (
    '<b>Wenig Speicher, eingeschränkte Funktionen.</b> Dieses Gerät hat wenig '
    'Arbeitsspeicher oder Flash. Seine Firmware ist deshalb gekürzt, je nach '
    'Gerät zum Beispiel ohne das WLAN „Freifunk verschlüsselt“, ohne '
    'Bandbreitenbegrenzung fürs VPN oder ohne USB-Funktionen. Geräte ohne '
    'diese Einschränkung zeigt die <a href="https://router.neanderfunk.de/" '
    'target="_blank" rel="noopener">Routerwahl</a>.'
)


def modellschluessel(name):
    """Image- und Modellname auf einen Vergleichsschluessel bringen:
    'TP-Link Archer C25 v1' und 'tp-link-archer-c25-v1' werden gleich."""
    return re.sub(r'[^a-z0-9+]', '', name.lower())


def modelle_zu_images(datei, images):
    """Modellnamen aus den Daten, die zu einem der Gluon-Imagenamen passen."""
    schluessel = {modellschluessel(n) for n in images}
    gefunden = set()
    try:
        with open(datei, encoding='utf-8') as f:
            for k in json.load(f).get('nodes', []):
                m = k.get('model')
                if m and modellschluessel(m) in schluessel:
                    gefunden.add(m)
    except (OSError, ValueError):
        pass
    return sorted(gefunden)


def gekuerzt(datei, listen=None):
    """Modellnamen aus den Daten, die zu einem gekuerzten Image gehoeren."""
    if listen is None:
        listen = firmware_listen()
    return modelle_zu_images(datei, [n for liste in listen.values() for n in liste])


# Blauer Kasten (Fork, modelHints): Geraete, auf denen mit Gluon 2026.1
# (OpenWrt 25.12, Kernel 6.12) wenig Flash frei bleibt (Auftrag adorfer ueber
# das Buildsystem, 11.12.2026). Seit 26.12.2026 gemessen statt geschaetzt:
# freies jffs2-Overlay hoechstens 512 KB im vollen Testbau 26122515bro
# (imageslive images2026.1/images-1798209619, buildinfo/overlay-*.txt,
# normale Variante ohne Key). Die Grenze ist eine Setzung (adorfer
# 26.12.2026); die Warngrenze des Buildsystems liegt bei 448 KB. Die alte
# Grenze 1024 KB galt fuer die Werte aus 2025.1 und liess Luft fuer das
# Wachstum, das in den neuen Zahlen schon steckt. Wie bei den anderen
# Kaesten ohne "ab Release X".
KNAPP_2026 = [
    'tp-link-archer-c6-v2-eu-ru-jp',   # 384 KB
    'd-link-dir-505',                  # 448
    'ubiquiti-nanostation-loco-m-xw',  # 448
    'librerouter-v1',                  # 512
]
# Wortlaut von adorfer
KNAPP_2026_TEXT = 'Voraussichtlich knapp mit Gluon 2026.1'

# Kurzfassungen fuer den Fall, dass mehrere Hinweise zutreffen: dann zeigt
# das Infofenster einen Kasten mit Stichpunkten (adorfer 11.12.2026: kurz)
ALTGERAETE_KURZ = ('Altgerät, bitte ersetzen (<a href="https://neanderfunk.de/'
                   'freifunk-router-austausch-aktion/" target="_blank" '
                   'rel="noopener">Austauschaktion</a>)')
GEKUERZT_KURZ = 'Wenig Speicher, eingeschränkte Funktionen'


def hinweise(datei):
    """modelHints fuer den Fork, in der Rangfolge: der erste Treffer gibt
    die Farbe des Kastens."""
    return [
        {'models': sorted(ALTGERAETE), 'text': ALTGERAETE_TEXT,
         'short': ALTGERAETE_KURZ, 'className': 'eol'},
        {'models': gekuerzt(datei), 'text': GEKUERZT_TEXT,
         'short': GEKUERZT_KURZ, 'className': 'deprecated'},
        {'models': knapp_2026(datei), 'text': KNAPP_2026_TEXT,
         'className': 'hinweis'},
    ]


def knapp_2026(datei):
    """Modellnamen aus den Daten, die zu KNAPP_2026 gehoeren."""
    return modelle_zu_images(datei, KNAPP_2026)


# Seiten des Vereins, oben in der Seitenleiste der neander-Karten
VEREINSLINKS = [{'title': titel, 'href': 'https://neanderfunk.de/' + seite + '/'}
                for titel, seite in (('Mitmachen', 'mitmachen'), ('Spenden', 'spenden'),
                                     ('Kontakt', 'kontakt'), ('Impressum', 'impressum'))]


# Zeitreihen im Knotenfenster. meshviewer zeichnet sie selbst mit d3 als SVG
# im Browser; kein iframe, kein PNG aus einem Grafana. Upstream holt die Daten
# ueber die Grafana-API, unser Fork Neanderfunk/meshviewer kann sie
# auch direkt aus einer Prometheus-API lesen, also aus unserem
# VictoriaMetrics. Damit brauchen wir kein Grafana als Uebersetzer.
#
# $node ersetzt meshviewer durch die node_id.
# Eigenheiten der Abfragesprache, beide gemessen am 23.09.2026:
#   - keine Backslash-Escapes in den Namensmustern, der Punkt darf hier fuer
#     sich stehen
#   - rate() wirft den Metriknamen weg, danach sind rx und tx nicht mehr
#     unterscheidbar ("duplicate output timeseries"); keep_metric_names haelt
#     ihn fest, das ist eine Erweiterung von VictoriaMetrics
# Grafana, /nf/ und das Service-Menue unter dem Namen der Gesamtkarte; bis
# 05.11.2026 hingen sie an neander.map.freifunk.space, das jetzt umleitet
DIENSTE = 'https://karte.neanderfunk.de'
ZEITREIHE_URL = DIENSTE + '/nf/prom'

# Alle Abfragen fassen zusammen (max by / sum by): yanic haengt Labels wie die
# Frequenz oder die Firmwareversion an jeden Punkt, und jede Aenderung daran
# waere sonst eine neue Reihe mit eigener Farbe und eigenem Eintrag in der
# Legende. Bei einem Knoten, der mehrfach neu startet, wird daraus eine sehr
# lange Legende (adorfer 23.09.2026).
DIAGRAMME = [
    {'name': 'Clients',
     'query': 'max(last_over_time({__name__="node_clients.total", nodeid="$node"}[10m]))',
     'legendFormat': 'Clients', 'format': ',.0f', 'integer': True},
    {'name': 'Bandbreite',
     # Drei Reihen: was der Knoten selbst empfaengt und sendet, und was er fuer
     # andere durchs Mesh reicht (adorfer 23.09.2026). Die Bezeichnungen macht
     # label_replace lesbar, sonst staende dort rx, tx und forward.
     'query': 'label_replace(label_replace(label_replace('
              'sum by (richtung) (label_replace('
              'rate({__name__=~"node_traffic.(rx|tx|forward).bytes", nodeid="$node"}[15m])'
              ' keep_metric_names, "richtung", "$1", "__name__",'
              ' "node_traffic.(rx|tx|forward).bytes")) * 8,'
              ' "richtung", "empfangen", "richtung", "rx"),'
              ' "richtung", "gesendet", "richtung", "tx"),'
              ' "richtung", "weitergereicht", "richtung", "forward")',
     'legendFormat': '{{richtung}}', 'unitSuffix': 'bit/s', 'format': '.2~s',
     # Alle Betraege positiv, wie in Grafana. Die Spiegelung von "gesendet"
     # nach unten war als Gegenueberstellung gedacht, liest sich aber
     # eigenartig (adorfer 23.09.2026).
     },
    {'name': 'Airtime',
     # 0 bis 100: Werte daneben sind Messfehler (mt76-Unterlauf, einmalig
     # die UniFi-APs am 25.09.2026 um 11:02), siehe dashboard-erzeugen.py
     'query': 'clamp(max by (band) (label_replace('
              '{__name__=~"node_airtime11(g|a).chan_util", nodeid="$node"},'
              ' "band", "$1", "__name__", "node_airtime11(g|a).chan_util")), 0, 100)',
     'legendFormat': '{{band}}', 'unitSuffix': '%', 'format': '.0f', 'integer': True},
    {'name': 'Ausfälle laut Knoten',
     # Zaehler des SSID-Changers seit dem letzten Start: wie oft der Knoten
     # sich selbst als offline gesehen hat. Der Wert ueberlebt den Ausfall,
     # weil er danach hoeher dasteht; der Knoten selbst kann waehrenddessen
     # nichts melden (adorfer 23.09.2026). Nur Knoten mit dem Paket
     # neanderfunk-respondd.
     'query': 'max by (was) (label_replace('
              '{__name__=~"node_nf.ssid_changer.(offline|gateway_losses|switches)",'
              ' nodeid="$node"}, "was", "$1", "__name__",'
              ' "node_nf.ssid_changer.(offline|gateway_losses|switches)"))',
     'legendFormat': '{{was}}', 'format': ',.0f', 'integer': True},
    {'name': 'Laufzeit',
     'query': 'max({__name__="node_time.up", nodeid="$node"}) / 86400',
     'legendFormat': 'Tage', 'unitSuffix': ' d', 'format': '.1f'},
    {'name': 'Freier Speicher',
     'query': 'max({__name__="node_memory.available", nodeid="$node"}) * 1024',
     'legendFormat': 'verfügbar', 'unitSuffix': 'B', 'format': '.2~s'},
]


# Waehlbare Zeitraeume ueber den Diagrammen. 400 Tage haelt die Datenbank,
# ein Jahr ist also die sinnvolle Obergrenze.
# Zeilen der Attributtabelle im Knotenfenster. Wie die Vorgabe von meshviewer,
# aber ohne node.ram: der Speicherbalken sagt wenig, und den Verlauf gibt es
# unten als Diagramm (adorfer 23.09.2026).
ATTRIBUTE = [
    {'name': 'node.status', 'value': 'Status'},
    # Kontakt, sofern die Betreiberin einen eingetragen hat. yanic liefert das
    # Feld nur fuer die eigene Community (KONTAKT in sammler/yanic-conf.py);
    # ohne Eintrag bleibt die Zeile weg, das macht meshviewer von selbst.
    {'name': 'Kontakt', 'value': 'owner'},
    {'name': 'node.gateway', 'value': 'Gateway'},
    {'name': 'node.coordinates', 'value': 'GeoURI'},
    {'name': 'node.hardware', 'value': 'model'},
    {'name': 'node.primaryMac', 'value': 'mac'},
    {'name': 'node.firmware', 'value': 'Firmware'},
    {'name': 'node.uptime', 'value': 'Uptime'},
    {'name': 'node.firstSeen', 'value': 'FirstSeen'},
    {'name': 'node.systemLoad', 'value': 'Load'},
    {'name': 'node.ipAddresses', 'value': 'IPs'},
    {'name': 'node.update', 'value': 'Autoupdate'},
    {'name': 'node.domain', 'value': 'Domain'},
    {'name': 'node.clients', 'value': 'Clients'},
]

# Airtime je Band als Balken hinter der Systemlast, wie auf der alten Karte
# (Fork, airtime; adorfer 27.09.2026). Der Kanal steht im Zeilentitel und
# ersetzt die fruehere Zeile "Kanäle" am Ende der Tabelle. Die Abfrage liefert
# je Band (g, a) die Werte busy, rx, tx in Prozent und frequency in MHz, den
# Kanal rechnet die Karte aus. Die Punkte in den Mustern stehen fuer jedes
# Zeichen; label_replace verankert selbst.
AIRTIME = {
    'query': ('max by (band, wert) (label_replace(label_replace(label_replace('
              '{__name__=~"node_airtime11(g|a).(chan_util|rx_util|tx_util|frequency)", nodeid="$node"},'
              ' "band", "$1", "__name__", "node_airtime11(g|a)..*"),'
              ' "wert", "$1", "__name__", "node_airtime11..(rx|tx|frequency).*"),'
              ' "wert", "busy", "__name__", "node_airtime11..chan_util"))'),
    'bands': [{'band': 'g', 'name': '2,4 GHz'}, {'band': 'a', 'name': '5 GHz'}],
    'after': 'node.systemLoad',
}


ZEITRAEUME = [
    {'name': '24 h', 'from': 'now-24h'},
    {'name': '7 Tage', 'from': 'now-7d'},
    {'name': '30 Tage', 'from': 'now-30d'},
    {'name': '1 Jahr', 'from': 'now-1y'},
]


# Vertiefung hinter einem Link: ein Grafana auf derselben Maschine, mit
# denselben Zeitreihen. Dort gibt es Tagesbilanzen als Balken, freie
# Zeitraeume und die Werte aus neanderfunk-respondd. meshviewer setzt
# {NODE_ID} ein; ohne "image" wird daraus ein reiner Textlink, also kein
# iframe und kein gerendertes Bild.
VERTIEFUNG = [{
    'name': 'Grafana',
    'title': 'Ausführliche Statistik (Grafana)',
    'href': 'https://karte.neanderfunk.de/grafana/d/nf-knoten/knoten'
            '?var-node={NODE_ID}&from=now-30d&to=now',
}]
# Dasselbe im Verbindungsfenster (adorfer 01.01.2027)
VERTIEFUNG_VERBINDUNG = [{
    'name': 'Grafana',
    'title': 'Ausführliche Statistik (Grafana)',
    'href': 'https://karte.neanderfunk.de/grafana/d/nf-verbindung/verbindung'
            '?var-a={SOURCE_ID}&var-b={TARGET_ID}&from=now-30d&to=now',
}]


# Oben im Reiter Statistik: die Gesamtsicht in Grafana, auf einer Ortskarte
# gleich mit deren Domain ausgewaehlt. Braucht den Fork (statisticsLinks).
GESAMTSICHT = ('https://karte.neanderfunk.de/grafana/d/nf-community/community'
               '?var-domain=%s&from=now-30d&to=now')


def statistik_links(pfad, alle):
    ort = pfad.partition('/')[2]
    # Ortskarte: ihre Domain. Sammelkarte: alle Mitglieder, die hier als
    # alle hereinkommen. Gesamtkarte: alle Domains.
    codes = ([d['code'] for d in alle if d['host'] == ort]
             or ([d['code'] for d in alle] if ort != 'alle' else ['$__all']))
    return [{'title': 'Verlauf und Gesamtsicht (Grafana)',
             'href': GESAMTSICHT % '&var-domain='.join(codes)}]


# Branch der laufenden Firmware, aus der Endung des Release-Namens
# (<JJMMTTHH>sta, bro, sackgasse), als Tabelle und Filter im Reiter Statistik
# (Fork, firmwareBranches; adorfer 30.12.2026). respondd meldet nur, wohin
# der Autoupdater zeigt. "bro-probe" sind Testbauten und zaehlen als broken.
# Was nicht passt (UniFi-APs, Supernodes), fehlt in der Tabelle.
FIRMWARE_BRANCHES = [
    {'name': 'stable', 'pattern': r'^\d+sta$'},
    {'name': 'broken', 'pattern': r'^\d+bro(-|$)'},
    {'name': 'sackgasse', 'pattern': r'^\d+sackgasse$'},
]


# Verlaeufe fuers ganze Netz oben im Reiter Statistik, wie der Kasten "Gerade
# im Netz" auf neanderfunk.de, dazu der Datenverkehr aus Panel 3 der
# Gesamtsicht (adorfer 26.11.2026). Fest sieben Tage, ohne Zeitraumleiste;
# ein Klick oeffnet das Panel in Grafana. Upstream globalCharts, mit dem Fork
# oben statt unten (globalChartsOnTop).
#
# Keine Abfrage rechnet beim Oeffnen ueber alle Knoten: Router und Clients
# zaehlt yanic in jeder Runde schon zusammen (global_*), den Verkehr rechnet
# vmalert alle fuenf Minuten vor (zeitreihe/vmalert-regeln.yml). Router wie
# im Kasten: alle Knoten ausser den Gateway-Instanzen der Supernodes.
# avg_over_time ohne Fenster nimmt den Schritt des Diagramms als Fenster
# (Erweiterung von VictoriaMetrics), so faellt keine Spitze zwischen zwei
# Punkte.
_PANEL = ('https://karte.neanderfunk.de/grafana/d/nf-community/community'
          '?var-domain=$__all&from=$from&to=$to&viewPanel=panel-%d')
# Zahlen ohne Tausendertrenner: d3 setzt sonst englisch "1,605".
# Reihenfolge Clients, Verkehr, Router (adorfer 26.11.2026).
STATISTIKDIAGRAMME = [
    {'name': 'Clients verbunden',
     'query': 'sum({__name__="global_clients.total", db="neander"})',
     'legendFormat': 'Clients', 'format': '.0f', 'integer': True, 'href': _PANEL % 2},
    {'name': 'Datenverkehr',
     # "Management" statt "Verwaltung" (adorfer 26.11.2026); die Reihen
     # behalten ihr Label, umbenannt wird nur fuer die Anzeige
     'query': ('label_replace(avg_over_time(nf_karte:verkehr_bps{db="neander"}),'
               ' "richtung", "Management $1", "richtung", "Verwaltung (.*)")'),
     'legendFormat': '{{richtung}}', 'unitSuffix': 'bit/s', 'format': '.2~s',
     'href': _PANEL % 3},
    {'name': 'Router online',
     'query': 'sum(global_nodes{db="neander"}) - sum(global_gateways{db="neander"})',
     'legendFormat': 'Router', 'format': '.0f', 'integer': True, 'href': _PANEL % 1},
]


def statistikdiagramme(pfad):
    if pfad.partition('/')[2] != 'alle':
        return []
    return [dict(d, datasourceType='prometheus-direct', datasourceUid='vm',
                 **{'from': 'now-7d', 'to': 'now', 'maxDataPoints': 300})
            for d in STATISTIKDIAGRAMME]


# Diagramme im Verbindungsfenster (Fork, linkCharts mit Zeitraumleiste).
# yanic schreibt link_tq je Richtung und je Paar von Schnittstellen; zwischen
# zwei Knoten laufen oft zwei Paare (2,4 und 5 GHz). Eine Linie je Richtung,
# der jeweils beste Wert; mit den MAC-Adressen der Schnittstellen waere die
# Legende unlesbar (adorfer 29.09.2026, wie auf der alten Karte).
_VERBINDUNG = 'source.id=~"$source|$target", target.id=~"$source|$target"'
VERBINDUNGSDIAGRAMME = [
    {'name': 'Linkqualität (TQ)',
     'query': ('max by (von, nach) (label_replace(label_replace('
               'last_over_time({__name__="link_tq", ' + _VERBINDUNG + '}[10m]),'
               ' "von", "$1", "source.hostname", "(.*)"),'
               ' "nach", "$1", "target.hostname", "(.*)"))'),
     'legendFormat': '{{von}} → {{nach}}', 'format': '.0f', 'unitSuffix': ' %'},
]


def verbindungsdiagramme():
    return [dict(d, datasourceType='prometheus-direct', datasourceUid='vm',
                 **{'from': 'now-7d', 'to': 'now', 'maxDataPoints': 300})
            for d in VERBINDUNGSDIAGRAMME]


def diagramme():
    return [dict(d, datasourceType='prometheus-direct', datasourceUid='vm',
                 **{'from': 'now-7d', 'to': 'now', 'maxDataPoints': 300})
            for d in DIAGRAMME]


def eol_unbekannt(datei):
    """Modelle auf einer _EOL-Domain, die nicht in ALTGERAETE stehen. Nur zum
    Nachsehen: beide Angaben kommen vom Knoten und sind faelschbar."""
    try:
        with open(datei, encoding='utf-8') as f:
            knoten = json.load(f).get('nodes', [])
    except (OSError, ValueError):
        return []
    return sorted({k['model'] for k in knoten
                   if (k.get('domain') or '').endswith('_EOL') and k.get('model')} - set(ALTGERAETE))


def konfig(titel, pfad, alle):
    community = pfad.split('/')[0]
    daten = f'{WEB}/sites/{pfad}/data/meshviewer.json'
    # Nur in der eigenen Community warnen. Wessen Geraet bei Freifunk EN zu
    # klein ist, entscheiden die selbst, und unsere Austauschaktion gilt dort
    # nicht.
    # Bis 23.09.2026 stand am Ende dieser Konfiguration ein pauschales
    # deprecation_enabled False. Es kam nach dieser Stelle und hat den Hinweis
    # ueberall abgeschaltet, auch dort, wo die Liste gesetzt war.
    alt = ({# Ein Kasten je Knoten (adorfer 11.12.2026): alle Hinweise kommen
            # ueber modelHints (Fork), die meshviewer-eigenen Kaesten sind
            # aus. eol und deprecated bleiben fuer den Reiter Statistik
            # ("Veralterungsstatus").
            'deprecation_enabled': False,
            'eol': sorted(ALTGERAETE), 'deprecated': gekuerzt(daten),
            'modelHints': hinweise(daten),
            'prometheus': {'url': ZEITREIHE_URL}, 'nodeCharts': diagramme(), 'linkCharts': verbindungsdiagramme(),
            'chartRanges': ZEITRAEUME, 'nodeInfos': VERTIEFUNG, 'linkInfos': VERTIEFUNG_VERBINDUNG,
            'nodeAttr': ATTRIBUTE, 'airtime': AIRTIME,
            'statisticsLinks': statistik_links(pfad, alle),
            'firmwareBranches': FIRMWARE_BRANCHES,
            'globalCharts': statistikdiagramme(pfad), 'globalChartsOnTop': True,
            # Zahnrad im Knotenfenster zum Service-Menue (Fork, serviceLink);
            # auch von den Ortskarten aus auf die Gesamtkarte, nur dort gibt es
            # das Menue
            'serviceLink': {'title': 'Service (Anmeldung)',
                            'href': DIENSTE + '/nf/service/?node={NODE_ID}'},
            # Zahnrad gelb, wenn Name oder Ort per Override kommen (Fork,
            # serviceOverrides; adorfer 04.10.2026)
            'serviceOverrides': DIENSTE + '/nf/overrides.json',
            # Links oben unter den Zahlen, wie auf der Karte von Freifunk EN
            # (adorfer 01.10.2026)
            'linkList': VEREINSLINKS}
           if community == 'neander' else {'deprecation_enabled': False})
    return {
        **alt,
        'dataPath': ['./data/'],
        # Hintergrund-Tabs laden nach 10 Minuten nicht mehr jede Minute neu
        # (Fork, pauseHiddenAfterMinutes). Firefox behielt den dabei
        # umgeschlagenen Speicher ueber Stunden, bis zu 35 GB je Tab
        # (28.09.2026, Bugzilla 2070900); 10 statt 20 Minuten seit 17.10.2026
        # (adorfer). Nur in Firefox und Abkoemmlingen (Gecko), Chromium und
        # Safari laden weiter (pauseHiddenGeckoOnly, adorfer 17.10.2026).
        # Ausbauen, wenn der Fehler behoben ist.
        'pauseHiddenAfterMinutes': 10,
        'pauseHiddenGeckoOnly': True,
        # Kopierknopf hinter jeder IP-Adresse im Knotenfenster (Fork,
        # ipCopyButton); markiert kam der Tabulator mit (adorfer 28.09.2026)
        'ipCopyButton': True,
        # "Letzte Aktualisierung" nur, wenn die Daten veraltet sind (Fork,
        # lastUpdateAfterMinutes); yanic schreibt jede Minute (adorfer 01.10.2026)
        'lastUpdateAfterMinutes': 10,
        # Kabel-Links blau schon ab TQ 0.9 statt 0.99 (Fork, otherLinkMinTq):
        # ueber Kabel meldet batman oft 0.98, dann sahen sie aus wie Funk;
        # unter 0.9 bleibt ein Kabel-Link farbig, das ist dann ein echtes
        # Problem (adorfer 07.10.2026)
        'otherLinkMinTq': 0.9,
        # Band der WLAN-Links (Fork, Frequenz aus dem yanic-Fork, Gluon-Patch
        # respondd-wifi-frequency): 2.4 GHz gestrichelt auf Karte und Graph,
        # das Band steht ohnehin im Tooltip (adorfer 25.10.2026, Anregung
        # 4830.org)
        'linkBandStyle': True,
        # Knoten mit eigenem VPN-Uplink hervorheben (Variante C, adorfer
        # 25.10.2026, Anregung 4830.org): ohne Uplink etwas kleiner (Radius 6
        # statt 8), mit Uplink voll und mit dunkelblauem Rand. Der Ring der
        # Vorgabe (heller Kern, Rand in derselben Farbe) war kaum zu erkennen.
        # Nur Vorschlag, andere duerfen anderer Meinung sein.
        'icon': {
            'online': {'radius': 6},
            'online.uplink': {'fillColor': '#1566A9', 'fillOpacity': 0.75,
                              'color': '#0B3D66', 'opacity': 1,
                              'stroke': True, 'weight': 2.5, 'radius': 8},
            'new.uplink': {'fillOpacity': 0.75, 'color': '#0B3D66',
                           'opacity': 1, 'stroke': True, 'weight': 2.5,
                           'radius': 8},
        },
        'uplinkTooltip': True,
        # Graphansicht (Fork, forceGraph.*), eingestellt mit adorfer am
        # 19.10.2026. Jede Domain eine eigene Galaxie (VPN-Zug 0.3, gewollt),
        # in sich locker (Abstossung -400, VPN-Links 150 lang), wenig Raum
        # dazwischen (Abstossung nur bis 600). Werte und Gruende einzeln in
        # docs/betrieb.md, Abschnitt "Graphansicht".
        'forceGraph': {'charge': -400, 'chargeDistanceMax': 600,
                       'velocityDecay': 0.1, 'vpnLinkStrength': 0.3,
                       'vpnLinkDistance': 150, 'gatewaysOnRim': True,
                       # Namen auf 2/3 der Canvas-Vorgabe 10px
                       'labelSize': 6.6,
                       # Offline-Knoten mit Namen in Altrosa, blasser als die
                       # weissen Online-Namen
                       'offlineLabels': True,
                       'offlineLabelColor': 'rgba(232, 160, 152, 0.8)'},
        'siteName': titel,
        'maxAge': 21,
        # Beschriftung der Knoten. Im Dunkelmodus nimmt meshviewer sonst die
        # Farben des Seitenkoerpers: helle Schrift mit dunklem Saum. Unsere
        # Grundkarte bleibt dabei hell (CARTO wird nicht umgedreht), und das
        # ist dann unlesbar. Deshalb fest dunkle Schrift auf weissem Saum,
        # in beiden Modi. Braucht den Fork Neanderfunk/meshviewer.
        'map': {
            'labelShadowColor': 'rgba(255, 255, 255, 0.85)',
            'labelColor': '#1c1c1c',
            # etwa eine Leerzeichenbreite mehr Luft zum Knotenpunkt
            'labelOffset': 4,
        },
        'nodeZoom': 19,
        # Reihenfolge entscheidet: meshviewer nimmt die erste Ebene als
        # Vorgabe (lib/map.ts sortiert nach config.order, das ohne start/end
        # dem Listenindex entspricht). CARTO steht deshalb vorn und hat
        # bewusst kein "start", sonst haengt die Vorgabe an der Tageszeit
        # (adorfer 20.09.2026).
        'mapLayers': [
            {'name': 'CARTO hell',
             'url': KACHEL + '/carto/light_all/{z}/{x}/{y}.png',
             'config': {'maxZoom': 19, 'className': 'karte-dunkel',
                        'attribution': OSM_ATTR + ', &copy; <a href="https://carto.com/attributions">CARTO</a>'}},
            {'name': 'OpenStreetMap (deutsch, blass)',
             'url': KACHEL + '/tile.openstreetmap.de/tiles/osmde/{z}/{x}/{y}.png',
             # className landet auf der Kachelebene; die Regeln dazu stehen in
             # web/eigenes.css und werden beim Bau in die index.html
             # eingefuegt. karte-dunkel wirkt nur im Dunkelmodus und macht
             # aus denselben Kacheln eine dunkle Karte.
             'config': {'type': 'osm', 'maxZoom': 19, 'className': 'entsaettigt karte-dunkel',
                        'attribution': OSM_ATTR + ', Kacheln: <a href="https://www.openstreetmap.de/">OpenStreetMap Deutschland</a>'}},
            {'name': 'Luftbilder NRW',
             # Amtliche Digitale Orthophotos des Landes, wie auf
             # map.eulenfunk.de eingebunden. Kein Kachelsatz, sondern WMS;
             # den WMTS-Host kennt unser Kachel-Proxy nicht (23.09.2026
             # gemessen: 404). Braucht den Fork Neanderfunk/meshviewer, upstream legt
             # nur einfache Kachelebenen an.
             #
             # Bewusst ohne karte-dunkel: ein umgedrehtes Luftbild ist
             # unbrauchbar.
             'url': KACHEL + '/www.wms.nrw.de/geobasis/wms_nw_dop?',
             'config': {'maxZoom': 20, 'layers': 'nw_dop_rgb',
                        'format': 'image/jpeg',
                        'attribution': (
                            '<a href="https://www.bezreg-koeln.nrw.de/geobasis-nrw/'
                            'produkte-und-dienste/luftbild-und-satellitenbildinformationen/'
                            'aktuelle-luftbild-und-0">DOP20</a>, Land NRW, '
                            'Datenlizenz Deutschland - Namensnennung - Version 2.0 '
                            '(<a href="https://www.govdata.de/dl-de/by-2-0">'
                            'www.govdata.de/dl-de/by-2-0</a>)')}},
        ],
        'fixedCenter': rahmen(daten, vorgabe=RAHMEN_VORGABE.get(community)),
        **({'startView': 'graph'} if community in START_GRAPH else {}),
        # Gesamtkarte eine Stufe enger als eingepasst (Fork,
        # fixedCenterZoomOffset): der Kern fuellt das Bild, wer weiter will,
        # schiebt oder zoomt heraus (adorfer 28.09.2026). Ortskarten nicht,
        # dort laege der Rand ihrer Domain sonst ausserhalb.
        **({'fixedCenterZoomOffset': 1} if pfad == 'neander/alle' else {}),
        'siteNames': [{'site': d['code'], 'name': d['name']} for d in alle],
        'domainNames': [{'domain': d['code'], 'name': d['name']} for d in alle],
        'devicePictures': '/pictures-svg/{MODEL_NORMALIZED}.svg',
        'devicePicturesSource': ("<a href='https://github.com/freifunk/device-pictures'>"
                                 "freifunk/device-pictures</a>"),
        'devicePicturesLicense': 'CC-BY-NC-SA 4.0',
        # Ueber unseren Proxy statt direkt zu Nominatim, siehe nginx-geo.conf
        'reverseGeocodingApi': '/nf/ort/reverse',
    }


def png_groesse(datei):
    """Breite und Hoehe aus dem IHDR-Kopf einer PNG-Datei, sonst None"""
    try:
        with open(datei, 'rb') as f:
            kopf = f.read(24)
    except OSError:
        return None
    if len(kopf) < 24 or kopf[:8] != b'\x89PNG\r\n\x1a\n' or kopf[12:16] != b'IHDR':
        return None
    return int.from_bytes(kopf[16:20], 'big'), int.from_bytes(kopf[20:24], 'big')


def vorschaubild(pfad, bilder=VORSCHAU_BILDER):
    g, _, ort = pfad.partition('/')
    for name in (f'{g}-{ort}.png', f'{g}.png'):
        datei = os.path.join(bilder, name)
        if png_groesse(datei):
            return datei
    return None


def kopf_ersetzen(html, titel, site_name, text, url, bild=None, bild_alt=''):
    """Titel und Linkvorschau in der index.html des meshviewer-Builds.

    Ersetzt <title>, name/description, itemprop name und die og:/twitter:
    Zeilen des Builds (dort mit name= statt property=) durch eigene mit
    property=. bild = (url, breite, hoehe) oder None. Was im Build fehlt,
    wird vor </head> gesetzt."""
    e = html_escape
    zeilen = [
        f'<title>{e(titel)}</title>',
        f'<meta name="description" content="{e(text)}" />',
        f'<meta itemprop="name" content="{e(titel)}" />',
        f'<meta property="og:type" content="website" />',
        f'<meta property="og:title" content="{e(titel)}" />',
        f'<meta property="og:site_name" content="{e(site_name)}" />',
        f'<meta property="og:description" content="{e(text)}" />',
        f'<meta property="og:url" content="{e(url)}" />',
        f'<meta property="og:locale" content="de_DE" />',
    ]
    if bild:
        b_url, breite, hoehe = bild
        zeilen += [
            f'<meta property="og:image" content="{e(b_url)}" />',
            f'<meta property="og:image:width" content="{breite}" />',
            f'<meta property="og:image:height" content="{hoehe}" />',
            f'<meta property="og:image:alt" content="{e(bild_alt or titel)}" />',
            '<meta name="twitter:card" content="summary_large_image" />',
        ]
    else:
        zeilen.append('<meta name="twitter:card" content="summary" />')
    # Alte Zeilen raus: auch mehrzeilige <meta ...> des Builds
    weg = re.compile(r'\s*<meta\b[^>]*?(?:name|property|itemprop)="(?:og:[^"]*|twitter:[^"]*|'
                     r'description|name)"[^>]*>', re.S)
    html = weg.sub('', html)
    html = re.sub(r'\s*<title>.*?</title>', '', html, flags=re.S)
    block = '\n    ' + '\n    '.join(zeilen) + '<!-- mapserver:vorschau -->\n'
    return html.replace('</head>', block + '  </head>', 1)


def manifest_ersetzen(manifest, titel, kurz, text):
    m = json.loads(manifest)
    m.update({'name': titel, 'short_name': kurz, 'description': text, 'lang': 'de'})
    return json.dumps(m, ensure_ascii=False)


def resolver(pfad='/etc/resolv.conf'):
    """Die Nameserver des Systems fuer nginx, IPv6 in eckigen Klammern."""
    ns = []
    try:
        with open(pfad) as f:
            for zeile in f:
                teile = zeile.split()
                if len(teile) >= 2 and teile[0] == 'nameserver':
                    ns.append('[%s]' % teile[1] if ':' in teile[1] else teile[1])
    except OSError:
        pass
    return ' '.join(ns) or '127.0.0.53'


VHOST = """
# %(titel)s
server {
	listen 80%(vorgabe)s;
	listen [::]:80%(vorgabe)s;
	server_name %(servername)s;

	root %(web)s/meshviewer;
	index index.html;
	charset utf-8;

	access_log /var/log/nginx/karte-en.access.log;
	error_log  /var/log/nginx/karte-en.error.log;

	# nosniff fuer alles (20.12.2026). Achtung: eine Location mit eigenem
	# add_header erbt diese Zeile nicht, sie steht dort deshalb noch einmal
	# (test_konfig.py prueft das).
	%(nosniff)s

	# Eigene Konfiguration und eigene Daten je Vhost, gemeinsamer Build.
	location = /config.json {
		alias %(web)s/sites/%(host)s/config.json;
		add_header Cache-Control "no-cache";
		%(nosniff)s
	}
	# Titel und Linkvorschau je Karte (kopf_ersetzen), auch fuer den
	# Rueckfall von try_files auf /index.html
	location = /index.html {
		alias %(web)s/sites/%(host)s/index.html;
		add_header Cache-Control "no-cache";
		%(nosniff)s
		# je Karte aus ihrer config.json (csp() oben)
		add_header Content-Security-Policy "%(csp)s" always;
%(kanonisch)s	}
	location = /manifest.webmanifest {
		alias %(web)s/sites/%(host)s/manifest.webmanifest;
		default_type application/manifest+json;
		add_header Cache-Control "no-cache";
		%(nosniff)s
	}
	location = /vorschau.png {
		alias %(web)s/sites/%(host)s/vorschau.png;
		expires 1d;
	}
	location /data/ {
		alias %(web)s/sites/%(host)s/data/;
		add_header Cache-Control "no-cache";
		%(nosniff)s
	}
	# Geraetebilder: eigene Bilder (SVG oder JPG), dann device-pictures, dann
	# ein Ersatzbild aus conf.d/karte-geraetebilder.conf; ein JPG kommt unter
	# der .svg-Adresse mit seinem eigenen Content-Type. Eigene zuerst, seit
	# 23.10.2026: sie werden bewusst angelegt, auch als Ersatz fuer ein
	# unpassendes device-pictures-Bild (Cudy WR3000 dort weiss, das Geraet ist
	# schwarz).
	location ~ ^/pictures-svg/(?<geraetebild>[^/]+)\\.svg$ {
		root %(web)s;
		try_files /pictures-eigen/$geraetebild.svg /pictures-eigen/$geraetebild.jpg
			/pictures-svg/$geraetebild.svg /pictures-svg/$geraetebild_ersatz.svg =404;
		expires 30d;
	}
	location /assets/ {
		expires 30d;
	}
	# Adresse zum Punkt in der Standortwahl, ueber uns statt direkt aus dem
	# Browser zu Nominatim; Zonen und Kuerzung in conf.d/karte-geo.conf.
	location = /nf/ort/reverse {
		if ($karte_geo_lat = "") { return 400; }
		if ($karte_geo_lon = "") { return 400; }
		limit_req zone=karteort burst=5 nodelay;
		limit_req zone=karteortalle burst=10;
		limit_req_status 429;
		# Erst zur Laufzeit aufloesen: scheitert DNS beim Start von nginx,
		# darf das nicht alle Karten mitreissen.
		resolver %(resolver)s valid=300s;
		set $nominatim https://nominatim.openstreetmap.org/reverse;
		proxy_pass $nominatim?format=json&zoom=18&addressdetails=0&lat=$karte_geo_lat&lon=$karte_geo_lon&accept-language=$karte_geo_sprache;
		proxy_ssl_server_name on;
		proxy_ssl_name nominatim.openstreetmap.org;
%(tls_pruefen)s		proxy_pass_request_headers off;
		proxy_set_header Host nominatim.openstreetmap.org;
		proxy_set_header User-Agent "Freifunk-Karte %(fqdn)s (projekt@neanderfunk.de)";
		proxy_set_header Referer "https://%(fqdn)s/";
		proxy_set_header Accept-Language $karte_geo_sprache;
		proxy_hide_header Set-Cookie;
		proxy_ignore_headers Set-Cookie Cache-Control Expires;
		proxy_cache kartegeo;
		proxy_cache_key "$karte_geo_lat,$karte_geo_lon,$karte_geo_sprache";
		proxy_cache_valid 200 30d;
		proxy_cache_valid any 5m;
		proxy_cache_lock on;
		proxy_cache_use_stale error timeout updating;
		add_header X-Cache-Status $upstream_cache_status always;
		add_header Cache-Control "public, max-age=86400" always;
		%(nosniff)s
	}
%(api)s%(service)s	location / {
		try_files $uri $uri/ /index.html;
		add_header Cache-Control "no-cache";
		%(nosniff)s
%(kanonisch)s	}
}
"""


# Nur auf der Gesamtkarte einer Community: maschinenlesbare Auszuege fuer
# Sammler ausserhalb, etwa das Adressbuch node_id -> Adressen
# (sammler/adressbuch.py). Lesend, ohne Anmeldung, dieselben Daten wie die Karte.
API = """	location /nf/ {
		alias %(web)s/api/%(community)s/;
		default_type application/json;
		add_header Cache-Control "no-cache";
		add_header Access-Control-Allow-Origin "*";
		%(nosniff)s
	}
	# Knotensuche (sammler/knotensuche.py): alte Adresse, node_id oder MAC ->
	# aktuelle Adressen, aus targets.json oben. Ohne Adressbuch der Community
	# antwortet sie mit 404.
	location = /nf/lookup {
		limit_except GET { deny all; }
		proxy_pass http://127.0.0.1:8782;
		proxy_set_header Host $host;
		proxy_set_header X-Karte-Community %(community)s;
	}
	# Zeitreihen, falls fuer diese Community eingerichtet (zeitreihe/). Das
	# Muster mit Stern macht das include optional.
	include /etc/nginx/karte-en/prom-%(community)s*.conf;
"""


# Content-Security-Policy der Karte (20.12.2026): Knotendaten kommen in
# meshviewer nur als Text in die Seite (Durchsicht 20.12.2026); die CSP ist
# das Netz darunter, falls sich doch eine Luecke findet. Karte, Grafana und
# Service-Menue teilen sich die Origin karte.neanderfunk.de, ein Skript aus
# der Karte koennte sonst im Namen einer angemeldeten Person Service-Aktionen
# ausloesen. Skripte nur vom eigenen Host, keine Inline-Skripte (der Build hat
# keine). Styles inline erlaubt: web/einrichten.sh fuegt eigenes.css als
# <style> ein. Fremde Hosts je Karte aus ihrer eigenen config.json, damit
# eine neue Kachelquelle nicht still blockiert wird. Kein frame-ancestors:
# Communities duerfen die Karte einbetten.
def _herkunft(url):
    """https://host[:port] einer absoluten URL, sonst None (relativ = self).
    Leaflet-Platzhalter {s} wird zum Stern."""
    if not isinstance(url, str):
        return None
    u = urlsplit(url)
    if u.scheme not in ('http', 'https') or not u.netloc:
        return None
    return '%s://%s' % (u.scheme, u.netloc.replace('{s}', '*'))


def csp(cfg):
    bilder, verbindungen = set(), set()
    for ebene in cfg.get('mapLayers') or []:
        bilder.add(_herkunft(ebene.get('url')))
    bilder.add(_herkunft(cfg.get('devicePictures')))
    for liste in ('nodeInfos', 'linkInfos', 'globalInfos'):
        for info in cfg.get(liste) or []:
            bilder.add(_herkunft(info.get('image')))
    pfade = cfg.get('dataPath') or []
    for url in [pfade] if isinstance(pfade, str) else pfade:
        verbindungen.add(_herkunft(url))
    verbindungen.add(_herkunft((cfg.get('prometheus') or {}).get('url')))
    for k in ('serviceOverrides', 'reverseGeocodingApi'):
        verbindungen.add(_herkunft(cfg.get(k)))

    def liste(s):
        return ''.join(' ' + h for h in sorted(s - {None}))
    return ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:%s; font-src 'self' data:; connect-src 'self'%s; "
            "worker-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'"
            % (liste(bilder), liste(verbindungen)))


# Zertifikat der Gegenstelle pruefen, bei https-Upstreams (Nominatim, idm;
# 20.12.2026). Ohne proxy_ssl_verify nimmt nginx jedes Zertifikat. Tiefe 3:
# Let's Encrypt liefert Blatt, YR1/YE1, Root YR/YE, darueber ISRG Root X1/X2;
# mit der nginx-Vorgabe 1 scheitern beide (gemessen auf map6 am 20.12.2026).
NOSNIFF = 'add_header X-Content-Type-Options "nosniff" always;'
TLS_PRUEFEN = """		proxy_ssl_verify on;
		proxy_ssl_verify_depth 3;
		proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;
"""


# Service-Menue hinter Anmeldung, nur auf der neander-Gesamtkarte (adorfer
# 26.09.2026). Wie bei mitfunken: Authentik, Proxy-Provider "Forward auth
# (single application)", Application neanderfunk-mapserver, Embedded Outpost
# auf idm.ffnef.de; nginx fragt per auth_request nach. Der Outpost erkennt die
# Application an X-Forwarded-Host und antwortet nur mit Host idm.ffnef.de.
# Die Adresse wird erst zur Laufzeit aufgeloest, damit DNS beim Start von
# nginx nicht alle Karten mitreisst. Den Benutzer setzt nginx selbst; eine
# vom Browser mitgeschickte Kopfzeile X-Service-User wird so ueberschrieben.
SERVICE = """	location /outpost.goauthentik.io {
		resolver %(resolver)s valid=300s;
		set $idm https://idm.ffnef.de;
		proxy_pass              $idm$uri$is_args$args;
		proxy_ssl_server_name   on;
		proxy_ssl_name          idm.ffnef.de;
%(tls_pruefen)s		proxy_set_header        Host idm.ffnef.de;
		proxy_set_header        X-Forwarded-Host $http_host;
		proxy_set_header        X-Forwarded-Proto https;
		proxy_set_header        X-Original-URL https://$http_host$request_uri;
		add_header              Set-Cookie $auth_cookie;
		%(nosniff)s
		auth_request_set        $auth_cookie $upstream_http_set_cookie;
		proxy_pass_request_body off;
		proxy_set_header        Content-Length "";
	}
	location @goauthentik_proxy_signin {
		internal;
		# relativ, sonst steht hinter dem Proxy http:// in der Umleitung
		absolute_redirect off;
		add_header Set-Cookie $auth_cookie;
		%(nosniff)s
		return 302 /outpost.goauthentik.io/start?rd=https://$http_host$request_uri;
	}
	# Welche Knoten einen Override haben, nur die Felder, ohne Anmeldung: die
	# Karte faerbt damit das Zahnrad (service.py schreibt sie, Fork
	# serviceOverrides). Auch die Ortskarten fragen hier an, daher CORS.
	location = /nf/overrides.json {
		alias /var/lib/karte/service/overrides.json;
		default_type application/json;
		add_header Cache-Control "no-cache";
		add_header Access-Control-Allow-Origin "*";
		%(nosniff)s
	}
	# Service-Menue (service/service.py), unter /nf/, weil der Service Worker
	# der Karte dort nicht eingreift
	location /nf/service/ {
		absolute_redirect off;
		auth_request     /outpost.goauthentik.io/auth/nginx;
		error_page       401 = @goauthentik_proxy_signin;
		auth_request_set $auth_cookie $upstream_http_set_cookie;
		add_header       Set-Cookie $auth_cookie;
		auth_request_set $service_user $upstream_http_x_authentik_username;
		proxy_pass http://127.0.0.1:8097;
		proxy_set_header Host $host;
		proxy_set_header X-Service-User $service_user;
		add_header Cache-Control "no-store" always;
		add_header X-Frame-Options "DENY" always;
		%(nosniff)s
		add_header Content-Security-Policy "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'" always;
		client_max_body_size 8k;
	}
"""


NAMENSWECHSEL = """
# %(titel)s: weitere Namen, dauerhaft auf %(ziel)s
server {
	listen 80;
	listen [::]:80;
	server_name %(namen)s;

	access_log /var/log/nginx/karte-en.access.log;
%(swabbau)s
	# Auch die Umleitung selbst mit CORS: Seiten, die Daten (/nf/, /data/)
	# noch unter einem alten Namen per fetch holen, folgen ihr sonst nicht
	add_header Access-Control-Allow-Origin "*" always;

	# Alte Ortsnamen (nef06han.karte.neanderfunk.de) stehen mit ihrer
	# nodelist.json in den Community-Dateien der Freifunk-API. Die Daten gehen
	# auf die der Domain (data/<code>/), nicht auf die des ganzen Netzes.
	# Benannte Gruppe: die Regex der map ueberschreibt $1 (04.11.2026)
	location ~ ^/data/(?<datei>nodelist|nodes|graph)\\.json$ {
		return 301 $karte_daten_%(community)s$datei.json;
	}

	# Dienste mit 308: POST (Prometheus-API, Service-Menue) bleibt POST, ein
	# 301 machte daraus in curl und Browsern ein GET
	location ~ ^/(nf|grafana)/ {
		return 308 https://%(ziel)s$request_uri;
	}

	location / {
		return 301 https://%(ziel)s$request_uri;
	}
}
"""


# Domainnummer im ersten Teil des alten Namens -> Daten dieser Domain
KNOTENLISTE = """
# Daten je alter Ortsname, an der Domainnummer erkannt (nef06han, dusuk12)
map $host $karte_daten_%(community)s {
	default https://%(ziel)s/data/;
%(zeilen)s}
"""


SW_ABBAU = '''
	# Alter Service Worker der Karte: ohne dieses /sw.js liefert er die Karte
	# weiter aus dem Cache und der 301 kommt nie an (web/sw-abbau.js)
	location = /sw.js {
		alias %s/sw-abbau.js;
		default_type application/javascript;
		add_header Cache-Control "no-cache" always;
	}
''' % WEB


UMLEITUNG = """
# %(titel)s: Standby, %(grund)s
server {
	listen 80;
	listen [::]:80;
	server_name %(fqdn)s%(namen)s;

	access_log /var/log/nginx/karte-en.access.log;

%(swabbau)s
	# Dauerhaft, nicht nur fuer diesen Aufruf: wir messen dieses Netz nicht
	# mehr. Wer die Karte verlinkt hat, soll bei der Community landen.
	location / {
		return 301 %(ziel)s;
	}
}
"""


VORGABE = """
# Vorgabe: alles, was keinen eigenen Vhost hat, landet hier. Die Karte einer
# Community soll nicht zufaellig unter dem Namen der VM erscheinen.
server {
	listen 80 default_server;
	listen [::]:80 default_server;
	server_name %(eigen)s _;

	root %(index)s;
	index index.html;
	charset utf-8;
	add_header Cache-Control "no-cache";
%(daten)s}
"""

# Daten jeder Community als Pfad auf dem Kartenhost (map.freifunk.space/data/
# <community>/) statt unter einer eigenen Subdomain; adorfer will weg von den
# vielen Vhosts (Mitfunken-Session, 04.11.2026). Die Karten selbst bleiben.
DATENPFAD = """
	location /data/%(community)s/ {
		alias %(web)s/sites/%(community)s/alle/data/;
		add_header Cache-Control "no-cache";
		add_header Access-Control-Allow-Origin "*";
	}
"""


def startseite(ziele, namen=None):
    zeilen = []
    for pfad, titel, fqdn, _seine in ziele:
        # Der erste weitere Name ist der kanonische, der eigene leitet dann um
        fqdn = ((namen or {}).get(pfad) or [fqdn])[0]
        zeilen.append(f'    <li><a href="https://{fqdn}/">{titel}</a> '
                      f'<span class="n">{fqdn}</span></li>')
    return """<!doctype html>
<html lang="de">
<meta charset="utf-8">
<title>Karten</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 body { font: 16px/1.5 system-ui, sans-serif; margin: 2rem auto; max-width: 42rem;
        padding: 0 1rem; color: #222; }
 h1 { font-size: 1.3rem; }
 ul { list-style: none; padding: 0; }
 li { padding: .35rem 0; border-bottom: 1px solid #eee; }
 .n { color: #888; font-size: .85em; display: block; }
 p { color: #555; }
</style>
<h1>Freifunk-Karten</h1>
<ul>
""" + chr(10).join(zeilen) + """
</ul>
<p>Betrieben vom Freifunk im Neanderland e.V.</p>
</html>
"""


def vorschau(verz, pfad, titel, kanonisch):
    """index.html, Manifest und Vorschaubild dieser Karte unter sites/"""
    g = pfad.split('/')[0]
    kopf = NAMEN.get(g, g)
    name, text = VORSCHAU.get(pfad, (f'Karte {titel}',
                                     f'Live-Karte der Freifunk-Router von {kopf}: wo sie '
                                     'stehen, wie sie verbunden sind, wie viele Geräte '
                                     'gerade im Netz sind.'))
    url = f'https://{kanonisch}/'
    bild = None
    bild_alt = ''
    quelle = vorschaubild(pfad)
    ziel = f'{verz}/vorschau.png'
    if quelle:
        shutil.copyfile(quelle, ziel)
        breite, hoehe = png_groesse(quelle)
        bild = (url + 'vorschau.png', breite, hoehe)
        # Alt-Text neben dem Bild (<name>.txt), sonst allgemein
        try:
            with open(quelle[:-4] + '.txt', encoding='utf-8') as f:
                bild_alt = ' '.join(f.read().split())
        except OSError:
            bild_alt = ''
    elif os.path.exists(ziel):
        os.remove(ziel)
    with open(f'{WEB}/meshviewer/index.html', encoding='utf-8') as f:
        html = f.read()
    with open(f'{verz}/index.html', 'w', encoding='utf-8') as f:
        f.write(kopf_ersetzen(html, name, kopf, text, url, bild,
                              bild_alt or f'Karte der Freifunk-Router von {kopf}'))
    with open(f'{WEB}/meshviewer/manifest.webmanifest', encoding='utf-8') as f:
        manifest = f.read()
    with open(f'{verz}/manifest.webmanifest', 'w', encoding='utf-8') as f:
        f.write(manifest_ersetzen(manifest, name, 'Karte', text))


def main():
    alle = list(domains())
    if not alle:
        print(f'keine Domains in {KONF}', file=sys.stderr)
        return 1

    # Je Community eine Gesamtkarte und je Domain eine Ortskarte. Der Pfad
    # unter sites/ spiegelt den Namen: sites/<community>/alle und sites/<community>/<ort>.
    ziele = []
    for g in sorted({d['community'] for d in alle}):
        seine = [d for d in alle if d['community'] == g]
        # Titel der Gesamtkarte. Wie eine Community heissen will, laesst
        # sich aus den Domainnamen nicht ableiten: "Freifunk Hagen" und
        # "Freifunk Witten" ergaeben "Freifunk", nicht "Freifunk EN".
        kopf = NAMEN.get(g, g)
        # Eine einzige Domain (Freifunk Essen) nicht "alle 1 Domains" nennen
        titel = f'{kopf}, alle {len(seine)} Domains' if len(seine) > 1 else kopf
        ziele.append((f'{g}/alle', titel,
                      f'{g}.{SUFFIX}', seine))
        for d in seine if g not in ORTSKARTEN_AUS else []:
            ziele.append((f'{g}/{d["host"]}', d['name'],
                          f'{d["host"]}.{g}.{SUFFIX}', seine))
        # Sammelkarten (gruppen.conf); seine sind hier nur die Mitglieder
        for gg, ort, codes, name in gruppen():
            mitglieder = [d for d in seine if d['code'] in codes]
            if gg == g and mitglieder:
                ziele.append((f'{g}/{ort}', f'{name}, alle {len(mitglieder)} Domains',
                              f'{ort}.{g}.{SUFFIX}', mitglieder))

    ruht = standby()
    namen, umleiten = weitere_namen()
    knotenlisten = set()
    site = ['# Erzeugt von konfig-erzeugen.py. Nicht von Hand aendern.']
    for pfad, titel, fqdn, seine in ziele:
        g, _, ort = pfad.partition('/')
        # Weitere Namen derselben Karte (namen.conf), etwa karte.neanderfunk.de
        extra = ''.join(' ' + n for n in namen.get(pfad, []))
        # Community im Standby: nur eine Umleitung, keine Karte. Die Daten
        # unter sites/ bleiben liegen, eine Zeile weniger in standby.conf
        # holt alles zurueck.
        if g in ruht:
            site.append(UMLEITUNG % {'swabbau': SW_ABBAU, 'titel': titel, 'fqdn': fqdn, 'namen': extra,
                                     'ziel': ruht[g], 'grund': f'Umleitung auf {ruht[g]}'})
            print(f'  {fqdn:38} -> {ruht[g]}')
            continue
        verz = f'{WEB}/sites/{pfad}'
        # data/ gleich mit anlegen: yanic legt fehlende Verzeichnisse nicht
        # selbst an und schreibt dann still nichts (20.09.2026). Die Rechte
        # setzt das Einrichtungsskript danach auf yanic:www-data.
        os.makedirs(f'{verz}/data', exist_ok=True)
        cfg = konfig(titel, pfad, seine)
        if pfad == 'neander/alle':
            for m in eol_unbekannt(f'{verz}/data/meshviewer.json')[:10]:
                print(f'  Modell auf _EOL-Domain, nicht in ALTGERAETE: {ascii(m)[:80]}')
        with open(f'{verz}/config.json', 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
        api = API % {'web': WEB, 'community': g, 'nosniff': NOSNIFF} if ort == 'alle' else ''
        if ort == 'alle':
            # Daten je Domain und Sammelkarte ohne eigene Karte (yanic-conf.py)
            for unter in [d['code'] for d in seine] + [o for gg, o, _c, _n in gruppen() if gg == g]:
                os.makedirs(f'{verz}/data/{unter}', exist_ok=True)
        service = (SERVICE % {'resolver': resolver(), 'tls_pruefen': TLS_PRUEFEN, 'nosniff': NOSNIFF}
                   if (g, ort) == ('neander', 'alle') else '')
        servername = fqdn + extra
        kanonisch = ''
        if g in ORTSKARTEN_AUS and namen.get(pfad):
            # Eine Karte, ein Name: der eigene Name (neander.map.freifunk.space,
            # lvr.neander...) leitet auf den ersten weiteren um. Grafana, /nf/
            # und das Service-Menue sind seit 05.11.2026 unter dem neuen Namen.
            servername = ' '.join(namen[pfad])
            umleiten.setdefault(pfad, []).append(fqdn)
        vorschau(verz, pfad, titel, (namen.get(pfad) or [fqdn])[0])
        site.append(VHOST % {'titel': titel, 'fqdn': fqdn, 'namen': extra, 'host': pfad,
                             'servername': servername, 'kanonisch': kanonisch,
                             'web': WEB, 'vorgabe': '', 'api': api, 'service': service,
                             'resolver': resolver(), 'tls_pruefen': TLS_PRUEFEN,
                             'nosniff': NOSNIFF, 'csp': csp(cfg)})
        print(f'  {fqdn:38} {titel}' + (f' (+{len(namen[pfad])} Namen)' if pfad in namen else '')
              + (f' (+{len(umleiten[pfad])} Umleitungen)' if pfad in umleiten else ''))
        if pfad in umleiten:
            # Ziel ist der erste weitere Name, sonst der eigene
            ziel = (namen.get(pfad) or [fqdn])[0]
            if g not in knotenlisten:
                knotenlisten.add(g)
                zeilen = ''.join(
                    '\t"~^[a-z]*%s[a-z0-9]*\\." https://%s/data/%s/;\n'
                    % (d['code'].split('_')[0], ziel, d['code']) for d in seine)
                site.append(KNOTENLISTE % {'community': g, 'ziel': ziel, 'zeilen': zeilen})
            site.append(NAMENSWECHSEL % {'swabbau': SW_ABBAU, 'titel': titel, 'namen': ' '.join(umleiten[pfad]),
                                         'ziel': ziel, 'community': g})

    daten = ''.join(DATENPFAD % {'community': g, 'web': WEB}
                    for g in sorted({d['community'] for d in alle}) if g not in ruht)
    site.append(VORGABE % {'eigen': EIGEN, 'index': INDEX, 'daten': daten})
    with open('/etc/nginx/sites-available/karte-en.conf', 'w', encoding='utf-8') as f:
        f.write('\n'.join(site) + '\n')
    print(f'\n  /etc/nginx/sites-available/karte-en.conf mit {len(ziele)} Vhosts')

    os.makedirs(INDEX, exist_ok=True)
    with open(f'{INDEX}/index.html', 'w', encoding='utf-8') as f:
        f.write(startseite([z for z in ziele if z[0].split('/')[0] not in ruht], namen))
    print(f'  {INDEX}/index.html als Vorgabe-Vhost')
    return 0


if __name__ == '__main__':
    sys.exit(main())
