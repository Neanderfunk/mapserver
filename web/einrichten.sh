#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
#
# Baut meshviewer und richtet die neun Vhosts ein.
# Auf der Karten-VM als root: sudo ./einrichten.sh
set -euo pipefail

HIER=$(cd "$(dirname "$0")" && pwd)
# Unser Fork von freifunk/meshviewer, Zweig neanderfunk: Upstream-Stand plus
# unsere Aenderungen, je Funktion ein Commit (NEANDERFUNK.md im Fork). Bis
# 25.09.2026 war das eine Patchdatei in diesem Repo; mit Frontend-Code wurde
# daraus ein Fork, damit sich Aenderungen einzeln nachziehen lassen.
MV_QUELLE=https://github.com/Neanderfunk/meshviewer
MV_ZWEIG=neanderfunk
BILDER_QUELLE=https://github.com/freifunk/device-pictures
BAU=/usr/local/src/meshviewer
BILDER=/usr/local/src/device-pictures
WEB=/var/www/karte-en

[ "$(id -u)" = 0 ] || { echo "Bitte als root starten." >&2; exit 1; }
[ -f /etc/karte-en/domains.conf ] || { echo "Erst die Tunnelschicht einrichten." >&2; exit 1; }

echo "== Pakete =="
export DEBIAN_FRONTEND=noninteractive
# Node 24 von NodeSource: Upstream-meshviewer baut seit November 2026 mit
# Node 24, vitest und vite-plugin-checker brauchen mindestens 22.22; trixie
# hat nur 20. Das nodejs von NodeSource bringt npm mit und ersetzt das
# Debian-Paket npm, deshalb steht npm unten nicht mehr in der Liste.
NODESOURCE_FPR=6F71F525282841EEDAF851B42F59B5F99B1BE0B4
if [ ! -f /etc/apt/keyrings/nodesource.gpg ]; then
	apt-get install -y -qq gnupg curl
	install -d -m 0755 /etc/apt/keyrings
	curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg.neu
	gpg --show-keys --with-colons /etc/apt/keyrings/nodesource.gpg.neu | grep -q "^fpr:::::::::$NODESOURCE_FPR:" \
		|| { echo "NodeSource-Schluessel hat einen unerwarteten Fingerabdruck." >&2; exit 1; }
	mv /etc/apt/keyrings/nodesource.gpg.neu /etc/apt/keyrings/nodesource.gpg
	chmod 0644 /etc/apt/keyrings/nodesource.gpg
fi
cat > /etc/apt/sources.list.d/nodesource.sources <<'X'
# Node 24 fuer den meshviewer-Bau (mapserver web/einrichten.sh)
Types: deb
URIs: https://deb.nodesource.com/node_24.x
Suites: nodistro
Components: main
Signed-By: /etc/apt/keyrings/nodesource.gpg
X
cat > /etc/apt/preferences.d/nodesource.pref <<'X'
Package: nodejs
Pin: origin deb.nodesource.com
Pin-Priority: 600
X
apt-get update -qq
# ca-certificates: nginx prueft damit Nominatim und idm (proxy_ssl_verify) und
# laedt die Datei beim Start; fehlt sie, scheitert nginx -t
apt-get install -y -qq nodejs git nginx ca-certificates
node --version

echo "== meshviewer bauen =="
if [ ! -d "$BAU/.git" ]; then
	git clone -q --depth 50 -b "$MV_ZWEIG" "$MV_QUELLE" "$BAU"
fi
# Ein Baum, der noch auf das Original zeigt, wird umgestellt
git -C "$BAU" remote set-url origin "$MV_QUELLE"
# Mit ausdruecklicher Zielreferenz: ein Baum, der als Einzelzweig geklont
# wurde, legt sonst fuer einen anderen Zweig kein origin/<zweig> an, und der
# Checkout scheitert (so am 25.09.2026 beim Umstieg von main auf neanderfunk).
git -C "$BAU" fetch -q origin "+refs/heads/$MV_ZWEIG:refs/remotes/origin/$MV_ZWEIG"
git -C "$BAU" checkout -q --force "origin/$MV_ZWEIG"
echo "  Stand: $(git -C "$BAU" log -1 --format='%h %ad %s' --date=short)"
( cd "$BAU" && npm install --no-audit --no-fund --loglevel=error && npm run build )
install -d -m 0755 "$WEB/meshviewer"
rsync -rlt --delete "$BAU/build/" "$WEB/meshviewer/"

# Eigene Regeln in die gebaute Seite einfuegen. Der Build wird dabei nicht
# angefasst, die Ergaenzung ueberlebt also jeden Neubau, und sie steht inline,
# damit kein zweiter Abruf noetig ist.
python3 - "$HIER/eigenes.css" "$WEB/meshviewer/index.html" <<'PY'
import sys
css, seite = open(sys.argv[1], encoding='utf-8').read(), sys.argv[2]
t = open(seite, encoding='utf-8').read()
marke = '<!-- mapserver:eigenes -->'
if marke not in t and '</head>' in t:
    t = t.replace('</head>', f'{marke}\n<style>\n{css}</style>\n</head>', 1)
    open(seite, 'w', encoding='utf-8').write(t)
    print('  eigene CSS-Regeln eingefuegt')
else:
    print('  eigene CSS-Regeln schon vorhanden oder kein </head>')
PY

echo "== Geraetebilder =="
# Lokal ausliefern statt von github.io: keine fremden Anfragen aus dem Browser.
if [ ! -d "$BILDER/.git" ]; then
	git clone -q --depth 1 "$BILDER_QUELLE" "$BILDER"
fi
git -C "$BILDER" pull -q --ff-only || true
if [ -d "$BILDER/pictures-svg" ]; then
	install -d -m 0755 "$WEB/pictures-svg"
	rsync -rlt --delete "$BILDER/pictures-svg/" "$WEB/pictures-svg/"
	echo "  $(find "$WEB/pictures-svg" -name '*.svg' | wc -l) Bilder"
fi
# Eigene Fotos fuer Modelle, die device-pictures nicht hat; getrennt, damit
# das rsync oben sie nicht wegraeumt
install -d -m 0755 "$WEB/pictures-eigen"
rsync -rlt --delete --include='*.svg' --include='*.jpg' --exclude='*' "$HIER/geraetebilder/" "$WEB/pictures-eigen/"
echo "  $(find "$WEB/pictures-eigen" -type f | wc -l) eigene Bilder"

echo "== Konfigurationen =="
install -m 0755 "$HIER/konfig-erzeugen.py" /usr/local/sbin/karte-en-konfig
# /sw.js unter alten Namen: baut den Service Worker der Karte ab
install -m 0644 "$HIER/sw-abbau.js" "$WEB/sw-abbau.js"
# Communities im Standby: nur anlegen, wenn es die Datei noch nicht gibt,
# sonst ueberschreibt ein Lauf den Betriebszustand.
[ -f /etc/karte-en/standby.conf ] || install -m 0644 "$HIER/standby.conf" /etc/karte-en/standby.conf
# Weitere Namen je Karte: Stand des Repos, also immer ueberschreiben
install -m 0644 "$HIER/namen.conf" /etc/karte-en/namen.conf
# Vorschaubilder fuer die Linkvorschau (Mastodon), Stand des Repos
install -d -m 0755 /etc/karte-en/vorschau
rsync -rlt --delete --include='*.png' --include='*.txt' --exclude='*' "$HIER/vorschau/" /etc/karte-en/vorschau/
/usr/local/sbin/karte-en-konfig
# Einmal am Tag neu erzeugen: Geraetelisten aus den FirmwareConfigs und
# Modelle aus den Daten (Kaesten fuer kleine Geraete im Infofenster)
install -m 0644 "$HIER/systemd/karte-konfig.service" "$HIER/systemd/karte-konfig.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now karte-konfig.timer
chown -R yanic:www-data "$WEB/sites"
find "$WEB/sites" \( -name config.json -o -name index.html -o -name manifest.webmanifest \
	-o -name vorschau.png \) -exec chmod 0644 {} +

echo "== nginx =="
install -m 0644 "$HIER/nginx-hash.conf" /etc/nginx/conf.d/karte-hash.conf
install -m 0644 "$HIER/nginx-geo.conf" /etc/nginx/conf.d/karte-geo.conf
install -m 0644 "$HIER/nginx-gzip.conf" /etc/nginx/conf.d/karte-gzip.conf
install -m 0644 "$HIER/nginx-geraetebilder.conf" /etc/nginx/conf.d/karte-geraetebilder.conf
install -d -m 0700 -o www-data /var/cache/nginx/karte-geo
# Die Vorgabe-Site des Pakets beansprucht ebenfalls default_server auf
# Port 80; mit ihr scheitert nginx -t ("duplicate default server"). Auf
# map6 war sie von Hand entfernt, auf einer frischen VM nicht
# (Neuaufbau-Test 24.10.2026).
rm -f /etc/nginx/sites-enabled/default
ln -sf /etc/nginx/sites-available/karte-en.conf /etc/nginx/sites-enabled/karte-en.conf
# locator.ffnef.de (HVB-Ortung) richtet locator/einrichten.sh ein
nginx -t
systemctl reload nginx
echo
echo "== Probe =="
for h in en.map.freifunk.space witten.en.map.freifunk.space; do
	printf '  %-34s %s\n' "$h" \
		"$(curl -s -o /dev/null -w '%{http_code} %{size_download}B' -H "Host: $h" http://[::1]/)"
done
