#!/usr/bin/env python3
"""Tests fuer tunnel-hook.sh und die Abschottung in checkmk/local/mapserver.

  python3 -m pytest tunnel/test_hook.py

Laeuft in einem eigenen Netz-Namespace (unshare -Urn), beruehrt also keine
echte Schnittstelle und braucht kein root. Ein zweiter Namespace spielt einen
boeswilligen Knoten im Mesh und schickt gefaelschte Router Advertisements.
"""
import os
import re
import shutil
import subprocess
import textwrap

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
KONF = """\
hamburg ffhh -  10003 132 sued 1312 b.example 2001:db8:1::/64 - Freifunk Hamburg
neander 25_hvb - 20025 89 hvb 1364 a.example fd00:1:2:6419::/64 - Halteverbot
hildesheim ffhi - 10101 130 hi 1426 c.example - - Ohne Praefix
"""
RA = '''
import socket, struct, sys
ifn, netz = sys.argv[1], sys.argv[2]
pre, plen = netz.split('/')
s = socket.socket(socket.AF_INET6, socket.SOCK_RAW, 58)
i = socket.if_nametoindex(ifn)
s.setsockopt(41, socket.IPV6_MULTICAST_HOPS, 255)
s.setsockopt(41, socket.IPV6_MULTICAST_IF, i)
s.sendto(struct.pack('!BBHBBHII', 134, 0, 0, 64, 0, 1800, 0, 0)
         + struct.pack('!BBBBIII', 3, 4, int(plen), 0xc0, 86400, 14400, 0)
         + socket.inet_pton(socket.AF_INET6, pre), ('ff02::1', 0, 0, i))
'''


def moeglich():
    return shutil.which('unshare') and shutil.which('nsenter') and subprocess.run(
        ['unshare', '-Urn', 'ip', 'link', 'add', 'x', 'type', 'dummy'], capture_output=True).returncode == 0


pytestmark = pytest.mark.skipif(not moeglich(), reason='kein unprivilegierter Netz-Namespace')


def abschottung():
    """Der Abschnitt aus dem Check, mit KONF und codes von aussen."""
    t = open(os.path.join(HIER, '../checkmk/local/mapserver'), encoding='utf-8').read()
    return re.search(r'^# --- Abschottung -.*?(?=^# --- )', t, re.S | re.M).group(0)


def lauf(tmp_path, code, mac, skript):
    """bat-<code> mit Gegenstelle, Hook session.up, dann skript."""
    (tmp_path / 'domains.conf').write_text(KONF)
    (tmp_path / 'ra.py').write_text(RA)
    (tmp_path / 'check.sh').write_text(f'KONF={tmp_path}/domains.conf; codes={code}\n' + abschottung())
    hook = open(os.path.join(HIER, 'tunnel-hook.sh'), encoding='utf-8').read()
    (tmp_path / 'hook.sh').write_text(hook.replace('/etc/karte-en/domains.conf', f'{tmp_path}/domains.conf'))
    (tmp_path / 'bin').mkdir()
    for n in ('batctl', 'logger'):
        (tmp_path / 'bin' / n).write_text('#!/bin/sh\nexit 0\n')
        (tmp_path / 'bin' / n).chmod(0o755)
    (tmp_path / 'lab.sh').write_text(textwrap.dedent(f'''\
        export PATH={tmp_path}/bin:$PATH
        ip link set lo up
        # warte <was> <Befehl ...>: bis der Befehl gelingt, hoechstens 10 s
        warte() {{ local w=$1 i; shift; for i in $(seq 200); do "$@" && return; sleep 0.05; done; echo "WARTEFEHLER $w"; }}
        eigenes_netz() {{ [ "$(readlink /proc/$B/ns/net)" != "$(readlink /proc/$$/ns/net)" ]; }}
        unshare -n sleep 60 & B=$!; warte Namespace eigenes_netz
        ip link add bat-{code} address {mac} type veth peer name boese netns $B
        ip link add td-{code} type dummy
        ip link add ens type dummy; ip link set ens up
        ip -6 addr add 2001:db8:ffff::10/64 dev ens nodad
        ip -6 route add default via 2001:db8:ffff::1 dev ens
        nsenter -t $B -n ip link set boese up
        # Link-Local da und fertig geprueft (DAD dauert je nach Zufall bis 2 s);
        # vorher kommt kein RA an, und der Test pruefte nichts
        ll() {{ "$@" ip -6 -o addr show dev $IFN scope link | grep -q . && ! "$@" ip -6 -o addr show dev $IFN tentative | grep -q .; }}
        bereit() {{ IFN=bat-{code} ll && IFN=boese ll nsenter -t $B -n; }}
        ras() {{ awk '$1 == "Icmp6InType134" {{n = $2}} END {{print n + 0}}' /proc/net/dev_snmp6/bat-{code}; }}
        ra_da() {{ [ "$(ras)" -gt "$1" ]; }}
        # der Kernel zaehlt das RA auch dann, wenn er es danach verwirft
        ra() {{ local v; v=$(ras); nsenter -t $B -n python3 {tmp_path}/ra.py boese "$1" || echo "WARTEFEHLER ra.py"; warte "RA $1" ra_da $v; sleep 0.1; }}
        hook() {{ sh {tmp_path}/hook.sh session.up td-{code} || echo HOOKFEHLER; warte Adressen bereit; }}
        check() {{ bash {tmp_path}/check.sh; }}
        adressen() {{ ip -6 -o addr show dev bat-{code} | awk '{{print $4}}' | sort | tr '\\n' ' '; echo; }}
        weg() {{ ip -6 route get "$1" | grep -o 'dev [^ ]*'; }}
        ''') + skript + '\nkill $B\n')
    p = subprocess.run(['unshare', '-Urn', 'bash', str(tmp_path / 'lab.sh')],
                       capture_output=True, text=True, timeout=60)
    assert 'HOOKFEHLER' not in p.stdout and 'WARTEFEHLER' not in p.stdout, p.stdout + p.stderr
    return p.stdout.splitlines()


MAC = {'ffhh': '02:45:4e:00:01:84', '25_hvb': '02:45:4e:00:01:59', 'ffhi': '02:45:4e:00:01:82'}


@pytest.mark.parametrize('code,adressen', [
    ('ffhh', '2001:db8:1:0:45:4eff:fe00:184/64 fe80::45:4eff:fe00:184/64'),
    ('25_hvb', 'fd00:1:2:6419:45:4eff:fe00:159/64 fe80::45:4eff:fe00:159/64'),
    ('ffhi', 'fe80::45:4eff:fe00:182/64'),
])
def test_feste_adresse_und_kein_ra(tmp_path, code, adressen):
    z = lauf(tmp_path, code, MAC[code], '''
hook; adressen
ra 2001:db8:99::/64; ra 2000::/3; ra 2606:4700::/32
adressen; weg 2606:4700::1111; check
''')
    assert z[0].strip() == adressen
    assert z[1].strip() == adressen
    assert z[2] == 'dev ens'
    assert z[3].startswith('0 mapserver-Abschottung')


def test_hook_raeumt_reste_auf(tmp_path):
    """Schnittstelle, die vorher RAs annahm: der Check sieht es, der Hook heilt es."""
    z = lauf(tmp_path, 'ffhh', MAC['ffhh'], '''
c=/proc/sys/net/ipv6/conf/bat-ffhh
echo 0 > $c/forwarding; echo 0 > $c/accept_ra_defrtr; echo 1 > $c/accept_ra; echo 1 > $c/accept_ra_pinfo; echo 1 > $c/autoconf
ip link set bat-ffhh up; warte Adressen bereit
ra 2606:4700::/32; ra 2001:db8:99::/64
weg 2606:4700::1111; check
hook; adressen; weg 2606:4700::1111; check
''')
    assert z[0] == 'dev bat-ffhh'          # der Befund selbst
    assert z[1].startswith('2 mapserver-Abschottung')
    assert 'RA-Routen 0' in z[1] and 'unerwartete Routen ueber bat 2' in z[1] and 'RA angenommen auf 1' in z[1]
    assert z[2].strip() == '2001:db8:1:0:45:4eff:fe00:184/64 fe80::45:4eff:fe00:184/64'
    assert z[3] == 'dev ens'
    assert z[4].startswith('0 mapserver-Abschottung')
