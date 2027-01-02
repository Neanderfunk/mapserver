#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Erzeugt das Grafana-Dashboard eines Knotens.

  dashboard-erzeugen.py > /var/lib/grafana/dashboards/knoten.json
  dashboard-erzeugen.py community|domain|supernode|health|verbindung > .../<name>.json

Das Dashboard ist die Vertiefung hinter dem Link im Knotenfenster der Karte.
Die Karte selbst zeichnet ihre Diagramme ohne Grafana, siehe zeitreihe/ und
unserem meshviewer-Fork
(github.com/Neanderfunk/meshviewer, Zweig neanderfunk). Hier steht, was dort nicht hingehoert: lange
Zeitraeume, Tagesbilanzen als Balken und die Werte aus dem Paket
neanderfunk-respondd.

Als Generator und nicht als JSON von Hand, weil die Abfragen sonst zwischen
Klammern verschwinden. Wer eine Reihe aendern will, aendert sie hier.
"""
import json
import sys

QUELLE = {'type': 'prometheus', 'uid': 'neanderfunk'}

# Hostnamen unterscheiden sich bei uns am Ende, nicht am Anfang: ein ganzes
# Haus heisst vorn gleich (wlf-uk-Schulstr7-...). Auf schmalen Anzeigen
# schneidet Grafana aber hinten ab, und dann sehen alle Eintraege gleich aus.
# Gemessen am 23.09.2026: von links auf 16 Zeichen gekuerzt sind 397 von 1076
# Namen nicht mehr unterscheidbar, von rechts nur fuenf. Deshalb steht in
# Legenden und Tabellen das Ende vorn, der volle Name daneben.
KURZ = '.*?([^-_]+[-_][^-_]+)'


def kurzname(ausdruck, quelle='hostname'):
    # Erst der volle Name, dann das Ende, falls das Muster passt. Namen ohne
    # Bindestrich oder Unterstrich ("Gelbtoni") blieben sonst leer.
    return (f'label_replace(label_replace({ausdruck}, "kurz", "$1", "{quelle}", "(.*)"), '
            f'"kurz", "$1", "{quelle}", "{KURZ}")')


# Alle Abfragen fassen zusammen. yanic haengt Labels wie Frequenz oder
# Firmwareversion an jeden Punkt; jede Aenderung waere sonst eine neue Reihe
# mit eigener Farbe und eigenem Eintrag in der Legende. Ein Knoten, der
# mehrfach neu startet, fuellt damit die halbe Kachel (adorfer 23.09.2026).
# Die Frequenzlabels wirft VictoriaMetrics inzwischen schon beim Empfang weg,
# fuer aeltere Daten und fuer Firmwarewechsel bleibt die Zusammenfassung
# noetig.


def ziel(expr, legende='', refid='A', schritt=''):
    z = {'refId': refid, 'expr': expr, 'legendFormat': legende,
         'datasource': QUELLE, 'range': True, 'editorMode': 'code'}
    if schritt:
        z['interval'] = schritt
    return z


def achse_rechts(name):
    """Override: diese Reihe auf eigener Achse rechts, sonst wie die anderen.
    Fuer einen Bestand neben kleinen Zahlen (500 freie Bloecke neben 20
    belegten)."""
    return {'matcher': {'id': 'byName', 'options': name}, 'properties': [
        {'id': 'custom.axisPlacement', 'value': 'right'},
    ]}


def linie_rechts(name):
    """Override: diese Reihe als Linie auf eigener Achse rechts, nicht
    gestapelt. Fuer eine Groesse, die um Groessenordnungen neben den Balken
    liegt und sie sonst plattdrueckt."""
    return {'matcher': {'id': 'byName', 'options': name}, 'properties': [
        {'id': 'custom.drawStyle', 'value': 'line'},
        {'id': 'custom.axisPlacement', 'value': 'right'},
        {'id': 'custom.stacking', 'value': {'mode': 'none', 'group': 'rechts'}},
        {'id': 'custom.fillOpacity', 'value': 0},
        {'id': 'custom.lineWidth', 'value': 2},
        {'id': 'custom.showPoints', 'value': 'always'},
        {'id': 'color', 'value': {'mode': 'fixed', 'fixedColor': 'red'}},
    ]}


def feld(einheit='', min_=None, balken=False, stapeln=False):
    eigen = {'drawStyle': 'bars' if balken else 'line',
             'lineWidth': 1 if balken else 2,
             'fillOpacity': 60 if balken else 10,
             'showPoints': 'never',
             'barAlignment': 0,
             'spanNulls': False}
    if stapeln:
        eigen['stacking'] = {'mode': 'normal', 'group': 'A'}
    d = {'unit': einheit, 'custom': eigen}
    if min_ is not None:
        d['min'] = min_
    return {'defaults': d, 'overrides': []}


def panel(nr, titel, ziele, x, y, w=12, h=8, einheit='', min_=None,
          balken=False, stapeln=False, beschreibung='', sortieren=False,
          abweichend=(), legende_rechts=False):
    legende = {'displayMode': 'table', 'placement': 'bottom', 'showLegend': True,
               'calcs': ['mean', 'lastNotNull', 'max']}
    if legende_rechts:
        # Wenige Reihen in einem breiten Panel: rechts daneben passen alle,
        # unten verschwaende die Tabelle die Breite und schnitte Zeilen ab
        legende.update(placement='right', width=330)
    if sortieren:
        # Verteilungen: haeufigster Stand oben, nach dem aktuellen Wert
        legende.update(sortBy='Last *', sortDesc=True)
    return {
        'id': nr, 'title': titel, 'type': 'timeseries',
        'description': beschreibung,
        'datasource': QUELLE,
        'gridPos': {'h': h, 'w': w, 'x': x, 'y': y},
        'targets': ziele,
        'fieldConfig': dict(feld(einheit, min_, balken, stapeln),
                            overrides=list(abweichend)),
        'options': {'legend': legende,
                    'tooltip': {'mode': 'multi', 'sort': 'desc'}},
    }


# Der Knoten kommt als Variable herein; der Link aus der Karte setzt sie per
# ?var-node=<node_id>. Die Liste erlaubt zusaetzlich das Stoebern.
VARIABLEN = [
    {'name': 'node', 'label': 'Knoten', 'type': 'query', 'datasource': QUELLE,
     'query': {'qryType': 1, 'query': 'label_values(node_load, nodeid)',
               'refId': 'node'},
     'definition': 'label_values(node_load, nodeid)',
     'refresh': 1, 'sort': 1, 'includeAll': False, 'multi': False,
     'current': {}, 'options': []},
]

# Kopfzeile: wer ist das, und hat er sich gerade gemeldet. Die Angaben
# kommen aus den Labels der Zeitreihe, eine eigene Abfrage braucht es nicht.
KOPF = [
    {
        'id': 100, 'title': 'Knoten', 'type': 'table', 'datasource': QUELLE,
        'gridPos': {'h': 5, 'w': 17, 'x': 0, 'y': 0},
        'targets': [dict(ziel('last_over_time({__name__="node_load", nodeid="$node"}[6h])',
                              '', 'A'), instant=True, range=False, format='table')],
        'transformations': [
            {'id': 'organize', 'options': {
                'excludeByName': {'Time': True, 'Value': True, '__name__': True,
                                  'db': True, 'firmware_base': True,
                                  'frequency11a': True, 'frequency11g': True,
                                  'firmware_image_name': True,
                                  'firmware_subtarget': True},
                'renameByName': {'hostname': 'Name', 'nodeid': 'node_id',
                                 'model': 'Gerät', 'site': 'Domain',
                                 'firmware_release': 'Firmware',
                                 'firmware_target': 'Target',
                                 'autoupdater': 'Autoupdater',
                                 'is_gateway': 'Gateway'}}},
        ],
        'options': {'showHeader': True},
        'fieldConfig': {'defaults': {'custom': {'align': 'auto'}}, 'overrides': []},
    },
    {
        'id': 101, 'title': 'Letzte Meldung', 'type': 'stat', 'datasource': QUELLE,
        'description': 'Abstand zur letzten respondd-Antwort. Mehr als etwa zehn '
                       'Minuten heißt: der Knoten ist weg.',
        'gridPos': {'h': 5, 'w': 7, 'x': 17, 'y': 0},
        # tlast_over_time, nicht timestamp(last_over_time()): das liefert in
        # VictoriaMetrics den Zeitpunkt der Abfrage, auch fuer Knoten, die seit
        # Tagen weg sind. max(), weil jede Firmware eine eigene Reihe hat.
        # 90 Tage wie prune_after in yanic.
        'targets': [dict(ziel('time() - max(tlast_over_time('
                              '{__name__="node_load", nodeid="$node"}[90d]))', 'vor', 'A'),
                         instant=True, range=False)],
        'fieldConfig': {'defaults': {
            'unit': 's', 'decimals': 0,
            'thresholds': {'mode': 'absolute', 'steps': [
                {'color': 'green', 'value': None},
                {'color': 'orange', 'value': 900},
                {'color': 'red', 'value': 3600}]}},
            'overrides': []},
        'options': {'colorMode': 'value', 'graphMode': 'none',
                    'textMode': 'auto', 'reduceOptions': {
                        'calcs': ['lastNotNull'], 'fields': '', 'values': False}},
    },
]

# ddhcpd, der verteilte DHCP (Paket neanderfunk-ddhcpd, nur Images mit dem
# Feed fuer 2025.1-next). Welche Werte etwas sagen, hat die Packages-Session
# am 27.11.2026 beantwortet (Belege Neanderfunk/ddhcpd c4b7245):
# - roaming.in zaehlt weitergeleitete Verlaengerungen (DHCPREQUEST fuer eine
#   Adresse aus einem fremden Block), keine Roaming-Ereignisse: ein Client,
#   der woanders bleibt, zaehlt bei jeder Verlaengerung neu. roaming.out
#   zaehlt beim Eigner und dazu die Uebergaben nach einem Konflikt, also
#   out >= in. Fuer Summen nur in nehmen.
# - discover deutlich ueber offer ueber laengere Zeit: der Knoten bedient
#   seine Clients nicht. dhcp.nak ist Rauschen (Client mit Adresse aus einem
#   anderen Netz) und enthaelt die Ablehnungen durch den Eigner;
#   roaming.nak_received waechst stetig nur, wenn ein Client in einem
#   Konflikt pendelt.
# - learning=1 dauert ab Werk 30 s; ueber mehrere Proben heisst es: der
#   Daemon startet im Kreis neu. Waehrend der Lernphase fehlt der Block
#   "blocks" ganz, die Werte sind dann nicht 0.
# - Alle Zaehler beginnen bei jedem Start des Daemons bei 0 (Neustart,
#   Domainwechsel, Respawn). Ueberlaeufe kommen nicht vor, rate() reicht.
# Weggelassen: dhcp.inform, dhcp.release, roaming.ack_*, conflicts.won (nur
# eine Untergrenze).
JE_STUNDE = 'suffix: /h'

# Eingriffe der Checks aus neanderfunk-hotfix, -linkcheck und -wifi-blackout
# (statistics.neanderfunk.interventions, neanderfunk-respondd 4, yanic-Fork
# data/interventions.go). Die Summe je Knoten steht in node_nf.interventions.*
# und ist auch ohne Eingriff da, als 0; je Check gibt es eine Reihe erst ab dem
# ersten Eingriff. Fehlt die Summe, kann die Firmware es noch nicht.
IV_TEXT = ('Nur mit dem Paket neanderfunk-respondd ab Version 4; die Linie "gesamt" auf 0 '
           'heißt: kein Eingriff. Ganz leer: Die Firmware meldet es noch nicht.')


def eingriffe_knoten(feld):
    return [ziel('max({__name__="node_nf.interventions.%s", nodeid="$node"})' % feld, 'gesamt', 'A'),
            ziel('max by (check) (nf_interventions_%s{nodeid="$node"})' % feld, '{{check}}', 'B')]


def dd(schluessel, filter_='nodeid="$node"'):
    return '{__name__="node_nf.ddhcpd.%s", %s}' % (schluessel, filter_)


def je_stunde(auswahl):
    return 'sum(rate(%s[$__rate_interval])) * 3600' % auswahl


PANELS = KOPF + [
    panel(1, 'Clients', [
        ziel('max({__name__="node_clients.total", nodeid="$node"})', 'gesamt', 'A'),
        ziel('max({__name__="node_clients.wifi24", nodeid="$node"})', '2,4 GHz', 'B'),
        ziel('max({__name__="node_clients.wifi5", nodeid="$node"})', '5 GHz', 'C'),
    ], 0, 5, min_=0, beschreibung='Gleichzeitig verbundene Geräte.'),

    panel(2, 'Bandbreite', [
        ziel('sum(rate({__name__="node_traffic.rx.bytes", nodeid="$node"}[$__rate_interval])) * 8',
             'empfangen', 'A'),
        ziel('sum(rate({__name__="node_traffic.tx.bytes", nodeid="$node"}[$__rate_interval])) * 8',
             'gesendet', 'B'),
        ziel('sum(rate({__name__="node_traffic.mgmt_rx.bytes", nodeid="$node"}[$__rate_interval])) * 8',
             'Management empfangen', 'C'),
        ziel('sum(rate({__name__="node_traffic.mgmt_tx.bytes", nodeid="$node"}[$__rate_interval])) * 8',
             'Management gesendet', 'D'),
        ziel('sum(rate({__name__="node_traffic.forward.bytes", nodeid="$node"}[$__rate_interval])) * 8',
             'weitergereicht', 'E'),
    ], 12, 5, einheit='bps', min_=0,
        beschreibung='Alle Beträge positiv. Management ist der batman-eigene Verkehr '
                     '(OGMs und Nachbarschaft), weitergereicht ist Verkehr für andere '
                     'Knoten im Mesh.'),

    panel(3, 'Datenmenge je Tag', [
        ziel('sum(increase({__name__="node_traffic.rx.bytes", nodeid="$node"}[1d]))',
             'Empfangen', 'A', '1d'),
        ziel('sum(increase({__name__="node_traffic.tx.bytes", nodeid="$node"}[1d]))',
             'Gesendet', 'B', '1d'),
        # Fuer andere Knoten im Mesh durchgereicht (adorfer 11.10.2026). Oft
        # tausendmal so viel wie der eigene Verkehr, deshalb eigene Achse.
        ziel('sum(increase({__name__="node_traffic.forward.bytes", nodeid="$node"}[1d]))',
             'Weitergereicht', 'C', '1d'),
    ], 0, 13, einheit='bytes', min_=0, balken=True, stapeln=True,
        abweichend=[linie_rechts('Weitergereicht')],
        beschreibung='Tagesbilanz. Balken: eigener Verkehr des Knotens. Linie (Achse '
                     'rechts): für andere Knoten im Mesh weitergereicht. Bei Zeiträumen '
                     'unter zwei Tagen bleibt das Bild leer.'),

    # Airtime ausserhalb von 0 bis 100 Prozent ist immer ein Messfehler: der
    # mt76-Unterlauf mancher Gluon-Knoten und einmalig am 25.09.2026 um 11:02
    # die UniFi-APs (alte Bytezaehler gegen neue Airtime-Zaehler). Ohne die
    # Klammer sprengt ein einziger solcher Wert die Achse fuer die ganze Aufbewahrung.
    panel(4, 'Airtime', [
        ziel('clamp(max by (band) (label_replace({__name__=~"node_airtime11(g|a).chan_util", nodeid="$node"},'
             ' "band", "$1", "__name__", "node_airtime11(g|a).chan_util")), 0, 100)',
             '{{band}} belegt', 'A'),
        ziel('clamp(max by (band) (label_replace({__name__=~"node_airtime11(g|a).rx_util", nodeid="$node"},'
             ' "band", "$1", "__name__", "node_airtime11(g|a).rx_util")), 0, 100)',
             '{{band}} Empfang', 'B'),
        ziel('clamp(max by (band) (label_replace({__name__=~"node_airtime11(g|a).tx_util", nodeid="$node"},'
             ' "band", "$1", "__name__", "node_airtime11(g|a).tx_util")), 0, 100)',
             '{{band}} Senden', 'C'),
    ], 12, 13, einheit='percent', min_=0,
        beschreibung='g ist 2,4 GHz, a ist 5 GHz. Dauerhaft über 60 Prozent belegt heißt: der Kanal ist voll.'),

    panel(5, 'Speicher', [
        ziel('max({__name__="node_memory.available", nodeid="$node"}) * 1024', 'verfügbar', 'A'),
        ziel('max({__name__="node_memory.free", nodeid="$node"}) * 1024', 'frei', 'B'),
    ], 0, 21, einheit='bytes', min_=0,
        beschreibung='Verfügbar ist der Wert, auf den es ankommt; frei allein sagt wenig.'),

    panel(6, 'Last', [
        ziel('max({__name__="node_load", nodeid="$node"})', 'loadavg', 'A'),
        ziel('max({__name__="node_proc.running", nodeid="$node"})', 'laufende Prozesse', 'B'),
    ], 12, 21, min_=0),

    panel(7, 'Laufzeit', [
        ziel('max({__name__="node_time.up", nodeid="$node"})', 'Laufzeit', 'A'),
    ], 0, 29, einheit='s',
        beschreibung='Ein Sprung nach unten ist ein Neustart.'),

    panel(8, 'Nachbarn und Gegenstelle', [
        ziel('max({__name__="node_neighbours.batadv", nodeid="$node"})', 'batman', 'A'),
        ziel('max({__name__="node_neighbours.vpn", nodeid="$node"})', 'VPN', 'B'),
    ], 12, 29, min_=0),

    panel(9, 'Temperatur', [
        ziel('max by (sensor) (nf_temperature_celsius{nodeid="$node"})', '{{sensor}}', 'A'),
    ], 0, 37, einheit='celsius',
        beschreibung='Nur Knoten mit Sensor und dem Paket neanderfunk-respondd.'),

    panel(10, 'Pagecache-Refaults', [
        ziel('sum(rate({__name__="node_nf.refault_file", nodeid="$node"}[$__rate_interval]))',
             'Refaults je Sekunde', 'A'),
    ], 12, 37, min_=0,
        beschreibung='Frühindikator für Speichermangel: der Knoten liest ständig nach, '
                     'was er gerade verworfen hat. Braucht das Paket neanderfunk-respondd.'),

    panel(11, 'Ethernet', [
        ziel('max by (port) (nf_ethernet_speed{nodeid="$node"})', '{{port}} ausgehandelt', 'A'),
        ziel('max by (port) (nf_ethernet_possible{nodeid="$node"})', '{{port}} möglich', 'B'),
    ], 0, 45, einheit='Mbits', min_=0,
        beschreibung='Möglich größer als ausgehandelt heißt: der Port kam nicht hoch. '
                     'Ein toter Port meldet beides als 0, dafür nf_ethernet_carrier.'),

    panel(13, 'Ausfälle laut Knoten', [
        ziel('max({__name__="node_nf.ssid_changer.offline", nodeid="$node"})',
             'offline gegangen', 'A'),
        ziel('max({__name__="node_nf.ssid_changer.gateway_losses", nodeid="$node"})',
             'Gateway verloren', 'B'),
        ziel('max({__name__="node_nf.ssid_changer.switches", nodeid="$node"})',
             'SSID gewechselt', 'C'),
    ], 0, 53, min_=0,
        beschreibung='Zähler des SSID-Changers seit dem letzten Start. Ein Knoten kann '
                     'nicht melden, dass er offline ist; dieser Zähler steht danach aber '
                     'höher da und zeigt damit auch kurze Störungen ohne Neustart. '
                     'Springt er auf null, hat der Knoten neu gestartet. Nur mit dem '
                     'Paket neanderfunk-respondd.'),

    panel(12, 'zram', [
        ziel('max({__name__="node_nf.zram.data", nodeid="$node"}) * 1024', 'Daten', 'A'),
        ziel('max({__name__="node_nf.zram.ram", nodeid="$node"}) * 1024', 'im RAM', 'B'),
    ], 12, 45, einheit='bytes', min_=0,
        beschreibung='Wie viel komprimiert im Speicher liegt. Braucht das Paket neanderfunk-respondd.'),

    panel(14, 'ddhcpd: Adressen', [
        ziel('max(%s)' % dd('leases.total'), 'in eigenen Blöcken', 'A'),
        ziel('max(%s)' % dd('leases.leased'), 'vergeben', 'B'),
        ziel('max(%s)' % dd('leases.offered'), 'angeboten', 'C'),
        ziel('max(%s)' % dd('leases.away'), 'davon Client woanders', 'D'),
        ziel('max({__name__="node_nf.clients_ipv4.total", nodeid="$node"})',
             'Clients mit IPv4', 'E'),
        ziel('max({__name__="node_nf.clients_ipv4.ddhcpd", nodeid="$node"})',
             'davon von ddhcpd', 'F'),
    ], 12, 53, min_=0,
        beschreibung='Verteilter DHCP (ddhcpd), nur auf Images mit dem Paket '
                     'neanderfunk-ddhcpd. Die Leases zählen nur die eigenen Blöcke des '
                     'Knotens. "Client woanders": eigene Lease, deren Client gerade an '
                     'einem anderen Knoten hängt oder seit 300 s still ist. Clients mit '
                     'IPv4 sind die lokalen Clients mit bekannter Adresse; was nicht von '
                     'ddhcpd kommt, hat der Kea des Supernodes vergeben.'),

    panel(15, 'ddhcpd: Anfragen je Stunde', [
        ziel(je_stunde(dd('dhcp.discover')), 'DISCOVER', 'A'),
        ziel(je_stunde(dd('dhcp.offer')), 'OFFER', 'B'),
        ziel(je_stunde(dd('dhcp.ack')), 'ACK', 'C'),
        ziel(je_stunde(dd('dhcp.nak')), 'NAK an Clients', 'D'),
        ziel(je_stunde(dd('roaming.in')), 'Verlängerung weitergeleitet', 'E'),
        ziel(je_stunde(dd('roaming.out')), 'Verlängerung für eigene Blöcke', 'F'),
        ziel(je_stunde(dd('roaming.nak_received')), 'vom Eigner abgelehnt', 'G'),
    ], 0, 61, einheit=JE_STUNDE, min_=0,
        beschreibung='Bleibt OFFER länger deutlich unter DISCOVER, bekommen die Clients '
                     'an diesem Knoten keine Adresse. NAK an Clients ist normales Rauschen '
                     '(Client mit einer Adresse aus einem anderen Netz) und enthält die '
                     'Ablehnungen durch den Eigner. Weitergeleitet: Verlängerung für eine '
                     'Adresse aus dem Block eines anderen Knotens, einmal je Verlängerung, '
                     'also kein Zählwerk für Roaming. Für eigene Blöcke: die Gegenseite, '
                     'dazu Übergaben nach einem Konflikt. Steigt "vom Eigner abgelehnt" '
                     'stetig, pendelt ein Client in einem Konflikt.'),

    panel(16, 'ddhcpd: Blöcke und Zustand', [
        ziel('max(%s)' % dd('blocks.ours'), 'eigene Blöcke', 'A'),
        ziel('max(%s)' % dd('blocks.claiming'), 'im Anspruch', 'B'),
        ziel('max(%s)' % dd('blocks.releasing'), 'in Übergabe', 'C'),
        ziel('max(%s)' % dd('running'), 'Daemon läuft', 'D'),
        ziel('max(%s)' % dd('learning'), 'Lernphase', 'E'),
        ziel('max(%s)' % dd('conflicts.lost'), 'Konflikte verloren', 'F'),
    ], 12, 61, min_=0,
        beschreibung='Daemon läuft 0: ddhcpd ist tot, die anderen Werte fehlen dann. '
                     'Lernphase 1 über mehrere Proben (sie dauert nur 30 s): der Daemon '
                     'startet im Kreis neu. In der Lernphase fehlen die Blockwerte, sie '
                     'sind dann nicht 0. Eigene Blöcke 0, obwohl Clients mit IPv4 da '
                     'sind: der Knoten hat keinen Block bekommen. "In Übergabe" hält nur '
                     'eine Runde und ist im 5-Minuten-Raster fast immer 0. Konflikte '
                     'verloren zählt seit dem Start des Daemons; steigt er, zerfällt das '
                     'Mesh wiederholt in Inseln.'),

    panel(17, 'Eingriffe der Checks: Reboots', eingriffe_knoten('reboots'), 0, 69, min_=0,
          beschreibung='Wie oft hotfix, linkcheck oder wifi-blackout den Knoten neu gestartet '
                       'haben, je Check, seit dem letzten Firmware-Update. Jede Stufe nach oben '
                       'ist ein Reboot. ' + IV_TEXT),
    panel(18, 'Eingriffe der Checks: WLAN-Neustarts', eingriffe_knoten('wifi_restarts'), 12, 69, min_=0,
          beschreibung='Wie oft ein Check das WLAN neu gestartet hat, seit dem letzten Start des '
                       'Knotens. Jede Stufe nach oben ist ein Eingriff, nach einem Neustart '
                       'beginnt die Zählung bei 0. ' + IV_TEXT),
]

# --- Domainnummer der Knoten -------------------------------------------------
# Supernode- und Domain-Dashboard ordnen Knoten ueber die Nummer der Domain
# zu (05 aus nef-05_mon). Sie steht im site_code, den jeder Knoten meldet.
#
# Knoten mit Multidomain-Firmware (ab RC 26112621sta) melden als site_code nur
# "ffnef", die Domain steht im Label domain (21_dias). Fuer sie kommt die
# Nummer aus domain (gefunden am 27.11.2026: alle 74 RC-Knoten fehlten im
# Domain-Dashboard, im Supernode-Dashboard bei den Clients und beim Verkehr
# dahinter). Nur bei site "ffnef": domain tragen auch die Domaininstanzen der
# Supernodes (ihr Verkehr zaehlte sonst doppelt), die UniFi-APs (dort steht
# der site_code) und die Instanzen des Kartenservers (Debian, is_gateway
# false, ohne site). Die zaehlten nach dem ersten Umbau am 27.11.2026 ein
# paar Stunden lang im Domain-Dashboard als Knoten mit, je Domain einer.
MULTIDOMAIN_SITE = 'ffnef'
DNUM_KNOTEN = ('label_replace(label_join(label_replace(%s, "dnum", "$1", "site", '
               '".*?([0-9]+)_.*"), "site_domain", "/", "site", "domain"), '
               '"dnum", "$1", "site_domain", "' + MULTIDOMAIN_SITE + '/([0-9]+)_.*")')

# --- Supernodes -------------------------------------------------------------
# Ein Supernode ist kein Knoten wie die anderen: kein WLAN, keine Airtime,
# keine Clients an ihm selbst. Interessant ist, was an ihm haengt. Je Domain
# tritt er als eigener Knoten auf (hostname <name>_<domain>, node_id
# f2beef00<dd><ss>). Das Dashboard fasst alle Instanzen eines Supernodes
# zusammen (adorfer 05.11.2026): die Domains wandern zwischen den Supernodes,
# je Instanz getrennt sagt der Verlauf nichts. Gewaehlt wird ueber <ss>, den
# hinteren Teil der node_id; der bleibt bei einer Umbenennung und bei einem
# Domainwechsel gleich. Gezeigt wird der Name aus dem Hostnamen. Eine Domain
# zaehlt also zu dem Supernode, auf dem sie zu der Zeit lief.
#
# KANTE bildet die Kanten auf die node_id der Gegenstelle ab. Damit lassen
# sich Werte der angebundenen Knoten summieren, ohne eine Liste zu pflegen:
# "* 0 + 1" macht aus der Kante einen Faktor 1, max by haelt jeden Knoten
# einmal, auch mit zwei Kanten.
SN = 'is_gateway="true", nodeid=~"f2beef00[0-9]{2}$sn"'
SN_KANTE = '"target.id"=~"f2beef00[0-9]{2}$sn"'

# CPU aus statistics.stat: Jiffies seit dem Boot, Anteil = Rate des Feldes
# durch die Summe der Raten aller Felder. Alle Instanzen eines Supernodes
# melden dieselbe Maschine, also max ueber die Instanzen.
CPU_FELDER = (('user', 'user'), ('nice', 'nice'), ('system', 'system'),
              ('softirq', 'softirq'), ('irq', 'irq'), ('iowait', 'iowait'), ('steal', 'steal'))
CPU_ALLE = 'user|nice|system|idle|iowait|irq|softirq|steal'


def cpu_anteil(f):
    return ('100 * max(rate({__name__="node_stat.cpu.%s", %s}[$__rate_interval])) / '
            'max(sum by (nodeid) (rate({__name__=~"node_stat.cpu.(%s)", %s}[$__rate_interval])))'
            % (f, SN, CPU_ALLE, SN))
KANTE = ('max by (nodeid) (label_replace(last_over_time({__name__="link_tq", %s}[15m]),'
         ' "nodeid", "$1", "source.id", "(.*)"))' % SN_KANTE)
DAHINTER = '%s * on(nodeid) group_left() (' + KANTE + ' * 0 + 1)'

# Alle Knoten der Domains, die der Supernode gerade traegt, ueber die
# Domainnummer verbunden. Nicht nur die mit Kante zu ihm: die meisten Knoten
# haengen per Mesh hinter einem anderen Knoten (am 05.11.2026 bei sinope 88
# mit Kante von 393), ihre Clients fehlten sonst.
SEINE_DOMAINS = ('(max by (dnum) (label_replace(last_over_time({__name__="node_load", %s}[15m]),'
                 ' "dnum", "$1", "domain", "[^0-9]*([0-9]+).*")) * 0 + 1)' % SN)


def in_seinen_domains(ausdruck):
    return ('sum(max by (nodeid, dnum) (%s) * on(dnum) group_left() %s)'
            % (DNUM_KNOTEN % ausdruck, SEINE_DOMAINS))

SUPERNODES = ('query_result(topk by (ss) (1, max by (sn, ss) (label_replace(label_replace('
              'tlast_over_time(node_load{is_gateway="true"}[$__range]), '
              '"ss", "$1", "nodeid", "f2beef00[0-9]{2}([0-9]{2})"), '
              '"sn", "$1", "hostname", "([a-z0-9]+)[_-].*"))))')

SUPERNODE_VARIABLEN = [
    {'name': 'sn', 'label': 'Supernode', 'type': 'query', 'datasource': QUELLE,
     'query': {'qryType': 3, 'query': SUPERNODES, 'refId': 'sn'},
     'definition': SUPERNODES,
     'regex': '/sn="(?<text>[^"]+)".*ss="(?<value>[^"]+)"/',
     'refresh': 1, 'sort': 1, 'includeAll': False, 'multi': False,
     'current': {}, 'options': []},
]


def summe(metrik):
    return ('sum(rate({__name__="node_traffic.%s.bytes", %s}[$__rate_interval])) * 8'
            % (metrik, SN))


def dahinter(metrik):
    return in_seinen_domains('rate({__name__="node_traffic.%s.bytes", firmware_base=~"gluon.*"}'
                             '[$__rate_interval])' % metrik) + ' * 8'


SUPERNODE_KOPF = [
    {
        'id': 100, 'title': 'Domains auf diesem Supernode', 'type': 'table',
        'datasource': QUELLE,
        'description': 'Instanzen, die gerade antworten, je Domain eine.',
        'gridPos': {'h': 5, 'w': 17, 'x': 0, 'y': 0},
        'targets': [dict(ziel('last_over_time({__name__="node_load", %s}[15m])' % SN,
                              '', 'A'), instant=True, range=False, format='table')],
        'transformations': [
            {'id': 'organize', 'options': {
                'excludeByName': {'Time': True, 'Value': True, '__name__': True,
                                  'db': True, 'firmware_base': True,
                                  'firmware_image_name': True, 'firmware_subtarget': True,
                                  'firmware_release': True, 'firmware_target': True,
                                  'model': True, 'autoupdater': True, 'site': True,
                                  'is_gateway': True},
                'indexByName': {'domain': 0, 'hostname': 1, 'nodeid': 2},
                'renameByName': {'hostname': 'Instanz', 'nodeid': 'node_id',
                                 'domain': 'Domain'}}},
            {'id': 'sortBy', 'options': {'fields': {},
                                         'sort': [{'field': 'Domain', 'desc': False}]}},
        ],
        'options': {'showHeader': True},
        'fieldConfig': {'defaults': {'custom': {'align': 'auto'}}, 'overrides': []},
    },
    {
        'id': 101, 'title': 'Knoten an diesem Supernode', 'type': 'stat', 'datasource': QUELLE,
        'gridPos': {'h': 5, 'w': 7, 'x': 17, 'y': 0},
        'targets': [dict(ziel('count(%s)' % KANTE, 'Knoten', 'A'), instant=True, range=False)],
        'fieldConfig': {'defaults': {'decimals': 0, 'thresholds': {'mode': 'absolute', 'steps': [
            {'color': 'red', 'value': None}, {'color': 'green', 'value': 1}]}}, 'overrides': []},
        'options': {'colorMode': 'value', 'graphMode': 'area', 'textMode': 'auto',
                    'reduceOptions': {'calcs': ['lastNotNull'], 'fields': '', 'values': False}},
    },
]

SUPERNODE_PANELS = SUPERNODE_KOPF + [
    panel(1, 'Angebundene Knoten und Domains', [
        ziel('count(%s)' % KANTE, 'Knoten', 'A'),
        ziel('count(count by (nodeid) (last_over_time({__name__="node_load", %s}[15m])))' % SN,
             'Domains', 'B'),
    ], 0, 5, min_=0, abweichend=[linie_rechts('Domains')],
        beschreibung='Knoten mit einer Kante zu einer Instanz dieses Supernodes, und wie '
                     'viele Domains er gerade trägt (rechte Achse). Springt die Zahl der '
                     'Domains, sind Domains umgezogen.'),

    panel(2, 'Clients dahinter', [
        ziel(in_seinen_domains('last_over_time({__name__="node_clients.total", '
                               'is_gateway="false"}[15m])'),
             'laut respondd', 'A'),
        # Verbunden ueber die Domainnummer: die Instanz meldet als Domain
        # ffnefdNN oder, seit der Umstellung der Supernodes, den Code der
        # Knoten (dus-23_dusuks). max by entfernt doppelte Reihen nach einem
        # Wechsel.
        ziel('sum(label_replace(last_over_time(tt_clients[15m]),'
             ' "dnum", "$1", "domain", "([0-9]+)_.*")'
             ' * on(dnum) group_left() (max by (dnum) (label_replace('
             'last_over_time({__name__="node_load", %s}[15m]),'
             ' "dnum", "$1", "domain", "[^0-9]*([0-9]+).*")) * 0 + 1))' % SN,
             'laut Übersetzungstabelle', 'B'),
    ], 12, 5, min_=0,
        beschreibung='Clients in den Domains, die der Supernode gerade trägt, auf zwei '
                     'Wegen gezählt. respondd: Summe von clients.total aller Knoten und '
                     'UniFi-APs dieser Domains, die gerade antworten. Übersetzungstabelle: '
                     'jede Station der Domains, auch hinter stummen Knoten, noch ein paar '
                     'Minuten nach dem Abmelden. Bis 05.11.2026 zählte respondd nur Knoten '
                     'mit direkter Kante zum Supernode und lag deshalb weit darunter.'),

    panel(3, 'Verkehr des Supernodes', [
        ziel(summe('forward'), 'weitergereicht', 'A'),
        ziel(summe('rx'), 'empfangen', 'B'),
        ziel(summe('tx'), 'gesendet', 'C'),
        ziel(summe('mgmt_rx'), 'Management empfangen', 'D'),
        ziel(summe('mgmt_tx'), 'Management gesendet', 'E'),
    ], 0, 13, einheit='bps', min_=0,
        beschreibung='Summe über alle Domaininstanzen des Supernodes. Empfangen und '
                     'gesendet ist der Verkehr zwischen Mesh und Internet, weitergereicht '
                     'der zwischen Knoten über den Supernode.'),

    panel(4, 'Verkehr der Knoten in seinen Domains', [
        ziel(dahinter('rx'), 'empfangen', 'A'),
        ziel(dahinter('tx'), 'gesendet', 'B'),
        ziel(dahinter('mgmt_rx'), 'Management empfangen', 'C'),
        ziel(dahinter('mgmt_tx'), 'Management gesendet', 'D'),
    ], 12, 13, einheit='bps', min_=0,
        beschreibung='Summe über die Gluon-Knoten der Domains, die der Supernode gerade '
                     'trägt, aus deren Sicht. Empfangen der Knoten sollte etwa gesendet des '
                     'Supernodes sein; die Differenz ist Verkehr, der im Mesh bleibt.'),

    panel(5, 'Linkqualität zu den Knoten', [
        ziel('min(last_over_time({__name__="link_tq", %s}[15m]))' % SN_KANTE, 'schlechteste', 'A'),
        ziel('avg(last_over_time({__name__="link_tq", %s}[15m]))' % SN_KANTE, 'Mittel', 'B'),
    ], 0, 21, einheit='percent', min_=0,
        beschreibung='TQ über alle Kanten. Fällt das Minimum, hat ein Knoten eine schlechte Anbindung.'),

    panel(6, 'Last der Maschine', [
        ziel('max({__name__="node_load", %s})' % SN, 'loadavg', 'A'),
        ziel('max({__name__="node_proc.running", %s})' % SN, 'laufende Prozesse', 'B'),
    ], 12, 21, min_=0,
        beschreibung='Alle respondd-Instanzen eines Supernodes melden dieselben '
                     'Systemwerte der Maschine.'),

    panel(7, 'Speicher der Maschine', [
        ziel('max({__name__="node_memory.available", %s}) * 1024' % SN, 'verfügbar', 'A'),
        ziel('max({__name__="node_memory.total", %s}) * 1024' % SN, 'gesamt', 'B'),
    ], 0, 29, einheit='bytes', min_=0),

    panel(8, 'Laufzeit', [
        ziel('max({__name__="node_time.up", %s})' % SN, 'Laufzeit', 'A'),
    ], 12, 29, einheit='s',
        beschreibung='Ein Sprung nach unten ist ein Neustart der Maschine '
                     '(23.09.2026 um 22:42 alle sechs, wegen batman-adv 2026.3).'),

    panel(10, 'CPU der Maschine', [
        ziel(cpu_anteil(f), name, chr(ord('A') + i)) for i, (f, name) in enumerate(CPU_FELDER)
    ], 0, 37, w=24, einheit='percent', min_=0, stapeln=True, legende_rechts=True,
        beschreibung='Anteile der CPU-Zeit aus /proc/stat (statistics.stat, seit 21.11.2026), '
                     'gestapelt, ohne idle. steal ist Zeit, die der Hypervisor der VM '
                     'vorenthalten hat: Sie fehlt dem Supernode, ohne dass loadavg sie zeigt.'),

    {
        'id': 9, 'title': 'Knoten an diesem Supernode', 'type': 'table', 'datasource': QUELLE,
        'description': 'Momentaufnahme mit Linkqualität, absteigend nach TQ.',
        'gridPos': {'h': 10, 'w': 24, 'x': 0, 'y': 45},
        'targets': [dict(ziel(kurzname('last_over_time({__name__="link_tq", %s}[15m])'
                                       % SN_KANTE, 'source.hostname'),
                              '', 'A'), instant=True, range=False, format='table')],
        'transformations': [
            {'id': 'organize', 'options': {
                'excludeByName': {'Time': True, '__name__': True, 'db': True,
                                  'target.addr': True, 'target.id': True,
                                  'source.addr': True},
                # Das Unterscheidende zuerst, der volle Name dahinter
                'indexByName': {'kurz': 0, 'Value': 1, 'target.hostname': 2,
                                'source.hostname': 3, 'type': 4, 'source.id': 5},
                'renameByName': {'kurz': 'Knoten', 'source.hostname': 'voller Name',
                                 'source.id': 'node_id', 'target.hostname': 'Instanz',
                                 'type': 'Art', 'Value': 'TQ'}}},
            {'id': 'sortBy', 'options': {'fields': {},
                                         'sort': [{'field': 'TQ', 'desc': False}]}},
        ],
        'options': {'showHeader': True},
        'fieldConfig': {'defaults': {'custom': {'align': 'auto'}}, 'overrides': []},
    },
]


# --- Domains ----------------------------------------------------------------
# Eine Domain als Ganzes. Die Knotenmetriken tragen den gemeldeten site_code
# (nef-05_mon, dus-30_sol_EOL), die Werte aus der Uebersetzungstabelle den
# Domaincode (05_mon). Gemeinsam ist beiden die Nummer, also wird sie per
# label_replace herausgezogen und darueber verbunden.
#
# DNUM_KNOTEN steht oben bei "Domainnummer der Knoten".
DNUM_TT = ('label_replace(%s, "dnum", "$1", "domain", "([0-9]+)_.*")')


def dnum(ausdruck, tt=False):
    return (DNUM_TT if tt else DNUM_KNOTEN) % ausdruck


def in_domain(ausdruck):
    """Die Knotenreihen der Domain, ausgewaehlt ueber $domain."""
    return (dnum(ausdruck) + ' * on(dnum) group_left() ('
            + dnum('last_over_time(tt_clients{domain="$domain"}[15m])', tt=True)
            + ' * 0 + 1)')


def je_domain(ausdruck, art='sum'):
    """Summe (oder max, min ...) ueber die Knoten einer Domain."""
    return art + '(' + in_domain(ausdruck) + ')'


def dd_domain(schluessel):
    """Momentaufnahme eines ddhcpd-Wertes, je Knoten der Domain."""
    return 'last_over_time({__name__="node_nf.ddhcpd.%s"}[15m])' % schluessel


def dd_domain_summe(schluessel):
    """Summe ueber die Knoten, je Knoten einmal: nach einem Firmwarewechsel
    liefert ein Knoten 15 Minuten lang zwei Reihen (gesehen beim Ausrollen
    des RC am 27.11.2026: 30 gemeldete Bloecke bei 22 belegten)."""
    return 'sum(max by (nodeid) (' + in_domain(dd_domain(schluessel)) + '))'


DD_FREI_MEDIAN = ('quantile(0.5, max by (nodeid) ('
                  + in_domain(dd_domain('blocks.free')) + '))')


def dd_domain_stunde(schluessel):
    return je_domain('rate({__name__="node_nf.ddhcpd.%s"}[$__rate_interval])'
                     % schluessel) + ' * 3600'


DOMAIN_VARIABLEN = [
    {'name': 'domain', 'label': 'Domain', 'type': 'query', 'datasource': QUELLE,
     'query': {'qryType': 1, 'query': 'label_values(tt_clients, domain)',
               'refId': 'domain'},
     'definition': 'label_values(tt_clients, domain)',
     'refresh': 1, 'sort': 1, 'includeAll': False, 'multi': False,
     'current': {}, 'options': []},
]


# Datenraten ohne feste Nachkommastellen: Grafana waehlt dann selbst so viele,
# dass drei gueltige Ziffern stehen (1.03 Gb/s, 45.6 Mb/s, 110 Mb/s), gut
# 1 % Aufloesung. Mit decimals 0 stand "1 Gb/s" fuer alles von 0,5 bis 1,5
# (adorfer 28.09.2026: mindestens etwa 5 % Genauigkeit).
DATENRATEN = {'bps', 'Bps', 'binbps', 'binBps', 'KBs', 'Kbits', 'MBs', 'Mbits', 'GBs', 'Gbits'}


# Farbe der Kennzahlen. Ohne eigene Schwellen nimmt Grafana seine Vorgabe
# (gruen, ab 80 rot): dann standen 1026 Knoten online rot und 45 offline gruen
# da (28.09.2026). Deshalb immer eigene Schwellen: gruen, oder "text" fuer
# Zahlen, die weder gut noch schlecht sind; orange erst ab warnung.
def zahl(nr, titel, ausdruck, x, w=6, einheit='', beschreibung='', warnung=None, y=0,
         farbe='green', leer=''):
    feld = {'unit': einheit}
    if leer:
        feld['noValue'] = leer
    if einheit not in DATENRATEN:
        feld['decimals'] = 0
    stufen = [{'color': farbe, 'value': None}]
    if warnung is not None:
        stufen.append({'color': 'orange', 'value': warnung})
    feld['thresholds'] = {'mode': 'absolute', 'steps': stufen}
    return {
        'id': nr, 'title': titel, 'type': 'stat', 'datasource': QUELLE,
        'description': beschreibung,
        'gridPos': {'h': 5, 'w': w, 'x': x, 'y': y},
        'targets': [dict(ziel(ausdruck, '', 'A'), instant=True, range=False)],
        'fieldConfig': {'defaults': feld, 'overrides': []},
        'options': {'colorMode': 'value', 'graphMode': 'area', 'textMode': 'auto',
                    'reduceOptions': {'calcs': ['lastNotNull'], 'fields': '', 'values': False}},
    }


DOMAIN_PANELS = [
    zahl(100, 'Knoten im Mesh', 'last_over_time(tt_im_mesh{domain="$domain"}[15m])', 0,
         beschreibung='Verschiedene Knoten, die batman in dieser Domain kennt.'),
    zahl(101, 'Dunkle Knoten', 'last_over_time(tt_dunkel{domain="$domain"}[15m])', 6,
         warnung=1,
         beschreibung='Im Mesh sichtbar, aber keiner Karte zuzuordnen: batman-Knoten, '
                      'deren respondd nicht antwortet. Ein Knoten dieser Art steckt '
                      'seit dem 23.09.2026 in jeder Domain (02:a5:a7:99:f0:fa, '
                      'antwortet weder auf respondd noch auf ping).'),
    zahl(102, 'Clients laut Tabelle', 'last_over_time(tt_clients{domain="$domain"}[15m])', 12,
         beschreibung='Stationen in der Übersetzungstabelle, ohne die Knoten selbst.'),
    zahl(103, 'Clients laut respondd',
         je_domain('last_over_time({__name__="node_clients.total"}[15m])'), 18,
         beschreibung='Summe über die Knoten, die gerade geantwortet haben.'),

    panel(1, 'Clients', [
        ziel('last_over_time(tt_clients{domain="$domain"}[15m])', 'Übersetzungstabelle', 'A'),
        ziel(je_domain('last_over_time({__name__="node_clients.total"}[15m])'), 'respondd', 'B'),
    ], 0, 5, min_=0,
        beschreibung='Obergrenze und Untergrenze. Die Tabelle hält Stationen noch einige '
                     'Minuten nach dem Abmelden, respondd verfehlt alles hinter stummen Knoten.'),

    panel(2, 'Knoten', [
        ziel('last_over_time(tt_im_mesh{domain="$domain"}[15m])', 'im Mesh', 'A'),
        ziel('last_over_time(tt_dunkel{domain="$domain"}[15m])', 'dunkel', 'B'),
        ziel('last_over_time(tt_originatoren{domain="$domain"}[15m])', 'Originatoren', 'C'),
    ], 12, 5, min_=0,
        beschreibung='Originatoren sind mehr als Knoten: jede Mesh-Schnittstelle zählt '
                     'einzeln, im Schnitt etwa doppelt.'),

    panel(3, 'Verkehr der Domain', [
        ziel(je_domain('rate({__name__="node_traffic.rx.bytes"}[$__rate_interval])') + ' * 8',
             'empfangen', 'A'),
        ziel(je_domain('rate({__name__="node_traffic.tx.bytes"}[$__rate_interval])') + ' * 8',
             'gesendet', 'B'),
        ziel(je_domain('rate({__name__="node_traffic.mgmt_rx.bytes"}[$__rate_interval])') + ' * 8',
             'Management empfangen', 'C'),
        ziel(je_domain('rate({__name__="node_traffic.mgmt_tx.bytes"}[$__rate_interval])') + ' * 8',
             'Management gesendet', 'D'),
    ], 0, 13, einheit='bps', min_=0,
        beschreibung='Summe über alle Knoten der Domain, aus deren Sicht. Alle Beträge '
                     'positiv; Management ist der batman-eigene Verkehr.'),

    panel(4, 'Datenmenge je Tag', [
        ziel(je_domain('increase({__name__="node_traffic.rx.bytes"}[1d])'), 'empfangen', 'A', '1d'),
        ziel(je_domain('increase({__name__="node_traffic.tx.bytes"}[1d])'), 'gesendet', 'B', '1d'),
    ], 12, 13, einheit='bytes', min_=0, balken=True, stapeln=True),

    panel(5, 'Knoten mit wenig freiem Speicher', [
        ziel('count(' + dnum('last_over_time({__name__="node_memory.available"}[15m]) < 10000')
             + ' * on(dnum) group_left() ('
             + dnum('last_over_time(tt_clients{domain="$domain"}[15m])', tt=True) + ' * 0 + 1))',
             'unter 10 MB', 'A'),
    ], 0, 21, min_=0,
        beschreibung='Kandidaten für den Austausch, unabhängig vom Gerätetyp.'),

    panel(6, 'Laufzeit der Knoten', [
        ziel('min(' + dnum('last_over_time({__name__="node_time.up"}[15m])')
             + ' * on(dnum) group_left() ('
             + dnum('last_over_time(tt_clients{domain="$domain"}[15m])', tt=True) + ' * 0 + 1))',
             'kürzeste', 'A'),
        ziel('avg(' + dnum('last_over_time({__name__="node_time.up"}[15m])')
             + ' * on(dnum) group_left() ('
             + dnum('last_over_time(tt_clients{domain="$domain"}[15m])', tt=True) + ' * 0 + 1))',
             'im Mittel', 'B'),
    ], 12, 21, einheit='s', min_=0,
        beschreibung='Fällt die kürzeste Laufzeit ständig, startet dort etwas immer wieder neu.'),

    # Die Blocktabelle kennt jeder Knoten der Domain, aber aus seiner Sicht.
    # Die Packages-Session riet zu max (der optimistischste Knoten). Ein
    # gerade gestarteter Knoten sieht aber kurz fast alles frei: am
    # 27.11.2026 sprang max in 21_dias von 490 auf 511, "belegt" fiel auf 0.
    # Der Median bleibt ruhig (486 bis 496 ueber einen Tag).
    panel(7, 'ddhcpd: Blöcke und Leases', [
        ziel(DD_FREI_MEDIAN, 'Blöcke frei', 'A'),
        ziel(je_domain(dd_domain('blocks.total'), 'max') + ' - ' + DD_FREI_MEDIAN,
             'Blöcke belegt', 'B'),
        ziel(dd_domain_summe('blocks.ours'), 'davon gemeldet', 'C'),
        ziel(dd_domain_summe('leases.leased'), 'Leases vergeben', 'D'),
        ziel(dd_domain_summe('leases.away'), 'davon Client woanders', 'E'),
        ziel('count(count by (nodeid) (' + in_domain(dd_domain('running') + ' == 1') + '))',
             'Knoten mit ddhcpd', 'F'),
    ], 0, 29, min_=0, abweichend=[achse_rechts('Blöcke frei')],
        beschreibung='Verteilter DHCP (ddhcpd), nur Knoten mit dem Paket '
                     'neanderfunk-ddhcpd. Blöcke frei (Achse rechts): Median über die '
                     'Knoten; ein gerade gestarteter Knoten sieht kurz fast alles frei. '
                     'Bei 0 ist der Pool leer. '
                     'Liegt "davon gemeldet" unter "belegt", gehören die übrigen Blöcke '
                     'Knoten, die nichts melden (alte Firmware), oder es sind Ansprüche, '
                     'die noch nicht abgelaufen sind (300 s). "Client woanders": Lease '
                     'eines Knotens, deren Client gerade an einem anderen hängt.'),

    panel(8, 'ddhcpd: Anfragen je Stunde', [
        ziel(dd_domain_stunde('roaming.in'), 'Verlängerungen weitergeleitet', 'A'),
        ziel(dd_domain_stunde('dhcp.ack'), 'ACK an Clients', 'B'),
        ziel(dd_domain_stunde('dhcp.nak'), 'NAK an Clients', 'C'),
        ziel(dd_domain_stunde('roaming.nak_received'), 'vom Eigner abgelehnt', 'D'),
        ziel(dd_domain_stunde('conflicts.lost'), 'Konflikte verloren', 'E'),
    ], 12, 29, einheit=JE_STUNDE, min_=0,
        beschreibung='Summe über die Knoten der Domain. Weitergeleitet: Verlängerung '
                     'einer Adresse aus dem Block eines anderen Knotens, einmal je '
                     'Verlängerung; das misst, wie viel Roaming es gibt, zählt aber keine '
                     'Wechsel. NAK an Clients ist normales Rauschen. Konflikte entstehen, '
                     'wenn die Domain in Inseln zerfiel und wieder zusammenwächst.'),
]


DOMAIN = {
    'uid': 'nf-domain',
    'title': 'Domain',
    'description': 'Eine Domain als Ganzes: Clients aus zwei Quellen, Knoten im '
                   'Mesh, dunkle Knoten, Verkehr.',
    'tags': ['neanderfunk'],
    'timezone': 'browser',
    'schemaVersion': 39,
    'version': 1,
    'refresh': '5m',
    'time': {'from': 'now-7d', 'to': 'now'},
    'templating': {'list': DOMAIN_VARIABLEN},
    'panels': DOMAIN_PANELS,
    'editable': False,
    'graphTooltip': 1,
    'links': [{'type': 'dashboards', 'tags': ['neanderfunk'], 'title': 'Weitere',
               'asDropdown': True, 'icon': 'external link', 'includeVars': False,
               'keepTime': True, 'targetBlank': False}],
}


# --- Community ----------------------------------------------------------------
# Die Gesamtsicht (adorfer 25.09.2026, Vorbild die "Global"-Seite der alten
# Karte): grosse Zahlen fuer das, was jetzt gilt, Verlaeufe fuer das, woran
# man einen Trend sieht, etwa das Ausrollen einer Firmware oder den Austausch
# alter Hardware.
#
# Gezaehlt wird aus den Knotenmetriken und nicht aus yanics fertigen Zaehlern
# (firmware_count, model_count): die mischen Gluon-Knoten, UniFi-APs und
# Supernodes. Hier stehen die drei Arten getrennt.
#
# Verkehr nur ueber die Gluon-Knoten: was ein AP uebertraegt, laeuft auch ueber
# das LAN seines Routers, und die Gateways sehen alles noch einmal.
#
# $domain waehlt Domains aus (mehrere, oder alle), als Domaincode (05_mon).
# Zwei Wege fuehren in die Auswahl: Knoten mit einer Firmware je Domain und
# UniFi-APs tragen den site_code (nef-05_mon, lvrso-35_lvrso_EOL), darin steckt
# der Domaincode. Knoten mit Multidomain-Firmware melden als site nur "ffnef";
# sie zaehlen in der Domain, in der sie gerade funken, und die steht im Label
# domain (adorfer 27.11.2026). Ein Selektor bekommt deshalb zwei or-Zweige,
# jeder mit allen uebrigen Filtern (MetricsQL: {a, b or a, c}). Bei "All"
# passt der erste Zweig auf alles, der zweite liefert nur dieselben Reihen.
FENSTER = '[10m]'   # yanic fragt alle 5 Minuten


class Oder(tuple):
    """Filter, von denen einer passen muss, je einer ein or-Zweig."""


AUSWAHL = Oder(('site=~".*(${domain:regex}).*"',
                'site="%s", domain=~"${domain:regex}"' % MULTIDOMAIN_SITE))
GLUON = ('firmware_base=~"gluon.*"', AUSWAHL)
UNIFI = ('firmware_base="UniFi"', AUSWAHL)
# Gluon-Knoten und APs; ohne die Supernodes, die ihre Clients nicht kennen
CLIENTS = ('is_gateway="false"', AUSWAHL)
GATEWAY = 'is_gateway="true"'


def reihen(metrik, filter_):
    """Selektor {__name__="metrik", ...}. filter_: ein Filter (Text oder
    Oder) oder ein Tupel davon; jede Oder-Gruppe vervielfacht die Zweige."""
    teile = (filter_,) if isinstance(filter_, (str, Oder)) else filter_
    zweige = ['__name__="%s"' % metrik]
    for teil in teile:
        wahl = teil if isinstance(teil, Oder) else (teil,)
        zweige = [z + ', ' + w for z in zweige for w in wahl]
    return '{' + ' or '.join(zweige) + '}'


def jetzt(metrik, filter_):
    return 'last_over_time(%s%s)' % (reihen(metrik, filter_), FENSTER)


def knoten(filter_):
    """Knoten, die gerade antworten, je Knoten einmal (ein Firmwarewechsel
    macht für ein paar Minuten zwei Reihen daraus)."""
    return 'count(count by (nodeid) (%s))' % jetzt('node_load', filter_)


def verteilung(label, filter_, leer='unbekannt'):
    return ('label_replace(count by (%s) (%s), "%s", "%s", "%s", "")'
            % (label, jetzt('node_load', filter_), label, leer, label))


def supernodes():
    """Supernodes selbst, nicht ihre Instanzen: je Domain läuft auf einem
    Supernode eine Instanz, Hostname <supernode>_<domain_code>."""
    return ('count(count by (supernode) (label_replace(%s, "supernode", "$1", '
            '"hostname", "([^_]+)_.*")))' % jetzt('node_load', GATEWAY))


def je_supernode():
    """rx+tx der Gateway-Instanzen, je Supernode summiert. Den Supernode
    traegt der Hostname vorn (<supernode>_<domain_code>); rate() wirft den
    Metriknamen weg, danach passen rx und tx Punkt fuer Punkt zusammen."""
    return ('sum by (supernode) (label_replace('
            'rate({__name__="node_traffic.rx.bytes", %(gw)s}[$__rate_interval]) + '
            'rate({__name__="node_traffic.tx.bytes", %(gw)s}[$__rate_interval]), '
            '"supernode", "$1", "hostname", "([a-z0-9]+)[_-].*"))' % {'gw': GATEWAY})


def verkehr(richtung):
    return ('sum(rate(%s[$__rate_interval])) * 8'
            % reihen('node_traffic.%s.bytes' % richtung, GLUON))


COMMUNITY_VARIABLEN = [
    {'name': 'domain', 'label': 'Domain', 'type': 'query', 'datasource': QUELLE,
     'query': {'qryType': 1, 'query': 'label_values(tt_clients, domain)',
               'refId': 'domain'},
     'definition': 'label_values(tt_clients, domain)',
     'refresh': 1, 'sort': 1, 'includeAll': True, 'allValue': '.*', 'multi': True,
     'current': {'selected': True, 'text': ['All'], 'value': ['$__all']},
     'options': []},
]

TAG = 86400
# Grafanas Einheit 'd' schreibt auch in der deutschen Oberflaeche "days";
# ein eigenes Suffix bleibt deutsch.
TAGE = 'suffix: Tage'

# Domainhelper (statistics.neanderfunk.domainhelper, yanic-Fork dab4259).
# from/to/peer_domain/follow_domain sind Domaincodes (21_dias), anders als
# site. Die Reihen gibt es nur, solange ein Knoten den Teil meldet.
DH_FENSTER = '[30d]'
DH_M = 'nf_domainhelper_last_switch_time'
# Eine Zeile je Knoten (adorfer 18.12.2026, mit Packages abgestimmt): der
# juengste Wechsel aus 30 Tagen, gruppiert nur nach nodeid/from/to/how, damit
# ein Umbenennen nach dem Wechsel keine zweite Zeile macht. Name und Domain
# kommen aus der juengsten Reihe des Knotens.
DH_SW = ('(max by (nodeid, from, to, how, via) (last_over_time({__name__="%(m)s", from=~"${domain:regex}"}%(f)s)) or '
         'max by (nodeid, from, to, how, via) (last_over_time({__name__="%(m)s", to=~"${domain:regex}"}%(f)s)))'
         % {'m': DH_M, 'f': DH_FENSTER})
DH_A = 'topk by (nodeid) (1, %s)' % DH_SW
# Erster Zeitpunkt, zu dem die Karte den Wechsel kennt. 90 Tage zurueck,
# damit ein Wechsel vom Rand des 30-Tage-Fensters nicht zu jung aussieht.
DH_TF = 'min by (nodeid, from, to, how) (tfirst_over_time({__name__="%s"}[90d]))' % DH_M
# Zweite Quelle: Manifest-Eintraege des Ortungsdienstes (locator/manifest.py).
# So erscheinen auch Knoten, die nach dem Verschieben nie wieder gemeldet haben.
DH_L = 'max by (nodeid) (last_over_time(nf_locator_ziel{ziel=~"${domain:regex}"}%s))' % DH_FENSTER
DH_ALLE = '(%s or %s)' % (DH_A, DH_L)
# Knotenzeit vor dem 01.11.2026 oder mehr als eine Stunde nach "gesehen":
# Die Uhr war beim Wechsel nicht gestellt (kein NTP). Bei island erwartbar.
DH_UHR_AB = 1793487600
DH_ZUERST = DH_A + ' * 1000'
DH_ABFRAGEN = [
    ('A', DH_ZUERST),
    ('B', '(max by (nodeid) (%s and on (nodeid, from, to, how) %s) or (%s unless on (nodeid) %s)) * 1000'
          % (DH_TF, DH_A, DH_L, DH_A)),
    ('C', 'max by (nodeid) ((%s >= bool %d) * on (nodeid, from, to, how) (%s <= bool on (nodeid, from, to, how) '
          '(%s + 3600)))' % (DH_A, DH_UHR_AB, DH_A, DH_TF)),
    ('D', 'max by (nodeid) (tlast_over_time(node_time.up%s)) * 1000 and on (nodeid) %s' % (DH_FENSTER, DH_ALLE)),
    ('E', '(max by (nodeid) ((time() - tlast_over_time(node_time.up%s)) < bool 900)) and on (nodeid) %s'
          % (DH_FENSTER, DH_ALLE)),
    ('F', kurzname('max by (nodeid, hostname, domain) (topk by (nodeid) (1, tlast_over_time(node_time.up%s)) '
                   'and on (nodeid) %s)' % (DH_FENSTER, DH_ALLE))),
    ('G', 'max by (nodeid, ziel, weg) (last_over_time(nf_locator_ziel{ziel=~"${domain:regex}"}%s)) * 1000'
          % DH_FENSTER),
    # Was der Knoten selbst meldet (nodeinfo.software.nodeplacer, yanic-Fork
    # 8544a92): Ziel und Zeitpunkt des zuletzt gelesenen Manifests, Versuche.
    # Steht er noch in 25_hvb und hat Versuche, steckt er im Wechsel fest.
    ('H', 'max by (nodeid, target) (last_over_time(nf_nodeplacer_last_manifest_date%s)) * 1000 '
          'and on (nodeid) %s' % (DH_FENSTER, DH_ALLE)),
    ('I', 'max by (nodeid) (last_over_time(nf_nodeplacer_attempts%s)) and on (nodeid) %s'
          % (DH_FENSTER, DH_ALLE)),
]
DH_SPALTEN = {'kurz': 'Knoten', 'from': 'von', 'to': 'nach', 'how': 'wodurch', 'via': 'über',
              'ziel': 'Ortung: Ziel', 'weg': 'Ortung: Weg', 'target': 'Manifest: Ziel',
              'Value #H': 'Manifest gelesen', 'Value #I': 'Manifest: Versuche', 'Value #B': 'gesehen',
              'Value #E': 'online', 'Value #D': 'zuletzt gesehen', 'domain': 'jetzt in Domain',
              'Value #A': 'Knotenzeit', 'Value #C': 'Uhr gestellt', 'Value #G': 'Ortung: Meldung',
              'hostname': 'voller Name', 'nodeid': 'node_id'}
DH_BREITE = {'Knoten': 170, 'von': 80, 'nach': 85, 'wodurch': 215, 'über': 110, 'Ortung: Ziel': 95,
             'Ortung: Weg': 165, 'Manifest: Ziel': 110, 'Manifest gelesen': 150, 'Manifest: Versuche': 130, 'gesehen': 150, 'online': 60, 'zuletzt gesehen': 150,
             'jetzt in Domain': 110, 'Knotenzeit': 150, 'Uhr gestellt': 95, 'Ortung: Meldung': 150}
DH_WODURCH = {
    'follow-R1': 'follow R1 (Kabel)', 'follow-R2': 'follow R2 (fremde Gateways)',
    'island': 'island (Insel)', 'lan_switch': 'lan_switch (Kabel aus 25_hvb)',
    'nodeplacer': 'nodeplacer (Mapserver)'}
DH_LEGENDE = """**Wodurch**

- **follow R1 (Kabel):** Am Kabel hängt ein Knoten einer anderen Domain mit eigenem VPN, ein Gateway der eigenen Domain kommt höchstens über WLAN. Nach 60 min wechselt der Knoten in dessen Domain.
- **follow R2 (fremde Gateways):** Es sind nur Gateways einer anderen Domain zu sehen, meist per WLAN hinter einem R1-Knoten. Wechsel nach 60 min, wenn der Supernode die Domain bestätigt.
- **island (Insel):** Lange kein Gateway, der Knoten sucht sich per WLAN ein Netz.
- **lan_switch:** Ein Knoten aus 25_hvb hängt am Kabel eines anderen und übernimmt sofort dessen Domain.
- **nodeplacer (Mapserver):** Die Entscheidung des Ortungsdienstes auf dem Kartenserver, nur für Knoten aus 25_hvb (andere verschiebt er nie). Der Weg steht unter Ortung: Mesh in Reichweite, Koordinaten, WLAN-Ortung, schwaches Mesh (E14) oder von Hand.
- **noch nicht gewechselt:** Der Ortungsdienst hat ein Ziel ins Manifest gestellt, der Knoten hat seitdem nicht aus der neuen Domain gemeldet (offline, oder er hat das Manifest noch nicht abgeholt).
- **über:** die Schnittstelle, über die der Wechsel kam (ab domainhelper 0.17): br-wan, br-mesh_other, eth… = Kabel, mesh0/mesh1 = WLAN. Leer bei nodeplacer und älterer Firmware.

**Manifest** (was der Knoten selbst meldet)

- **Manifest: Ziel / gelesen / Versuche:** Ziel und Zeitpunkt des zuletzt gelesenen nodeplacer-Manifests und die Zahl der Versuche (höchstens 3 in 7 Tagen). Steht ein Knoten noch in 25_hvb und hat ein Ziel mit Versuchen, **steckt er im Wechsel fest**. Nach dem Wechsel und Neustart meldet er das nicht mehr, es bleibt der letzte Stand.

**Zeiten**

- **Knotenzeit:** die Uhr des Knotens beim Wechsel. **Uhr gestellt = nein** heißt, er hatte noch kein NTP (bei island erwartbar, sonst ein Befund).
- **gesehen:** wann die Karte den Wechsel zuerst kannte; sortiert wird danach. Bei Knoten, die nur der Ortungsdienst kennt, die Meldung, auf der seine Entscheidung beruht.
- **online / zuletzt gesehen / jetzt in Domain:** Stand der Karte. Wer verschoben wurde und seitdem nicht mehr auftaucht, steht hier mit online = nein.
"""

# Domain-Bruecken am Kabel ("Domain-Kurzschluss") mit Verlauf, getrennt von
# den Umzuegen (adorfer 18.12.2026: dort ist die History interessant). Eine
# Zeile je Knoten, Nachbar und Port; Zustand und Hinweis aus der juengsten
# Reihe. Alle Abfragen tragen dieselben Labels, Grafana fuehrt sie per merge
# zusammen. group_left (), damit "on" die uebrigen Labels nicht verwirft.
#
# Nur echte Domain-Bruecken (adorfer 18.12.2026): wo sich potentiell zwei
# Supernodes sehen, also beide Seiten einen Uplink haben. Raus fallen
# ohne_vpn (dieser Knoten ohne eigenes VPN, der R1-Fall, er folgt)
# gegenseite_ohne_uplink (der Nachbar folgt) und neu (noch nicht bewertet).
# locate und abgeschaltet prueft cmd_bridge.sh vor der VPN-Frage; ob dort
# beide Seiten versorgt sind, ist offen, sie bleiben als potentielle drin.
BR_M = 'nf_domainhelper_bridge_age'
BR_K = 'nodeid, peer_domain, peer_node, where'
BR_L = BR_K + ', hostname, domain, state, note'
# Ab domainhelper 0.17 melden die Knoten own_vpn/peer_uplink; ist einer davon
# false, ist die Bruecke nicht echt, auch bei locate und abgeschaltet.
BR_ECHT = 'note!~"ohne_vpn|gegenseite_ohne_uplink|neu", own_vpn!="false", peer_uplink!="false"'


def br_roll(fn):
    return ('(%(fn)s({__name__="%(m)s", %(e)s, domain=~"${domain:regex}"}%(f)s) or '
            '%(fn)s({__name__="%(m)s", %(e)s, peer_domain=~"${domain:regex}"}%(f)s))'
            % {'fn': fn, 'm': BR_M, 'e': BR_ECHT, 'f': DH_FENSTER})


BR_B = 'topk by (%s) (1, %s)' % (BR_K, br_roll('tlast_over_time'))
BR_ABFRAGEN = [
    ('A', 'max by (%s) (%s) * 1000' % (BR_L, BR_B)),
    ('B', 'max by (%s) ((%s * 0 + 1) * on (%s) group_left () min by (%s) (%s)) * 1000'
          % (BR_L, BR_B, BR_K, BR_K, br_roll('tfirst_over_time'))),
    ('C', 'max by (%s) ((time() - %s) < bool 900)' % (BR_L, BR_B)),
    ('D', 'max by (%s) (((%s * 0 + 1) * on (%s) group_left () (max by (%s) (count_over_time('
          '{__name__="%s", state="cut"}%s)) > bool 0)) or (%s * 0))'
          % (BR_L, BR_B, BR_K, BR_K, BR_M, DH_FENSTER, BR_B)),
]
BR_SPALTEN = {'kurz': 'Knoten', 'domain': 'Domain', 'peer_domain': 'Nachbar-Domain', 'where': 'Port',
              'state': 'Zustand', 'note': 'Hinweis', 'Value #D': 'getrennt in 30 Tagen',
              'Value #B': 'zuerst gesehen', 'Value #A': 'zuletzt gesehen', 'Value #C': 'jetzt aktiv',
              'peer_node': 'Nachbar (node_id)', 'hostname': 'voller Name', 'nodeid': 'node_id'}
BR_BREITE = {'Knoten': 170, 'Domain': 90, 'Nachbar-Domain': 115, 'Port': 115, 'Zustand': 130,
             'Hinweis': 200, 'getrennt in 30 Tagen': 145, 'zuerst gesehen': 150,
             'zuletzt gesehen': 150, 'jetzt aktiv': 90, 'Nachbar (node_id)': 130}
BR_ZUSTAND = {'bridge': 'verbunden (bridge)', 'cut': 'getrennt (cut)'}
BR_HINWEIS = {'neu': 'neu, Frist läuft', 'ohne_vpn': 'ohne eigenes VPN',
              'gegenseite_ohne_uplink': 'Gegenseite ohne Uplink', 'eigene_am_lan': 'eigene Domain am LAN',
              'keine_schnittstelle': 'keine Schnittstelle', 'locate': 'Domain mit Ortung',
              'abgeschaltet': 'Trennen abgeschaltet'}
BR_LEGENDE = """**Domain-Brücke** (Domain-Kurzschluss): Am Kabel hängt ein Knoten einer anderen Domain, die batman-Wolken verschmelzen. **Hier stehen nur echte:** beide Seiten haben einen Uplink, zwei Supernodes sehen sich potentiell. Nicht hier, weil harmlos und in „Wohin sind Knoten umgezogen?“ sichtbar: Knoten ohne eigenes VPN (sie folgen per R1) und Nachbarn ohne Uplink (sie folgen uns). Den Momentstand aller Brücken zeigt „Domainhelper gerade aktiv“.

**Zustand**

- **verbunden (bridge):** erkannt, der Knoten trennt nicht. Der Grund steht im Hinweis.
- **getrennt (cut):** batman am Port verworfen, bis zum nächsten Neustart. Nur wenn dieser Knoten eigenes VPN hat und die Gegenseite einen Uplink. Wechselt der Nachbar herüber, wird sofort wieder verbunden. Gegen 25_hvb wird nie getrennt.

**Hinweis**

- **eigene Domain am LAN:** ohne Port-Isolation (swconfig) hängen am selben LAN auch Knoten der eigenen Domain.
- **keine Schnittstelle:** weder Bridge noch gluon_wired-Interface zum Port, Trennen technisch nicht möglich.
- **Domain mit Ortung** (25_hvb, lan_switch schaltet um) und **Trennen abgeschaltet** (uci): Mit Firmware vor domainhelper 0.17 prüft der Knoten hier die Uplinks nicht, die Brücke ist also nur potentiell echt. Ab 0.17 meldet er beide Uplinks, nicht echte fallen dann heraus.

**Fremde Gateways an Supernodes** (Tabelle darunter): dieselbe Frage von der anderen Seite. Sieht eine Supernode-Instanz Gateways einer anderen Domain, gibt es irgendwo eine Brücke, auch hinter Knoten ohne domainhelper (alte Firmware, Offloader, fremde Switches).

**getrennt in 30 Tagen:** ob es im Zeitraum mindestens einmal einen cut gab. **jetzt aktiv:** die Brücke wird gerade gemeldet.
"""


def dh_teil(metrik, art, labels):
    return ('label_replace(max by (nodeid, hostname, %s) (%s), '
            '"art", "%s", "", "")' % (labels, jetzt(metrik, AUSWAHL), art))


DH_AKTIV = kurzname(' or '.join([
    dh_teil('nf_domainhelper_bridge_age', 'Brücke', 'state, where, peer_domain, peer_node, note'),
    dh_teil('nf_domainhelper_follow_age', 'follow', 'follow_domain, rule'),
    dh_teil('nf_domainhelper_island_age', 'Insel', 'site'),
]))


def tabelle(nr, titel, ausdruck, x, y, w=24, h=8, beschreibung='', spalten=None,
            sortieren=None, einheit_wert=''):
    """Momentaufnahme als Tabelle. spalten: Label -> Ueberschrift, in dieser
    Reihenfolge; alle anderen Labels fallen weg."""
    spalten = spalten or {}
    return {
        'id': nr, 'title': titel, 'type': 'table', 'datasource': QUELLE,
        'description': beschreibung,
        'gridPos': {'h': h, 'w': w, 'x': x, 'y': y},
        'targets': [dict(ziel(ausdruck, '', 'A'), instant=True, range=False, format='table')],
        'transformations': [
            {'id': 'filterFieldsByName', 'options': {'include': {'names': list(spalten)}}},
            {'id': 'organize', 'options': {
                'indexByName': {k: i for i, k in enumerate(spalten)},
                'renameByName': spalten}},
        ] + ([{'id': 'sortBy', 'options': {'fields': {}, 'sort': [
            {'field': sortieren, 'desc': sortieren == 'Zeit'}]}}] if sortieren else []),
        'options': {'showHeader': True},
        # Die Einheit nur an Zahlenspalten. In defaults gilt sie fuer alle
        # Felder, auch fuer die Labelspalten: mit dateTimeAsIso stand dann
        # in Knoten, von, nach und wodurch nur NaN (bis 18.12.2026).
        'fieldConfig': {'defaults': {'custom': {'align': 'auto', 'filterable': True}},
                        'overrides': [{'matcher': {'id': 'byType', 'options': 'number'},
                                       'properties': [{'id': 'unit', 'value': einheit_wert}]}]
                        if einheit_wert else []},
    }


def umzuege(nr, x, y, w, h):
    """Wohin sind Knoten umgezogen? Mehrere Abfragen, je eine Zeile je node_id,
    zusammengefuehrt ueber das Feld nodeid."""
    zeiten = ['Knotenzeit', 'gesehen', 'zuletzt gesehen', 'Ortung: Meldung', 'Manifest gelesen']
    janein = [{'type': 'value', 'options': {'0': {'text': 'nein', 'color': 'orange'},
                                            '1': {'text': 'ja', 'color': 'green'}}}]
    ueber = [{'matcher': {'id': 'byName', 'options': n},
              'properties': [{'id': 'unit', 'value': 'dateTimeAsIso'}]} for n in zeiten]
    ueber += [{'matcher': {'id': 'byName', 'options': n},
               'properties': [{'id': 'mappings', 'value': janein},
                              {'id': 'custom.cellOptions', 'value': {'type': 'color-text'}}]}
              for n in ('Uhr gestellt', 'online')]
    ueber.append({'matcher': {'id': 'byName', 'options': 'wodurch'},
                  'properties': [{'id': 'mappings', 'value': [
                      {'type': 'value', 'options': {k: {'text': v} for k, v in DH_WODURCH.items()}},
                      {'type': 'special', 'options': {'match': 'null+nan',
                                                      'result': {'text': 'noch nicht gewechselt'}}},
                      {'type': 'special', 'options': {'match': 'empty',
                                                      'result': {'text': 'noch nicht gewechselt'}}}]}]})
    ueber += [{'matcher': {'id': 'byName', 'options': n},
               'properties': [{'id': 'custom.width', 'value': b}]} for n, b in DH_BREITE.items()]
    return {
        'id': nr, 'title': 'Wohin sind Knoten umgezogen?', 'type': 'table', 'datasource': QUELLE,
        'description': 'Letzter automatischer Domainwechsel je Knoten aus den letzten 30 Tagen '
                       '(neanderfunk-domainhelper, im Flash gemerkt), dazu Knoten, die der '
                       'Ortungsdienst aus 25_hvb verschoben hat, auch wenn sie danach nie wieder '
                       'gemeldet haben. Gefiltert wird über von, nach oder Ortungsziel. '
                       'Erklärung der Spalten rechts daneben.',
        'gridPos': {'h': h, 'w': w, 'x': x, 'y': y},
        'targets': [dict(ziel(a, '', r), instant=True, range=False, format='table')
                    for r, a in DH_ABFRAGEN],
        'transformations': [
            {'id': 'joinByField', 'options': {'byField': 'nodeid', 'mode': 'outer'}},
            {'id': 'filterFieldsByName', 'options': {'include': {'names': list(DH_SPALTEN)}}},
            {'id': 'organize', 'options': {
                'indexByName': {k: i for i, k in enumerate(DH_SPALTEN)},
                'renameByName': DH_SPALTEN}},
            {'id': 'sortBy', 'options': {'fields': {}, 'sort': [{'field': 'gesehen', 'desc': True}]}},
        ],
        'options': {'showHeader': True},
        'fieldConfig': {'defaults': {'custom': {'align': 'auto', 'filterable': True}}, 'overrides': ueber},
    }


def bruecken(nr, x, y, w, h):
    """Domain-Bruecken am Kabel mit Verlauf (30 Tage)."""
    janein = [{'type': 'value', 'options': {'0': {'text': 'nein', 'color': 'text'},
                                            '1': {'text': 'ja', 'color': 'orange'}}}]
    ueber = [{'matcher': {'id': 'byName', 'options': n},
              'properties': [{'id': 'unit', 'value': 'dateTimeAsIso'}]}
             for n in ('zuerst gesehen', 'zuletzt gesehen')]
    ueber += [{'matcher': {'id': 'byName', 'options': n},
               'properties': [{'id': 'mappings', 'value': janein},
                              {'id': 'custom.cellOptions', 'value': {'type': 'color-text'}}]}
              for n in ('getrennt in 30 Tagen', 'jetzt aktiv')]
    ueber += [{'matcher': {'id': 'byName', 'options': n},
               'properties': [{'id': 'mappings', 'value': [{'type': 'value', 'options': {
                   k: {'text': v} for k, v in t.items()}}]}]}
              for n, t in (('Zustand', BR_ZUSTAND), ('Hinweis', BR_HINWEIS))]
    ueber += [{'matcher': {'id': 'byName', 'options': n},
               'properties': [{'id': 'custom.width', 'value': b}]} for n, b in BR_BREITE.items()]
    return {
        'id': nr, 'title': 'Echte Domain-Brücken am Kabel (30 Tage)', 'type': 'table', 'datasource': QUELLE,
        'description': 'Domain-Kurzschlüsse am Kabel laut neanderfunk-domainhelper (bridge), nur '
                       'wo beide Seiten einen Uplink haben, mit Verlauf: eine Zeile je Knoten, '
                       'Nachbar und Port, Zustand und Hinweis aus der jüngsten Meldung. Daten ab '
                       '24.11.2026. Gefiltert wird über die eigene oder die Nachbar-Domain. '
                       'Erklärung rechts daneben.',
        'gridPos': {'h': h, 'w': w, 'x': x, 'y': y},
        'targets': [dict(ziel(a, '', r), instant=True, range=False, format='table')
                    for r, a in [(r, kurzname(a) if r == 'A' else a) for r, a in BR_ABFRAGEN]],
        'transformations': [
            {'id': 'merge', 'options': {}},
            {'id': 'filterFieldsByName', 'options': {'include': {'names': list(BR_SPALTEN)}}},
            {'id': 'organize', 'options': {
                'indexByName': {k: i for i, k in enumerate(BR_SPALTEN)},
                'renameByName': BR_SPALTEN}},
            {'id': 'sortBy', 'options': {'fields': {}, 'sort': [{'field': 'zuletzt gesehen', 'desc': True}]}},
        ],
        'options': {'showHeader': True},
        'fieldConfig': {'defaults': {'custom': {'align': 'auto', 'filterable': True},
                                     'noValue': 'keine echte Domain-Brücke im Zeitraum'},
                        'overrides': ueber},
    }


# Fremde Gateways an den Supernodes (statistics.neanderfunk.foreign_gateways,
# sn-ansible 31f285d, yanic-Fork b75f79f): je Instanz und fremder Domain
# (Domainnummer), mit Verlauf. Gleiche Labels in allen Abfragen, merge.
FG_L = 'nodeid, hostname, domain, peer_domain'
FG_SEL = '{__name__="nf_foreign_gateways_count", domain=~"${domain:regex}"}%s' % DH_FENSTER
FG_ABFRAGEN = [
    ('A', 'max by (%s) (tfirst_over_time(%s)) * 1000' % (FG_L, FG_SEL)),
    ('B', 'max by (%s) (tlast_over_time(%s)) * 1000' % (FG_L, FG_SEL)),
    ('C', 'max by (%s) (max_over_time(%s))' % (FG_L, FG_SEL)),
    ('D', 'max by (%s) ((time() - tlast_over_time(%s)) < bool 900)' % (FG_L, FG_SEL)),
]
FG_SPALTEN = {'hostname': 'Supernode-Instanz', 'domain': 'Domain', 'peer_domain': 'fremde Domain (Nr.)',
              'Value #C': 'Gateways höchstens', 'Value #A': 'zuerst gesehen', 'Value #B': 'zuletzt gesehen',
              'Value #D': 'jetzt', 'nodeid': 'node_id'}

# Knoten online mit falscher Uhr (adorfer 18.12.2026: erst ab 5 min, nicht
# schon bei Sekunden Drift). time.offset aus statistics.time, yanic-Fork 3b1db7b.
UHR_GRENZE = 300
UHR_L = 'nodeid, hostname, domain, site, model, firmware_release'
UHR_SEL = jetzt('node_time.offset', AUSWAHL)
UHR_ABFRAGEN = [
    ('A', 'max by (%s) (%s > %d or %s < -%d)' % (UHR_L, UHR_SEL, UHR_GRENZE, UHR_SEL, UHR_GRENZE)),
    ('B', 'max by (%s) ((time() + %s) * 1000 and (%s > %d or %s < -%d))'
          % (UHR_L, UHR_SEL, UHR_SEL, UHR_GRENZE, UHR_SEL, UHR_GRENZE)),
]
UHR_SPALTEN = {'kurz': 'Knoten', 'domain': 'Domain', 'site': 'Site', 'model': 'Modell',
               'firmware_release': 'Firmware', 'Value #A': 'Abweichung', 'Value #B': 'Uhr des Knotens',
               'hostname': 'voller Name', 'nodeid': 'node_id'}


def merge_tabelle(nr, titel, abfragen, spalten, x, y, w, h, beschreibung, leer, zeiten=(),
                  einheiten=None, janein=(), sortieren=None, kurz=False):
    """Tabelle aus mehreren Abfragen mit gleichen Labels, per merge. leer
    steht in der leeren Tabelle, aber auch in jeder leeren Zelle; mit None
    bleiben die Zellen leer, und die Tabelle zeigt Grafanas Vorgabe."""
    ueber = [{'matcher': {'id': 'byName', 'options': n},
              'properties': [{'id': 'unit', 'value': 'dateTimeAsIso'}]} for n in zeiten]
    ueber += [{'matcher': {'id': 'byName', 'options': n},
               'properties': [{'id': 'unit', 'value': e}]} for n, e in (einheiten or {}).items()]
    ueber += [{'matcher': {'id': 'byName', 'options': n},
               'properties': [{'id': 'mappings', 'value': [{'type': 'value', 'options': {
                   '0': {'text': 'nein', 'color': 'text'}, '1': {'text': 'ja', 'color': 'orange'}}}]},
                   {'id': 'custom.cellOptions', 'value': {'type': 'color-text'}}]} for n in janein]
    return {
        'id': nr, 'title': titel, 'type': 'table', 'datasource': QUELLE, 'description': beschreibung,
        'gridPos': {'h': h, 'w': w, 'x': x, 'y': y},
        'targets': [dict(ziel(kurzname(a) if kurz else a, '', r), instant=True, range=False, format='table')
                    for r, a in abfragen],
        'transformations': [
            {'id': 'merge', 'options': {}},
            {'id': 'filterFieldsByName', 'options': {'include': {'names': list(spalten)}}},
            {'id': 'organize', 'options': {'indexByName': {k: i for i, k in enumerate(spalten)},
                                           'renameByName': spalten}},
        ] + ([{'id': 'sortBy', 'options': {'fields': {}, 'sort': [{'field': sortieren, 'desc': True}]}}]
             if sortieren else []),
        'options': {'showHeader': True},
        'fieldConfig': {'defaults': {'custom': {'align': 'auto', 'filterable': True},
                                     **({'noValue': leer} if leer else {})},
                        'overrides': ueber},
    }


def legende(nr, titel, text, x, y, w, h):
    return {'id': nr, 'title': titel, 'type': 'text',
            'gridPos': {'h': h, 'w': w, 'x': x, 'y': y},
            'options': {'mode': 'markdown', 'content': text}}


def domaintabelle(nr, titel, spalten, x, y, w=24, h=8, beschreibung=''):
    """Eine Zeile je Domain, eine Spalte je Abfrage. spalten: Liste von
    (Ueberschrift, Ausdruck), jeder Ausdruck aggregiert by (domain)."""
    namen = {'domain': 'Domain'}
    namen.update({'Value #%s' % chr(65 + i): n for i, (n, _) in enumerate(spalten)})
    return {
        'id': nr, 'title': titel, 'type': 'table', 'datasource': QUELLE,
        'description': beschreibung,
        'gridPos': {'h': h, 'w': w, 'x': x, 'y': y},
        'targets': [dict(ziel(a, '', chr(65 + i)), instant=True, range=False, format='table')
                    for i, (_, a) in enumerate(spalten)],
        'transformations': [
            {'id': 'merge', 'options': {}},
            {'id': 'filterFieldsByName', 'options': {'include': {'names': list(namen)}}},
            {'id': 'organize', 'options': {
                'indexByName': {k: i for i, k in enumerate(namen)},
                'renameByName': namen}},
            {'id': 'sortBy', 'options': {'fields': {}, 'sort': [{'field': 'Domain'}]}},
        ],
        'options': {'showHeader': True},
        'fieldConfig': {'defaults': {'custom': {'align': 'auto'}, 'decimals': 0},
                        'overrides': []},
    }


# ddhcpd laeuft nur auf Multidomain-Firmware, die Tabelle gruppiert nach
# deren Label domain; ausgewaehlt wird deshalb direkt darueber.
DD_AUSWAHL = 'domain=~"${domain:regex}"'


def dd_jetzt(schluessel, art='sum', parameter=''):
    """ddhcpd-Momentaufnahme je Domain; je Knoten erst einmal zusammengefasst,
    ein Firmwarewechsel macht fuer ein paar Minuten zwei Reihen daraus."""
    return '%s by (domain) (%smax by (domain, nodeid) (%s))' % (
        art, parameter, jetzt('node_nf.ddhcpd.' + schluessel, DD_AUSWAHL))


def dd_tag(schluessel):
    return ('sum by (domain) (increase({__name__="node_nf.ddhcpd.%s", %s}[1d]))'
            % (schluessel, DD_AUSWAHL))


DD_LAEUFT = 'max by (domain, nodeid) (%s)' % jetzt('node_nf.ddhcpd.running', DD_AUSWAHL)
DD_TABELLE = [
    ('Knoten mit ddhcpd', 'count by (domain) (%s == 1)' % DD_LAEUFT),
    # "or ... * 0": eine 0 statt eines leeren Feldes, solange alle laufen
    ('Daemon aus', 'count by (domain) (%s == 0) or count by (domain) (%s) * 0'
     % (DD_LAEUFT, DD_LAEUFT)),
    # Median statt max, siehe Domain-Dashboard
    ('Blöcke frei', dd_jetzt('blocks.free', 'quantile', '0.5, ')),
    ('Blöcke belegt', dd_jetzt('blocks.total', 'max') + ' - '
     + dd_jetzt('blocks.free', 'quantile', '0.5, ')),
    ('Leases vergeben', dd_jetzt('leases.leased')),
    ('Client woanders', dd_jetzt('leases.away')),
    ('Clients mit ddhcpd-Adresse', 'sum by (domain) (max by (domain, nodeid) (%s))'
     % jetzt('node_nf.clients_ipv4.ddhcpd', DD_AUSWAHL)),
    ('Verlängerungen weitergeleitet 24 h', dd_tag('roaming.in')),
    ('NAK an Clients 24 h', dd_tag('dhcp.nak')),
    ('Konflikte verloren 24 h', dd_tag('conflicts.lost')),
]


# IPv4-Adressen nach Herkunft (Wunsch Content 09.12.2026, fuer Blog und
# Forenpost): nur Knoten, deren ddhcpd laeuft. clients_ipv4.ddhcpd zaehlt
# Clients mit einer Adresse aus dem ddhcpd-Netz, der Rest hat seine Adresse
# vom Kea der Supernodes. Je Knoten erst zusammengefasst, siehe dd_jetzt.
DD_KNOTEN = 'on (nodeid) (max by (nodeid) (%s) == 1)' % jetzt('node_nf.ddhcpd.running',
                                                              DD_AUSWAHL)
IPV4_ROUTER = 'sum(max by (nodeid) (%s) and %s)' % (
    jetzt('node_nf.clients_ipv4.ddhcpd', DD_AUSWAHL), DD_KNOTEN)
IPV4_ALLE = 'sum(max by (nodeid) (%s) and %s)' % (
    jetzt('node_nf.clients_ipv4.total', DD_AUSWAHL), DD_KNOTEN)


def flaeche(name, farbe):
    """Override: gestapelte Flaeche, kraeftiger gefuellt als die Vorgabe."""
    return {'matcher': {'id': 'byName', 'options': name}, 'properties': [
        {'id': 'custom.fillOpacity', 'value': 45},
        {'id': 'color', 'value': {'mode': 'fixed', 'fixedColor': farbe}},
    ]}


def anteil_rechts(name, farbe):
    """Override: Prozentlinie rechts, nicht gestapelt, 0 bis 100."""
    return {'matcher': {'id': 'byName', 'options': name}, 'properties': [
        {'id': 'custom.axisPlacement', 'value': 'right'},
        {'id': 'custom.stacking', 'value': {'mode': 'none', 'group': 'rechts'}},
        {'id': 'custom.fillOpacity', 'value': 0},
        {'id': 'custom.lineWidth', 'value': 2},
        {'id': 'unit', 'value': 'percent'},
        {'id': 'min', 'value': 0},
        {'id': 'max', 'value': 100},
        {'id': 'decimals', 'value': 0},
        {'id': 'color', 'value': {'mode': 'fixed', 'fixedColor': farbe}},
    ]}


# Offline zaehlt ein Knoten nur, wenn er nirgends online ist, und nur in der
# Domain, in der er zuletzt gesehen wurde (adorfer 01.12.2026: zuletzt gesehen
# gewinnt). Vorher zaehlte "in 7 Tagen in der Domain, jetzt nicht dort": wer
# die Domain gewechselt hatte, stand sieben Tage lang in der alten als
# offline, am 01.12.2026 10 von 62 (davon 5 in 12_dusuk), und ein wirklich
# stummer Knoten in jeder Domain, in der er war. Bei "All" aendert sich nichts.
# Die Zeitpunkte kommen aus denselben Rohpunkten, == vergleicht also exakt.
GLUON_ALLE = 'firmware_base=~"gluon.*"'
ZULETZT_HIER = ('max by (nodeid) (tlast_over_time(%s[7d]))' % reihen('node_load', GLUON))
ZULETZT = ('max by (nodeid) (tlast_over_time(%s[7d]))' % reihen('node_load', GLUON_ALLE))
OFFLINE = ('count((%s == %s) < time() - %d)'
           % (ZULETZT_HIER, ZULETZT, 600))   # 600 s wie FENSTER

# --- Gesundheit der Knoten, fuer Community und Health -----------------------
# Eingriffe im Zeitraum kommen aus der Summe je Knoten mit increase_prometheus:
# gezaehlt wird nur, was zwischen zwei Meldungen im Fenster dazukam. Das
# uebliche increase von VictoriaMetrics nimmt bei einer neu auftauchenden Reihe
# 0 als Ausgangswert an; ein Knoten, der nach zwei Tagen wiederkommt, brachte
# so alle alten Reboots noch einmal mit. Je Check geht es nur mit increase
# (die Reihe entsteht erst mit dem ersten Eingriff), deshalb zaehlen dort nur
# Knoten, deren Summe im selben Fenster gestiegen ist.
def iv_summe(feld):
    return reihen('node_nf.interventions.' + feld, GLUON)


def iv_mehr(feld, fenster, labels='nodeid'):
    return 'sum by (%s) (increase_prometheus(%s[%s]))' % (labels, iv_summe(feld), fenster)


def iv_je_check(feld, fenster, labels='check'):
    return ('sum by (%s) (increase(%s[%s]) and on (nodeid) (%s > 0)) > 0'
            % (labels, reihen('nf_interventions_' + feld, GLUON), fenster, iv_mehr(feld, fenster)))


IV_MELDEN = 'count(count by (nodeid) (%s))' % jetzt('node_nf.interventions.reboots', GLUON)
# "or ... * 0": 0, solange Knoten melden; ohne einen einzigen bleibt es leer
IV_BETROFFEN = ('count((%s + %s) > 0) or %s * 0'
                % (iv_mehr('reboots', '24h'), iv_mehr('wifi_restarts', '24h'), IV_MELDEN))
IV_LEER = 'noch keine Meldung'
# Die Titel der Zahlenfelder (w=4) fassen etwa 17 Zeichen, deshalb steht
# "Knoten" als Einheit hinter der Zahl.
KNOTEN = 'suffix: Knoten'

# Neustarts aus jedem Grund: die Laufzeit faellt. Der Neustart beim
# Firmware-Update fehlt, weil die Reihe dabei das Label wechselt.
STARTS = 'max by (nodeid) (resets(%s[%%s]))' % reihen('node_time.up', GLUON)
OFT = 3
OFT_NEU = 'count(%s >= %d) or vector(0)' % (STARTS % '24h', OFT)
OFT_TEXT = ('Gluon-Knoten mit mindestens %d Neustarts in 24 Stunden, egal warum: Check, '
            'Strom, Absturz. Der Neustart beim Firmware-Update zählt nicht.' % OFT)

COMMUNITY_PANELS = [
    # Erste Zeile: wer ist da
    zahl(100, 'Gluon-Knoten online', knoten(GLUON), 0, w=4,
         beschreibung='Gluon-Knoten, die in den letzten 10 Minuten geantwortet haben.'),
    zahl(101, 'Knoten offline', OFFLINE, 4, w=4,
         farbe='text',
         beschreibung='In den letzten 7 Tagen gesehen, jetzt nirgends. Gezählt in der '
                      'Domain, in der der Knoten zuletzt war.'),
    zahl(102, 'UniFi-APs online', knoten(UNIFI), 8, w=4,
         beschreibung='Accesspoints aus dem UniFi-Controller, die an einem Freifunk-Router hängen.'),
    zahl(103, 'Supernodes', supernodes(), 12, w=4,
         beschreibung='Supernodes, die antworten. Unabhängig von der Domainauswahl.'),
    zahl(109, 'Gateway-Instanzen', knoten(GATEWAY), 16, w=4,
         beschreibung='Je Domain eine Instanz auf einem Supernode. Unabhängig von der '
                      'Domainauswahl.'),
    zahl(104, 'Clients', 'sum(' + jetzt('node_clients.total', CLIENTS) + ')',
         20, w=4,
         beschreibung='Summe über Knoten und APs; Clients an einem AP zählen nur dort, '
                      'nicht noch einmal beim Router.'),
    # Zweite Zeile: was laeuft
    zahl(105, 'Download jetzt', verkehr('rx'), 0, einheit='bps', y=5,
         w=4, beschreibung='Was die Knoten an ihre Clients ausliefern, Summe über alle Gluon-Knoten.'),
    zahl(106, 'Upload jetzt', verkehr('tx'), 4, w=4, einheit='bps', y=5,
         beschreibung='Was die Clients über die Knoten ins Netz schicken.'),
    zahl(107, 'Laufzeit im Mittel', 'avg(' + jetzt('node_time.up', GLUON) + ') / %d' % TAG,
         8, w=4, einheit=TAGE, y=5, beschreibung='Tage seit dem letzten Start, Mittel über die Gluon-Knoten.'),
    zahl(108, 'Laufzeit höchste', 'max(' + jetzt('node_time.up', GLUON) + ') / %d' % TAG,
         12, w=4, einheit=TAGE, y=5, beschreibung='Der Knoten, der am längsten durchläuft.'),
    # Gesundheit, mehr dazu im Dashboard Health (Vorgabe 01.01.2027: hier
    # hoechstens zwei Diagramme und drei Zahlen, besser weniger)
    zahl(110, 'Check-Eingriffe', IV_BETROFFEN, 16, w=4, einheit=KNOTEN, y=5, farbe='text', leer=IV_LEER,
         beschreibung='Knoten, bei denen ein Check in 24 Stunden das WLAN oder den ganzen Knoten '
                      'neu gestartet hat. Nur Firmware mit neanderfunk-respondd ab Version 4. '
                      'Einzelheiten im Dashboard Health.'),
    zahl(111, '%d+ Neustarts 24 h' % OFT, OFT_NEU, 20, w=4, einheit=KNOTEN, y=5, farbe='text',
         beschreibung=OFT_TEXT + ' Die Liste steht im Dashboard Health.'),

    panel(1, 'Knoten', [
        ziel(knoten(GLUON), 'Gluon-Knoten', 'A'),
        ziel(knoten(UNIFI), 'UniFi-APs', 'B'),
        ziel(knoten(GATEWAY), 'Gateway-Instanzen', 'C'),
        ziel(supernodes(), 'Supernodes', 'D'),
    ], 0, 10, min_=0),
    panel(2, 'Clients', [
        ziel('sum(' + jetzt('node_clients.total', CLIENTS) + ')', 'gesamt', 'A'),
        ziel('sum(' + jetzt('node_clients.total', UNIFI) + ')', 'davon an UniFi-APs', 'B'),
        ziel('sum(' + jetzt('node_clients.wifi24', CLIENTS) + ')', '2,4 GHz', 'C'),
        ziel('sum(' + jetzt('node_clients.wifi5', CLIENTS) + ')', '5 GHz', 'D'),
    ], 12, 10, min_=0),

    panel(3, 'Verkehr', [
        ziel(verkehr('rx'), 'Download', 'A'),
        ziel(verkehr('tx'), 'Upload', 'B'),
        ziel(verkehr('forward'), 'weitergeleitet', 'C'),
        ziel(verkehr('mgmt_rx'), 'Management empfangen', 'D'),
        ziel(verkehr('mgmt_tx'), 'Management gesendet', 'E'),
    ], 0, 18, einheit='bps', min_=0,
        beschreibung='Summe über die Gluon-Knoten, aus deren Sicht. Management ist der '
                     'batman-eigene Verkehr.'),
    # Was ein Knoten empfaengt, hat ein Gateway gesendet, und umgekehrt: beide
    # Summen muessen fast gleich sein (am 25.09.2026: 764 zu 771 Mbit/s und
    # 65,2 zu 64,8 Mbit/s). Deshalb zaehlt oben nur eine Seite; zusammengezaehlt
    # waere es glatt verdoppelt (adorfer). Gehen die Linien auseinander, misst
    # eine Seite falsch oder es laeuft viel Verkehr direkt zwischen Knoten.
    panel(13, 'Gegenprobe: Knoten und Gateways', [
        ziel(verkehr('rx'), 'Knoten empfangen', 'A'),
        ziel('sum(rate({__name__="node_traffic.tx.bytes", %s}[$__rate_interval])) * 8' % GATEWAY,
             'Gateways gesendet', 'B'),
        ziel(verkehr('tx'), 'Knoten gesendet', 'C'),
        ziel('sum(rate({__name__="node_traffic.rx.bytes", %s}[$__rate_interval])) * 8' % GATEWAY,
             'Gateways empfangen', 'D'),
    ], 0, 74, w=24, einheit='bps', min_=0,
        beschreibung='Je zwei Linien sollten aufeinanderliegen. Gilt für alle Domains; '
                     'die Gateways lassen sich nicht nach Domain auswählen.'),
    # Anteil je Supernode an 100 %, gestapelt wie die Firmware (adorfer
    # 05.11.2026). Der Anteil kommt aus der Abfrage, nicht aus Grafanas
    # Prozent-Stapel: so stehen in Legende und Tooltip Prozente, keine bit/s.
    panel(14, 'Verkehr nach Supernode', [
        ziel('%s / scalar(sum(%s)) * 100' % (je_supernode(), je_supernode()),
             '{{supernode}}', 'A'),
    ], 0, 82, w=24, h=9, einheit='percent', min_=0, stapeln=True, sortieren=True,
        legende_rechts=True,
        beschreibung='Anteil jedes Supernodes am Verkehr aller Gateways (empfangen und '
                     'gesendet), zusammen 100 %. Verschiebt sich, wenn Domains umziehen. '
                     'Gilt für alle Domains, unabhängig von der Auswahl.'),
    panel(4, 'Datenmenge je Tag', [
        ziel('sum(increase(%s[1d]))' % reihen('node_traffic.rx.bytes', GLUON), 'Download', 'A', '1d'),
        ziel('sum(increase(%s[1d]))' % reihen('node_traffic.tx.bytes', GLUON), 'Upload', 'B', '1d'),
    ], 12, 18, einheit='bytes', min_=0, balken=True, stapeln=True),

    panel(5, 'Laufzeit', [
        ziel('avg(' + jetzt('node_time.up', GLUON) + ') / %d' % TAG, 'Mittel', 'A'),
        ziel('quantile(0.5, ' + jetzt('node_time.up', GLUON) + ') / %d' % TAG, 'Median', 'B'),
        ziel('max(' + jetzt('node_time.up', GLUON) + ') / %d' % TAG, 'höchste', 'C'),
    ], 0, 26, einheit=TAGE, min_=0,
        beschreibung='Tage seit dem letzten Start. Der wöchentliche Neustart (Do 3:15) '
                     'begrenzt die meisten Knoten auf sieben Tage.'),
    panel(6, 'Autoupdater', [
        ziel(verteilung('autoupdater', GLUON), '{{autoupdater}}', 'A'),
    ], 12, 26, min_=0, stapeln=True, sortieren=True,
        beschreibung='Zweig, dem die Knoten folgen.'),

    panel(7, 'Firmware', [
        ziel(verteilung('firmware_release', GLUON), '{{firmware_release}}', 'A'),
    ], 0, 34, w=24, h=10, min_=0, stapeln=True, sortieren=True,
        beschreibung='Gluon-Knoten je Firmwarestand, gestapelt. Beim Ausrollen wandert die '
                     'Fläche von einem Stand zum nächsten.'),

    panel(8, 'Targets', [
        ziel(verteilung('firmware_target', GLUON), '{{firmware_target}}', 'A'),
    ], 0, 44, min_=0, stapeln=True, sortieren=True,
        beschreibung='Plattform der Gluon-Knoten. "unbekannt": ältere Firmware meldet sie nicht.'),
    panel(9, 'Arbeitsspeicher', [
        ziel('count(count by (nodeid) (%s < 40000))' % jetzt('node_memory.total', GLUON), 'bis 32 MB', 'A'),
        ziel('count(count by (nodeid) (%s >= 40000 < 80000))' % jetzt('node_memory.total', GLUON), '64 MB', 'B'),
        ziel('count(count by (nodeid) (%s >= 80000 < 160000))' % jetzt('node_memory.total', GLUON), '128 MB', 'C'),
        ziel('count(count by (nodeid) (%s >= 160000))' % jetzt('node_memory.total', GLUON), '256 MB und mehr', 'D'),
    ], 12, 44, min_=0, stapeln=True, sortieren=True,
        beschreibung='Gluon-Knoten nach Arbeitsspeicher. Beim Austausch alter Hardware '
                     'schrumpfen die unteren Klassen.'),

    panel(10, 'Geräte', [
        ziel('topk_last(20, ' + verteilung('model', GLUON) + ', "model=andere")', '{{model}}', 'A'),
    ], 0, 52, w=24, h=12, min_=0, stapeln=True, sortieren=True,
        beschreibung='Die 20 häufigsten Modelle der Gluon-Knoten, der Rest als "andere".'),

    panel(11, 'UniFi-APs: Firmware', [
        ziel(verteilung('firmware_release', UNIFI), '{{firmware_release}}', 'A'),
    ], 0, 64, min_=0, stapeln=True, sortieren=True),
    panel(12, 'UniFi-APs: Modelle', [
        ziel(verteilung('model', UNIFI), '{{model}}', 'A'),
    ], 12, 64, min_=0, stapeln=True, sortieren=True),

    # Reihenfolge (adorfer 18.12.2026): nach 'Verkehr nach Supernode' erst DHCP
    # (ddhcpd, IPv4-Herkunft), dann falsche Uhrzeit, dann Umzuege und Bruecken.
    umzuege(15, 0, 117, 17, 14),
    legende(19, 'Erklärung zu „Wohin sind Knoten umgezogen?“', DH_LEGENDE, 17, 117, 7, 14),
    bruecken(20, 0, 131, 17, 13),
    legende(21, 'Erklärung zu „Echte Domain-Brücken am Kabel“', BR_LEGENDE, 17, 131, 7, 13),
    merge_tabelle(22, 'Fremde Gateways an Supernodes (30 Tage)', FG_ABFRAGEN, FG_SPALTEN, 0, 144, 24, 6,
                  'Supernode-Instanzen, die in ihrem batman Gateways einer anderen Domain sehen '
                  '(statistics.neanderfunk.foreign_gateways). Das ist eine echte Domain-Brücke, '
                  'wo auch immer sie steckt. Leer heißt: keine, oder die Supernodes melden es '
                  'noch nicht.',
                  'keine fremden Gateways im Zeitraum', zeiten=('zuerst gesehen', 'zuletzt gesehen'),
                  janein=('jetzt',), sortieren='zuletzt gesehen'),
    tabelle(16, 'Domainhelper gerade aktiv', DH_AKTIV, 0, 150, h=8,
            beschreibung='Was neanderfunk-domainhelper gerade tut, im Normalfall leer. '
                         'Brücke: fremde Domain am Kabel, Zustand bridge (bleibt, Grund in '
                         'Hinweis) oder cut (getrennt), Nachbar mit Domain und node_id. '
                         'follow: das Netz kommt aus einer anderen Domain, Regel R1 (Kabel) '
                         'oder R2 (nur fremde Gateways); gewechselt wird, wenn das Alter die '
                         'Wartezeit erreicht. Insel: kein Gateway. Alter seit dem Ereignis.',
            sortieren='Alter',
            spalten={'art': 'Art', 'kurz': 'Knoten', 'state': 'Zustand', 'where': 'Port',
                     'peer_domain': 'Nachbar-Domain', 'peer_node': 'Nachbar',
                     'follow_domain': 'folgt', 'rule': 'Regel', 'note': 'Hinweis',
                     'Value': 'Alter', 'hostname': 'voller Name', 'nodeid': 'node_id'},
            einheit_wert='s'),

    domaintabelle(17, 'ddhcpd je Domain', DD_TABELLE, 0, 91, h=10,
                  beschreibung='Verteilter DHCP, nur Domains mit Knoten, die das Paket '
                               'neanderfunk-ddhcpd haben. Daemon aus: Knoten, deren ddhcpd '
                               'nicht antwortet. Blöcke frei: Median über die Knoten der '
                               'Domain; bei 0 ist der Pool leer. Weitergeleitete '
                               'Verlängerungen zählen jede Verlängerung einer Adresse aus '
                               'einem fremden Block, keine Wechsel. Zähler beginnen bei '
                               'jedem Start des Daemons bei 0.'),

    panel(18, 'IPv4-Adressen nach Herkunft', [
        ziel(IPV4_ROUTER, 'vom Router vergeben', 'A'),
        ziel(IPV4_ALLE + ' - ' + IPV4_ROUTER, 'von den Supernodes vergeben', 'B'),
        ziel('100 * ' + IPV4_ROUTER + ' / ' + IPV4_ALLE, 'Anteil vom Router', 'C'),
    ], 0, 101, w=24, h=9, min_=0, stapeln=True,
        abweichend=[flaeche('vom Router vergeben', 'green'),
                    flaeche('von den Supernodes vergeben', 'blue'),
                    anteil_rechts('Anteil vom Router', 'orange')],
        beschreibung='Geräte mit IPv4-Adresse an Routern, die ihre Adressen selbst '
                     'vergeben (ddhcpd). Vom Router vergeben: Adresse aus dem verteilten '
                     'DHCP. Von den Supernodes vergeben: Adresse vom zentralen DHCP, '
                     'meist von früher; ein Gerät behält sie, solange es sie verlängert. '
                     'Anteil vom Router auf der Achse rechts.'),
    merge_tabelle(23, 'Knoten online mit falscher Uhrzeit (über 5 min)', UHR_ABFRAGEN, UHR_SPALTEN,
                  0, 110, 24, 7,
                  'Knoten, die gerade antworten und deren Uhr mehr als 5 Minuten falsch geht '
                  '(statistics.time gegen die Uhr des Kartenservers). Kleine Abweichungen bis 10 s '
                  'kommen von der verzögerten Antwort und sind normal. Meist fehlt NTP: kein '
                  'Gateway, oder der Knoten erreicht den Zeitserver nicht.',
                  'keine Uhr über 5 min daneben', zeiten=('Uhr des Knotens',),
                  einheiten={'Abweichung': 's'}, kurz=True),
]

# Ein Diagramm zu den Checks zwischen Laufzeit und Firmware; alles darunter
# rueckt nach unten.
CHECKS_Y, CHECKS_H = 34, 8
for _p in COMMUNITY_PANELS:
    if _p['gridPos']['y'] >= CHECKS_Y:
        _p['gridPos']['y'] += CHECKS_H
COMMUNITY_PANELS.append(panel(24, 'Eingriffe der Checks je Tag', [
    ziel('sum(%s)' % iv_mehr('reboots', '1d'), 'Reboots', 'A', '1d'),
    ziel('sum(%s)' % iv_mehr('wifi_restarts', '1d'), 'WLAN-Neustarts', 'B', '1d'),
], 0, CHECKS_Y, w=24, h=CHECKS_H, min_=0, balken=True, stapeln=True, legende_rechts=True,
    beschreibung='Wie oft hotfix, linkcheck und wifi-blackout Knoten oder deren WLAN neu '
                 'gestartet haben. Zählt nur Firmware mit neanderfunk-respondd ab Version 4, '
                 'steigt also auch mit dem Ausrollen. Welcher Check und wo: Dashboard Health.'))


# --- Health -----------------------------------------------------------------
# Wo greifen die Checks ein, und welche Knoten laufen schlecht (Stand
# 01.01.2027). Zweck der Eingriffe: bis dahin sah man sie nur auf den wenigen
# Knoten mit Syslog, fuer die Haelfte der Modelle gar nicht.
WOCHE = '7d'
# Name, Modell und Firmware aus der juengsten Reihe des Knotens, damit ein
# Umbenennen oder Update keine zweite Zeile macht
HL_LABELS = 'hostname, domain, site, model, firmware_release'
HL_STAMM = ('(topk by (nodeid) (1, max by (nodeid, %s) (tlast_over_time(%s[%s]))) * 0 + 1)'
            % (HL_LABELS, reihen('node_load', GLUON), WOCHE))


def mit_stamm(ausdruck):
    return kurzname('(%s) * on (nodeid) group_left (%s) %s' % (ausdruck, HL_LABELS, HL_STAMM))


HL_WO = [('A', mit_stamm(iv_je_check('reboots', WOCHE, 'nodeid, check'))),
         ('B', mit_stamm(iv_je_check('wifi_restarts', WOCHE, 'nodeid, check')))]
HL_WO_SPALTEN = {'kurz': 'Knoten', 'check': 'Check', 'Value #A': 'Reboots', 'Value #B': 'WLAN-Neustarts',
                 'domain': 'Domain', 'model': 'Modell', 'firmware_release': 'Firmware',
                 'hostname': 'voller Name', 'nodeid': 'node_id'}


def hl_nach(label):
    """Eine Zeile je Modell oder Firmware. Nur Knoten, die Eingriffe melden."""
    melden = ('count by (%s) (count by (nodeid, %s) (%s))'
              % (label, label, jetzt('node_nf.interventions.reboots', GLUON)))
    je = 'nodeid, ' + label
    return [
        ('A', melden),
        ('B', 'count by (%s) ((%s + %s) > 0) or %s * 0'
              % (label, iv_mehr('reboots', WOCHE, je), iv_mehr('wifi_restarts', WOCHE, je), melden)),
        ('C', iv_mehr('reboots', WOCHE, label)),
        ('D', iv_mehr('wifi_restarts', WOCHE, label)),
    ]


def hl_nach_spalten(label, name):
    return {label: name, 'Value #A': 'melden', 'Value #B': 'mit Eingriff', 'Value #C': 'Reboots',
            'Value #D': 'WLAN-Neustarts'}


HL_OFT = [('A', mit_stamm('%s >= %d' % (STARTS % '24h', OFT))),
          ('B', mit_stamm('max by (nodeid) (%s)' % jetzt('node_time.up', GLUON)
                          + ' and on (nodeid) (%s >= %d)' % (STARTS % '24h', OFT))),
          ('C', mit_stamm('%s and on (nodeid) (%s >= %d)' % (iv_mehr('reboots', '24h'), STARTS % '24h', OFT)))]
HL_OFT_SPALTEN = {'kurz': 'Knoten', 'Value #A': 'Neustarts 24 h', 'Value #C': 'durch Checks',
                  'Value #B': 'läuft seit', 'domain': 'Domain', 'site': 'Site', 'model': 'Modell',
                  'firmware_release': 'Firmware', 'hostname': 'voller Name', 'nodeid': 'node_id'}


def wenig_speicher(grenze):
    return ('count(max by (nodeid) (%s) < %d) or vector(0)'
            % (jetzt('node_memory.available', GLUON), grenze))


HEALTH_PANELS = [
    zahl(100, 'Melden Eingriffe', IV_MELDEN, 0, w=4, einheit=KNOTEN, farbe='text', leer=IV_LEER,
         beschreibung='Gluon-Knoten mit neanderfunk-respondd ab Version 4. Nur sie zählen in den '
                      'Angaben zu den Checks.'),
    zahl(101, 'Mit Eingriff 24 h', IV_BETROFFEN, 4, w=4, einheit=KNOTEN, farbe='text', leer=IV_LEER,
         beschreibung='Ein Check hat das WLAN oder den ganzen Knoten neu gestartet.'),
    zahl(102, 'Reboots 24 h', 'sum(%s)' % iv_mehr('reboots', '24h'), 8, w=4,
         farbe='text', leer=IV_LEER, beschreibung='Neustarts von Knoten, die ein Check ausgelöst hat.'),
    zahl(103, 'WLAN-Neust. 24 h', 'sum(%s)' % iv_mehr('wifi_restarts', '24h'), 12, w=4,
         farbe='text', leer=IV_LEER, beschreibung='WLAN-Neustarts, die ein Check ausgelöst hat.'),
    zahl(104, '%d+ Neustarts 24 h' % OFT, OFT_NEU, 16, w=4, einheit=KNOTEN, farbe='text',
         beschreibung=OFT_TEXT),
    zahl(105, 'Unter 10 MB RAM', wenig_speicher(10000), 20, w=4, einheit=KNOTEN, farbe='text',
         beschreibung='Verfügbarer Arbeitsspeicher laut Knoten, jetzt. Bei Geräten mit 64 MB ist '
                      'das üblich.'),

    panel(1, 'Reboots durch Checks je Tag', [
        ziel(iv_je_check('reboots', '1d'), '{{check}}', 'A', '1d'),
    ], 0, 5, h=9, min_=0, balken=True, stapeln=True, sortieren=True,
        beschreibung='Je Check, Summe über alle Knoten. Der wöchentliche Neustart '
                     '(weeklyreboot) steht hier nur, wenn er erzwungen werden musste.'),
    panel(2, 'WLAN-Neustarts durch Checks je Tag', [
        ziel(iv_je_check('wifi_restarts', '1d'), '{{check}}', 'A', '1d'),
    ], 12, 5, h=9, min_=0, balken=True, stapeln=True, sortieren=True,
        beschreibung='Je Check, Summe über alle Knoten.'),

    merge_tabelle(3, 'Welcher Check greift wo ein (7 Tage)', HL_WO, HL_WO_SPALTEN, 0, 14, 24, 10,
                  'Eine Zeile je Knoten und Check. Die Spalten lassen sich filtern.',
                  None, sortieren='Reboots'),
    merge_tabelle(4, 'Eingriffe nach Modell (7 Tage)', hl_nach('model'), hl_nach_spalten('model', 'Modell'),
                  0, 24, 14, 10,
                  'melden: Knoten, deren Firmware Eingriffe meldet. mit Eingriff: davon '
                  'mindestens einer in 7 Tagen.', IV_LEER, sortieren='mit Eingriff'),
    merge_tabelle(5, 'Eingriffe nach Firmware (7 Tage)', hl_nach('firmware_release'),
                  hl_nach_spalten('firmware_release', 'Firmware'), 14, 24, 10, 10,
                  'Nach einem Update zählen die Eingriffe weiter bei der Firmware, unter der sie '
                  'passiert sind.', IV_LEER, sortieren='Firmware'),

    panel(6, 'Neustarts je Tag, alle Gründe', [
        ziel('sum(%s)' % (STARTS % '1d'), 'Neustarts', 'A', '1d'),
        ziel('count(%s > 0)' % (STARTS % '1d'), 'Knoten mit Neustart', 'B', '1d'),
        ziel('count(%s >= %d)' % (STARTS % '1d', OFT), 'Knoten mit %d+ Neustarts' % OFT, 'C', '1d'),
    ], 0, 34, h=9, min_=0, balken=True,
        beschreibung='Aus der Laufzeit aller Gluon-Knoten, auch mit alter Firmware. Donnerstags '
                     'kommt der wöchentliche Neustart dazu. Der Neustart beim Firmware-Update '
                     'fehlt hier.'),
    panel(7, 'Knoten mit wenig Speicher', [
        ziel(wenig_speicher(10000), 'unter 10 MB', 'A'),
        ziel(wenig_speicher(5000), 'unter 5 MB', 'B'),
    ], 12, 34, h=9, min_=0,
        beschreibung='Verfügbarer Arbeitsspeicher laut Knoten.'),

    merge_tabelle(8, 'Knoten mit %d+ Neustarts in 24 Stunden' % OFT, HL_OFT, HL_OFT_SPALTEN, 0, 43, 24, 12,
                  OFT_TEXT + ' "durch Checks" bleibt leer, wenn die Firmware es nicht meldet.',
                  None, einheiten={'läuft seit': 's'}, sortieren='Neustarts 24 h'),
]


# --- Verbindung ---------------------------------------------------------------
# Ziel des Grafana-Links im Verbindungsfenster der Karte (adorfer 01.01.2027),
# mit ?var-a=<node_id>&var-b=<node_id>. TQ je Richtung wie im Diagramm der
# Karte, zusaetzlich nach Art getrennt (Funk und Kabel zugleich).
VB = 'nodeid=~"$a|$b"'
VB_TQ = '"source.id"=~"$a|$b", "target.id"=~"$a|$b"'


def vb_variable(name, label):
    return dict(VARIABLEN[0], name=name, label=label,
                query=dict(VARIABLEN[0]['query'], refId=name))


def vb_je(metrik, rate=False):
    sel = '{__name__="%s", %s}' % (metrik, VB)
    return 'max by (hostname) (%s)' % ('rate(%s[$__rate_interval]) * 8' % sel if rate else sel)


def vb_airtime(art):
    return ('clamp(max by (hostname, band) (label_replace({__name__=~"node_airtime11(g|a).%s", %s},'
            ' "band", "$1", "__name__", "node_airtime11(g|a).%s")), 0, 100)' % (art, VB, art))


VERBINDUNG_PANELS = [
    dict(KOPF[0], title='Knoten an dieser Verbindung', gridPos={'h': 5, 'w': 24, 'x': 0, 'y': 0},
         targets=[dict(ziel('last_over_time({__name__="node_load", %s}[6h])' % VB, '', 'A'),
                       instant=True, range=False, format='table')]),
    panel(1, 'Linkqualität (TQ)', [
        ziel('max by (von, nach, type) (label_replace(label_replace('
             'last_over_time({__name__="link_tq", %s}[10m]),'
             ' "von", "$1", "source.hostname", "(.*)"),'
             ' "nach", "$1", "target.hostname", "(.*)"))' % VB_TQ,
             '{{von}} → {{nach}} ({{type}})', 'A'),
    ], 0, 5, w=24, h=10, einheit='percent', min_=0,
        beschreibung='Je Richtung und Art der Verbindung der beste Wert. Eine Lücke heißt: Die '
                     'Knoten haben sich nicht gesehen, oder einer hat nicht geantwortet.'),
    panel(2, 'Airtime: Kanal belegt', [ziel(vb_airtime('chan_util'), '{{hostname}} {{band}}', 'A')],
          0, 15, einheit='percent', min_=0,
          beschreibung='g ist 2,4 GHz, a ist 5 GHz. Ein voller Kanal drückt die Linkqualität.'),
    panel(3, 'Weitergereicht', [ziel(vb_je('node_traffic.forward.bytes', True), '{{hostname}}', 'A')],
          12, 15, einheit='bps', min_=0,
          beschreibung='Verkehr, den jeder der beiden Knoten für andere im Mesh weiterreicht, über '
                       'alle seine Verbindungen.'),
    panel(4, 'Clients', [ziel(vb_je('node_clients.total'), '{{hostname}}', 'A')], 0, 23, min_=0),
    panel(5, 'Laufzeit', [ziel(vb_je('node_time.up'), '{{hostname}}', 'A')], 12, 23, einheit='s', min_=0,
          beschreibung='Ein Sprung nach unten ist ein Neustart.'),
]


COMMUNITY = {
    'uid': 'nf-community',
    'title': 'Community',
    'description': 'Gesamtsicht: Knoten, APs, Gateways, Clients, Verkehr, Laufzeit, '
                   'Firmware- und Hardwarestände im Verlauf.',
    'tags': ['neanderfunk'],
    'timezone': 'browser',
    'schemaVersion': 39,
    'version': 1,
    'refresh': '5m',
    'time': {'from': 'now-30d', 'to': 'now'},
    'templating': {'list': COMMUNITY_VARIABLEN},
    'panels': COMMUNITY_PANELS,
    'editable': False,
    'graphTooltip': 1,
    'links': [{'type': 'dashboards', 'tags': ['neanderfunk'], 'title': 'Weitere',
               'asDropdown': True, 'icon': 'external link', 'includeVars': False,
               'keepTime': True, 'targetBlank': False}],
}


DASHBOARD = {
    'uid': 'nf-knoten',
    'title': 'Knoten',
    'description': 'Zeitreihen eines Knotens. Aufgerufen aus dem Knotenfenster '
                   'der Karte; die Karte selbst zeichnet ihre Diagramme ohne Grafana.',
    'tags': ['neanderfunk'],
    'timezone': 'browser',
    'schemaVersion': 39,
    'version': 1,
    'refresh': '5m',
    'time': {'from': 'now-7d', 'to': 'now'},
    'templating': {'list': VARIABLEN},
    'panels': PANELS,
    'editable': False,
    'graphTooltip': 1,
    'links': [{'type': 'dashboards', 'tags': ['neanderfunk'], 'title': 'Weitere',
               'asDropdown': True, 'icon': 'external link', 'includeVars': False,
               'keepTime': True, 'targetBlank': False}],
}


SUPERNODE = {
    'uid': 'nf-supernode',
    'title': 'Supernode',
    'description': 'Ein Supernode mit allen seinen Domaininstanzen und was an '
                   'ihm hängt.',
    'tags': ['neanderfunk'],
    'timezone': 'browser',
    'schemaVersion': 39,
    'version': 1,
    'refresh': '5m',
    'time': {'from': 'now-7d', 'to': 'now'},
    'templating': {'list': SUPERNODE_VARIABLEN},
    'panels': SUPERNODE_PANELS,
    'editable': False,
    'graphTooltip': 1,
    'links': [{'type': 'dashboards', 'tags': ['neanderfunk'], 'title': 'Weitere',
               'asDropdown': True, 'icon': 'external link', 'includeVars': False,
               'keepTime': True, 'targetBlank': False}],
}

HEALTH = dict(COMMUNITY, uid='nf-health', title='Health',
              description='Eingriffe der Checks (hotfix, linkcheck, wifi-blackout) und Knoten, '
                          'die oft neu starten oder wenig Speicher haben.',
              panels=HEALTH_PANELS)

VERBINDUNG = dict(DASHBOARD, uid='nf-verbindung', title='Verbindung',
                  description='Zwei Knoten und die Verbindung dazwischen. Aufgerufen aus dem '
                              'Verbindungsfenster der Karte.',
                  templating={'list': [vb_variable('a', 'Knoten A'), vb_variable('b', 'Knoten B')]},
                  panels=VERBINDUNG_PANELS)


def main():
    was = sys.argv[1] if len(sys.argv) > 1 else 'knoten'
    json.dump({'supernode': SUPERNODE, 'domain': DOMAIN, 'community': COMMUNITY,
               'health': HEALTH, 'verbindung': VERBINDUNG, 'knoten': DASHBOARD}[was],
              sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == '__main__':
    sys.exit(main())
