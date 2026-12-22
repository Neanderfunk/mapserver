#!/usr/bin/env python3
"""Tests fuer verlauf.py und clients-zaehlen.py:  python3 -m pytest sammler/test_zaehler.py"""
import csv
import datetime
import importlib.util
import json
import os
import subprocess

import pytest


def laden(datei):
    spec = importlib.util.spec_from_file_location(
        datei.replace('-', '_'), os.path.join(os.path.dirname(__file__), datei + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


KONF = '''# Kommentar
essen   ffe   -  10000  129 essen  1280 a.example 2001:db8::/64 10.0.0.0/16 Freifunk Essen
hamburg ffhh  -  10003  132 sued   1312 b.example 2001:db8::/64 10.0.0.0/16 Freifunk Hamburg
'''


@pytest.fixture
def konf(tmp_path):
    (tmp_path / 'domains.conf').write_text(KONF, encoding='utf-8')
    return tmp_path


def nodes_json(ordner, *online):
    ordner.mkdir(parents=True)
    jetzt = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S+0000')
    (ordner / 'nodes.json').write_text(json.dumps({'version': 2, 'nodes': [
        {'flags': {'online': o}, 'lastseen': jetzt, 'nodeinfo': {}} for o in online]}))


def test_verlauf_liest_die_daten_je_domain(konf, monkeypatch):
    """Auch ohne Ortskarte (sites/hamburg/sued/ gibt es nicht)."""
    v = laden('verlauf')
    nodes_json(konf / 'essen/alle/data/ffe', True, False)
    nodes_json(konf / 'hamburg/alle/data/ffhh', True, True, False)
    monkeypatch.setattr(v, 'KONF', str(konf / 'domains.conf'))
    monkeypatch.setattr(v, 'WEB', str(konf))
    monkeypatch.setattr(v, 'ZIEL', str(konf / 'verlauf.csv'))
    monkeypatch.setattr(v, 'batctl', lambda iface, was: 7)
    assert v.main() == 0
    zeilen = list(csv.DictReader(open(konf / 'verlauf.csv', encoding='utf-8')))
    assert [(z['community'], z['host'], z['knoten'], z['online'], z['juengste_sichtung_min'])
            for z in zeilen] == [('essen', 'essen', '2', '1', '0'), ('hamburg', 'sued', '3', '2', '0')]


def test_batctl_haengt_laesst_nur_die_domain_aus(konf, monkeypatch, capsys):
    c = laden('clients-zaehlen')
    monkeypatch.setattr(c, 'KONF', str(konf / 'domains.conf'))
    monkeypatch.setattr(c, 'WEB', str(konf))
    monkeypatch.setattr(c, 'dunkelliste', lambda *a: None)
    monkeypatch.setattr(c, 'tabelle', lambda iface, a=None: {'02:00:00:00:00:01'})
    geschrieben = []
    monkeypatch.setattr(c, 'schreiben', lambda z, g: geschrieben.extend(z))
    monkeypatch.setattr(c, 'domains', lambda g: iter([{'code': '01_a'}, {'code': '02_b'}]))

    def run(args, **k):
        if args[2] == 'bat-01_a':
            raise subprocess.TimeoutExpired(args, 30)
        return subprocess.CompletedProcess(args, 0, 'kopf\nkopf\n * 02:00:00:00:00:09 0.1s (255) '
                                                    '02:00:00:00:00:09 [ l2tp]\n', '')
    monkeypatch.setattr(c.subprocess, 'run', run)
    monkeypatch.setattr(c.sys, 'argv', ['karte-clients', 'neander'])
    assert c.main() == 0
    assert len(geschrieben) == 1 and geschrieben[0].startswith('tt,domain=02_b,')
    assert 'originatoren=1i' in geschrieben[0]
    assert 'bat-01_a' in capsys.readouterr().err
