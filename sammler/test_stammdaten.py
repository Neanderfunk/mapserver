#!/usr/bin/env python3
"""Tests fuer neue_bloecke (stammdaten-uebernehmen.py) und das Adressbuch:
python3 -m pytest sammler/test_stammdaten.py"""
import importlib.util
import json
import os
import sys


def laden(datei):
    spec = importlib.util.spec_from_file_location(
        datei.replace('-', '_'), os.path.join(os.path.dirname(__file__), datei + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def knoten(tmp_path, code, *adressen):
    d = tmp_path / code
    d.mkdir()
    (d / 'nodes.json').write_text(json.dumps({'nodes': [
        {'flags': {'online': True}, 'nodeinfo': {'network': {'addresses': [a, 'fe80::1', 'fd00::1', 'unsinn']}}}
        for a in adressen]}))


def test_neue_bloecke(tmp_path):
    s = laden('stammdaten-uebernehmen')
    (tmp_path / 'bloecke.conf').write_text('# x\n2001:db8:1::/48\n')
    knoten(tmp_path, '01_a', '2001:db8:1:101::1', '2001:db8:1:101::2', '2001:db8:1:101::3', '2001:db8:66::1')
    knoten(tmp_path, '02_b', '2001:db8:2:102::1', '2001:db8:2:102::2', '2001:db8:2:102::3')
    knoten(tmp_path, '03_c', '2001:db8:77::1', '2001:db8:77::2')     # zwei Stimmen reichen nicht
    ruf = lambda b: s.neue_bloecke(['01_a', '02_b', '03_c', '04_fehlt'],
                                   str(tmp_path) + '/{code}/nodes.json', str(tmp_path / b))
    assert ruf('bloecke.conf') == {'2001:db8:2::/48': ['02_b']}
    assert ruf('gibt-es-nicht') == {}


def test_adressbuch_nur_wohlgeformte_node_id(tmp_path, monkeypatch):
    a = laden('adressbuch')
    monkeypatch.setattr(a, 'WEB', str(tmp_path / 'sites'))
    monkeypatch.setattr(a, 'API', str(tmp_path / 'api'))
    monkeypatch.setattr(a, 'BESTAND', str(tmp_path / 'bestand'))
    monkeypatch.setattr(a, 'domain_nach_code', lambda: {})
    d = tmp_path / 'sites/neander/alle/data'
    d.mkdir(parents=True)
    (d / 'nodes.json').write_text(json.dumps({'nodes': [
        {'flags': {'online': True}, 'nodeinfo': {'node_id': i, 'hostname': 'x'}}
        for i in ('!', '02aabb000001', '02AABB000001', '02aabb000001\n', '../x', '')]}))
    monkeypatch.setattr(sys, 'argv', ['adressbuch', 'neander'])
    assert a.main() == 0
    assert list(json.load(open(tmp_path / 'api/neander/targets.json'))['nodes']) == ['02aabb000001']
