#!/usr/bin/env python3
"""Tests fuer den Startausschnitt in konfig-erzeugen.py:  python3 -m pytest web/"""
import importlib.util
import json
import os
import re

spec = importlib.util.spec_from_file_location('konfig', os.path.join(os.path.dirname(__file__), 'konfig-erzeugen.py'))
konfig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(konfig)


def haufen(la, lo, anzahl, streuung=0.05):
    """anzahl Punkte in einem Raster um la/lo, Abstand weit unter 25 km"""
    return [(la + streuung * (i % 5) / 4, lo + streuung * (i // 5) / 4) for i in range(anzahl)]


def test_einzelne_ausreisser_fallen_raus():
    orte = haufen(51.2, 6.9, 90) + [(39.55, 2.63), (39.55, 2.63), (53.29, 12.8)]
    kern = konfig.kern(orte)
    assert len(kern) == 90
    assert all(la > 51 for la, _ in kern)


def test_grosse_zweite_gruppe_bleibt():
    # wie das Siegerland: weit weg, aber gut ein Zehntel der Knoten
    orte = haufen(51.2, 6.9, 80) + haufen(50.9, 8.0, 15)
    assert len(konfig.kern(orte)) == 95


def test_kette_haelt_zusammen():
    # Punkte je 20 km auseinander bilden eine Gruppe, auch ueber 100 km
    orte = [(51.0 + i * 20 / 111.2, 7.0) for i in range(6)]
    assert len(konfig.kern(orte)) == 6


def test_wenige_punkte_unveraendert():
    orte = [(51.2, 6.9), (39.5, 2.6)]
    assert konfig.kern(orte) == orte


def test_rahmen_ohne_null_island_und_ausreisser(tmp_path):
    knoten = [{'location': {'latitude': la, 'longitude': lo}} for la, lo in haufen(51.2, 6.9, 30)]
    knoten += [{'location': {'latitude': 0.0, 'longitude': 0.0}},
               {'location': {'latitude': 39.55, 'longitude': 2.63}}, {}]
    datei = tmp_path / 'meshviewer.json'
    datei.write_text(json.dumps({'nodes': knoten}))
    (nord, west), (sued, ost) = konfig.rahmen(str(datei))
    assert 51.1 < sued < nord < 51.3
    assert 6.8 < west < ost < 7.0


def test_rahmen_ohne_datei_gibt_vorgabe(tmp_path):
    assert konfig.rahmen(str(tmp_path / 'fehlt.json')) == [[51.52, 7.05], [51.20, 7.55]]


def test_weitere_namen(tmp_path):
    p = tmp_path / 'namen.conf'
    p.write_text('# Kommentar\nneander/alle  a.example b.example  # Rest\n\n'
                 'neander/alle *.c.example\nkaputt\n')
    assert konfig.weitere_namen(str(p)) == ({'neander/alle': ['a.example', 'b.example', '*.c.example']}, {})


def test_weitere_namen_umleiten(tmp_path):
    p = tmp_path / 'namen.conf'
    p.write_text('neander/alle ziel.example\nneander/alle umleiten alt.example *.alt.example\n')
    assert konfig.weitere_namen(str(p)) == ({'neander/alle': ['ziel.example']},
                                             {'neander/alle': ['alt.example', '*.alt.example']})


def test_weitere_namen_ohne_datei(tmp_path):
    assert konfig.weitere_namen(str(tmp_path / 'fehlt.conf')) == ({}, {})


def test_gruppen(tmp_path):
    p = tmp_path / 'gruppen.conf'
    p.write_text('# Kommentar\nneander lvr 11_lvr,31_lvrno Freifunk LVR-HPH\nkaputt zeile\n')
    assert konfig.gruppen(str(p)) == [('neander', 'lvr', ['11_lvr', '31_lvrno'], 'Freifunk LVR-HPH')]


def test_statistik_links_sammelkarte():
    alle = [{'code': '11_lvr', 'host': 'lvr-hph'}, {'code': '31_lvrno', 'host': 'lvr-hph-nordost'}]
    href = konfig.statistik_links('neander/lvr', alle)[0]['href']
    assert 'var-domain=11_lvr&var-domain=31_lvrno' in href
    assert '$__all' in konfig.statistik_links('neander/alle', alle)[0]['href']
    assert 'var-domain=11_lvr' in konfig.statistik_links('neander/lvr-hph', alle)[0]['href']


def test_statistikdiagramme_nur_gesamtkarte():
    d = konfig.statistikdiagramme('neander/alle')
    assert [x['name'] for x in d] == ['Clients verbunden', 'Datenverkehr', 'Router online']
    assert all(x['datasourceType'] == 'prometheus-direct' and x['from'] == 'now-7d' for x in d)
    # $from/$to setzt die Karte ein, $__all bleibt fuer Grafana stehen
    assert all('from=$from&to=$to' in x['href'] and '$__all' in x['href'] for x in d)
    assert 'nf_karte:verkehr_bps' in d[1]['query']
    assert '"Management $1"' in d[1]['query']
    assert konfig.statistikdiagramme('neander/lvr') == []


# Kopf aus dem meshviewer-Build (Stand 13.2.0), gekuerzt
BUILD_KOPF = '''<!doctype html>
<html itemscope itemtype="http://schema.org/WebPage">
  <head>
    <meta charset="utf-8" />
    <meta itemprop="name" content="Meshviewer" />
    <meta
      name="description"
      itemprop="description"
      content="Knotenkarte - Zeigt alle Knoten"
    />
    <meta name="twitter:card" content="summary" />
    <meta name="og:title" content="Meshviewer" />
    <meta
      name="og:description"
      content="Meshviewer Knotenkarte - Zeigt alle Knoten"
    />
    <meta name="og:site_name" content="Meshviewer" />
    <meta name="og:type" content="website" />
    <title>Meshviewer - loading...</title>
    <link rel="manifest" href="./manifest.webmanifest">
  </head>
<body></body></html>'''


def test_kopf_ersetzen_ohne_bild():
    html = konfig.kopf_ersetzen(BUILD_KOPF, 'Neanderfunk-Karte', 'Neanderfunk', 'Text & mehr',
                                'https://karte.neanderfunk.de/')
    assert 'Meshviewer' not in html
    assert html.count('<title>') == 1 and '<title>Neanderfunk-Karte</title>' in html
    assert '<meta property="og:title" content="Neanderfunk-Karte" />' in html
    assert '<meta property="og:url" content="https://karte.neanderfunk.de/" />' in html
    assert 'content="Text &amp; mehr"' in html
    assert html.count('twitter:card') == 1 and 'content="summary"' in html
    assert 'og:image' not in html
    assert '<meta charset="utf-8" />' in html and 'rel="manifest"' in html
    assert html.index('mapserver:vorschau') < html.index('</head>')


def test_kopf_ersetzen_mit_bild():
    html = konfig.kopf_ersetzen(BUILD_KOPF, 'K', 'N', 'T', 'https://k/',
                                ('https://k/vorschau.png', 1200, 630), 'Alt')
    assert '<meta property="og:image" content="https://k/vorschau.png" />' in html
    assert 'og:image:width" content="1200"' in html
    assert 'content="summary_large_image"' in html


def test_png_groesse_und_vorschaubild(tmp_path):
    png = (b'\x89PNG\r\n\x1a\n' + b'\x00\x00\x00\x0dIHDR' + (1200).to_bytes(4, 'big')
           + (630).to_bytes(4, 'big') + b'\x08\x06\x00\x00\x00')
    (tmp_path / 'neander.png').write_bytes(png)
    (tmp_path / 'kaputt.png').write_bytes(b'kein png')
    assert konfig.png_groesse(tmp_path / 'neander.png') == (1200, 630)
    assert konfig.png_groesse(tmp_path / 'kaputt.png') is None
    assert konfig.vorschaubild('neander/lvr', tmp_path).endswith('neander.png')
    (tmp_path / 'neander-lvr.png').write_bytes(png)
    assert konfig.vorschaubild('neander/lvr', tmp_path).endswith('neander-lvr.png')
    assert konfig.vorschaubild('essen/alle', tmp_path) is None


def test_manifest_ersetzen():
    m = json.loads(konfig.manifest_ersetzen('{"name":"Meshviewer","lang":"en","icons":[1]}',
                                            'Neanderfunk-Karte', 'Karte', 'T'))
    assert m['name'] == 'Neanderfunk-Karte' and m['short_name'] == 'Karte'
    assert m['lang'] == 'de' and m['icons'] == [1]


def test_alte_namen_bauen_service_worker_ab():
    # Ohne eigenes /sw.js haelt der alte Service Worker die Karte unter dem
    # alten Namen fest, der 301 kommt nie an (09.11.2026)
    for vorlage in (konfig.NAMENSWECHSEL, konfig.UMLEITUNG):
        conf = vorlage % {'swabbau': konfig.SW_ABBAU, 'titel': 't', 'namen': 'alt.example',
                          'fqdn': 'alt.example', 'ziel': 'neu.example', 'grund': 'g',
                          'community': 'neander'}
        assert 'location = /sw.js' in conf
        assert conf.index('location = /sw.js') < conf.index('location / {')
    assert os.path.exists(os.path.join(os.path.dirname(__file__), 'sw-abbau.js'))


def test_gekuerzt_findet_gemeldete_modellnamen(tmp_path):
    knoten = [{'model': m} for m in (
        'Netgear R6120', 'TP-Link TL-WR1043ND v2', 'GL.iNet GL-AR150',
        'Ubiquiti UniFi AP Outdoor+', 'TP-Link TL-WR1043ND v2',
        'TP-Link Archer C6 v2 (EU/RU/JP)', 'TP-Link TL-WDR3600 v1',
        'TP-Link TL-WR2543N/ND',
        # nicht gekuerzt: andere Version oder Variante, genug Speicher,
        # USB-Port mit genug Flash
        'TP-Link CPE510 v1', 'TP-Link Archer C6 v2', 'Ubiquiti UniFi AC Pro',
        'Netgear WNDR3800', 'GL.iNet GL-MT300N v2')]
    knoten.append({})
    datei = tmp_path / 'meshviewer.json'
    datei.write_text(json.dumps({'nodes': knoten}))
    assert konfig.gekuerzt(str(datei), konfig.FIRMWARE_RUECKFALL) == [
        'GL.iNet GL-AR150', 'Netgear R6120', 'TP-Link Archer C6 v2 (EU/RU/JP)',
        'TP-Link TL-WDR3600 v1', 'TP-Link TL-WR1043ND v2',
        'TP-Link TL-WR2543N/ND', 'Ubiquiti UniFi AP Outdoor+']


def test_gekuerzt_ohne_datei(tmp_path):
    assert konfig.gekuerzt(str(tmp_path / 'fehlt.json'), konfig.FIRMWARE_RUECKFALL) == []


def test_rueckfall_ohne_doppelte_schluessel():
    alle = {n for liste in konfig.FIRMWARE_RUECKFALL.values() for n in liste}
    assert len({konfig.modellschluessel(n) for n in alle}) == len(alle)
    assert set(konfig.FIRMWARE_RUECKFALL) == {
        n for namen in konfig.FIRMWARE_LISTEN.values() for n in namen}


LUA = """-- Kopf
local usb_port = device({
    -- ath79-generic
    'netgear-wndr3800',
    'tp-link-tl-wdr3600-v1',  -- 8000k
})
-- davon mit weniger Flash
local usb_wenig_flash = device({
    'tp-link-tl-wdr3600-v1',  -- 8000k
    -- 'auskommentiert-v1',
})
local lowmem_64m = lowmem_dualradio or lowmem_singleradio
return usb_port, usb_wenig_flash
"""


def test_lua_listen():
    assert konfig.lua_listen(LUA) == {
        'usb_port': ['netgear-wndr3800', 'tp-link-tl-wdr3600-v1'],
        'usb_wenig_flash': ['tp-link-tl-wdr3600-v1']}


def test_firmware_listen_rueckfall_und_cache(tmp_path, monkeypatch):
    cache = str(tmp_path / 'listen.json')
    roh = konfig.firmware_listen.__wrapped__

    def kaputt():
        raise OSError('kein Netz')
    monkeypatch.setattr(konfig, 'firmware_abrufen', kaputt)
    assert roh(cache) is konfig.FIRMWARE_RUECKFALL

    frisch = {'lowmem_dualradio': ['a'], 'lowmem_singleradio': ['b'],
              'lowflash': ['c'], 'usb_wenig_flash': ['d']}
    monkeypatch.setattr(konfig, 'firmware_abrufen', lambda: frisch)
    assert roh(cache) == frisch
    assert json.loads(open(cache).read()) == frisch

    monkeypatch.setattr(konfig, 'firmware_abrufen', kaputt)
    assert roh(cache) == frisch


def test_knapp_2026(tmp_path):
    knoten = [{'model': m} for m in (
        'TP-Link Archer C6 v2 (EU/RU/JP)', 'Ubiquiti UniFi AP', 'D-Link DIR-505',
        # nicht knapp: ueber 512 KB, andere Variante oder anderes Geraet
        # derselben Familie
        'TP-Link Archer C7 v4', 'TP-Link Archer C6 v2',
        'Ubiquiti NanoStation M2')]
    datei = tmp_path / 'meshviewer.json'
    datei.write_text(json.dumps({'nodes': knoten}))
    assert konfig.knapp_2026(str(datei)) == [
        'D-Link DIR-505', 'TP-Link Archer C6 v2 (EU/RU/JP)']
    assert len(set(konfig.KNAPP_2026)) == len(konfig.KNAPP_2026) == 4


def test_firmware_branches():
    def branch(release):
        return next((b['name'] for b in konfig.FIRMWARE_BRANCHES if re.search(b['pattern'], release)), None)
    assert [branch(r) for r in ('26122313sta', '26122603bro', '26101802bro-probe', '24112329sackgasse')] == [
        'stable', 'broken', 'broken', 'sackgasse']
    assert [branch(r) for r in ('6.8.2.15592', '2026.1', 'stable-1.2.3', '')] == [None] * 4


def test_hinweise_rangfolge(tmp_path, monkeypatch):
    monkeypatch.setattr(konfig, 'firmware_listen', lambda: konfig.FIRMWARE_RUECKFALL)
    datei = tmp_path / 'meshviewer.json'
    datei.write_text(json.dumps({'nodes': [
        {'model': 'D-Link DIR-505'}, {'model': 'Ubiquiti UniFi AP'}]}))
    h = konfig.hinweise(str(datei))
    assert [x['className'] for x in h] == ['eol', 'deprecated', 'hinweis']
    assert 'D-Link DIR-505' in h[1]['models'] and 'D-Link DIR-505' in h[2]['models']
    # der UniFi AP liegt mit 728 KB ueber der Grenze von 512 KB
    assert h[2]['models'] == ['D-Link DIR-505']
    assert all(x['text'] for x in h) and h[0]['short'] and h[1]['short']


def test_https_upstreams_pruefen_das_zertifikat():
    """Nominatim und idm: proxy_ssl_verify mit Tiefe 3 (Let's Encrypt, 20.12.2026)"""
    werte = {k: '' for k in ('titel', 'fqdn', 'namen', 'host', 'servername', 'kanonisch', 'web', 'vorgabe',
                             'api', 'service')}
    for text in (konfig.VHOST % dict(werte, resolver='127.0.0.53', tls_pruefen=konfig.TLS_PRUEFEN,
                                     nosniff=konfig.NOSNIFF, csp="default-src 'self'"),
                 konfig.SERVICE % {'resolver': '127.0.0.53', 'tls_pruefen': konfig.TLS_PRUEFEN,
                                   'nosniff': konfig.NOSNIFF}):
        bloecke = [b for b in text.split('location') if re.search(r'proxy_pass\s+\$', b) and 'https://' in b]
        assert bloecke
        for b in bloecke:
            b = re.sub(r'[ \t]+', ' ', b)
            assert 'proxy_ssl_verify on;' in b and 'proxy_ssl_verify_depth 3;' in b
            assert 'proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;' in b


CSP_KONFIG = {
    'mapLayers': [{'url': 'https://{s}.tile.example.org/{z}/{x}/{y}.png'}, {'url': 'https://tiles.example/x?'}],
    'devicePictures': '/pictures-svg/{MODEL_NORMALIZED}.svg',
    'nodeInfos': [{'href': 'https://grafana.example/d/x', 'name': 'Grafana'}],
    'prometheus': {'url': 'https://zeit.example/nf/prom'},
    'serviceOverrides': 'https://zeit.example/nf/overrides.json',
    'reverseGeocodingApi': '/nf/ort/reverse',
    'dataPath': ['./data/', 'https://daten.example:8443/data/'],
}


def test_csp_aus_der_konfiguration():
    """Fremde Hosts je Karte aus ihrer config.json (20.12.2026)"""
    c = konfig.csp(CSP_KONFIG)
    teile = {s.split()[0]: s.split()[1:] for s in c.split('; ')}
    assert teile['script-src'] == ["'self'"]
    assert teile['img-src'] == ["'self'", 'data:', 'blob:', 'https://*.tile.example.org', 'https://tiles.example']
    assert teile['connect-src'] == ["'self'", 'https://daten.example:8443', 'https://zeit.example']
    assert teile['object-src'] == ["'none'"] and 'frame-ancestors' not in teile
    # Links (href) sind keine Quellen; nichts, was die nginx-Zeile bricht
    assert 'grafana.example' not in c and '"' not in c and 'None' not in c
    assert konfig.csp({}) == konfig.csp({'dataPath': './data/', 'prometheus': {}})


def bloecke(text):
    """(Kopf, Inhalt) jeder location in einer nginx-Konfiguration, Inhalt mit
    verschachtelten Bloecken."""
    aus = []
    for m in re.finditer(r'location\b[^{;]*\{', text):
        tiefe, i = 1, m.end()
        while tiefe:
            tiefe += {'{': 1, '}': -1}.get(text[i], 0)
            i += 1
        aus.append((m.group(0), text[m.end():i - 1]))
    return aus


def test_nosniff_auch_in_locations_mit_eigenem_add_header():
    """nginx vererbt add_header nicht in Locations mit eigenem add_header"""
    werte = {k: '' for k in ('titel', 'fqdn', 'namen', 'host', 'servername', 'kanonisch', 'web', 'vorgabe')}
    api = konfig.API % {'web': '/w', 'community': 'neander', 'nosniff': konfig.NOSNIFF}
    service = konfig.SERVICE % {'resolver': '127.0.0.53', 'tls_pruefen': konfig.TLS_PRUEFEN, 'nosniff': konfig.NOSNIFF}
    vhost = konfig.VHOST % dict(werte, api=api, service=service, resolver='127.0.0.53',
                                tls_pruefen=konfig.TLS_PRUEFEN, nosniff=konfig.NOSNIFF, csp=konfig.csp(CSP_KONFIG))
    prom = open(os.path.join(os.path.dirname(__file__), '..', 'zeitreihe', 'nginx-prom.conf'), encoding='utf-8').read()
    assert konfig.NOSNIFF in vhost[:vhost.index('location')]
    geprueft = 0
    for kopf, inhalt in bloecke(vhost) + bloecke(prom):
        if 'add_header' in inhalt:
            geprueft += 1
            assert 'X-Content-Type-Options "nosniff" always;' in inhalt, kopf
    assert geprueft >= 12
    seite = dict(bloecke(vhost))['location = /index.html {']
    assert 'add_header Content-Security-Policy "%s" always;' % konfig.csp(CSP_KONFIG) in seite


def test_rahmen_vorgabe_je_community(tmp_path):
    """Hamburg ohne Koordinaten: Startausschnitt ueber Hamburg (21.12.2026)"""
    datei = tmp_path / 'meshviewer.json'
    datei.write_text(json.dumps({'nodes': [{'node_id': 'a'}, {'node_id': 'b', 'location': None}]}))
    hh = konfig.RAHMEN_VORGABE['hamburg']
    assert konfig.rahmen(str(datei), vorgabe=hh) == hh
    assert konfig.rahmen(str(datei)) == [[51.52, 7.05], [51.20, 7.55]]
    (nord, west), (sued, ost) = hh
    assert nord > sued and ost > west and 53 < sued < nord < 54 and 9.5 < west < ost < 10.5


def test_altgeraete_nur_aus_der_liste(tmp_path):
    """Domain und Modell meldet der Knoten selbst; eine gefaelschte
    _EOL-Domain darf kein aktuelles Modell zum Altgeraet machen."""
    datei = tmp_path / 'meshviewer.json'
    datei.write_text(json.dumps({'nodes': [
        {'domain': '04_hld_EOL', 'model': 'Cudy WR3000 v1'},
        {'domain': '04_hld_EOL', 'model': 'TP-Link TL-WR841N/ND v9'},
        {'domain': '04_hld', 'model': 'Cudy M3000 v1'}]}))
    eol = konfig.hinweise(str(datei))[0]['models']
    assert eol == sorted(konfig.ALTGERAETE)
    assert konfig.eol_unbekannt(str(datei)) == ['Cudy WR3000 v1']
    assert konfig.eol_unbekannt(str(tmp_path / 'fehlt.json')) == []
