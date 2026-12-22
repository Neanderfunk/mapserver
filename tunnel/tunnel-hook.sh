#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
#
# Hook des Tunneldigger-Clients. Aufruf durch l2tp_client:
#   tunnel-hook.sh session.up|session.down <iface>
# Der Schnittstellenname traegt die Domain: td-ffwit -> Domain ffwit.
#
# Wir sind in fremden Netzen ein Knoten, der nur fragt. Deshalb:
#   - keine Bridge, kein DHCP, keine Clients,
#   - forwarding aus und gw_mode off, sonst zoegen wir Verkehr auf uns,
#     den wir gar nicht bedienen wollen,
#   - Router Advertisements nehmen wir nicht an, weder Router noch Praefix.
#     Sonst koennte eigener Verkehr dieser VM, im schlimmsten Fall die Tunnel
#     selbst, in ihr Netz hinauslaufen (adorfer 20.09.2026). Bis 22.12.2026
#     nahmen wir das Praefix; ein RA darf aber jeder im Mesh schicken, und das
#     Praefix darin darf beliebig gross sein. Die Adresse, die daraus
#     entstand, setzen wir jetzt selbst, mit dem Praefix aus domains.conf.
set -e

HOOK="$1"
IF="$2"
KONF=/etc/karte-en/domains.conf
CODE="${IF#td-}"
BAT="bat-$CODE"

zeile=$(awk -v c="$CODE" '$2 == c { print; exit }' "$KONF" 2>/dev/null || true)
if [ -z "$zeile" ]; then
	logger -t karte-en "Hook $HOOK fuer unbekannte Domain '$CODE' ($IF)"
	exit 1
fi
ID=$(echo "$zeile" | awk '{ print $5 }')
MTU=$(echo "$zeile" | awk '{ print $7 }')
PREFIX6=$(echo "$zeile" | awk '{ print $9 }')

# Feste, lokal verwaltete MACs: 02 = locally administered, 45:4e = "EN" in
# ASCII. Die MAC der L2TP-Schnittstelle ist unsere Originator-Adresse in ihrem
# batman, die soll ueber Neustarts gleich bleiben und erkennbar keine
# Hersteller-MAC sein.
#
# Das vierte Byte ist die Kennungsserie aus /etc/karte-en/kennung. Sie wird
# nur dann hochgezaehlt, wenn wir eine neue Identitaet im fremden Netz
# brauchen, etwa um zu pruefen, ob eine Sperre oder ein Limit an unserer
# bisherigen Kennung haengt (kennung-wechseln.sh). Mit ihr wechseln beide
# MACs und der Name am Broker gemeinsam, sonst waere die Probe nichts wert.
SERIE=$(cat /etc/karte-en/kennung 2>/dev/null || echo 0)
MAC_IF=$(printf '02:45:4e:%02x:00:%02x' "$SERIE" "$ID")
MAC_BAT=$(printf '02:45:4e:%02x:01:%02x' "$SERIE" "$ID")

setze() {
	[ -e "/proc/sys/$1" ] && printf '%s' "$2" > "/proc/sys/$1" || true
}

# Link-Local-Adresse (EUI-64) zu einer MAC, so geschrieben, wie ip sie zeigt.
# Gleiche Funktion in sammler/warten.sh.
linklocal() {
	set -- $(echo "$1" | tr ':' ' ')
	printf 'fe80::%x:%x:%x:%x' $(((0x$1 ^ 2) << 8 | 0x$2)) $((0x$3 << 8 | 0xff)) \
		$((0xfe00 | 0x$4)) $((0x$5 << 8 | 0x$6))
}

# Jede andere Link-Local-Adresse der bat-Instanz entfernen. yanic bindet sich
# beim Start an eine beliebige davon; verschwindet sie spaeter, ist die
# Domain stumm (22.10.2026, bat-02_met: yanic auf fe80::705a:8ff:fed0:7fd,
# einer Adresse, die nicht zur festen MAC gehoerte; woher sie kam, liess sich
# nicht mehr klaeren).
fremde_linklocal_weg() {
	soll=$(linklocal "$2")
	for a in $(ip -6 addr show dev "$1" scope link 2>/dev/null | awk '/inet6 fe80/ { sub("/.*", "", $2); print $2 }'); do
		[ "$a" = "$soll" ] && continue
		ip -6 addr del "$a/64" dev "$1" 2>/dev/null || true
		logger -t karte-en "$CODE: fremde Link-Local-Adresse $a von $1 entfernt (soll $soll)"
	done
}

# Unsere Adresse im Praefix der Domain, dieselbe, die SLAAC bilden wuerde
# (EUI-64 der festen MAC), und sonst keine. Gebraucht wird sie, um Sammlern zu
# antworten, die mit globaler Adresse fragen: Hamburg und Nord tun das
# (22.12.2026), ohne sie waeren wir auf deren Karten verschwunden.
# Alles andere Globale auf der Schnittstelle kommt weg, auch Routen, die ein
# RA hinterlassen hat.
feste_adresse() {
	ip -6 addr flush dev "$BAT" scope global 2>/dev/null || true
	ip -6 route show dev "$BAT" 2>/dev/null | awk '$1 !~ /^(fe80:|ff)/ { print $1 }' | while read -r r; do
		ip -6 route del "$r" dev "$BAT" 2>/dev/null || true
	done
	case "$PREFIX6" in *::/64) ;; *) return 0 ;; esac
	p=${PREFIX6%::/64}
	while [ "$(echo "$p" | tr -cd : | wc -c)" -lt 3 ]; do p="$p:0"; done
	ip -6 addr add "$p:$(linklocal "$MAC_BAT" | sed 's/^fe80:://')/64" dev "$BAT" ||
		logger -t karte-en "$CODE: feste Adresse aus $PREFIX6 nicht gesetzt"
}

case "$HOOK" in
session.up)
	ip link set dev "$IF" down
	ip link set dev "$IF" address "$MAC_IF"
	# MTU aus ihrer site.json (mesh_vpn.<art>.mtu), je Community anders.
	ip link set dev "$IF" mtu "${MTU:-1420}"
	setze "net/ipv6/conf/$IF/accept_ra" 0
	setze "net/ipv6/conf/$IF/autoconf" 0
	setze "net/ipv6/conf/$IF/forwarding" 0
	ip link set dev "$IF" up

	# Muss vor dem Anlegen der ersten Mesh-Schnittstelle stehen; EN faehrt
	# BATMAN_IV (mesh.batman_adv.routing_algo in ihrer site.json).
	batctl routing_algo BATMAN_IV 2>/dev/null || true
	batctl meshif "$BAT" interface add "$IF"
	batctl meshif "$BAT" gw_mode off

	# Die MAC nur setzen, wenn sie nicht schon stimmt: die bat-Instanz
	# ueberlebt inzwischen den Abbau des Tunnels (siehe session.down), und ein
	# unnoetiges down/up wirft ihre Adressen kurz weg.
	if [ "$(cat "/sys/class/net/$BAT/address" 2>/dev/null)" != "$MAC_BAT" ]; then
		ip link set dev "$BAT" down 2>/dev/null || true
		ip link set dev "$BAT" address "$MAC_BAT"
	fi
	# Keine RAs, keine Redirects. Vor dem "up", sonst verarbeiten wir das
	# erste RA noch mit den Vorgabewerten. Die einzelnen Verbote bleiben fuer
	# den Fall, dass accept_ra doch einmal jemand einschaltet.
	setze "net/ipv6/conf/$BAT/accept_ra" 0
	setze "net/ipv6/conf/$BAT/forwarding" 0
	setze "net/ipv6/conf/$BAT/accept_ra_defrtr" 0
	setze "net/ipv6/conf/$BAT/accept_ra_rt_info_max_plen" 0
	setze "net/ipv6/conf/$BAT/accept_ra_rtr_pref" 0
	setze "net/ipv6/conf/$BAT/accept_ra_mtu" 0
	setze "net/ipv6/conf/$BAT/use_tempaddr" 0
	setze "net/ipv6/conf/$BAT/accept_ra_pinfo" 0
	setze "net/ipv6/conf/$BAT/autoconf" 0
	setze "net/ipv6/conf/$BAT/accept_redirects" 0
	ip link set dev "$BAT" up
	feste_adresse
	fremde_linklocal_weg "$BAT" "$MAC_BAT"
	logger -t karte-en "$CODE: $IF an $BAT, Originator $MAC_IF"
	;;
session.down)
	# Nur die L2TP-Schnittstelle loesen, die bat-Instanz bleibt stehen.
	# yanic bindet je Domain einen Socket an die bat-Instanz, und zwar an
	# ihren ifindex. Wird sie geloescht und beim naechsten session.up neu
	# angelegt, hat sie einen neuen Index, und yanic hoert in dieser Domain
	# nie wieder etwas, ohne sich zu beschweren. So geschehen am 22.09.2026
	# um 06:27: elara schickte allen Tunneln einen Teardown, der Client
	# verband sich binnen Sekunden neu, und fuenfzehn Domains blieben zwoelf
	# Stunden lang stumm, obwohl Tunnel und Mesh einwandfrei liefen.
	batctl meshif "$BAT" interface del "$IF" 2>/dev/null || true
	logger -t karte-en "$CODE: $IF abgebaut, $BAT bleibt"
	;;
esac
