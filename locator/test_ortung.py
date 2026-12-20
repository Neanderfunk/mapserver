# SPDX-License-Identifier: BSD-3-Clause
import json
import os
import sys
import threading
import urllib.request
import urllib.error

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortung  # noqa: E402

MESHIDS = {'vel-mesh': '01_vel', 'met-mesh': '02_met', 'hvb-mesh': '25_hvb', 'lvrno-mesh': '31_lvrno'}


def w(bssid, mesh_id='', signal=-60):
    return {'bssid': bssid, 'ssid': '', 'mesh_id': mesh_id, 'signal': signal, 'freq': 2437}


def meldung(**k):
    m = {'v': 1, 'node_id': '0123456789ab', 'domain': '25_hvb', 'wifi': []}
    m.update(k)
    return m


def test_pruefen_gut():
    assert ortung.pruefen(meldung(wifi=[w('aa:bb:cc:dd:ee:ff')])) == 1


@pytest.mark.parametrize('m', [
    [], meldung(v=2), meldung(node_id='0123456789AB'), meldung(node_id='x'),
    meldung(wifi='x'), meldung(wifi=[{'signal': -1}]), meldung(wifi=[{'bssid': 'a'}]),
])
def test_pruefen_schlecht(m):
    with pytest.raises(ortung.Ungueltig):
        ortung.pruefen(m)


def ziel(wifi, s=-75):
    return ortung.zieldomain(ortung.mesh_partner(wifi, MESHIDS), s)


def test_ein_starker_punkt_reicht():
    assert ziel([w('1', 'vel-mesh', -70)]) == '01_vel'


def test_ein_schwacher_punkt_reicht_nicht():
    assert ziel([w('1', 'vel-mesh', -78)]) is None
    assert ziel([w('1', 'vel-mesh', -78)], -80) == '01_vel'


def test_zwei_punkte_beliebig():
    assert ziel([w('1', 'vel-mesh', -90), w('2', 'vel-mesh', -91)]) == '01_vel'


def test_dieselbe_bssid_zaehlt_einmal():
    assert ziel([w('1', 'vel-mesh', -90), w('1', 'vel-mesh', -88)]) is None


def test_staerkster_entscheidet():
    assert ziel([w('1', 'vel-mesh', -70), w('2', 'met-mesh', -60)]) == '02_met'


def test_hvb_und_unbekannt_zaehlen_nicht():
    assert ziel([w('1', 'hvb-mesh', -40), w('2', 'xyz-mesh', -40)]) is None


def test_lvr_ueber_mesh_erlaubt():
    assert ziel([w('1', 'lvrno-mesh', -60)]) == '31_lvrno'


def test_meshids_conf_eindeutig():
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'meshids.conf')
    ids = [z.split()[0] for z in open(pfad) if z.strip() and not z.startswith('#')]
    assert len(ids) == len(set(ids)) and 'hvb-mesh' in ids


# /proc/net/if_inet6 von map6 im Kleinen (Dokumentationspraefix statt der
# echten): bat-25_hvb im Block 2001:db8:2f00::/48 mit Supernode 07, Domain
# 0x19; bat-01_vel in einem zweiten Block; Link-local, ULA und ens18 zaehlen nicht.
INET6 = """20010db82f0007190000000000000001 1a 40 00 80 bat-25_hvb
fd66666e656664190000000000000001 1a 40 00 80 bat-25_hvb
fe800000000000000000000000000001 1a 40 20 80 bat-25_hvb
20010db8aaaa04010000000000000001 05 40 00 80 bat-01_vel
20010db8bbbb00000000000000000001 02 40 00 80 ens18
20010db8cccc12190000000000000001 07 40 00 80 bat-ffhh_sued
"""
# node_id 0123456789ab: EUI-64 0323:45ff:fe67:89ab
GUT = '2001:db8:2f00:719:323:45ff:fe67:89ab'


@pytest.fixture
def praefixe(tmp_path):
    p = tmp_path / 'if_inet6'
    p.write_text(INET6)
    return ortung.bat_praefixe(str(p))


def test_bat_praefixe(praefixe):
    eigene, bloecke = praefixe
    assert {str(n) for n in eigene} == {'2001:db8:2f00:719::/64'}
    assert {str(n) for n in bloecke} == {'2001:db8:2f00::/48', '2001:db8:aaaa::/48'}


def test_eui64():
    assert ortung.eui64('0123456789ab').hex() == '032345fffe6789ab'
    assert ortung.eui64('deadbeef0001').hex() == 'dcadbefffeef0001'


def test_absender_vom_knoten_selbst(praefixe):
    ortung.absender_pruefen(GUT, '0123456789ab', praefixe)


@pytest.mark.parametrize('absender,grund', [
    ('', 'unbekannt'),
    ('192.0.2.10', 'nur IPv6'),
    ('::ffff:192.0.2.10', 'nur IPv6'),
    ('2001:db8:9999:719:323:45ff:fe67:89ab', 'nicht aus dem Mesh'),   # fremder Block
    ('2001:db8:2f00:718:323:45ff:fe67:89ab', 'nicht aus dem Mesh'),   # Domain 24
    ('fd66:666e:6566:6419:323:45ff:fe67:89ab', 'nicht aus dem Mesh'),  # ULA
    ('2001:db8:2f00:719:323:45ff:fe67:89ac', 'node_id'),               # anderer Knoten
    ('2001:db8:2f00:719::1234', 'node_id'),
])
def test_absender_abgelehnt(praefixe, absender, grund):
    with pytest.raises(ortung.Ungueltig, match=grund):
        ortung.absender_pruefen(absender, '0123456789ab', praefixe)


def test_absender_25er_netz_eines_anderen_supernodes(praefixe):
    """Wechselt 25_hvb den Supernode, gilt dessen :<sn>19::/64 im bekannten Block."""
    ortung.absender_pruefen('2001:db8:aaaa:319:323:45ff:fe67:89ab', '0123456789ab', praefixe)
    with pytest.raises(ortung.Ungueltig):
        ortung.absender_pruefen('2001:db8:aaaa:318:323:45ff:fe67:89ab', '0123456789ab', praefixe)
    # Block einer anderen Community: deren 25er-Netz ist nicht 25_hvb
    with pytest.raises(ortung.Ungueltig):
        ortung.absender_pruefen('2001:db8:cccc:1219:323:45ff:fe67:89ab', '0123456789ab', praefixe)


def test_ohne_praefixe_nimmt_niemand_an():
    with pytest.raises(ortung.Ungueltig):
        ortung.absender_pruefen(GUT, '0123456789ab', (set(), set()))


@pytest.fixture
def server(tmp_path, monkeypatch):
    (tmp_path / 'if_inet6').write_text(INET6)
    monkeypatch.setenv('LOCATOR_INET6', str(tmp_path / 'if_inet6'))
    ablage = tmp_path / 'eingang'
    ablage.mkdir()
    tmp_path = ablage
    monkeypatch.setenv('LOCATOR_ABLAGE', str(tmp_path))
    import importlib
    import annahme
    importlib.reload(annahme)
    s = annahme.ThreadingHTTPServer(('127.0.0.1', 0), annahme.Annahme)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield 'http://127.0.0.1:%d' % s.server_address[1], tmp_path
    s.shutdown()


def post(url, daten, absender=GUT):
    r = urllib.request.Request(url, data=daten, method='POST',
                               headers={'Content-Type': 'application/json', 'X-Locator-Absender': absender,
                                        'X-Forwarded-For': '192.0.2.10'})
    try:
        with urllib.request.urlopen(r) as a:
            return a.status, json.load(a)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def test_annahme_legt_ab(server):
    url, ablage = server
    st, a = post(url + '/hvb/locate', json.dumps(meldung(wifi=[w('1')])).encode())
    assert (st, a) == (200, {'angenommen': True, 'netze': 1})
    dateien = list(ablage.glob('*/*.json'))
    assert len(dateien) == 1 and oct(dateien[0].stat().st_mode & 0o777) == '0o600'
    e = json.load(open(dateien[0]))
    assert e['absender'] == GUT and e['meldung']['node_id'] == '0123456789ab'
    assert 'x_forwarded_for' not in e


def test_annahme_nur_vom_knoten_selbst(server):
    url, ablage = server
    daten = json.dumps(meldung(wifi=[w('1')])).encode()
    assert post(url + '/hvb/locate', daten, absender='192.0.2.10')[0] == 403
    assert post(url + '/hvb/locate', daten, absender='2001:db8:2f00:719::1')[0] == 403
    assert post(url + '/hvb/locate', daten, absender='')[0] == 403
    assert not list(ablage.glob('*/*.json'))


def test_annahme_legt_sparsam_ab(server):
    url, ablage = server
    netze = [dict(w('a0:00:00:00:00:01'), ssid='FRITZ!Box 7590 XY'),
             dict(w('a0:00:00:00:00:02'), ssid='Freifunk'),
             dict(w('a0:00:00:00:00:03', 'vel-mesh'))]
    m = meldung(wifi=netze, coordinates={'lat': 51.23456, 'lon': 6.98765})
    assert post(url + '/hvb/locate', json.dumps(m).encode())[0] == 200
    roh = list(ablage.glob('*/*.json'))[0].read_text()
    assert '"ssid"' not in roh and 'FRITZ' not in roh and '51.23456' not in roh
    a = json.loads(roh)['meldung']
    assert [x.get('freifunk') for x in a['wifi']] == [None, True, None]
    assert [x['bssid'] for x in a['wifi']] == [x['bssid'] for x in netze]
    assert a['coordinates'] == dict(zip(('lat', 'lon'), ortung.vergroebern(51.23456, 6.98765)))


def test_sparsam_laesst_unsinn_stehen():
    m = meldung(wifi=[dict(w('1'), ssid=5)], coordinates={'lat': 0, 'lon': 0})
    s = ortung.sparsam(m)
    assert s['coordinates'] == {'lat': 0, 'lon': 0} and 'ssid' not in s['wifi'][0]
    assert m['wifi'][0]['ssid'] == 5   # Eingabe unveraendert


def test_annahme_verwirft_unsinn(server):
    url, ablage = server
    assert post(url + '/hvb/locate', b'{kaputt')[0] == 400
    assert post(url + '/hvb/locate', json.dumps(meldung(v=9)).encode())[0] == 400
    assert post(url + '/anderswo', b'{}')[0] == 404
    assert not list(ablage.glob('*/*.json'))


def test_absender_nur_gleiche_familie():
    import auswertung
    assert auswertung.absender_passt('192.0.2.10', {'ipv4': '192.0.2.10'}) is True
    assert auswertung.absender_passt('192.0.2.11', {'ipv4': '192.0.2.10'}) is False
    assert auswertung.absender_passt('2001:db8::1', {'ipv4': '192.0.2.10'}) is None
    assert auswertung.absender_passt('', {}) is None



def knoten(nid, vpn, nexthop=None, macs=(), domain='25_hvb'):
    u = {'vpn': vpn, 'gw_via': 'mesh-vpn' if vpn else 'mesh1', 'mesh_macs': list(macs)}
    if nexthop:
        u['gw_nexthop'] = nexthop
    return meldung(node_id=nid, domain=domain, uplink=u)


A = knoten('aaaaaaaaaaaa', True, '02:ca:ff:ee:21:00', ['aa:00:00:00:00:01', 'aa:00:00:00:00:02'])


def test_e12_ohne_vpn_nein():
    assert ortung.darf_gehen(knoten('bbbbbbbbbbbb', False, 'a6:f7:ba:13:fd:09'), [])[0] is False


def test_e12_vpn_allein_ja():
    assert ortung.darf_gehen(A, [A])[0] is True


def test_e12_haengt_jemand_dran_nein():
    b = knoten('bbbbbbbbbbbb', False, 'AA:00:00:00:00:02')
    ok, grund = ortung.darf_gehen(A, [A, b])
    assert ok is False and 'bbbbbbbbbbbb' in grund


def test_e12_andere_domain_zaehlt_nicht():
    b = knoten('bbbbbbbbbbbb', False, 'aa:00:00:00:00:02', domain='21_dias')
    assert ortung.darf_gehen(A, [A, b])[0] is True


def test_e12_zwei_vpn_blockieren_sich_nicht():
    c = knoten('cccccccccccc', True, '02:ca:ff:ee:21:00', ['cc:00:00:00:00:01'])
    assert ortung.darf_gehen(A, [A, c])[0] is True


def test_e12_unklar():
    assert ortung.darf_gehen(meldung(), [])[0] is None
    assert ortung.darf_gehen(knoten('dddddddddddd', True, None, ['dd:00:00:00:00:01']), [])[0] is None
    assert ortung.darf_gehen(knoten('dddddddddddd', True, '02:ca:ff:ee:21:00'), [])[0] is None


LM = [{'iface': 'br-mesh_other', 'node_id': 'aabbccddeeff', 'domain': '21_dias'}]


@pytest.mark.parametrize('m', [
    meldung(lan_mesh=LM), meldung(lan_mesh={}), meldung(lan_mesh=[]), meldung(wifi={}),
    meldung(lan_mesh=[{'iface': 'br-mesh_other', 'node_id': 'aabbccddeeff'}], lan_switch='21_dias'),
    meldung(lan_mesh=[{'iface': 'br-mesh_other', 'mac': '02:00:00:00:00:01'}]),
])
def test_lan_mesh_gut(m):
    ortung.pruefen(m)


@pytest.mark.parametrize('m', [
    meldung(lan_mesh='x'), meldung(lan_mesh={'a': 1}), meldung(lan_mesh=['x']), meldung(lan_switch=21),
])
def test_lan_mesh_schlecht(m):
    with pytest.raises(ortung.Ungueltig):
        ortung.pruefen(m)


def test_lan_mesh_leer_als_objekt():
    assert ortung.lan_mesh(meldung(lan_mesh={})) == []
    assert ortung.lan_mesh(meldung()) == []
    assert ortung.lan_mesh(meldung(lan_mesh=LM)) == LM


def test_lan_switch_ohne_e11_e12_und_umgeschaltet():
    import auswertung
    vorher = {'empfangen': '2026-11-20T10:00:00', 'meldung': meldung(lan_mesh=LM, lan_switch='21_dias', wifi={})}
    k = {'meldungen': 1, 'letzte': vorher, 'lan_switch': {'ziel': '21_dias', 'zeit': vorher['empfangen']}}
    a = auswertung.auswerten({'0123456789ab': k}, MESHIDS)[0]
    assert a['darf_gehen'] is None and a['wuerde_verschieben'] is None
    assert not a['lan_umgeschaltet'] and a['lan_mesh'] == LM
    a = auswertung.auswerten({'0123456789ab': k}, MESHIDS, karte={'0123456789ab': '21_dias'})[0]
    assert a['lan_umgeschaltet']
    spaeter = dict(k, letzte={'empfangen': '2026-11-20T10:30:00', 'meldung': meldung()})
    a = auswertung.auswerten({'0123456789ab': spaeter}, MESHIDS)[0]
    assert a['lan_switch'] is None and a['darf_gehen'] is not None
    k['letzte'] = {'empfangen': '2026-11-20T11:00:00', 'meldung': meldung(domain='21_dias')}
    k['meldungen'] = 2
    a = auswertung.auswerten({'0123456789ab': k}, MESHIDS)[0]
    assert a['lan_umgeschaltet'] and a['darf_gehen'] is not None


def test_lan_mesh_schweigt_im_text(capsys):
    import auswertung
    e = {'empfangen': '2026-11-20T12:00:00', 'meldung': meldung(lan_mesh=[
        {'iface': 'br-mesh_other', 'mac': '02:00:00:00:00:01'},
        dict(LM[0], mac='02:00:00:00:00:02')])}
    auswertung.text(auswertung.auswerten({'0123456789ab': {'meldungen': 1, 'letzte': e, 'lan_switch': None}}, MESHIDS))
    t = capsys.readouterr().out
    assert '02:00:00:00:00:01 schweigt' in t
    assert '02:00:00:00:00:02 aabbccddeeff 21_dias' in t


def _a(nid, domain='25_hvb', ziel='21_dias', darf=(True, ''), letzte='2026-11-20T10:00:00+00:00'):
    return {'node_id': nid, 'domain': domain, 'wuerde_verschieben': ziel,
            'darf_gehen': darf, 'letzte': letzte}


def test_manifest_auswahl():
    import datetime
    import manifest
    jetzt = datetime.datetime(2026, 11, 20, 12, tzinfo=datetime.timezone.utc)
    aus = [_a('aaaaaaaaaaa1'),                                  # rein
           _a('aaaaaaaaaaa2', domain='21_dias'),                # nicht in 25_hvb
           _a('aaaaaaaaaaa3', ziel=None),                       # kein E11-Ziel
           _a('aaaaaaaaaaa4', ziel='25_hvb'),                   # eigene Domain
           _a('aaaaaaaaaaa5', darf=(False, 'x')),               # E12 nein
           _a('aaaaaaaaaaa6', darf=(None, 'x')),                # E12 unklar
           _a('aaaaaaaaaaa7', darf=None),                       # lan_switch
           _a('aaaaaaaaaaa8', letzte='2026-11-16T10:00:00+00:00'),  # zu alt
           _a('aaaaaaaaaaa9', ziel='31_lvrno')]                 # LVR per Mesh erlaubt
    assert manifest.auswahl(aus, jetzt) == [('aaaaaaaaaaa1', '21_dias'), ('aaaaaaaaaaa9', '31_lvrno')]


def test_manifest_koerper():
    import datetime
    import manifest
    jetzt = datetime.datetime(2026, 11, 20, 18, 5, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=1)))
    t = manifest.koerper([('aaaaaaaaaaa1', '21_dias')], jetzt)
    z = t.split('\n')
    assert z[0] == 'FORMAT=1'
    assert z[1] == 'DATE=2026-11-20 18:05:00+01:00'
    assert z[2] == 'EXPIRES=2026-11-23 18:05:00+01:00'
    assert z[3].startswith('COMMENT=')
    assert z[4] == 'aaaaaaaaaaa1 domain target=21_dias'
    assert t.endswith('\n') and '---' not in t


# --- Teil 2: Position ---------------------------------------------------

def _pt(lat, lon, dkm_n=0, dkm_o=0):
    """Punkt dkm_n km noerdlich, dkm_o km oestlich von (lat, lon)."""
    import math
    return (lat + dkm_n / 111.2, lon + dkm_o / (111.2 * math.cos(math.radians(lat))))


MITTE = (51.25, 6.95)   # Mitte Domain MITTE
FL = {'01_vel': [_pt(*MITTE, i * 0.5) for i in range(5)],
      '02_met': [_pt(*MITTE, i * 0.5, 30) for i in range(5)]}


@pytest.mark.parametrize('lat,lon,ok', [
    (51.2, 6.9, True), (0, 6.9, False), (51.2, 0, False), (7.0, 7.0, False),
    (91, 6.9, False), ('51', 6.9, False), (None, None, False), (True, 6.9, False)])
def test_ort_gueltig(lat, lon, ok):
    assert ortung.ort_gueltig(lat, lon) is ok


def test_kern_ballung_nah_und_extraterritorial():
    ballung = [_pt(*MITTE, 0, i * 2) for i in range(3)]
    nah = _pt(*MITTE, 20)
    weit = _pt(*MITTE, 60)
    k = ortung.kern(ballung + [nah, weit])
    assert set(k) == set(ballung + [nah])
    assert ortung.kern([nah, weit]) == []


def test_position_im_kern():
    z = ortung.position_ziel(_pt(*MITTE, 1), 20, FL)
    assert z['ziel'] == '01_vel' and z['stufe_km'] == 3 and z['unklar'] is None


def test_position_zwischen_zwei_unklar():
    z = ortung.position_ziel(_pt(*MITTE, 1, 15), 20, FL)
    assert z['ziel'] in ('01_vel', '02_met') and z['stufe_km'] == 20
    assert z['unklar'] in ('01_vel', '02_met') and z['unklar'] != z['ziel']


def test_position_ausserhalb_diaspora():
    z = ortung.position_ziel(_pt(*MITTE, 0, -80), 20, FL)
    assert z == {'ziel': '21_dias', 'stufe_km': None, 'feld': None, 'unklar': None}


def test_genauigkeit_verbreitert():
    # Randlage 26 km neben fuenf Knoten: ohne Messfehler knapp ausserhalb,
    # mit 5 km Messfehler verschmiert der Kern und holt sie herein
    p = _pt(*MITTE, 1, -26)
    assert ortung.position_ziel(p, 0, FL)['ziel'] == '21_dias'
    assert ortung.position_ziel(p, 5000, FL)['ziel'] == '01_vel'


def test_positionsziele_ohne_lvr_unterkunft():
    z = ortung.positionsziele(ortung.meshids_lesen(os.path.join(os.path.dirname(__file__), 'meshids.conf')))
    assert '01_vel' in z and '43_bggl' in z
    for d in ('11_lvr', '31_lvrno', '36_lvrsw', '12_dusuk', '24_dusukw', '21_dias', '25_hvb'):
        assert d not in z


def test_vergroebern_200m():
    lat, lon = ortung.vergroebern(51.23456, 6.98765)
    assert ortung.abstand_km((lat, lon), (51.23456, 6.98765)) < 0.15


def _k(nid, m, datei='x.json'):
    return {nid: {'meldungen': 1, 'lan_switch': None,
                  'letzte': {'empfangen': '2026-11-21T10:00:00+00:00', 'datei': datei, 'meldung': m}}}


def _vpn():
    return {'vpn': True, 'gw_nexthop': 'aa:aa:aa:aa:aa:aa', 'mesh_macs': ['02:00:00:00:00:09']}


def test_auswertung_koordinaten_des_knotens():
    import auswertung
    m = meldung(coordinates={'lat': _pt(*MITTE, 1)[0], 'lon': MITTE[1]}, uplink=_vpn())
    a = auswertung.auswerten(_k('0123456789ab', m), MESHIDS, FL, None)[0]
    assert a['ziel'] == '01_vel' and a['weg'] == 'Position' and a['klaerung'] is None


def test_auswertung_genauigkeit_zu_gross_und_veraltet(tmp_path):
    import auswertung
    (tmp_path / '0123456789ab.json').write_text(json.dumps(
        {'datei': 'x.json', 'quelle': 'beaconDB', 'lat': MITTE[0], 'lon': MITTE[1], 'genauigkeit': 6000}))
    a = auswertung.auswerten(_k('0123456789ab', meldung()), MESHIDS, FL, str(tmp_path))[0]
    assert a['ziel'] is None and a['klaerung'].startswith('Genauigkeit 6000')
    a = auswertung.auswerten(_k('0123456789ab', meldung(), 'y.json'), MESHIDS, FL, str(tmp_path))[0]
    assert a['klaerung'] == 'noch nicht geortet'


def test_auswertung_e11_vor_position():
    import auswertung
    m = meldung(wifi=[w('1', 'met-mesh', -60)], coordinates={'lat': MITTE[0], 'lon': MITTE[1]})
    a = auswertung.auswerten(_k('0123456789ab', m), MESHIDS, FL, None)[0]
    assert a['ziel'] == '02_met' and a['weg'] == 'E11' and a['position'] is None


def test_manifest_karte_hand_klaerung():
    import datetime
    import manifest
    jetzt = datetime.datetime(2026, 11, 21, 12, tzinfo=datetime.timezone.utc)
    aus = [dict(_a('aaaaaaaaaaa1'), ziel='01_vel', klaerung=None),
           dict(_a('aaaaaaaaaaa2'), ziel=None, klaerung='noch nicht geortet'),
           _a('aaaaaaaaaaa3'),
           dict(_a('aaaaaaaaaaa4', darf=(False, 'x')))]
    karte = {'aaaaaaaaaaa1': '25_hvb', 'aaaaaaaaaaa2': '25_hvb', 'aaaaaaaaaaa3': '21_dias'}
    hand = {'aaaaaaaaaaa4': '21_dias', 'bbbbbbbbbbbb': '13_dusfl'}
    assert manifest.auswahl(aus, jetzt, karte, hand) == [
        ('aaaaaaaaaaa1', '01_vel'), ('aaaaaaaaaaa4', '21_dias'), ('bbbbbbbbbbbb', '13_dusfl')]


def test_hand_ablauf(tmp_path):
    import datetime
    import manifest
    p = tmp_path / 'hand.conf'
    p.write_text('# x\naaaaaaaaaaa1 21_dias 2026-11-21T13:00:00+00:00\n'
                 'aaaaaaaaaaa2 21_dias 2026-11-21T11:00:00+00:00\nkaputt\n')
    jetzt = datetime.datetime(2026, 11, 21, 12, tzinfo=datetime.timezone.utc)
    assert manifest.hand_gueltig(manifest.hand_lesen(str(p)), jetzt) == {'aaaaaaaaaaa1': '21_dias'}


def test_anbieter_nur_fremde_wlans():
    import orten
    wifi = [{'bssid': 'A0:00:00:00:00:01', 'ssid': 'FRITZ!Box', 'mesh_id': '', 'signal': -70},
            {'bssid': 'a0:00:00:00:00:02', 'ssid': 'Freifunk', 'mesh_id': '', 'signal': -60},
            {'bssid': 'a0:00:00:00:00:03', 'ssid': '', 'mesh_id': 'vel-mesh', 'signal': -60},
            {'bssid': 'a2:00:00:00:00:04', 'ssid': 'Handy', 'mesh_id': '', 'signal': -50}]
    assert orten.netze_fuer_anbieter(wifi) == [{'macAddress': 'a0:00:00:00:00:01', 'signalStrength': -70}]
    # so legt die Annahme seit 15.12.2026 ab: Merkmal statt SSID
    abgelegt = ortung.sparsam(meldung(wifi=wifi))['wifi']
    assert orten.netze_fuer_anbieter(abgelegt) == [{'macAddress': 'a0:00:00:00:00:01', 'signalStrength': -70}]


def test_flaechen_berechnen():
    import flaechen
    k = [{'domain': '01_vel', 'is_online': True, 'location': {'latitude': p[0], 'longitude': p[1]}}
         for p in FL['01_vel']]
    k += [{'domain': '11_lvr', 'is_online': True, 'location': {'latitude': MITTE[0], 'longitude': MITTE[1]}}] * 3
    k += [{'domain': '01_vel', 'is_online': False, 'location': {'latitude': 50.0, 'longitude': 7.0}}]
    k[0]['domain'] = 'nef-01_vel'
    f = flaechen.berechnen(k, ['01_vel', '02_met'])
    assert list(f) == ['01_vel'] and len(f['01_vel']) == 5


def test_zaehler(tmp_path):
    import datetime
    import auswertung
    import orten
    p = str(tmp_path / 'zaehler.json')
    assert orten.art({'netze': 1}) == 'zu_wenige'
    assert orten.art({'netze': 3, 'lat': None}) == 'unbekannt'
    assert orten.art({'netze': 3, 'lat': 51.0, 'genauigkeit': 9000}) == 'zu_ungenau'
    assert orten.art({'netze': 3, 'lat': 51.0, 'genauigkeit': None}) == 'zu_ungenau'
    assert orten.art({'netze': 3, 'lat': 51.0, 'genauigkeit': 120}) == 'treffer'
    dez = datetime.datetime(2026, 12, 15, tzinfo=datetime.timezone.utc)
    for was in ('unbekannt', 'unbekannt', 'treffer'):
        orten.zaehlen(was, p, dez)
    orten.zaehlen('unbekannt', p, datetime.datetime(2027, 1, 2, tzinfo=datetime.timezone.utc))
    assert json.load(open(p)) == {'2026-12': {'unbekannt': 2, 'treffer': 1}, '2027-01': {'unbekannt': 1}}
    assert oct(os.stat(p).st_mode & 0o777) == '0o600'
    assert '2026-12: Treffer 1, zu ungenau 0, unbekannt 2, zu wenige WLANs 0' in auswertung.zaehler_text(p)
    assert 'noch keine Ortung' in auswertung.zaehler_text(str(tmp_path / 'fehlt.json'))


def test_ergebnis_unbekannt_zaehlt_als_unbekannt(monkeypatch):
    import orten
    monkeypatch.setattr(orten, 'beacondb', lambda netze: None)
    e = orten.ergebnis(meldung(wifi=[w('a0:00:00:00:00:01'), w('a0:00:00:00:00:02')]))
    assert e['netze'] == 2 and orten.art(e) == 'unbekannt'


def test_schwacher_mesh_punkt_nur_wenn_sonst_nichts(tmp_path):
    import auswertung
    nid = '0123456789ab'
    (tmp_path / (nid + '.json')).write_text(json.dumps(
        {'datei': 'x.json', 'quelle': 'beaconDB', 'lat': None, 'lon': None, 'genauigkeit': None,
         'grund': 'beaconDB kennt die WLANs nicht'}))
    def a(signal, datei='x.json', **k):
        m = meldung(wifi=[w('1', 'met-mesh', signal)], uplink=_vpn(), **k)
        return auswertung.auswerten(_k(nid, m, datei), MESHIDS, FL, str(tmp_path))[0]
    r = a(-83)
    assert (r['ziel'], r['weg'], r['klaerung']) == ('02_met', 'Mesh schwach', None)
    assert a(-88)['ziel'] == '02_met'                      # einschliesslich
    assert a(-89)['ziel'] is None and a(-89)['klaerung'].startswith('keine Position')
    # Ortung steht noch aus: warten, nicht schwach entscheiden
    r = a(-83, 'y.json')
    assert r['ziel'] is None and r['klaerung'] == 'noch nicht geortet'
    # Wizard-Koordinaten gehen vor
    r = a(-83, coordinates={'lat': MITTE[0], 'lon': MITTE[1]})
    assert (r['ziel'], r['weg']) == ('01_vel', 'Position')
    # E11 bleibt bei -75
    assert a(-75)['weg'] == 'E11' and a(-76)['weg'] == 'Mesh schwach'
    # hvb-mesh zaehlt auch schwach nicht
    m = meldung(wifi=[w('1', 'hvb-mesh', -80)], uplink=_vpn())
    assert auswertung.auswerten(_k(nid, m), MESHIDS, FL, str(tmp_path))[0]['ziel'] is None


def test_manifest_halten():
    import datetime
    import manifest
    jetzt = datetime.datetime(2026, 12, 15, 22, tzinfo=datetime.timezone.utc)
    frisch = '2026-12-15T21:00:00+00:00'
    aus = [dict(_a('aaaaaaaaaaa1', letzte=frisch), ziel='05_mon', klaerung=None),
           dict(_a('aaaaaaaaaaa2', letzte=frisch), ziel='01_vel', klaerung=None)]
    karte = {'aaaaaaaaaaa1': '25_hvb', 'aaaaaaaaaaa2': '25_hvb'}
    assert manifest.auswahl(aus, jetzt, karte, {}) == [('aaaaaaaaaaa1', '05_mon'), ('aaaaaaaaaaa2', '01_vel')]
    hand = {'aaaaaaaaaaa1': manifest.HALTEN}
    assert manifest.auswahl(aus, jetzt, karte, hand) == [('aaaaaaaaaaa2', '01_vel')]


def test_manifest_reihen():
    import datetime
    import manifest
    jetzt = datetime.datetime(2026, 12, 18, 12, tzinfo=datetime.timezone.utc)
    aus = [dict(_a('aaaaaaaaaaa1', letzte='2026-12-18T10:00:00+00:00'), weg='E11'),
           dict(_a('aaaaaaaaaaa2'), weg='Position', position={'quelle': 'Knoten'}),
           dict(_a('aaaaaaaaaaa3'), weg='Position', position={'quelle': 'beaconDB'}),
           dict(_a('aaaaaaaaaaa4'), weg='Mesh schwach')]
    zeilen = [('aaaaaaaaaaa1', '01_vel'), ('aaaaaaaaaaa2', '21_dias'), ('aaaaaaaaaaa3', '05_mon'),
              ('aaaaaaaaaaa4', '05_mon'), ('aaaaaaaaaaa5', '02_met')]
    z = manifest.reihen(zeilen, aus, {'aaaaaaaaaaa5': '02_met'}, jetzt).splitlines()
    ms = int(jetzt.timestamp() * 1000)
    assert z[0] == 'nf_locator_ziel{nodeid="aaaaaaaaaaa1",ziel="01_vel",weg="Mesh in Reichweite"} %d %d' % (
        int(datetime.datetime(2026, 12, 18, 10, tzinfo=datetime.timezone.utc).timestamp()), ms)
    assert 'weg="Koordinaten"' in z[1]
    assert 'weg="WLAN-Ortung (beaconDB)"' in z[2]
    assert 'weg="schwaches Mesh (E14)"' in z[3]
    assert 'weg="von Hand"' in z[4] and z[4].endswith(' %d %d' % (int(jetzt.timestamp()), ms))
    assert manifest.reihen([], aus, {}, jetzt) == ''


# --- Absturzschutz und Mengengrenze (20.12.2026) ----------------------------

def adresse(nid):
    """SLAAC-Adresse eines Knotens im 25_hvb-Praefix aus INET6."""
    import ipaddress
    return str(ipaddress.IPv6Address(bytes.fromhex('20010db82f000719') + ortung.eui64(nid)))


def test_adresse_wie_gut():
    assert adresse('0123456789ab') == GUT


VOLL = {'v': 1, 'node_id': '0123456789ab', 'domain': '25_hvb', 'release': '26111912bro', 'uptime': 12345,
        'scan': [{'iface': 'mesh0', 'ok': True, 'count': 17}],
        'wifi': [{'bssid': 'aa:bb:cc:dd:ee:ff', 'ssid': 'Freifunk', 'mesh_id': '', 'signal': -61,
                  'freq': 2437, 'age_ms': 320}],
        'uplink': {'vpn': True, 'gw_via': 'mesh-vpn', 'gw_nexthop': '02:ca:ff:ee:21:00',
                   'mesh_macs': ['12:3d:87:ce:a7:bb'], 'neighbours': {'vpn': 1, 'wifi': 3, 'lan': 0}},
        'lan_mesh': [{'iface': 'br-mesh_other', 'mac': 'ce:30:aa:de:09:54', 'node_id': '0123456789cd',
                      'domain': '01_vel'}],
        'lan_switch': '01_vel', 'coordinates': {'lat': 51.0, 'lon': 7.0}, 'exit_ip': {'ipv4': '192.0.2.10'}}


@pytest.mark.parametrize('m', [
    VOLL, ortung.sparsam(VOLL), meldung(exit_ip={}), meldung(exit_ip=[]),
    meldung(uplink={'vpn': False, 'mesh_macs': {}}), meldung(wifi=[w('a0:00:00:00:00:01', None)]),
    meldung(coordinates={'lat': 'x'}),   # Klaerungsfall, kein Absturz
])
def test_pruefen_gut_mit_feldern(m):
    ortung.pruefen(m)


@pytest.mark.parametrize('m', [
    meldung(node_id='0123456789ab\n'),
    meldung(wifi=[w('a', ['a'])]), meldung(wifi=[w('a', 'x' * 200)]),
    meldung(wifi=[w('a', signal=float('inf'))]), meldung(wifi=[w('a', signal=float('nan'))]),
    meldung(wifi=[w('a', signal=True)]), meldung(wifi=[dict(w('a'), freq='x')]),
    meldung(wifi=[dict(w('a'), ssid=['x'])]), meldung(wifi=[w(['a'])]),
    meldung(domain=['25_hvb']), meldung(release=5), meldung(lan_switch='x' * 200),
    meldung(exit_ip=5), meldung(exit_ip='192.0.2.10'), meldung(exit_ip={'ipv4': 5}),
    meldung(uplink='x'), meldung(uplink={'vpn': 'false'}), meldung(uplink={'vpn': True, 'mesh_macs': 'x'}),
    meldung(uplink={'vpn': True, 'mesh_macs': [5]}), meldung(uplink={'vpn': True, 'gw_nexthop': 5}),
    meldung(lan_mesh=[{'iface': 5}]), meldung(lan_mesh=[{'domain': ['01_vel']}]),
])
def test_pruefen_falsche_typen(m):
    with pytest.raises(ortung.Ungueltig):
        ortung.pruefen(m)


@pytest.mark.parametrize('roh', ['NaN', 'Infinity', '-Infinity', '{"a": [NaN]}'])
def test_laden_ohne_nan(roh):
    with pytest.raises(ortung.Ungueltig):
        ortung.laden(roh)


def eintrag(m, empfangen='2026-12-20T10:00:00+00:00'):
    return json.dumps({'empfangen': empfangen, 'absender': GUT, 'user_agent': 'x', 'meldung': m})


def test_lesen_ueberspringt_kaputte_ablage(tmp_path, capsys):
    import auswertung
    d = tmp_path / '2026-12-20'
    d.mkdir()
    (d / '100000-0123456789ab-000001.json').write_text(eintrag(meldung(uplink=_vpn())))
    (d / '100001-0123456789ab-000002.json').write_text('{kaputt')
    (d / '100002-0123456789ab-000003.json').write_text(eintrag(meldung(wifi=[w('a', ['a'])]),
                                                               '2026-12-20T10:00:02+00:00'))
    (d / '100003-0123456789ab-000004.json').write_text(eintrag(meldung(), 'gestern'))
    (d / '100004-0123456789ab-000005.json').write_text(
        eintrag(meldung(), '2026-12-20T10:00:04+00:00').replace('"v": 1', '"v": 1, "x": NaN'))
    (d / '100005-0123456789ab-000006.json').write_text('[]')
    k = auswertung.lesen(str(tmp_path))
    assert list(k) == ['0123456789ab'] and k['0123456789ab']['meldungen'] == 1
    assert k['0123456789ab']['letzte']['datei'] == '100000-0123456789ab-000001.json'
    assert capsys.readouterr().err.count('uebersprungen') == 5
    # und das Manifest kommt durch
    aus = auswertung.auswerten(k, MESHIDS, FL, None)
    assert [a['node_id'] for a in aus] == ['0123456789ab']


def test_auswerten_ein_knoten_haelt_die_anderen_nicht_auf(monkeypatch, capsys):
    import auswertung
    echt = ortung.darf_gehen

    def darf(m, andere):
        if m['node_id'] == 'bbbbbbbbbbbb':
            raise TypeError('kaputt')
        return echt(m, andere)
    monkeypatch.setattr(ortung, 'darf_gehen', darf)
    k = dict(_k('aaaaaaaaaaaa', meldung(node_id='aaaaaaaaaaaa', uplink=_vpn())),
             **_k('bbbbbbbbbbbb', meldung(node_id='bbbbbbbbbbbb', uplink=_vpn())))
    aus = auswertung.auswerten(k, MESHIDS)
    assert [a['node_id'] for a in aus] == ['aaaaaaaaaaaa']
    assert 'bbbbbbbbbbbb nicht auswertbar (TypeError)' in capsys.readouterr().err


def test_text_ohne_steuerzeichen(capsys):
    import auswertung
    m = meldung(release='\x1b]0;x\x07', wifi=[w('a0:00:00:00:00:01', '\x1b[2Jvel', -50)],
                lan_mesh=[{'iface': '\x9b31m', 'mac': '02:00:00:00:00:01'}], uplink=dict(_vpn(), gw_via='\x1bc'))
    ortung.pruefen(m)
    auswertung.text(auswertung.auswerten(_k('0123456789ab', m), MESHIDS))
    t = capsys.readouterr().out
    assert not any(c in t for c in '\x1b\x07\x9b') and '?[2Jvel' in t


def test_annahme_aussen_vor_dem_zerlegen(server):
    url, ablage = server
    assert post(url + '/hvb/locate', b'{kaputt', absender='192.0.2.10')[0] == 403
    assert post(url + '/hvb/locate', b'{kaputt')[0] == 400


def test_annahme_ohne_nan(server):
    url, ablage = server
    daten = json.dumps(meldung(wifi=[w('a0:00:00:00:00:01')])).replace('-60', 'NaN').encode()
    assert post(url + '/hvb/locate', daten)[0] == 400
    assert not list(ablage.glob('*/*.json'))


def test_annahme_tagesgrenze_je_knoten(server, monkeypatch):
    import annahme
    monkeypatch.setattr(annahme, 'MAX_JE_KNOTEN', 2)
    url, ablage = server
    daten = json.dumps(meldung()).encode()
    assert [post(url + '/hvb/locate', daten)[0] for _ in range(3)] == [200, 200, 429]
    andere = json.dumps(meldung(node_id='0123456789cd')).encode()
    assert post(url + '/hvb/locate', andere, absender=adresse('0123456789cd'))[0] == 200
    assert len(list(ablage.glob('*/*.json'))) == 3


def test_annahme_tagesgrenze_gesamt(server, monkeypatch):
    import annahme
    monkeypatch.setattr(annahme, 'MAX_JE_TAG', 2)
    url, ablage = server
    st = [post(url + '/hvb/locate', json.dumps(meldung(node_id=n)).encode(), absender=adresse(n))
          for n in ('0123456789a1', '0123456789a2', '0123456789a3')]
    assert [s[0] for s in st] == [200, 200, 429] and st[2][1] == {'fehler': 'zu viele Meldungen heute'}
    assert len(list(ablage.glob('*/*.json'))) == 2


class _Antwort:
    def __init__(self, roh):
        self.roh = roh

    def read(self, n=-1):
        return self.roh.encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.mark.parametrize('roh,ergebnis', [
    ('{"location": {"lat": 51.2, "lng": 6.9}, "accuracy": 120}', (51.2, 6.9, 120)),
    ('{"location": {"lat": 51.2, "lng": 6.9}, "accuracy": -1}', (51.2, 6.9, None)),
    ('{"location": {"lat": 51.2, "lng": 6.9}, "accuracy": "x"}', (51.2, 6.9, None)),
    ('[]', None), ('{"location": [51.2, 6.9]}', None), ('{"location": {"lat": "x", "lng": 6.9}}', None),
])
def test_beacondb_antwort_wie_eine_meldung(monkeypatch, roh, ergebnis):
    import orten
    monkeypatch.setattr(orten.urllib.request, 'urlopen', lambda req, timeout: _Antwort(roh))
    assert orten.beacondb([]) == ergebnis


def test_beacondb_nan_ist_kein_ergebnis(monkeypatch):
    import orten
    monkeypatch.setattr(orten.urllib.request, 'urlopen',
                        lambda req, timeout: _Antwort('{"location": {"lat": 51.2, "lng": 6.9}, "accuracy": NaN}'))
    with pytest.raises(ValueError):   # wie kaputtes JSON: naechster Lauf
        orten.beacondb([])
