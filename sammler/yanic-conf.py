#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Erzeugt die yanic-Konfiguration einer Community.

  yanic-conf.py <community> > /etc/yanic-<community>.conf

Je Community laeuft eine eigene Instanz. Das hat zwei Gruende:

1. Die Gesamtkarte braucht dann keinen site-Filter, denn die Trennung entsteht
   schon dadurch, welche Schnittstellen die Instanz abhoert. Ohne Filter
   faellt niemand heraus, insbesondere nicht die Supernodes: die melden nur
   einen domain_code und keinen site_code und wurden deshalb bisher verworfen.
   Mit ihnen erscheinen auch die VPN-Kanten und damit die Uplink-Faerbung.
2. Eine Community kann die andere nicht mehr mitreissen.

Die Ortskarten behalten ihren Filter, dort gehoert der Supernode nicht hin.
Er prueft site_code oder domain_code (Filter site_or_domain im Fork), damit
alte Single- und neue Multi-Domain-Knoten in derselben Ortsausgabe landen.

Die Kontaktangabe (no_owner) zeigen wir im eigenen Netz. Das Pico Peering
Agreement, auf dem Freifunk fusst, sieht genau das vor: wer sein Netz oeffnet,
macht sich ansprechbar (picopeer.net, Abschnitt 2.2; adorfer 24.09.2026). Die
alte Karte zeigt die Angabe ebenfalls, und eingetragen wird sie freiwillig.

In fremden Netzen bleibt der Filter an: dort hat niemand damit gerechnet, dass
ausgerechnet wir seine Adresse veroeffentlichen.
"""
import os
import sys

KONF = '/etc/karte-en/domains.conf'
WEB = '/var/www/karte-en/sites'
# Abfragetakt und Offline-Schwelle. Bewusst schonender als ueblich, siehe
# Begruendung im erzeugten Kopf.
TAKT = '5m'
OFFLINE = '20m'

# Abfragegruppen je Community, eine Abfrage je Gruppe und batman-Instanz.
# Vorgabe ist ff05::2:1001, die Gruppe, die Stock-Gluon auf br-client bedient.
#
# Neanderfunk seit 24.11.2026: ff05::2:1001 und ff02::1, beide dauerhaft. Bisher
# fragten wir nur ff02::1, das oeffnet der Firmware-Patch fix-respondd-rsk
# zusaetzlich. Der Patch entfaellt (adorfer 24.11.2026). Gemessen am
# 24.11.2026 ueber alle 48 Domains: ff05 875, ff02::1 1076 Antworten.
# 2025.1-Knoten antworten auf ff05 (744 von 752). Die Sackgasse 2021.1
# antwortet dort nicht: im 2021.x-Patch hat ff05 keine Schnittstelle
# (Tippfehler $clientdev); ohne Patch gilt wieder Gluons Zeile. ff02::1
# bleibt trotzdem dabei: alte Knoten mit dem Patch wird es im Feld immer
# geben, das ist kein Zwischenzustand (adorfer 24.11.2026). Die alte Messung
# "auf ff05 nur der Supernode" (20.09.2026) ist ueberholt.
#
# Wer auf beide Gruppen antwortet, wird je Lauf zweimal gespeichert, mit
# demselben Zeitstempel und leicht verschiedenen Zaehlern. Die Annahme vom
# 24.11.2026, das aendere die Graphen nicht, war falsch: rate() teilte bei
# solchen Paaren durch null Sekunden (+Inf, Luecken). Seit 26.11.2026 legt
# VictoriaMetrics sie zusammen (zeitreihe/victoria-metrics.default,
# dedup.minScrapeInterval). Die Abfragelast im eigenen Netz ist gering.
# ff02::2:1001 hilft ueber batman nicht: Stock-Gluon lauscht darauf nur auf
# den Mesh-Schnittstellen.
ABFRAGE = {'neander': ('ff05::2:1001', 'ff02::1'),
           # Freifunk Essen (Gluon v2019.1, 25.09.2026 gemessen): ff05::2:1001
           # beantwortet nur der Supernode, ff02::2:1001 alle 36 Knoten.
           'essen': ('ff02::2:1001',),
           # Hildesheim: angenommen wie Essen, nach der Freischaltung messen
           'hildesheim': ('ff02::2:1001',),
           # Freifunk Wuppertal (Gluon v2016.1, 23.11.2026 gemessen bei 42
           # Originatoren): ff05::2:1001 13, ff02::2:1001 30, ff02::1 33 Antworten
           'wupper': ('ff02::1',),
           # Freifunk Hamburg (v2025.1.3 und v2021.1.2, 09.12.2026): auf
           # ff05::2:1001 antworten 525 Knoten, keine Unicast-Nachfragen
           'hamburg': ('ff05::2:1001',),
           # Freifunk Nord (Gluon 2020.2.3, 09.12.2026 gemessen bei 374
           # Originatoren): ff05::2:1001 264, ff02::2:1001 268, ff02::1 24
           'ffnord': ('ff05::2:1001', 'ff02::2:1001'),
           # Freifunk Troisdorf, Domain tdf (09.12.2026): ff05::2:1001 108
           # Antworten; ff02::1 und ff02::2:1001 laesst ihr ebtables-Filter
           # ueber bat0 nicht zu respondd
           'troisdorf': ('ff05::2:1001',)}

# Communities, in denen wir die Kontaktangabe der Knoten mit veroeffentlichen.
# Nur das eigene Netz, siehe oben.
KONTAKT = {'neander'}

# Was die Knoten als site_code melden, ist nicht der Code, unter dem die Domain
# gebaut wird, und die Praefixe unterscheiden sich je Domain: 10_wlf meldet
# nef-10_wlf, 30_sol meldet dus-30_sol, 43_bggl meldet bgl-43_bggl, dazu jeweils
# eine Variante auf _EOL. Raten hilft da nicht, deshalb erhebt
# sitecodes-ermitteln.py die Codes im Netz und legt sie hier ab.
SITE_KONF = '/etc/karte-en/sitecodes.conf'

# Zeitreihen je Community: yanic schreibt ueber seinen Influx-Ausgang in
# VictoriaMetrics (zeitreihe/einrichten.sh). Der Name landet dort als Label
# db, damit sich die Communities trennen lassen. Nur neander: EN hat seine
# Karte wieder selbst (adorfer 22.09.2026, Auftrag der Paketfeed-Session).
ZEITREIHE = {'neander': 'http://127.0.0.1:8428'}

# Communities mit Service-Menue (adorfer 26.09.2026: nur neander)
SERVICE = {'neander'}

# Communities ohne Ortskarten (web/konfig-erzeugen.py): je Domain nur die
# Daten unter alle/data/<code>/, keine meshviewer.json fuer eine Karte
ORTSKARTEN_AUS = {'neander', 'wupper', 'hamburg', 'ffnord', 'troisdorf'}


def gemeldete_codes():
    try:
        z = {}
        for zeile in open(SITE_KONF, encoding='utf-8'):
            zeile = zeile.strip()
            if zeile and not zeile.startswith('#'):
                code, _, liste = zeile.partition(' ')
                z[code] = [c for c in liste.replace(' ', '').split(',') if c]
        return z
    except OSError:
        return {}


GEMELDET = gemeldete_codes()


def site_codes(x):
    # Der blanke Code bleibt immer dabei: einzelne Knoten melden ihn so, und
    # eine Domain ohne Erhebung soll nicht ganz ohne Filter dastehen.
    codes = list(GEMELDET.get(x['code'], []))
    if x['code'] not in codes:
        codes.append(x['code'])
    return codes


FELDER = ('community', 'code', 'ordner', 'port', 'id', 'host', 'mtu', 'broker',
          'prefix6', 'prefix4', 'name')


def domains(pfad):
    for z in open(pfad, encoding='utf-8'):
        z = z.strip()
        if not z or z.startswith('#'):
            continue
        t = z.split(None, len(FELDER) - 1)
        if len(t) == len(FELDER):
            yield dict(zip(FELDER, t))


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


def ausgabe(pfad, sites=None, titel='', kontakt=False, daten=None):
    """meshviewer.json fuer die Karte unter pfad; mit daten dazu nodelist.json,
    nodes.json und graph.json derselben Knoten in diesem Verzeichnis."""
    filter_ = f'no_owner = {str(not kontakt).lower()}\n'
    if sites:
        # site_or_domain (Fork Neanderfunk/yanic): alte Knoten per site_code
        # (nef-10_wlf), Multi-Domain-Knoten per domain_code (site_code ffnef,
        # domain_code 10_wlf; der blanke Code steht immer in der Liste).
        # Supernodes melden keinen site_code und bleiben draussen (20.11.2026).
        filter_ += 'site_or_domain = ["%s"]\n' % '", "'.join(sites)
    f = f'\n# {titel}\n' if titel else '\n'
    if pfad:
        f += '[[nodes.output.meshviewer-ffrgb]]\n'
        f += 'enable = true\n'
        f += f'path = "{pfad}/meshviewer.json"\n'
        f += '[nodes.output.meshviewer-ffrgb.filter]\n' + filter_
    if daten:
        # Daten je Domain ohne eigene Karte, unter karte.neanderfunk.de/data/<code>/:
        # die Community-Dateien der Freifunk-API brauchen je Ort eine
        # nodelist.json und daneben eine nodes.json (ffmuc liest Modell und
        # Last daraus). Bis 04.11.2026 zaehlte dort jeder Ort das ganze Netz.
        f += '[[nodes.output.nodelist]]\n'
        f += 'enable = true\n'
        f += f'path = "{daten}/nodelist.json"\n'
        f += '[nodes.output.nodelist.filter]\n' + filter_
        f += '[[nodes.output.meshviewer]]\n'
        f += 'enable = true\n'
        f += 'version = 2\n'
        f += f'nodes_path = "{daten}/nodes.json"\n'
        f += f'graph_path = "{daten}/graph.json"\n'
        f += '[nodes.output.meshviewer.filter]\n' + filter_
    return f


def main():
    ruf = [a for a in sys.argv[1:] if not a.startswith('-')]
    if len(ruf) != 1:
        print(__doc__.splitlines()[2].strip(), file=sys.stderr)
        return 2
    community = ruf[0]

    d = [x for x in domains(KONF) if x['community'] == community]
    if not d:
        print(f'keine Domains der Community {community} in {KONF}', file=sys.stderr)
        return 1

    # Eine einzige fehlende Schnittstelle beendet yanic mit einem Panic
    # ("route ip+net: no such network interface"). Bei 56 Domains heisst das:
    # ein Broker, der nicht antwortet, nimmt die ganze Karte mit. Deshalb
    # kommen nur Domains in die Konfiguration, deren bat-Instanz es auch gibt.
    # Die Ausgaben bleiben vollstaendig, eine Domain ohne Tunnel ist dann eine
    # leere Karte statt gar keiner (20.09.2026).
    fehlen = [x for x in d if not os.path.isdir(f'/sys/class/net/bat-{x["code"]}')]
    if fehlen and '--alle' not in sys.argv:
        print('# ohne Tunnel, deshalb nicht abgefragt: '
              + ', '.join(x['code'] for x in fehlen))
        for x in fehlen:
            print(f'#   {x["code"]:12} {x["name"]}')

    t = [f'# Erzeugt von yanic-conf.py {community} aus /etc/karte-en/domains.conf.',
         '# Nicht von Hand aendern, sondern die Domaintabelle pflegen.',
         '',
         '[respondd]',
         'enable = true',
         '# Wir sind Gast in fremden Domains. Die verbreitete Minute waere fuer',
         '# eine eigene Karte in Ordnung, hier heisst sie: acht Multicast-Rufe je',
         '# Minute in fremde Netze, dazu die Unicast-Nachfragen an Knoten, die',
         f'# nicht geantwortet haben. Deshalb {TAKT} statt einer Minute',
         '# (adorfer 20.09.2026). Eine Karte, die alle paar Minuten nachfuehrt,',
         '# ist immer noch aktueller als die meisten Freifunk-Karten.',
         f'synchronize = "{TAKT}"',
         f'collect_interval = "{TAKT}"',
         '']
    for x in d:
        for c in site_codes(x):
            t.append(f'[respondd.sites.{c}]')
            t.append("domains = ['']")
    t.append('')
    t.append('# Je batman-Instanz und Abfragegruppe eine Abfrage, jede mit eigenem')
    t.append('# Socket. Ohne multicast_address nimmt yanic ff05::2:1001, und genau')
    t.append('# darauf antwortet Stock-Gluon auf br-client.')
    vorhanden = [x for x in d if x not in fehlen] if '--alle' not in sys.argv else d
    for x in vorhanden:
        t.append('')
        t.append(f'# {x["name"]}')
        for g in ABFRAGE.get(x['community'], (None,)):
            t.append('[[respondd.interfaces]]')
            t.append(f'ifname = "bat-{x["code"]}"')
            if g:
                t.append(f'multicast_address = "{g}"')

    t.append('')
    t.append('[webserver]')
    t.append('enable = false')
    t.append('')
    t.append('[nodes]')
    t.append(f'state_path = "/var/lib/yanic/{community}.json"')
    t.append('# Offline-Knoten bleiben ein Vierteljahr sichtbar, danach fallen sie raus.')
    t.append('prune_after = "90d"')
    t.append('save_interval = "1m"')
    t.append('# Muss deutlich groesser sein als collect_interval, sonst flackern')
    t.append('# Knoten nach einer einzigen verpassten Runde auf offline.')
    t.append(f'offline_after = "{OFFLINE}"')
    # Service-Menue der Karte (service/service.py, Fork Neanderfunk/yanic):
    # Koordinaten-Override als Aliase und Loeschauftraege fuer Offline-Knoten
    if community in SERVICE:
        t.append(f'aliases_path = "/var/lib/karte/service/aliases-{community}.json"')
        t.append(f'remove_dir = "/var/lib/karte/service/remove-{community}"')
        # Rahmen fuer die Ortsangaben (Fork, location_bbox): Deutschland, grob
        t.append('location_bbox = [47.2, 5.8, 55.1, 15.1]')

    # Gesamtansicht ohne Filter: diese Instanz hoert nur die Domains dieser
    # Community ab, mehr kann also gar nicht hineingeraten. Ohne Filter
    # bleiben die Supernodes drin, und nur mit ihnen entstehen die VPN-Kanten.
    kontakt = community in KONTAKT
    t.append(ausgabe(f'{WEB}/{community}/alle/data', None,
                     f'{community}: alle {len(d)} Domains, {community}.map.freifunk.space',
                     kontakt))
    for x in d:
        karte = None if community in ORTSKARTEN_AUS else f'{WEB}/{community}/{x["host"]}/data'
        t.append(ausgabe(karte, site_codes(x),
                         f'{x["name"]}: ' + (f'{x["host"]}.{community}.map.freifunk.space'
                                             if karte else f'nur Daten, alle/data/{x["code"]}/'),
                         kontakt, f'{WEB}/{community}/alle/data/{x["code"]}'))
    # Sammelkarten: ein Filter mit den site_codes aller Mitglieder
    for g, ort, codes, name in gruppen():
        if g != community:
            continue
        mitglieder = [x for x in d if x['code'] in codes]
        sites = [c for x in mitglieder for c in site_codes(x)]
        t.append(ausgabe(f'{WEB}/{community}/{ort}/data', sites,
                         f'{name}: {len(mitglieder)} Domains, {ort}.{community}.map.freifunk.space',
                         kontakt, f'{WEB}/{community}/alle/data/{ort}'))

    # nodes.json/graph.json und nodelist.json nur fuer die Gesamtsicht: das
    # sind die Formate, die andere Karten und Verzeichnisse einlesen.
    # nodes.json/graph.json und nodelist.json: die Formate, die andere Karten
    # und Verzeichnisse einlesen. Ebenfalls ohne Filter, aus demselben Grund.
    t.append('')
    t.append('[[nodes.output.meshviewer]]')
    t.append('enable = true')
    t.append('version = 2')
    t.append(f'nodes_path = "{WEB}/{community}/alle/data/nodes.json"')
    t.append(f'graph_path = "{WEB}/{community}/alle/data/graph.json"')
    t.append('[nodes.output.meshviewer.filter]')
    t.append(f'no_owner = {str(not kontakt).lower()}')
    t.append('')
    t.append('[[nodes.output.nodelist]]')
    t.append('enable = true')
    t.append(f'path = "{WEB}/{community}/alle/data/nodelist.json"')
    t.append('[nodes.output.nodelist.filter]')
    t.append(f'no_owner = {str(not kontakt).lower()}')
    t.append('')
    t.append('[database]')
    t.append('delete_after = "90d"')
    t.append('delete_interval = "1d"')
    t.append('')
    if community in ZEITREIHE:
        t.append('# Zeitreihen. Die Kontaktangabe schreibt yanic hier als Tag owner,')
        t.append('# no_owner gibt es fuer diesen Ausgang nicht; VictoriaMetrics wirft')
        t.append('# das Label beim Empfang weg (/etc/victoria-metrics/relabel.yml).')
        t.append('# delete_after wirkt hier nicht, die Aufbewahrung regelt VictoriaMetrics.')
        t.append('[[database.connection.influxdb]]')
        t.append('enable = true')
        t.append(f'address = "{ZEITREIHE[community]}"')
        t.append(f'database = "{community}"')
        t.append('username = ""')
        t.append('password = ""')
        t.append('')
    t.append('[[database.connection.logging]]')
    t.append('enable = false')
    t.append('path = "/var/log/yanic.log"')
    t.append('')
    print('\n'.join(t))
    return 0


if __name__ == '__main__':
    sys.exit(main())
