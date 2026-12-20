# SPDX-License-Identifier: BSD-3-Clause
"""Gemeinsames fuer Annahme und Auswertung der HVB-Ortung (Prototyp).

Format der Meldung: Version 1, abgestimmt mit der Packages-Session
(20.11.2026), Konzept Neanderfunk/packages docs/konzept-hvb-ortung.md 4.3.
Regel fuer Mesh-Partner: Entscheidung E11 im Konzept (4.4).
lan_mesh/lan_switch: Knoten in 25_hvb mit LAN-Mesh-Nachbarn genau einer
anderen Domain schalten selbst um (adorfer 20.11.2026, Konzept 4.3/4.4);
dafuer keine Auswertung, kein Manifest, E12 gilt nicht.
"""
import ipaddress
import json
import math
import re

FORMAT_VERSION = 1
# \Z statt $: $ liesse ein Zeilenende hinten zu
NODE_ID = re.compile(r'^[0-9a-f]{12}\Z')
MAX_NETZE = 200   # der Knoten schickt hoechstens 50; Puffer gegen Unsinn
MAX_BYTES = 65536
MAX_TEXT = 128    # Kurzangaben (Domain, Release, Mesh-ID, MAC, Interface)

# Mesh-IDs, die nichts ueber den Standort sagen
MESH_OHNE_AUSSAGE = {'hvb-mesh'}


class Ungueltig(ValueError):
    pass


def _keine_konstante(name):
    raise Ungueltig('%s ist keine Zahl' % name)


def laden(text):
    """json.loads ohne NaN und Infinity (die Python sonst annimmt)."""
    return json.loads(text, parse_constant=_keine_konstante)


def zahl(x):
    """Endliche Zahl, kein true/false."""
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _text(x, laenge=MAX_TEXT):
    return isinstance(x, str) and len(x) <= laenge


def _felder(d, namen, wo, pruef=_text, was='Zeichenkette'):
    """Optionale Felder von d: wenn da (und nicht null), dann passend."""
    for k in namen:
        if d.get(k) is not None and not pruef(d[k]):
            raise Ungueltig('%s.%s: %s' % (wo, k, was))


def pruefen(m):
    """Wirft Ungueltig, wenn die Meldung nicht zum Format passt. Gibt die
    Zahl der Netze zurueck. Unbekannte Felder sind erlaubt (spaetere
    Versionen), fehlende optionale auch. Was die Auswertung liest, muss den
    Typ aus dem Format haben (20.12.2026): Eine Meldung mit mesh_id als
    Liste oder exit_ip als Zahl kam sonst durch und brach danach jeden Lauf
    von Auswertung und Manifest ab, bis sie nach 14 Tagen geloescht war.
    Die Auswertung prueft die abgelegten Meldungen noch einmal so."""
    if not isinstance(m, dict):
        raise Ungueltig('kein JSON-Objekt')
    if m.get('v') != FORMAT_VERSION:
        raise Ungueltig('v muss %d sein' % FORMAT_VERSION)
    if not isinstance(m.get('node_id'), str) or not NODE_ID.match(m['node_id']):
        raise Ungueltig('node_id: 12 Hexziffern, klein')
    _felder(m, ('domain', 'release'), 'meldung')
    wifi = m.get('wifi', [])
    if wifi == {}:  # jsonc: leeres Array als {}
        wifi = []
    if not isinstance(wifi, list) or len(wifi) > MAX_NETZE:
        raise Ungueltig('wifi: Liste mit hoechstens %d Eintraegen' % MAX_NETZE)
    for w in wifi:
        if not isinstance(w, dict) or not _text(w.get('bssid')):
            raise Ungueltig('wifi: Eintraege brauchen bssid')
        if not zahl(w.get('signal')):
            raise Ungueltig('wifi: Eintraege brauchen signal')
        _felder(w, ('mesh_id',), 'wifi')
        _felder(w, ('ssid',), 'wifi', lambda x: isinstance(x, str))
        _felder(w, ('freq',), 'wifi', zahl, 'Zahl')
    lm = m.get('lan_mesh', [])
    if not (lm == {} or isinstance(lm, list) and len(lm) <= MAX_NETZE):
        raise Ungueltig('lan_mesh: Liste (leer auch als {})')
    for n in lan_mesh(m):
        if not isinstance(n, dict):
            raise Ungueltig('lan_mesh: Eintraege muessen Objekte sein')
        _felder(n, ('iface', 'mac', 'node_id', 'domain'), 'lan_mesh')
    if 'lan_switch' in m and not _text(m['lan_switch']):
        raise Ungueltig('lan_switch: Domain als Zeichenkette')
    ex = m.get('exit_ip')
    if ex not in (None, []):   # [] wie {} bei jsonc
        if not isinstance(ex, dict):
            raise Ungueltig('exit_ip: Objekt')
        _felder(ex, list(ex), 'exit_ip')
    u = m.get('uplink')
    if u is not None:
        if not isinstance(u, dict):
            raise Ungueltig('uplink: Objekt')
        _felder(u, ('vpn',), 'uplink', lambda x: isinstance(x, bool), 'true oder false')
        _felder(u, ('gw_via', 'gw_nexthop'), 'uplink')
        _felder(u, ('mesh_macs',), 'uplink', lambda x: x == {} or isinstance(x, list) and len(x) <= MAX_NETZE
                and all(_text(y) for y in x), 'Liste von MACs')
    return len(wifi)


# --- Absender (adorfer 20.12.2026) -----------------------------------------
# Echte Meldungen kommen ueber das Mesh von 25_hvb: IPv6 aus dessen Praefix,
# hinten die EUI-64 der primaeren MAC, also der node_id (Gluon gibt sie
# br-client). Am 20.12.2026 traf das auf alle 9 gespeicherten Meldungen zu.
# IPv4 kaeme aus dem Heimnetz des Betreibers und laesst sich nicht pruefen.
#
# Das Praefix kommt von map6 selbst: was auf bat-25_hvb per RA ankommt.
# Wechselt 25_hvb zu einem anderen Supernode, gilt auch dessen 25er-Netz:
# Adressplan der Supernodes <Block /48>:<Supernode><Domain>::/64, die
# Domainnummer hexadezimal im letzten Byte der vierten Gruppe (25 = 0x19),
# Bloecke wie auf einer bat-Schnittstelle einer Neanderfunk-Domain auf map6
# (bat-<NN>_<kuerzel>); die anderer Communities zaehlen nicht.
QUELL_BAT = 'bat-25_hvb'
QUELL_NUMMER = 25
EIGENE_BAT = re.compile(r'^bat-[0-9]{2}_')
ULA = ipaddress.IPv6Network('fc00::/7')


def eui64(node_id):
    """Die hinteren 8 Byte der SLAAC-Adresse zur node_id (primaere MAC)."""
    b = bytearray(bytes.fromhex(node_id))
    b[0] ^= 0x02
    return bytes(b[:3]) + b'\xff\xfe' + bytes(b[3:])


def bat_praefixe(pfad='/proc/net/if_inet6', quelle=QUELL_BAT):
    """(Praefixe /64 auf bat-25_hvb, Bloecke /48 auf bat-<NN>_*), jeweils
    nur globale Adressen ohne ULA. Zeilenformat von /proc/net/if_inet6:
    Adresse, Index, Praefixlaenge, Scope, Flags, Name (Zahlen hexadezimal)."""
    eigene, bloecke = set(), set()
    with open(pfad, encoding='ascii') as f:
        for zeile in f:
            t = zeile.split()
            if len(t) < 6 or not EIGENE_BAT.match(t[5]) or t[3] != '00':
                continue
            a = ipaddress.IPv6Address(bytes.fromhex(t[0]))
            if a in ULA:
                continue
            bloecke.add(ipaddress.IPv6Network((a, 48), strict=False))
            if t[5] == quelle and int(t[2], 16) == 64:
                eigene.add(ipaddress.IPv6Network((a, 64), strict=False))
    return eigene, bloecke


def absender_pruefen(absender, node_id, praefixe):
    """Wirft Ungueltig, wenn die Meldung nicht vom Knoten selbst aus dem
    Mesh von 25_hvb kommt. praefixe: Ergebnis von bat_praefixe. node_id
    None: nur das Netz pruefen (vor dem Lesen der Meldung)."""
    try:
        a = ipaddress.ip_address(absender or '')
    except ValueError:
        raise Ungueltig('Absender unbekannt')
    if a.version != 6 or a.ipv4_mapped:
        raise Ungueltig('nur IPv6 aus dem Mesh von 25_hvb')
    eigene, bloecke = praefixe
    netz = ipaddress.IPv6Network((a, 64), strict=False)
    fuenfundzwanziger = a.packed[7] == QUELL_NUMMER and any(a in b for b in bloecke)
    if netz not in eigene and not fuenfundzwanziger:
        raise Ungueltig('Absender nicht aus dem Mesh von 25_hvb')
    if node_id is not None and a.packed[8:] != eui64(node_id):
        raise Ungueltig('Absender passt nicht zur node_id')


def lan_mesh(m):
    """LAN-Mesh-Nachbarn als Liste. jsonc schreibt ein leeres Array als {}."""
    lm = m.get('lan_mesh')
    return lm if isinstance(lm, list) else []


def meshids_lesen(pfad):
    z = {}
    for zeile in open(pfad, encoding='utf-8'):
        t = zeile.split('#', 1)[0].split()
        if len(t) >= 2:
            z[t[0]] = t[1]
    return z


def mesh_partner(wifi, meshids):
    """Je gesehener Mesh-ID: Domain (oder None), staerkster Pegel, Zahl der
    BSSIDs. Gibt {mesh_id: {...}} zurueck."""
    p = {}
    for w in wifi:
        mid = w.get('mesh_id') or ''
        if not mid:
            continue
        e = p.setdefault(mid, {'domain': meshids.get(mid), 'staerkster': None, 'bssids': set()})
        e['bssids'].add(w['bssid'].lower())
        s = w['signal']
        if e['staerkster'] is None or s > e['staerkster']:
            e['staerkster'] = s
    for e in p.values():
        e['bssids'] = len(e['bssids'])
    return p


def zieldomain(partner, schwelle):
    """Regel E11 als Trockenlauf: eine Domain kommt in Frage mit einem
    Mesh-Punkt ab <schwelle> dBm oder mit zwei Mesh-Punkten beliebigen
    Pegels. Mehrere Kandidaten: der staerkste Mesh-Punkt entscheidet.
    hvb-mesh und unbekannte Mesh-IDs zaehlen nicht. Gibt Domain oder None."""
    je_domain = {}
    for mid, e in partner.items():
        if mid in MESH_OHNE_AUSSAGE or not e['domain']:
            continue
        d = je_domain.setdefault(e['domain'], {'staerkster': e['staerkster'], 'bssids': 0})
        d['bssids'] += e['bssids']
        d['staerkster'] = max(d['staerkster'], e['staerkster'])
    kandidaten = [(d['staerkster'], dom) for dom, d in je_domain.items()
                  if d['staerkster'] >= schwelle or d['bssids'] >= 2]
    return max(kandidaten)[1] if kandidaten else None


def _macs(liste):
    return {x.lower() for x in liste if isinstance(x, str)} if isinstance(liste, list) else set()


def darf_gehen(m, andere):
    """Regel E12 (adorfer 20.11.2026, Konzept 4.4 "Wer darf gehen?",
    a2ac1fd) als Trockenlauf, allein aus den Meldungen; kein Abgleich mit
    Kartendaten. m: letzte Meldung des Knotens X, andere: die letzten
    Meldungen aller Knoten. Gibt (True/False/None, Grund) zurueck; None
    heisst unklar, also nicht verschieben.

    - X meldet vpn false: nein.
    - Ein Knoten derselben Domain mit vpn false meldet als gw_nexthop eine
      MAC aus den mesh_macs von X, geht also ueber X ins Netz: nein.
    - Sonst ja. Ketten erledigen sich, weil jeder Knoten ohne VPN seinen
      eigenen Next Hop meldet.
    - Fehlen uplink, gw_nexthop oder mesh_macs: unklar."""
    u = m.get('uplink')
    if not isinstance(u, dict) or 'vpn' not in u:
        return None, 'kein Feld uplink in der Meldung'
    if not u['vpn']:
        return False, 'kein eigener VPN-Uplink (gw_via %s)' % u.get('gw_via', '?')
    if not u.get('gw_nexthop'):
        return None, 'gw_nexthop fehlt'
    eigene = _macs(u.get('mesh_macs'))
    if not eigene:
        return None, 'mesh_macs fehlen'
    haengen = sorted(
        a['node_id'] for a in andere
        if a.get('node_id') != m['node_id'] and a.get('domain') == m.get('domain')
        and isinstance(a.get('uplink'), dict) and a['uplink'].get('vpn') is False
        and str(a['uplink'].get('gw_nexthop', '')).lower() in eigene)
    if haengen:
        return False, 'ueber ihn gehen ins Netz: ' + ', '.join(haengen)
    return True, 'eigener VPN-Uplink, kein Knoten ohne VPN geht ueber ihn'


# --- Teil 2: Position zu Domain (adorfer 21.11.2026) ----------------------
# Konzept 4.4 Schritte 2 bis 4. Domainflaechen als Feld aus Gauss-Kernen
# ueber die Knoten je Ortsdomain, wie der Community-Finder von Mitfunken
# (mitfunken docs/community-survey.md, "Community-Finder"); Kerne um den
# Genauigkeitsradius verbreitert.

DIASPORA = '21_dias'
# Ueber die Position nie Ziel (Mesh-only, adorfer 20.11.), dazu Diaspora und
# HVB selbst; alle anderen Domains aus meshids.conf sind Ortsdomains.
POSITION_NIE = {'11_lvr', '31_lvrno', '32_lvrnw', '33_lvrmo', '34_lvrmw', '35_lvrso', '36_lvrsw',
                '12_dusuk', '18_nefuk', '22_dusukn', '23_dusuks', '24_dusukw',
                DIASPORA, '25_hvb'}
SIGMAS_KM = (3, 8, 20)    # Stufen; was erst danach Feld haette, liegt ausserhalb
MINFELD = 1.0
UEBERLAPP = 0.35          # zweite Domain ab 35 % des Feldes: im Bericht als unklar
MAX_GENAUIGKEIT = 5000    # E10, Meter; darueber oder ohne: Klaerung von Hand
BALLUNG_KM = 6            # Nachbarschaft fuer Ballungen
BALLUNG_MIN = 3           # Ballung ab so vielen Knoten ist Kerngebiet
NAHE_KM = 25              # Einzelknoten so nah an einem Kern zaehlen mit
RASTER_M = 200            # gespeicherte Positionen (Konzept 4.4 Punkt 7)


def karten_domain(n):
    """Domaincode eines Knotens aus meshviewer.json. Alte Knoten stehen dort
    mit site_code wie nef-05_mon, Multi-Domain-Knoten mit dem Domaincode."""
    d = n.get('domain') or ''
    v, _, h = d.partition('-')
    return h if h[:2].isdigit() else d


def positionsziele(meshids):
    return sorted(set(meshids.values()) - POSITION_NIE)


def ort_gueltig(lat, lon):
    """Falschkoordinaten wie Mitfunken sammeln.py ort(): Null Island,
    lat == lon, ausserhalb des Gradbereichs."""
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (lat, lon)):
        return False
    return lat != 0 and lon != 0 and lat != lon and -90 <= lat <= 90 and -180 <= lon <= 180


def abstand_km(a, b):
    """Naeherung fuer kurze Strecken (lat, lon in Grad)."""
    x = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    y = math.radians(b[0] - a[0])
    return 6371.0 * math.hypot(x, y)


def vergroebern(lat, lon, raster_m=RASTER_M):
    s = raster_m / 111320.0
    t = s / max(math.cos(math.radians(lat)), 0.01)
    return round(round(lat / s) * s, 5), round(round(lon / t) * t, 5)


# WLANs mit solchen SSIDs gehen nie an einen Ortungsanbieter
FREIFUNK_SSID = re.compile(r'freifunk|neanderfunk|ffnef|eulenfunk', re.I)


def sparsam(m):
    """Die Meldung so, wie sie abgelegt wird (adorfer 15.12.2026, Konzept
    4.4 Punkt 7): keine SSIDs, nur das Merkmal "freifunk" fuer den Filter
    vor dem Anbieter, und eingetragene Koordinaten gleich im 200-m-Raster.
    Was die Auswertung braucht (BSSID, Pegel, Mesh-ID, Frequenz), bleibt.
    Ungueltige Koordinaten bleiben stehen, damit die Auswertung den
    Klaerungsfall zeigt; sie verraten keinen Ort."""
    m = dict(m)
    if isinstance(m.get('wifi'), list):
        netze = []
        for w in m['wifi']:
            w = dict(w)
            ssid = w.pop('ssid', None)
            if isinstance(ssid, str) and FREIFUNK_SSID.search(ssid):
                w['freifunk'] = True
            netze.append(w)
        m['wifi'] = netze
    c = m.get('coordinates')
    if isinstance(c, dict) and ort_gueltig(c.get('lat'), c.get('lon')):
        lat, lon = vergroebern(c['lat'], c['lon'])
        m['coordinates'] = dict(c, lat=lat, lon=lon)
    return m


def kern(punkte):
    """Kerngebiet einer Domain: Ballungen (Nachbarschaft BALLUNG_KM) ab
    BALLUNG_MIN Knoten, dazu Einzelknoten bis NAHE_KM daneben. Weiter
    entfernte gelten als extraterritorial und ziehen nicht."""
    n = len(punkte)
    gruppe = list(range(n))

    def wurzel(i):
        while gruppe[i] != i:
            gruppe[i] = gruppe[gruppe[i]]
            i = gruppe[i]
        return i
    for i in range(n):
        for j in range(i + 1, n):
            if abstand_km(punkte[i], punkte[j]) <= BALLUNG_KM:
                gruppe[wurzel(i)] = wurzel(j)
    groesse = {}
    for i in range(n):
        groesse[wurzel(i)] = groesse.get(wurzel(i), 0) + 1
    gross = [p for i, p in enumerate(punkte) if groesse[wurzel(i)] >= BALLUNG_MIN]
    nah = [p for i, p in enumerate(punkte) if groesse[wurzel(i)] < BALLUNG_MIN
           and any(abstand_km(p, q) <= NAHE_KM for q in gross)]
    return gross + nah


def feld(p, punkte, sigma_km):
    f = 0.0
    for q in punkte:
        d = abstand_km(p, q)
        if d < 3 * sigma_km:
            f += math.exp(-(d / sigma_km) ** 2)
    return f


def position_ziel(p, genauigkeit_m, flaechen):
    """Domain zur Position p = (lat, lon). flaechen: {domain: [(lat, lon)]}
    (Kerngebiete). Stufen SIGMAS_KM, jede um die Genauigkeit verbreitert
    (sigma_eff = sqrt(sigma^2 + acc^2)); in der ersten Stufe mit Feld ab
    MINFELD gewinnt das staerkste Feld. Kein Feld bis zur letzten Stufe:
    ausserhalb unseres Gebiets, also 21_dias. Gibt ein dict mit ziel,
    stufe_km (None ausserhalb), feld und unklar (zweite Domain ab
    UEBERLAPP oder None)."""
    acc = (genauigkeit_m or 0) / 1000.0
    for s in SIGMAS_KM:
        se = math.sqrt(s * s + acc * acc)
        f = sorted(((feld(p, pk, se), d) for d, pk in flaechen.items()), reverse=True)
        if f and f[0][0] >= MINFELD:
            zweite = f[1] if len(f) > 1 and f[1][0] >= UEBERLAPP * f[0][0] else None
            return {'ziel': f[0][1], 'stufe_km': s, 'feld': round(f[0][0], 2),
                    'unklar': zweite[1] if zweite else None}
    return {'ziel': DIASPORA, 'stufe_km': None, 'feld': None, 'unklar': None}
