# Betrieb

## Was läuft

| Einheit | Zweck |
| --- | --- |
| `karte-en-tunnel@<code>.service` | ein Tunneldigger-Client je Domain, acht Stück |
| `yanic.service` | fragt alle bat-Instanzen ab, schreibt die JSON-Dateien |
| `nginx.service` | liefert Build, Konfiguration und Daten aus |

Für die Karte selbst gibt es keinen Timer und keinen Cron. yanic sammelt im
Takt von `collect_interval` (eine Minute) und schreibt alle 30 Sekunden.
Nebenaufgaben laufen als Timer, etwa Adressbuch, Kennzahlen, Konfiguration
und HVB-Ortung (siehe [skripte.md](skripte.md)).

## Wo was liegt

```
/etc/karte-en/domains.conf              Domaintabelle, einzige Quelle
/etc/karte-en/namen.conf                weitere Namen und Umleitungen je Karte
/etc/karte-en/gruppen.conf              Sammelkarten (LVR)
/etc/yanic-<community>.conf             erzeugt, nicht von Hand pflegen
/etc/modules-load.d/karte-en.conf       l2tp_eth, l2tp_netlink, batman-adv
/etc/nginx/sites-available/karte-en.conf erzeugt
/usr/local/bin/tunneldigger             C-Client
/usr/local/bin/yanic                    Collector
/usr/local/sbin/karte-en-tunnel         Starter je Domain
/usr/local/sbin/karte-en-hook           Hook, hängt Tunnel an batman
/usr/local/sbin/karte-en-yanic-conf     erzeugt /etc/yanic-<community>.conf
/usr/local/sbin/karte-en-konfig         erzeugt config.json und nginx-Site
/usr/local/src/{tunneldigger,yanic,meshviewer,device-pictures}
/var/lib/yanic/<community>.json         Zwischenstand, überlebt Neustarts
/var/www/karte-en/meshviewer            gemeinsamer Build
/var/www/karte-en/pictures-svg          Gerätebilder
/var/www/karte-en/sites/<community>/alle/config.json
/var/www/karte-en/sites/<community>/alle/data/meshviewer.json
/var/www/karte-en/sites/<community>/alle/data/<code>/nodes.json  je Domain
/var/www/karte-index/index.html         Vorgabeseite unter dem VM-Namen
```

Alle Skripte mit ihrem Namen auf der VM und dem, was sie aufruft:
[`skripte.md`](skripte.md).

Für die Gesamtsicht schreibt yanic zusätzlich `nodes.json` (Version 2),
`graph.json` und `nodelist.json` in `sites/alle/data/`. Das sind die Formate,
die andere Karten und Verzeichnisse einlesen. Dieselben drei Dateien gibt es
je Domain und je Sammelkarte in `sites/neander/alle/data/<code>/` bzw.
`.../data/lvr/`, ohne eigene Karte.

Ausgaben je Domain und Sammelkarten filtern mit `site_or_domain` (Fork
Neanderfunk/yanic): Ein Knoten gehört dazu, wenn sein `site_code` in der Liste
steht (alte Firmware, z. B. `nef-10_wlf`) oder wenn er einen `site_code` hat
und sein `domain_code` darin steht (Multi-Domain-Firmware: `ffnef` plus
`10_wlf`). Supernodes melden nur einen `domain_code` und bleiben draußen.

## Namen, Umleitungen, Sammelkarten

Eine Karte, ein Name (adorfer 04.11.2026): Suchmaschinen werten dieselbe Seite
unter vielen Namen als doppelten Inhalt ab. Für Neanderfunk gibt es nur
`karte.neanderfunk.de` (alles) und `lvr.karte.neanderfunk.de` (LVR); Ortskarten zum Ansehen
nicht mehr. Die Tabelle aller Namen steht in `uebergabe.md`.

- **`web/namen.conf`** (VM: `/etc/karte-en/namen.conf`): je Zeile ein Pfad
  unter `sites/` und Namen. `<pfad> <name...>` liefert die Karte auch unter
  diesen Namen, der erste ist der kanonische. `<pfad> umleiten <name...>`
  leitet per `301` auf den kanonischen um, Pfad und Parameter bleiben. Namen
  wie in nginx `server_name`, also auch `*.karte.neanderfunk.de`; ein genauer
  Name geht jeder Wildcard vor.
- **Alte Ortsnamen und ihre Daten:** `/data/nodelist.json`, `nodes.json` und
  `graph.json` unter einem umgeleiteten Namen gehen auf die Daten der Domain,
  deren Nummer im ersten Namensteil steht (`nef06han` → `data/06_han/`). Die
  nginx-`map` dafür erzeugt `konfig-erzeugen.py` aus der Domaintabelle. In
  der `location` steht eine benannte Gruppe (`?<datei>`), weil die Regex der
  `map` die Gruppe `$1` überschreibt.
- **`sammler/gruppen.conf`** (VM: `/etc/karte-en/gruppen.conf`):
  Sammelkarten aus mehreren Domains, je eine yanic-Ausgabe mit den site_codes
  aller Mitglieder und ein Vhost `<ort>.<community>.map.freifunk.space`, der
  bei Communities ohne Ortskarten auf den Namen aus `namen.conf` umleitet.
- **`ORTSKARTEN_AUS`** in `web/konfig-erzeugen.py` und
  `sammler/yanic-conf.py`: Communities ohne Ortskarten (`neander`). yanic
  schreibt für deren Domains nur die Daten unter `alle/data/<code>/`, keine
  `meshviewer.json` für eine Karte.
- `neander.map.freifunk.space` und `lvr.neander.map.freifunk.space` leiten
  seit 05.11.2026 ebenfalls um. Grafana, `/nf/` und das Service-Menü liegen
  seither unter `karte.neanderfunk.de`. Für `/nf/` und `/grafana/` antworten
  alle alten Namen mit `308` statt `301`, damit ein POST (Prometheus-API,
  Service-Menü) ein POST bleibt.

Nach einer Änderung: `karte-en-konfig`, `nginx -t`, `systemctl reload nginx`;
bei `gruppen.conf` oder `ORTSKARTEN_AUS` zusätzlich `systemctl restart
yanic@<community>` (die Unit erzeugt ihre Konfiguration beim Start neu). Neue
öffentliche Namen brauchen einen Eintrag und ein Zertifikat auf twin2.

## Gesundheitsprüfung

Von unten nach oben, jede Stufe einzeln:

```bash
# 1. Tunnel: acht Dienste, acht L2TP-Schnittstellen
systemctl list-units 'karte-en-tunnel@*' --no-legend
ip -br link show | grep '^td-'

# 2. Mesh: je Domain ein Nachbar (der Broker) und viele Originatoren
for c in $(awk '!/^#/ && NF {print $1}' /etc/karte-en/domains.conf); do
  printf '%-7s %4s Originatoren  %s Nachbarn\n' "$c" \
    "$(batctl meshif bat-$c originators | tail -n +3 | grep -c .)" \
    "$(batctl meshif bat-$c neighbors | tail -n +3 | grep -c .)"
done

# 3. Adressen: je Instanz eine aus dem Präfix in domains.conf, sonst nichts
ip -6 -br addr show | grep '^bat-'
ip -6 route show | grep "dev bat-" | grep -v ^fe80   # nur diese Präfixe
ip -6 route show default         # nur die eigene Uplink-Schnittstelle

# 4. Collector
systemctl status 'yanic@*' --no-pager
journalctl -u 'yanic@*' -n 30

# 5. Daten: Alter und Knotenzahl
for f in /var/www/karte-en/sites/*/alle/data/meshviewer.json; do
  printf '%-52s %3s min alt\n' "$f" "$(( ($(date +%s) - $(stat -c %Y "$f")) / 60 ))"
done
```

Eine frische Datei ist nie älter als eine Minute. Alles darüber heißt, dass
yanic nicht schreibt.

## Typische Störungen

**IPv6-Nachbartabelle voll.** Kernel: "neighbor table overflow!", Dienste
scheitern bei `sendto` mit Errno 22 (EINVAL). Mit der Debian-Vorgabe
(`gc_thresh3` 1024) geschah das am 25.09.2026 in jeder Sammelrunde,
unifi-respondd stürzte alle fünf Minuten ab. Seitdem `vm/sysctl-neighbours.conf`
(16384). Prüfen: `journalctl -k | grep -c "neighbor table overflow"`,
`sysctl net.ipv6.neigh.default.gc_thresh3`.

**Eine Domain verschwindet aus der Karte.** Meist der Tunnel. `systemctl
status karte-en-tunnel@<code>` und `journalctl -u karte-en-tunnel@<code>`.
Der Client wiederholt von selbst, `Restart=always` mit 15 Sekunden Abstand.
Bleibt es dabei, prüfen, ob der Broker auf dem Port überhaupt antwortet:

```bash
werkzeug/broker-probe.py            # liest /etc/karte-en/domains.conf
```

**Alle Domains gleichzeitig weg.** Dann ist der Broker oder unser
Internetzugang das Problem, nicht acht Tunnel auf einmal.

**Tunnel steht, aber keine Originatoren.** Zwei Ursachen, beide heilt
`systemctl restart karte-en-tunnel@<code>`:

- Bei uns hängt das L2TP-Interface nicht am batman. Der Hook hat versagt oder
  wurde nicht gerufen: `journalctl -t karte-en`, `batctl meshif bat-<code> if`.
- Beim Broker hängt seine Seite nicht am batman. Bei uns sieht alles richtig
  aus, aber an `td-<code>` steigen nur die gesendeten Pakete
  (`ip -s link show td-<code>`), batman kennt keinen Nachbarn. So am
  30.09.2026 in Velbert: amalthea baute den Tunnel um 06:33 ab, nahm ihn
  sofort wieder an ("Tunnel successfully established") und hängte ihn nicht
  an; alle Knoten der Domain standen sechs Stunden auf offline.

Der Wächter (`tunnel/waechter.sh`, alle fünf Minuten) startet seit dem
30.09.2026 einen Tunnel ohne batman-Nachbarn selbst neu: beim zweiten Fund in
Folge, höchstens einmal je Domain und halbe Stunde, nicht für Domains aus
`tunnel/ruhend.conf`. Im Journal: `journalctl -t karte-en | grep Nachbarn`.
Gluon-Knoten haben dafür seit jeher einen eigenen Watchdog
(`tunneldigger-watchdog` in gluon-mesh-vpn-tunneldigger bzw.
ff-mesh-vpn-tunneldigger): alle fünf Minuten `batctl o`, ohne Zeile mit
mesh-vpn Neustart des Tunnels. Der Tunneldigger-Client selbst merkt den
Zustand nicht, seine Keepalives laufen über den Kontrollkanal, nicht über das
L2TP-Interface. map6 fehlte bis 30.09.2026 das Gegenstück.

**Originatoren da, aber keine Knoten in der Ausgabe.** Dann kommt die
respondd-Antwort nicht durch. Von Hand nachstellen:

```bash
werkzeug/respondd-probe.py bat-ffha
```

Antwortet dort etwas und yanic nicht, liegt es an `/etc/yanic.conf`
(Schnittstellenname falsch) oder an Rechten.

**Originatoren da, Probe antwortet, yanic sammelt trotzdem nichts.** Der
Collector hängt an einer Schnittstelle, die es nicht mehr gibt:

```bash
ss -uanp | grep yanic | grep '%if[0-9]'
```

Jede Zeile ist eine stumme Domain. Der Wächter startet den Collector dann
innerhalb von fünf Minuten neu; von Hand `systemctl restart yanic@<community>`.
Hintergrund in [kartenausfall-diagnose.md](kartenausfall-diagnose.md).

Zweite Spielart: Die Schnittstelle gibt es noch, aber nicht mehr die
Link-Local-Adresse, an die yanic gebunden hat. Am 22.10.2026 nahm yanic nach
dem Neustart der VM für `bat-02_met` die Adresse der zufälligen MAC, mit der
batman die Instanz anlegt, bevor der Hook die feste MAC `02:45:4e:…` setzt.
Beim Tunnelabbau durch den Broker um 23:31 verschwand diese Adresse. Tunnel,
batman und Probe waren in Ordnung, yanic sendete aber nichts mehr (in einer
Aufzeichnung fragte nur noch die alte Karte), und die Domain stand
anderthalb Stunden auf offline. Zum Vergleich:

```bash
ss -Hulnp | grep yanic
ip -6 -br addr show dev bat-<code>
```

Steht bei yanic eine `fe80`-Adresse, die die Schnittstelle nicht mehr hat,
startet der Wächter den Collector seit 23.10.2026 ebenfalls selbst neu (beim
ersten Fund; ein Neustart kostet nur etwa zwei Minuten, weil yanic beim Start
auf alle Domains wartet). Im Journal: `journalctl -t karte-en | grep
Adresse`.

**Karte lädt, bleibt aber leer.** Browserkonsole ansehen. Meist ist es
`config.json` oder `data/meshviewer.json`, beide müssen unter dem Vhost-Namen
200 liefern:

```bash
curl -s -o /dev/null -w '%{http_code}\n' -H 'Host: witten.en.map.freifunk.space' \
  http://[::1]/data/meshviewer.json
```

**Eine fremde Route zeigt in ihr Netz.** Sollte nicht vorkommen, wäre aber
ernst: dann läuft eigener Verkehr durch ihr Mesh. `ip -6 route show`
und die sysctl-Werte auf den bat-Instanzen prüfen, siehe `hintergrund.md`.

**Gateway oder Verbindung zeigt auf eine Supernode-Instanz, die offline ist
(rot).** Die Domaininstanzen der Supernodes melden seit 04.11.2026 alle
dieselbe Mesh-MAC `02:ca:ff:ee:<NN>:00`, die Knoten kennen als Gateway und
Nachbarn nur diese. yanic baute die Zuordnung MAC -> node_id beim Start und
für jede Ausgabe in zufälliger Reihenfolge neu auf. Gewonnen hat deshalb eine
zufällige Instanz, auch eine längst offline (am 01.12.2026 251 Knoten in 8
Domains, in 05_mon wechselte es von Ausgabe zu Ausgabe). Seit Fork-Commit
`b58f46f` (01.12.2026, live 15:53) behält beim Neuaufbau der aktuellere Knoten
die MAC: online vor offline, dann zuletzt gesehen. Prüfen: in
`data/meshviewer.json` das Feld `gateway` der Knoten gegen `flags.online`
der genannten Instanz in `data/nodes.json`. Der Knoten selbst ist davon
nicht betroffen, nur die Karte.

## Stammdaten der Neanderfunk-Domains

Seit 29.10.2026 sind die Stammdaten der Supernodes die eine Quelle für die
Neanderfunk-Domains (adorfer, E2): `erzeugt/stammdaten.json` im Repo
`neanderfunk/supernode/stammdaten`. `karte-stammdaten.timer` gleicht einmal am
Tag ab (`sammler/stammdaten-uebernehmen.py`):

- `domains.conf`, Zeilen der Community neander: port, mtu, broker, prefix6
  und name (`langname`) kommen aus den Stammdaten. id, host, ordner und
  prefix4 bleiben bei uns.
- `sitecodes.conf` ganz aus `site_codes`.
- Ein Tunnel startet neu, wenn Port oder MTU sich ändern oder ein Broker
  wegfällt. Neue Namen oder site_codes erzeugen yanic- und
  Kartenkonfiguration neu.
- Neue Domains legt der Abgleich nicht an, verschwundene löscht er nicht.
  Beides meldet Checkmk (`mapserver-Stammdaten`) als offenen Punkt, ebenso
  einen Adressblock, der in `locator/bloecke.conf` fehlt.
- Unbrauchbare Stammdaten ändern nichts; die Karte läuft mit dem letzten
  guten Stand (`/var/lib/karte/stammdaten.json`) weiter.

```
# was sich aendern wuerde
sudo karte-stammdaten --trocken
# sofort abgleichen
sudo systemctl start karte-stammdaten.service; journalctl -u karte-stammdaten -n 20
```

Die Kopien von `domains.conf` und `sitecodes.conf` im Repo können hinter dem
Abgleich zurückliegen. `tunnel/einrichten.sh` legt deshalb nach dem
Einspielen den letzten Stand wieder darüber.

## fastd-Domains

Seit 25.09.2026 kann der Tunnel-Layer außer Tunneldigger auch fastd, erste
Community ist Freifunk Essen (Not-Karte für mitfunken.freifunk.space).

- **Wo es steht:** `tunnel/fastd.conf` (je Domain Methoden und Peers mit
  Schlüssel), Port und MTU wie gehabt in `tunnel/domains.conf`. Ein Peer
  kann einen eigenen Port tragen (`name=host=schluessel=port`), Hamburg
  braucht das: gw01-03 und gw04-06 einer Domain lauschen auf
  verschiedenen Ports. Steht eine
  Domain in beiden, startet `karte-en-tunnel@<code>` fastd statt
  Tunneldigger. Interface `td-<code>`, Hook, batman-Instanz und Watchdog sind
  dieselben.
- **Unser Schlüssel:** je Community einer, `/etc/karte-en/fastd/<community>.secret`
  (0600, von `tunnel/einrichten.sh` einmalig erzeugt), der öffentliche Teil
  in `<community>.pub`. Er ist unsere Kennung dort: eine Sperrliste (Essen)
  oder eine Freischaltung (Hildesheim) hängt daran. Nie neu erzeugen, ohne
  das mit der Community abzustimmen.
- **Konfiguration:** entsteht bei jedem Start im RuntimeDirectory der Unit,
  der geheime Schlüssel nur per `include`. Prüfen:
  `fastd --verify-config --config /run/karte-en-tunnel-<code>/fastd.conf`.
- **Verbunden?** `journalctl -u karte-en-tunnel@<code>` zeigt
  "connection with <peer> established". Das Interface `td-<code>` gibt es bei
  fastd auch ohne Verbindung; der Watchdog merkt einen stummen fastd also
  nicht, die Domain-Checks in Checkmk schon (keine Originatoren).
- **Abfragegruppe:** je Community in `sammler/yanic-conf.py` (`ABFRAGE`).
  Essen antwortet nur auf `ff02::2:1001` (36 Knoten), auf `ff05::2:1001`
  nur der Supernode.

**Auf Freischaltung warten (Hildesheim, seit 26.09.2026):** Die Domain läuft
ganz normal; fastd versucht den Handshake wie jeder Gluon-Knoten laufend von
selbst, abgelehnt werden kostet nichts. Bis zur Freischaltung steht sie in
`tunnel/ruhend.conf` mit einer Begründung, die mit `WARTET` beginnt. Checkmk
meldet dann OK, solange nichts verbunden ist, und WARN, sobald der Tunnel
einen Nachbarn hat. Dann: Zeile aus `ruhend.conf` nehmen, Abfragegruppe
messen (vorläufig `ff02::2:1001`), Erstsichtung der map6-Knoten nachziehen.

**Hamburg (seit 09.12.2026):** vier Domains, gleicher Weg. Die Gateways
nehmen nur Schlüssel an, die im Knotenformular `formular.hamburg.freifunk.net`
(ffffng) eingetragen sind; alle anderen Handshakes bleiben ohne Antwort,
die Gateway-Hosts selbst antworten auf Ping. Unser Schlüssel steht in
`/etc/karte-en/fastd/hamburg.pub` und gilt für alle vier Domains, ein
Eintrag genügt. Eingetragen am 09.12.2026, wenige Minuten später standen
alle vier Tunnel. Erste Runde: 525 Knoten online (am 17.11. zeigte die
Hamburger Karte 531), auch die 2021.1-Knoten antworten auf `ff05::2:1001`,
Unicast-Nachfragen keine. Ein Tunnel je Domain reicht: jede Domain sieht
fünf Gateways, und die Knoten hängen über viele verschiedene. Das Formular
führt uns unter der MAC von `td-ffhh_sued`; mesh-announce meldet je Domain
die MAC der batman-Instanz (`02:45:4e:00:01:<id>`).

Die Hamburger Knoten melden per respondd keine Koordinaten: am 21.12.2026
kamen 100 von 100 direkten Antworten ohne `location`, quer durch Gluon
v2021.1 bis v2025.1, und im Zustand von yanic fehlt es bei allen 555. Auf
der Landkarte steht deshalb kein Knoten. Die Not-Karte startet darum im
Mesh-Graphen (`START_GRAPH` in `web/konfig-erzeugen.py`, Fork-Option
`startView`), und die Landkarte öffnet über Hamburg statt über dem
Ruhrgebiet (`RAHMEN_VORGABE`). Links mit Ansicht, etwa `#/de/map/<node_id>`,
bleiben, wie sie sind.

**Freifunk Nord (seit 09.12.2026):** eine Domain `ffnord`, acht Peers auf
Port 10050. Obwohl das Verzeichnis ein Formular nennt, stand der Tunnel
ohne Eintrag binnen Sekunden. Community und Karte heißen `ffnord`, nicht
`nord`, weil der Name sonst mit Nordwest oder Nordhessen verwechselt wird.

**Troisdorf, nur Domain `tdf` (seit 09.12.2026):** Tunneldigger, die beiden
Broker lauschen auf verschiedenen Ports; die Broker-Spalte in
`domains.conf` nimmt dafür `host:port`. Nur `tdf`, weil `inn` und `flu`
weiter auf der Troisdorfer Karte stehen. Der Tunnel steht (205
Originatoren, rund 1570 Client-Einträge), in der ersten yanic-Runde 110
Knoten. Eine Probe gut eine Minute nach dem Tunnelaufbau bekam auf keiner
Gruppe eine Antwort, zehn Minuten später auf `ff05::2:1001` 108 (Absender
fe80) bzw. 70 (Absender aus ihrem Präfix). Also: frisch aufgebaute Tunnel
nicht sofort proben. Die Gluon-respondd-Firewall nimmt UDP 1001 nur von
fe80::/64 und den Präfixen der Domain; yanic fragt von fe80 aus.
`ff02::1` und `ff02::2:1001` erreichen respondd über bat0 nicht
(gluon-ebtables-filter-multicast).

**Einbeck (blockiert seit 25.09.2026):** Tunneldigger, eine Domain, Port
20001. Keiner der vier Broker antwortet (COOKIE-Probe zuletzt 27.09.2026), eine
Nachricht an die Community blieb ohne Antwort. Der Name
`einbeck.map.freifunk.space` steht im Zertifikat, eine Karte gibt es dort
nicht. Antwortet ein Broker, wie jede neue Domain einzeln einspielen.

Achtung: `tunnel/einrichten.sh` schaltet am Ende die Tunnel **aller**
Domains ein, auch ruhender Communities (EN). Neue Domains deshalb einzeln
einspielen (Dateien installieren, `systemctl enable --now karte-en-tunnel@<code>`).

## Der Kartenserver als Knoten (mesh-announce)

Seit 26.09.2026 beantwortet map6 respondd in jedem Mesh, in dem er hängt,
auch für sich selbst. Vorher war er für andere Karten ein "dunkler Knoten":
batman-Originator ohne Namen und Kontakt (adorfer: "nicht dass ausgerechnet
wir für andere ein dunkler Knoten sind").

- **Dienst:** `mesh-announce.service`, ffnord/mesh-announce auf festem Commit
  in `/opt/mesh-announce` (dasselbe wie auf den Supernodes), eingerichtet mit
  `sammler/mesh-announce-einrichten.sh`. Läuft als root, weil batctl die
  Nachbarn nur root zeigt, sonst eingesperrt.
- **Was er meldet:** je aktiver batman-Instanz einen Knoten
  `map-neanderfunk-<code>`, Kontakt `projekt@neanderfunk.de`, Modell
  "Kartenserver (VM)", `vpn: false`, den Tunnel als Mesh-Interface und den
  Supernode als batman-Nachbarn. Ruhende Communities (EN) nicht.
- **Konfiguration:** bei jedem Start aus `domains.conf`
  (`karte-mesh-announce-conf`). mesh-announce tritt den Multicast-Gruppen nur
  beim Start bei; der Watchdog startet ihn neu, wenn Domains dazukommen oder
  einer batman-Instanz die Gruppe `ff02::2:1001` fehlt.
- **Port 1001** teilt er sich mit unifi-respondd, beide mit `SO_REUSEADDR`.
  Multicast-Anfragen bekommen beide, eine Unicast-Nachfrage nur einer; yanic
  fragt per Unicast nur nach, wer auf den Multicast der Runde nicht
  geantwortet hat, das kostet also höchstens eine Runde.

## Service-Menü (hinter Anmeldung)

Seit 26.09.2026, nur für die neander-Karte: ein kleines Zahnrad neben dem
Knotennamen im Knotenfenster führt auf
`https://karte.neanderfunk.de/nf/service/?node=<node_id>`, auch von
`karte.neanderfunk.de` und der LVR-Karte aus. Ohne Anmeldung geht es zu Authentik (idm.ffnef.de,
Application `neanderfunk-mapserver`, Proxy-Provider "Neanderfunk Map",
Forward auth single application, Embedded Outpost); wer darf, regelt die
Bindung an der Application.

- **Offline-Knoten sofort entfernen:** legt einen Löschauftrag an; yanic
  entfernt den Knoten beim nächsten Speichern (spätestens nach einer Minute)
  aus seinem Zustand, nur wenn er offline ist. Kein dauerhafter Eintrag:
  meldet er sich wieder, erscheint er neu. Ein Koordinaten-Override für ihn
  fällt dabei mit weg (andere Alias-Felder bleiben). Nach dem Klick zeigt die
  Seite "Löschung erfolgt …" und lädt sich neu, bis der Knoten weg ist.
- **Koordinaten-Override:** an eine Stelle rücken, von der Landkarte nehmen
  (`location: null`), aufheben. Als Alias im Format von hopglass-server in
  `/var/lib/karte/service/aliases-neander.json`; von Hand ergänzbar, etwa um
  Namen zu überschreiben. yanic lädt die Datei jede Minute nach.
- **Namen ändern:** Hostname auf der Karte überschreiben, etwa für Knoten mit
  Vorgabenamen (`dusukw_…`), an die gerade niemand herankommt; zurücksetzbar.
  Bleibt beim Löschen stehen.
- **Gelbes Zahnrad** (seit 04.10.2026): Knoten mit Namens- oder
  Orts-Override bekommen ein gelbes, voll sichtbares Zahnrad; der Tooltip
  nennt, was überschrieben ist ("per Override: Ort"). Grundlage ist
  `/var/lib/karte/service/overrides.json` ({node_id: ["ort" | "ort-weg" |
  "name"]}, nur Felder, keine Werte), geschrieben von `service.py` bei jeder
  Änderung und beim Start, öffentlich unter `/nf/overrides.json` (mit CORS
  für `karte.neanderfunk.de` und die LVR-Karte). Die Karte lädt sie höchstens einmal je Minute
  (Fork, `serviceOverrides`).
- **Protokoll:** `/var/lib/karte/service/protokoll.jsonl`, je Aktion Zeit,
  Authentik-Benutzer, Knoten; die letzten zehn je Knoten stehen als Verlauf
  auf seiner Service-Seite.
- **Technik:** `service/service.py` (127.0.0.1:8097, `karte-service.service`,
  Benutzer `karte-service`, Gruppe `yanic`), eingerichtet mit
  `service/einrichten.sh`; nginx-Teil in `web/konfig-erzeugen.py` (`SERVICE`);
  yanic-Schlüssel `aliases_path` und `remove_dir` für neander in
  `sammler/yanic-conf.py`; Zahnrad im meshviewer-Fork (`serviceLink`).
  Den Benutzer setzt nur nginx (`X-Service-User`), POST nur mit Origin der
  Karte.

## Eine Community in den Standby nehmen

Wenn eine Community wieder selbst eine Karte betreibt, brauchen wir ihr Netz
nicht mehr mitzumessen. Der Aufbau bleibt vollständig stehen, er hört nur auf
zu arbeiten, und ihre Namen leiten dauerhaft auf ihre eigene Karte um.

Geschaltet wird das in **`web/standby.conf`**, eine Zeile je Community:

```
en   https://map.ff-en.de/   Freifunk EN betreibt eine eigene Karte
```

Daraus folgt alles Weitere: `karte-en-konfig` erzeugt für alle Namen dieser
Community statt einer Karte einen `301` auf das Ziel, die Startseite führt sie
nicht mehr auf, und beide Checks überspringen sie. Der Web-Check prüft dann,
dass die Umleitung steht; ein `200` wäre dort der Fehler.

```bash
# 1. Zeile in standby.conf eintragen und ausspielen
sudo install -m 0644 web/standby.conf /etc/karte-en/standby.conf

# 2. Dienste anhalten (Tunnel und Collector bleiben installiert)
for c in $(awk '!/^#/ && NF && $1 == "en" { print $2 }' /etc/karte-en/domains.conf); do
    sudo systemctl disable --now "karte-en-tunnel@$c"
done
sudo systemctl disable --now yanic@en
# EN hat einen eigenen Unicast-Zielsucher (karte-ziele, nur fuer en); beim
# Standby am 23.09.2026 uebersehen, scheiterte nach dem Neustart am 25.09.
sudo systemctl disable --now karte-ziele.timer

# 3. Vhosts neu erzeugen
sudo /usr/local/sbin/karte-en-konfig
sudo nginx -t && sudo systemctl reload nginx
```

Zurückholen heißt: Zeile aus `standby.conf` entfernen, `karte-en-konfig`
laufen lassen, die Dienste wieder `enable --now`. Die Domaintabelle bleibt
dabei unangetastet, und die Daten unter `sites/<community>/` liegen weiter da.

Vorher zu klären, weil es an anderer Stelle weh tut: **wer unsere Karte als
Datenquelle liest**, verliert sie. Bei mitfunken steht sie in der
`initiativen.yaml` unter `daten:`; dort gehört dann die eigene Karte der
Community unter `quellen.karte` hinein, und zwar bevor hier abgeschaltet wird,
sonst steht die Community dort für einen Lauf ohne Daten da.

Die Zeitreihe in `/var/lib/karte/verlauf.csv` bleibt erhalten und ist der
Grund, warum sich das Abschalten lohnt statt des Löschens: sie dokumentiert,
was das Netz getan hat, solange wir hingesehen haben. Die Spalten `knoten`,
`online` und `juengste_sichtung_min` sind bis 22.12.2026 für Communities ohne
Ortskarten falsch: neander steht seit dem 04.11.2026 auf dem Stand dieses
Tages, wupper, hamburg, ffnord und troisdorf stehen auf 0. Die Spalten aus
batman (`originatoren`, `nachbarn`, `gateways`) stimmen durchgehend.

**Stand 26.09.2026:** Freifunk EN ist im Standby, acht Tunnel, der Collector
`yanic@en` und `karte-ziele.timer` sind abgeschaltet, neun Namen leiten auf
`map.ff-en.de` um. Es laufen 48 Tunnel für Neanderfunk, einer für Essen und einer für Hildesheim (wartet auf Freischaltung).
Seit 23.11.2026 dazu einer für Wuppertal (`yanic@wupper`, ohne Freischaltung angenommen).
Seit 09.12.2026 vier für Hamburg (`yanic@hamburg`, Schlüssel im Knotenformular eingetragen)
und einer für Freifunk Nord (`yanic@ffnord`, ohne Eintrag angenommen).

## Überwachung

Die Checks liegen in `checkmk/` und werden von dort ausgespielt
(`sudo ./installieren.sh 'mapserver*'`). Auf der VM:

```
/usr/lib/check_mk_agent/local/mapserver             jeder Agentenlauf
/usr/lib/check_mk_agent/local/60/mapserver-domains  jede Minute, im Hintergrund
/usr/lib/check_mk_agent/local/300/mapserver-web     alle fünf Minuten
```

`mapserver` und `60/mapserver-domains` sind **dieselbe Datei** und erkennen am
eigenen Namen, welche Rolle sie haben. Im Repo ist die zweite ein Verweis auf
die erste, `installieren.sh` kopiert beide. Die 48 Domain-Checks kosten rund
190 `batctl`-Aufrufe und ändern sich langsam; im Vordergrund ließen sie den
Agentenlauf auf fast 8 Sekunden wachsen, und der Host flackerte im Dashboard.

Laufzeiten, gemessen am 24.09.2026:

| | vorher | nachher |
| --- | --- | --- |
| `mapserver` je Lauf | 5,8 s | 0,96 s |
| `60/mapserver-domains`, im Hintergrund | (war im Vordergrund) | 1,8 s |
| ganzer Agent | 7,8 s | 3,0 s |

Neben der Trennung wurde der Check selbst billiger: je Tunnel drei
`systemctl`-Aufrufe und je Kartendatei ein eigener Python-Start sind durch je
einen Sammelaufruf ersetzt. Wer hier etwas ergänzt: **keine Programmstarts in
Schleifen über Domains oder Tunnel**, das summiert sich bei 48 Domains
schnell auf Sekunden.

Beide lassen sich von Hand aufrufen und geben ihre Zeilen direkt aus.

| Dienst | schlägt an, wenn |
| --- | --- |
| `mapserver-Tunnel` | eine der acht Instanzen nicht aktiv ist, oder über 20 Neustarts |
| `mapserver-Sammler` | yanic steht, die Ausgabe altert oder niemand mehr online ist |
| `mapserver-Abschottung` | über bat ein anderer Weg führt als Link-Local und das Präfix aus `domains.conf`, eine bat-Schnittstelle RAs annimmt oder Forwarding an ist |
| `mapserver-Batman` | weniger L2TP-Schnittstellen da sind als Domains |
| `mapserver-EN-<ort>` | kein Nachbar, keine Originatoren, kein Gateway oder alte Datei |
| `mapserver-nginx-konfig` | `nginx -t` scheitert; der laufende nginx merkt das erst beim Neustart |
| `mapserver-Firmwarelisten` | WARN: `karte-konfig` gescheitert oder die Gerätelisten aus den FirmwareConfigs seit drei Tagen nicht erneuert; die Karte zeigt dann die Hinweiskästen nach dem alten Stand |
| `mapserver-adressbuch-<community>` | `targets.json` älter als 7 bzw. 15 Minuten oder leer |
| `mapserver-knotensuche` | `/nf/lookup` über nginx antwortet nicht mit 200 |
| `mapserver-zeitreihe` | VictoriaMetrics antwortet nicht, keine frischen Werte, oder die Platte wird knapp |
| `mapserver-vorberechnet` | WARN: `karte-vmalert` läuft nicht oder der vorberechnete Verkehr ist älter als 15 Minuten; nur das Verkehrsdiagramm in der Statistik friert ein |
| `mapserver-kennung` | eine bat- oder td-Schnittstelle nicht die MAC aus dem Schema trägt |
| `mapserver-Web` | eine Karte oder ihre Daten nicht mit 200 antworten, oder eine Umleitung fehlt; eine Ortskarte wird nur erwartet, wenn yanic ihre Daten schreibt |

Die aussagekräftigste Größe je Domain sind die **Originatoren**, nicht die
Knotenzahl: sie fällt in dem Moment, in dem der Tunnel abreißt, während die
Knoten noch fünf Minuten lang als online in der Datei stehen.

`mapserver-Abschottung` ist kein Betriebswert, sondern eine Zusicherung. Wenn
dort etwas anderes als OK steht, läuft möglicherweise eigener Verkehr durch
ein fremdes Netz, siehe [hintergrund.md](hintergrund.md).

Nicht überwacht wird von hier aus der Weg von außen, also Proxy und
Zertifikat auf twin2. Das gehört in einen Check dort.

## Schnittstellen für andere

### Kartendaten

| Adresse | Inhalt |
| --- | --- |
| `https://karte.neanderfunk.de/data/meshviewer.json` | Gesamtkarte, meshviewer-ffrgb |
| `https://karte.neanderfunk.de/data/nodes.json`, `graph.json` | Gesamtkarte, meshviewer Version 2 |
| `https://karte.neanderfunk.de/data/nodelist.json` | Gesamtkarte, nodelist 1.0.1 |
| `https://karte.neanderfunk.de/data/<code>/{nodelist,nodes,graph}.json` | eine Domain (`04_hld`), ohne Karte |
| `https://karte.neanderfunk.de/data/lvr/...` | Sammelkarte LVR |
| `https://map.freifunk.space/data/<community>/` | dieselben Dateien jeder erfassten Community (`essen`, `neander`), mit `Access-Control-Allow-Origin: *` |

Die Community-Dateien der Freifunk-API (Neanderfunk/communities, gepflegt von
der Mitfunken-Session) nennen seit 04.11.2026 nur noch `karte.neanderfunk.de`; diese
Pfade also stabil halten.

### Kennzahlen für neanderfunk.de

`https://karte.neanderfunk.de/nf/kennzahlen.json`, für den Kasten "Gerade im Netz"
auf neanderfunk.de. `karte-kennzahlen.timer` schreibt sie alle fünf Minuten
aus VictoriaMetrics:

```
{"timestamp": "2026-11-04T02:28:42+01:00", "nodes_online": 1632, "clients": 2287,
 "map": "https://karte.neanderfunk.de/", "series_step": 3600,
 "series": [{"t": <unix>, "nodes_online": ..., "clients": ...}, ...]}
```

- Router sind alle Knoten ohne Supernodes (Gluon und UniFi-APs), je node_id
  einmal; Clients die Summe von `clients.total` dieser Knoten.
- `series` stündlich über sieben Tage, fehlende Werte als `null`.
- Ohne aktuelle Werte bleibt die alte Datei stehen; die Seite erkennt das am
  Alter von `timestamp`.

Beides lesend, ohne Anmeldung, dual-stack über den Proxy auf twin2. Genutzt
von der Paketfeed-Session (nfcollect, Release-Abnahme).

### Bandbreite je Domain

`https://karte.neanderfunk.de/nf/traffic-domaenen.json`, für die Verteilung der
Domains auf die Supernodes nach Last (Supernode-Session, damit dort kein
Checkmk-Zugang nötig ist). `karte-traffic-domaenen.timer` schreibt sie
täglich um 03:20 aus VictoriaMetrics:

```
{"erzeugt": "2026-11-04T15:30:57Z", "quelle": "...",
 "01": {"step": 1800, "start": "2026-10-21T15:30:00Z", "mbit": [...]},
 ...
 "48": {...}}
```

- Quelle: `traffic.rx.bytes` + `traffic.tx.bytes` der Gateway-Instanzen
  (Batman-Statistik aus deren respondd), summiert über alle Instanzen einer
  Domain. Die Domain kommt aus der node_id `f2beef00<NN><SS>`, weil die Labels
  `domain` und `hostname` ihr Format gewechselt haben.
- Je 30 Minuten die Spitze der 5-Minuten-Werte, in Mbit/s, 14 Tage rückwärts;
  der Punkt mit Index i gilt für (start + i·1800 s − 30 min, start + i·1800 s].
  Fehlende Werte als `null`.
- Ohne Werte bleibt die alte Datei stehen; ihr Alter steht in `erzeugt`.
- Von Hand: `karte-traffic-domaenen -` schreibt nach stdout.
- Abgleich gegen Checkmk (bat<NN>, 21.10. bis 04.11.2026, Supernode-Session):
  Verlauf passt (Korrelation 0,85 bis 0,98 je Domain), wenn man beachtet,
  dass Checkmk den Intervallanfang stempelt und diese Datei das Ende. Die
  Spitzen liegen meist bei 0,65 bis 0,85 der Checkmk-Werte, bei kleinen,
  sprunghaften Domains tiefer, weil hier nur 5-Minuten-Werte vorliegen.
  Für die Verteilung reicht das, sie kam auf dasselbe Ergebnis.

### Adressbuch

`https://karte.neanderfunk.de/nf/targets.json`, node_id auf aktuelle
Adressen. Die node_id bleibt, das öffentliche Präfix wandert mit dem
Supernode.

```
{"generated": "...Z", "source": "...Z", "community": "neander",
 "nodes": {"<node_id>": {"hostname", "site_code", "domain",
                         "addresses": [öffentlich..., ULA...],
                         "last_seen": "...Z", "online": true}}}
```

- `site_code` wie gemeldet (`nef-10_wlf`, `..._EOL`), `domain` normalisiert
  über `sitecodes.conf`. Supernodes melden nur `domain_code`: seit dem
  31.10.2026 den Code der Knoten (`nef-01_vel`, Hostname
  `amalthea_nef-01_vel`), davor `ffnefd01`. Instanzen ohne Rolle antworten
  nicht und behalten den alten Namen, bis sie die Rolle wieder bekommen oder
  yanic sie nach 90 Tagen vergisst (`prune_after`). Grafana verbindet
  Supernode und Domain deshalb über die Domainnummer, die Graphansicht
  sortiert die Gateways ebenso.
- Erzeugt von `karte-adressbuch@neander.timer` alle zwei Minuten aus
  `nodes.json`. Eigener Bestand in `/var/lib/karte/adressbuch/`: wen yanic
  vergisst, der bleibt mit altem `last_seen` und `online: false` stehen.

### Knotensuche

`https://karte.neanderfunk.de/nf/lookup`, seit 25.11.2026 (Auftrag adorfer
über die Packages-Session). Macht aus einer gemerkten, veralteten Adresse die
aktuellen. Lesend, ohne Anmeldung, dieselben Daten wie das Adressbuch.

```
curl -s 'https://karte.neanderfunk.de/nf/lookup?ip=2001:db8:1:315:aa:bbff:fe00:1'
curl -s 'https://karte.neanderfunk.de/nf/lookup?node_id=02aabb000001'
curl -s 'https://karte.neanderfunk.de/nf/lookup?mac=02:aa:bb:00:00:01'
```

- `ip`: erst genau diese Adresse (`match: address`), dann die unteren 64 Bit
  (Interface-ID) gegen alle Adressen im Adressbuch, das Präfix ist egal
  (öffentlich, ULA, Link-Local, auch mit `%zone`, `[...]` oder `/64`). Von
  Hand vergebene Interface-IDs unter 2^32, etwa `::1` der Supernodes, zählen
  nur bei genau gleicher Adresse, sonst käme jeder Supernode. Kennt das Adressbuch
  die Interface-ID nicht und ist sie eine EUI-64, geht es über die MAC zur
  node_id (`match: eui64`).
- `node_id` und `mac` in beliebiger Schreibweise; die node_id ist die
  primäre MAC.
- Antwort `{"query", "generated", "nodes": [{node_id, hostname, domain,
  site_code, addresses, online, last_seen, match}]}`, bei mehreren Treffern
  alle; kein Treffer 404, unbrauchbare Anfrage 400.
- Dienst `karte-knotensuche` (`sammler/knotensuche.py`, 127.0.0.1:8782,
  DynamicUser), nginx reicht `location = /nf/lookup` mit der Community als
  Kopfzeile durch. Liest `targets.json` neu, sobald es sich ändert.

### Zeitreihen

`https://karte.neanderfunk.de/nf/prom/api/v1/...`, Prometheus-API von
VictoriaMetrics. Freigegeben sind nur `query`, `query_range`, `series`,
`labels`, `label/<name>/values`, `export`, `status/tsdb` und `federate`, alles
andere unter `/nf/prom/` gibt 403.

- Quelle: yanic schreibt über seinen Influx-Ausgang (`ZEITREIHE` in
  `sammler/yanic-conf.py`), nur die Community neander. Metriknamen sind
  `<measurement>_<feld>`, etwa `node_memory.available`, `node_time.up`,
  `node_load`, `link_tq`; Labels u.a. `nodeid`, `hostname`, `site`, `domain`,
  `model`, `firmware_release`, `db` (= Community).
- Beispiel: `curl -s 'https://karte.neanderfunk.de/nf/prom/api/v1/query' --data-urlencode 'query={__name__="node_memory.available",nodeid="bc7ec351c4a4"}'`
  (Metriknamen mit Punkt gehen nur über `__name__`).
- **Größe der respondd-Antworten:** yanic nimmt höchstens 8192 Byte
  (komprimiert, nodeinfo, statistics und neighbours zusammen) und entpackt
  höchstens 1 MiB. Gemessen am 01.01.2027 über einen Abfragetakt, 2049
  Antworten: Median 1216, 99 % unter 2003, höchstens 2269 Byte. Ab etwa 1232
  Byte wird fragmentiert, das trifft rund die Hälfte.
- **Neanderfunk-Felder** aus `statistics.neanderfunk` (Paket
  neanderfunk-respondd) liest yanic erst durch den Commit "statistics.neanderfunk" im Fork
  Neanderfunk/yanic:

  | Metrik | Art | Labels zusätzlich |
  | --- | --- | --- |
  | `node_nf.refault_file` | Zähler seit Start, `rate()` | |
  | `node_nf.forks` | Zähler seit Start | |
  | `node_nf.zram.ram`, `.data`, `.size` | kB | |
  | `node_nf.ssid_changer.gateway_losses`, `.offline`, `.switches` | Zähler | |
  | `nf_ethernet_carrier` (0/1), `nf_ethernet_speed`, `nf_ethernet_possible` | Mbit/s, `possible` 0 = unbekannt | `port`, `duplex` |
  | `nf_temperature_celsius` | °C | `sensor` |
  | `nf_wireless_txpower`, `nf_wireless_channel`, `nf_wireless_mesh` (0/1) | Konfiguration | `radio`, `ssid`, `htmode`, `country` |
  | `node_nf.ddhcpd.running`, `.learning` | 0/1 | |
  | `node_nf.ddhcpd.blocks.{total,free,ours,claiming,foreign,releasing}` | Momentaufnahme | |
  | `node_nf.ddhcpd.leases.{total,leased,offered,free,away}` | Momentaufnahme | |
  | `node_nf.ddhcpd.roaming.{in,out,ack_sent,ack_received,nak_sent,nak_received}` | Zähler seit Start des Daemons | |
  | `node_nf.ddhcpd.dhcp.{discover,offer,request,ack,nak,release,inform}` | Zähler seit Start des Daemons | |
  | `node_nf.ddhcpd.conflicts.{won,lost,handover_ack,handover_nak}` | Zähler seit Start des Daemons | |
  | `node_nf.clients_ipv4.total`, `.ddhcpd` | Momentaufnahme | |

  ddhcpd (verteilter DHCP) kommt nur mit 2025.1-next-Images (Fork-Commit
  "statistics.neanderfunk.ddhcpd und clients_ipv4 lesen"). Die Blocktabelle
  ist auf allen Knoten einer Domain fast gleich, jeder sieht sie aus seiner
  Sicht. Für den Domainwert von `blocks.free` den Median nehmen, nicht
  `max by (domain)`: ein gerade gestarteter Knoten sieht kurz fast alles
  frei (27.11.2026 in 21_dias: max sprang von 490 auf 511, der Median blieb
  zwischen 486 und 496). Grund laut Packages-Session: Nach den 30 s
  Lernphase meldet er die Blöcke schon, die Claims der anderen hört er aber
  erst, wenn sie im Takt von `block_timeout` (300 s) neu angekündigt werden;
  bis zu etwa 5 Minuten sieht er zu viele freie Blöcke. Ein Alarm "Pool
  leer" also auf den Median, und erst wenn er mindestens 10 Minuten anliegt. Es gilt total = free + ours + claiming + foreign +
  releasing. `releasing` sind Blöcke, die der Knoten nach Inselbetrieb in
  einem Konflikt verloren hat und deren Leases er noch übergibt;
  `conflicts.handover_nak` zählt Leases, die auf beiden Inseln vergeben
  waren. Für die Zahl der Konflikte nur `conflicts.lost` summieren (einmal
  je Block und Konflikt, beim abgebenden Knoten); `won` ist nur eine
  Untergrenze, weil der Gewinner nichts erfährt, wenn der andere zuerst
  nachgibt. won == lost gilt nicht. `handover_ack`/`_nak` sind exakt (eine
  Antwort je Lease). `blocks.releasing` hält nur eine Übergaberunde und ist
  im 5-Minuten-Raster fast immer 0, daraus keinen Konfliktalarm bauen.
  `roaming.in` zählt weitergeleitete Verlängerungen (DHCPREQUEST für eine
  Adresse aus einem fremden Block, beim Knoten, an dem der Client hängt),
  keine Wechsel: ein Client, der woanders bleibt, zählt bei jeder
  Verlängerung neu. `roaming.out` zählt beim Eigner und dazu die Übergaben
  nach einem Konflikt, also `out` >= `in`; für Summen nur `in` nehmen.
  Wie viele Clients gerade woanders hängen, zeigt `leases.away`. `dhcp.nak`
  ist Rauschen und enthält die Ablehnungen durch den Eigner;
  `roaming.nak_received` steigt nur stetig, wenn ein Client in einem
  Konflikt pendelt. Bleibt `dhcp.offer` länger deutlich unter
  `dhcp.discover`, bedient der Knoten seine Clients nicht. Die Lernphase
  dauert ab Werk 30 s, `learning` = 1 über mehrere Proben heißt: der Daemon
  startet im Kreis neu. Alle Zähler beginnen bei jedem Start des Daemons
  bei 0, Überläufe kommen nicht vor (Packages-Session 27.11.2026). Grafana
  zeigt das im Knoten-Dashboard (Adressen, Anfragen je Stunde, Blöcke und
  Zustand), im Domain-Dashboard (Blöcke und Leases, Anfragen je Stunde) und
  im Community-Dashboard als Tabelle "ddhcpd je Domain". yanic nimmt jede Gruppe und jede Zahl, wie sie kommt
  (`nf.ddhcpd.<gruppe>.<schlüssel>`), neue Gruppen brauchen keinen neuen
  yanic.
  `leases` zählt nur die eigenen Blöcke, `leases.away` sind eigene vergebene
  Leases, deren Client gerade an einem anderen Knoten hängt. Antwortet der
  Daemon nicht, kommt nur `running` = 0. In der Lernphase (`learning` = 1)
  fehlen `blocks.free`, `.claiming`, `.foreign` und `.releasing`, die Summe ist dann nicht
  prüfbar; `leases` steht dann echt auf 0. `clients_ipv4` zählt die lokalen
  Clients an br-client (ohne bat0) mit IPv4 aus DAT-Cache, ARP oder eigener
  ddhcpd-Lease, `ddhcpd` davon die mit Adresse aus `ddhcpd.range` oder
  eigener Lease, der Rest kommt vom Kea des Supernodes. Erwartet: `total`
  knapp unter `clients.total` (Clients ohne IPv4 fehlen), `ddhcpd` <=
  `total`. Images bis einschließlich 26110603sta zählten nur ARP an
  local-node, diese Werte sind nicht belastbar (G1: 0 bei zwei Clients).
  Neue Zählung ab Feed 9e0fb17, verlässlich erst nach Rückmeldung der
  Packages-Session. Ab Feed 40b48a8 nur Clients, die in den letzten 60 s
  aktiv waren, wie `clients.total`. Ab Feed 68c5946 kommen die lokalen
  Clients aus derselben batman-Abfrage wie bei Gluon (lokale TT, 60 s),
  nicht mehr aus der Bridge; damit gilt `clients_ipv4.ddhcpd` <=
  `clients_ipv4.total` <= `clients.total`, bis auf den Abfragezeitpunkt.

  Der Zähler `node_nf.ssid_changer.offline` beantwortet eine Frage, die sonst
  niemand beantworten kann: **wie oft war dieser Knoten weg, ohne neu zu
  starten?** Ein Knoten kann nicht melden, dass er offline ist, aber der
  Zähler steht danach höher da. Er steht deshalb im Knotenfenster der Karte
  (Diagramm "Ausfälle laut Knoten") und im Grafana-Dashboard. Springt er auf
  null, hat der Knoten neu gestartet, dann zählt `node_time.up`.

  Fehlende Werte werden nicht als 0 geschrieben: Alt-Firmware ohne das Paket
  und Knoten ohne Sensor tauchen einfach nicht auf. `system.mem_available`
  doppelt `node_memory.available` und bleibt weg. Alarmsignal am Port ist
  `possible > speed` (2,5G-Port, der nicht hochkam), nicht `possible` allein.
  Ein ganz toter Port meldet `possible` 0 und fällt durch diesen Vergleich,
  dafür `nf_ethernet_carrier == 0`. Portnamen sind nicht einheitlich: TR3000
  meldet `eth0`/`eth1`, andere `wan`/`lan1`. Einen Alarm also nicht auf
  `port="wan"` bauen, sondern über alle Ports oder über `model`
  (gemessen 22.09.2026 an 80af: `eth0` carrier 0, der tote RTL8221B).
- **Eine Reihe je Sache, nicht je Zustand.** yanic hängt Labels wie die
  Frequenz oder die Firmwareversion an jeden Punkt. Wechselt ein Knoten den
  Kanal, etwa nach einem Neustart, entsteht dadurch eine neue Zeitreihe mit
  eigener Farbe und eigenem Eintrag in der Legende; ein Gerät kam so an einem
  Tag auf 16 Reihen. Zwei Gegenmaßnahmen, beide nötig:
  - die Frequenzlabels wirft VictoriaMetrics beim Empfang weg
    (`relabel.yml`). Die Frequenz bleibt als Messwert
    `node_airtime11a.frequency` erhalten.
  - alle Abfragen fassen zusammen (`max by (band)`, `sum by (richtung)`, sonst
    `max(...)`). Das deckt auch ältere Daten und Firmwarewechsel ab, bei denen
    sich `firmware_release` ändert.
- **Namen von hinten kürzen, nicht von vorn.** Unsere Hostnamen unterscheiden
  sich am Ende (`wlf-uk-Schulstr7-AP01-c4a4`), der Anfang ist über ein ganzes
  Haus gleich. Grafana schneidet auf schmalen Anzeigen aber hinten ab.
  Gemessen: von links auf 16 Zeichen gekürzt sind 397 von 1076 Namen nicht
  mehr unterscheidbar, von rechts nur fünf. Wo Hostnamen in Legenden oder
  Tabellen stehen, erzeugt `kurzname()` deshalb ein Label `kurz` mit den
  letzten beiden Namensteilen und stellt es voran; der volle Name steht
  daneben.
- `owner` wird beim Empfang verworfen (`/etc/victoria-metrics/relabel.yml`),
  yanic kennt für diesen Ausgang kein `no_owner`.
- Aufbewahrung 1300 Tage, gut dreieinhalb Jahre (`-retentionPeriod=1300d`, seit 14.10.2026; vorher 400 Tage), Limits für Abfragen in
  `/etc/default/victoria-metrics`. VictoriaMetrics lauscht nur auf
  `127.0.0.1:8428`, die Paketvorgabe wäre `0.0.0.0` gewesen.
- Einrichtung: `sudo ./zeitreihe/einrichten.sh`. Das Skript richtet auch
  Grafana ein.

### Filter nach laufendem Firmware-Branch

Im Reiter "Statistiken" zählt die Tabelle "Firmware-Branch (läuft gerade)"
die Knoten auf `stable`, `broken` und `sackgasse` (30.12.2026). Ein Klick
filtert Karte und Liste, ein zweiter auf den Filter kehrt ihn um. Als Link:
`https://karte.neanderfunk.de/#/de/map?node.firmwareBranch=broken`.

respondd meldet nur den Branch, auf den der Autoupdater zeigt (Tabelle
"Auto-Update"). Die Karte leitet den laufenden deshalb aus der Endung des
Release-Namens ab: `FIRMWARE_BRANCHES` in `konfig-erzeugen.py`. `bro-probe`
zählt als broken. UniFi-APs und Supernodes haben keinen Branch und fehlen in
der Tabelle. Kommt ein neuer Branch mit eigener Endung dazu, dort eintragen.

### Vorberechnete Reihen (vmalert)

Die Diagramme oben im Reiter "Statistiken" der Gesamtkarte zeigen sieben Tage
Clients verbunden, Datenverkehr und Router online (adorfer 26.11.2026). Keins
davon rechnet beim Öffnen über alle Knoten:

- Router und Clients zählt yanic in jeder Runde schon zusammen:
  `global_nodes − global_gateways` und `global_clients.total`. Das ist bis auf
  ein oder zwei Knoten dieselbe Zahl wie in `kennzahlen.json`.
- Den Datenverkehr rechnet `karte-vmalert.service` alle fünf Minuten vor und
  schreibt ihn als `nf_karte:verkehr_bps{richtung=...}` zurück, fünf Reihen
  (Download, Upload, weitergeleitet, Verwaltung empfangen/gesendet; Karte und
  Grafana zeigen "Verwaltung" als "Management"). Dieselbe
  Summe über die Gluon-Knoten wie Panel 3 "Verkehr" der Gesamtsicht in
  Grafana, aber ohne Knoten, deren `rate()` gerade `+Inf` ist. Vom 24. bis
  26.11.2026 standen Knoten, die auf beide Abfragegruppen antworten, zweimal
  mit gleichem Zeitstempel in der Datenbank, und ein einziger solcher Knoten
  machte die Summe `+Inf`. Seitdem legt VictoriaMetrics solche Punkte
  zusammen (`-dedup.minScrapeInterval=1ms`, Begründung und Messung in
  `zeitreihe/victoria-metrics.default`); der Filter bleibt als Schutz. Regeln:
  `zeitreihe/vmalert-regeln.yml`. Die erste Fassung ohne diesen Filter
  schrieb `nf_netz:verkehr_bps` (nur am 26.11.2026, samt `+Inf`); die Reihe
  wird nicht mehr geschrieben und ist von nichts mehr benutzt.

vmalert stammt aus dem Debian-Paket `victoria-metrics`, lauscht auf
`127.0.0.1:8880` und schreibt ohne Schlüssel (den braucht nur die
Verwaltung). Einrichtung: `sudo ./zeitreihe/vmalert-einrichten.sh`, auch
am Ende von `zeitreihe/einrichten.sh`. Gibt es die Reihe noch nicht, rechnet
das Skript die letzten acht Tage einmal nach (Replay).

Eine neue Regel nachträglich für die Vergangenheit füllen:

```bash
sudo vmalert -rule=/etc/victoria-metrics/vmalert-regeln.yml \
  -datasource.url=http://127.0.0.1:8428 -remoteWrite.url=http://127.0.0.1:8428 \
  -replay.timeFrom=2026-11-18T00:00:00Z -replay.timeTo=2026-11-26T00:00:00Z
```

Das rechnet alle Regeln der Datei nach. Nur Zeiträume angeben, für die es
noch keine Punkte gibt; ob VictoriaMetrics doppelte Zeitpunkte ohne
`-dedup.minScrapeInterval` zusammenlegt, ist nicht geprüft.

### Vorgeschichte aus der alten Karte

Aus dem Prometheus der alten Karte (map.eulenfunk.de) übernommen, lesend über
deren Grafana-Datasource-Proxy, an der alten Karte hat sich nichts geändert:
`zeitreihe/altkarte-uebernehmen.py`. Erster Lauf am 14.10.2026, am
15.10.2026 gelöscht und mit Labels für das Community-Dashboard neu
eingespielt. Zeitraum ab 08.07.2026 (so weit das alte Prometheus mit rund
98 Tagen zurückreichte) bis 22.09.2026 18:25 (Beginn unserer eigenen
Reihen), alle 48 Domains, ohne Wuppertal. Rund 1000 Gluon-Knoten und 48
Gateway-Instanzen, 441 Millionen Werte.

- **Übernommen**, umgerechnet auf unsere Namen und Einheiten: Clients
  (`node_clients.total/wifi/wifi24/wifi5`), `node_load`, `node_time.up`,
  Traffic (`node_traffic.rx/tx/forward/mgmt_rx/mgmt_tx.bytes`), Airtime
  (aus den alten Zählern `active/busy/rx/tx` in Prozent wie yanic, dazu
  `noise`), `link_tq` (alt 0 bis 1, neu 0 bis 100; Labels umbenannt).
- **Labels zur Art des Knotens**, damit das Community-Dashboard die Werte
  findet: `firmware_release` je Zeitpunkt aus dem Label `firmware` der alten
  Metrik `online`; Supernodes ("KVM VirtualMachine" mit Ubuntu-Version)
  `is_gateway="true"`, `firmware_base="Ubuntu"`; andere Server mit
  Ubuntu-Version (himalia, horst, eulenmap) Ubuntu ohne Gateway; alle
  übrigen `firmware_base="gluon"`, `is_gateway="false"`.
- **Nicht übernommen**: Speicher und Flash (alt nur als Anteil, im
  Community-Dashboard "Arbeitsspeicher" daher leer), Autoupdater-Zweig und
  Target (dort "unbekannt"), alles aus neanderfunk-respondd, die
  Clientzählung aus batman (`tt_*`), die UniFi-APs (gab es vorher nicht auf
  der Karte).
- **Label `quelle="altkarte"`** an jeder übernommenen Reihe. Entfernen ohne
  Folgen für eigene Daten: `delete_series` mit `match[]={quelle="altkarte"}`
  und dem Wert von `-deleteAuthKey` aus `/etc/victoria-metrics/geheim.env`
  (die Datei enthält fertige Startparameter, nicht nur den Schlüssel). Labels
  lassen sich nicht nachträglich ergänzen; für eine Änderung löschen und neu
  einspielen, ein zweiter Import daneben verdoppelte die Summen.
- Geprüft an Velbert: Tagesmengen alt und übernommen gleich (4,2 / 3,87 /
  0,46 GiB an drei Stichtagen), Kurven laufen über den 22.09. durch.
  Community-Dashboard über 100 Tage: Knoten, Clients, Verkehr, Datenmenge,
  Laufzeit und Firmware durchgehend. Spitzen bei "Laufzeit höchste" im Juli
  sind echt (ein Knoten mit Firmware von 2017, ohne wöchentlichen Neustart).

### Diagramme im Knotenfenster

meshviewer zeichnet sie seit 13.x selbst mit d3 als SVG, ohne iframe und ohne
gerendertes Bild. Upstream holt die Daten über die Grafana-API; unser Patch
(Fork [Neanderfunk/meshviewer](https://github.com/Neanderfunk/meshviewer), Zweig `neanderfunk`) ergänzt `datasourceType: prometheus-direct`,
das liest `query_range` direkt aus VictoriaMetrics. Dazu eine Leiste, mit der
sich der Zeitraum aller Diagramme gemeinsam umschalten lässt.

Konfiguriert wird beides in `web/konfig-erzeugen.py`: `DIAGRAMME`,
`ZEITRAEUME`, `ZEITREIHE_URL`. Zwei Eigenheiten der Abfragesprache, beide
gemessen:

- keine Backslash-Escapes in den Namensmustern, der Punkt steht für sich
- `rate()` wirft den Metriknamen weg, danach sind `rx` und `tx` nicht mehr
  unterscheidbar; `keep_metric_names` hält ihn fest (VictoriaMetrics)

**Verbindungsfenster** (seit 29.09.2026): Diagramm "Linkqualität (TQ)" aus
`link_tq`, eine Linie je Richtung, bei mehreren Schnittstellenpaaren (2,4 und
5 GHz) der jeweils beste Wert. Dieselbe Zeitraumleiste wie im Knotenfenster
(Fork, `linkCharts`), Konfiguration `VERBINDUNGSDIAGRAMME` in
`web/konfig-erzeugen.py`. Lücken im Diagramm heißen: die Verbindung stand in
dieser Zeit nicht in den Daten, batman kannte sie also nicht.

### Airtime im Knotenfenster

Seit 27.09.2026 steht hinter "Systemlast" je Band eine Zeile "Airtime Kanal 9"
mit einem Balken wie auf der alten Karte (HopGlass): grün empfangen, orange
gesendet, blau der Rest der Belegung (andere Sender, Störungen), rechts die
Belegung insgesamt. Der Tooltip nennt die drei Anteile einzeln. Die Zeile
"Kanäle" am Ende der Tabelle ist damit entfallen, der Kanal steht im
Zeilentitel.

- Fork: Schlüssel `airtime` (`lib/infobox/airtime.ts`), Konfiguration
  `AIRTIME` in `web/konfig-erzeugen.py`, nur auf den Karten von neander.
- Die Abfrage liefert je Band (Label `band`, `g`/`a`) vier Reihen mit dem
  Label `wert`: `busy`, `rx`, `tx` in Prozent aus
  `node_airtime11{g,a}.chan_util`, `.rx_util`, `.tx_util`, dazu `frequency`
  in MHz. Den Kanal rechnet die Karte aus der Frequenz.
- Die Karte klemmt auf 0 bis 100 % und zeichnet `rx` und `tx` nie breiter
  als die Belegung; Messfehler einzelner Treiber machen den Balken so nicht
  kaputt.
- Ohne Daten (Gerät ohne Funk, Firmware ohne Airtime, lange offline) bleibt
  die Zeile versteckt. Sie wird nur versteckt, nie aus der Tabelle entfernt,
  weil meshviewer das Knotenfenster bei jeder neuen Kartendatei neu patcht.
- Gelesen wird beim Öffnen und bei jeder neuen Kartendatei, dieselbe Abfrage
  höchstens alle 30 Sekunden. UniFi-APs zeigen die Werte aus dem Controller,
  also einige Minuten alt (siehe `docs/unifi-sites.md`).

### Linkvorschau

Mastodon und Messenger lesen nur das ausgelieferte HTML, kein Javascript.
`karte-en-konfig` schreibt deshalb je Karte eine eigene `index.html` und ein
eigenes `manifest.webmanifest` nach `sites/<pfad>/`, nginx liefert sie je
Vhost aus (auch beim Rückfall von `try_files`). Titel und Text stehen in
`VORSCHAU` in `web/konfig-erzeugen.py` (`neander/alle`: "Neanderfunk-Karte",
seit 07.11.2026), sonst "Karte <Titel>". Ein Vorschaubild kommt aus
`web/vorschau/` (siehe `LIESMICH.md` dort), dann auch `og:image` und
`summary_large_image`. Prüfen:
`curl -s https://karte.neanderfunk.de/ | grep -iE 'og:|<title'`. Mastodon
behält alte Vorschauen im Cache, neue Toots zeigen die neue sofort.

### Startausschnitt

Mit welchem Ausschnitt eine Karte öffnet (`fixedCenter`), rechnet
`karte-en-konfig` aus den Knotenkoordinaten, ohne Ausreißer: Knoten, die
höchstens 25 km auseinander liegen, bilden eine Gruppe (auch über Ketten),
es zählen die größte Gruppe und jede mit mindestens 10 % der Knoten
(`kern()` in `web/konfig-erzeugen.py`, Tests in `web/test_konfig.py`).
Punkte bei 0/0 zählen nie. Gemessen am 28.09.2026 an neander: 977 von 1002
Knoten mit Ort, Emmerich bis Bad Berleburg; vorher zogen einzelne Knoten auf
Mallorca, in Lille oder Zürich den Ausschnitt über halb Europa.

- Neu gerechnet wird nur bei einem Lauf von `karte-en-konfig`, also auch bei
  `web/einrichten.sh`, nicht laufend.
- Stellschrauben: `abstand_km` (größer: mehr entfernte Orte hängen sich an
  die Hauptgruppe) und `anteil` (kleiner: auch kleinere Außenposten zählen).
- Die Gesamtkarte (nur `neander/alle`) startet eine Zoomstufe enger als
  eingepasst (Fork, `fixedCenterZoomOffset: 1`, seit 28.09.2026): der Kern
  füllt das Bild, Ränder wie das Siegerland liegen je nach Bildschirmbreite
  am Rand oder knapp außerhalb und sind per Schieben erreichbar. Halbe
  Stufen gehen nicht, Leaflet zoomt hier in ganzen Stufen.
- Eingepasst wird rechts neben der offenen Seitenleiste (Fork,
  `NEANDERFUNK.md`, "Startausschnitt neben der Seitenleiste"). Nimmt die
  Leiste mehr als die halbe Breite ein oder liegt sie unter der Karte (Handy),
  gilt das ganze Kartenfeld.

**Links mit eigenem Ausschnitt** (meshviewer-Router, Zoom ganzzahlig, Breite
und Länge in Dezimalgrad mit Punkt):

```
https://karte.neanderfunk.de/#/de/map/<zoom>/<lat>/<lng>
https://karte.neanderfunk.de/#/de/map/13/51.2528/6.9778?standort=0
```

Ohne Parameter öffnet links die Leiste "Standort" (Adresse, uci-Befehle zum
Setzen der Koordinaten). `?standort=0` (Fork, seit 06.11.2026, Commit
f64921b) setzt nur Ausschnitt und Zoom und zeigt die normale Seitenleiste;
gedacht für Links von Stadtseiten. Der Parameter bleibt beim Filtern stehen
und fällt weg, sobald jemand selbst einen Punkt wählt. Statt Koordinaten geht
auch eine Knoten-ID: `#/de/map/<nodeid>`.
- Den Unterschied zeigt ein Vergleich der `fixedCenter` aller
  `config.json` vor und nach dem Lauf (`/var/www/karte-en/sites/*/*/config.json`).

### Kopf der Seitenleiste

Seit 01.10.2026 stehen auf den neander-Karten unter den Zahlen Links auf
Mitmachen, Spenden, Kontakt und Impressum von neanderfunk.de, wie auf der
Karte von Freifunk EN (Upstream-Schlüssel `linkList`, `VEREINSLINKS` in
`konfig-erzeugen.py`). Die Zeile "Letzte Aktualisierung vor ..." erscheint
auf allen Karten nur noch, wenn die Daten älter als 10 Minuten sind (Fork,
`lastUpdateAfterMinutes`). Die Karte prüft das auch dann jede Minute, wenn
keine neuen Daten mehr kommen; eine sichtbare Zeile heißt also: yanic schreibt
nicht mehr, oder der Browser erreicht den Server nicht.

### Kopierknopf hinter IP-Adressen

Seit 28.09.2026 steht im Knotenfenster hinter jeder Adresse ein kleiner,
blasser Knopf mit dem Clipboard-Icon (Fork, Schlüssel `ipCopyButton`, in
`konfig-erzeugen.py` für alle Karten eingeschaltet). Er kopiert genau die
Adresse und wird danach kurz grün. Mit der Maus markiert nahm der Browser den
Übergang von der Zelle "IP Adressen" als Tabulator mit, und ein
`ssh root@<eingefügt>` scheiterte daran.

- Kopiert wird über `navigator.clipboard`, sonst über ein verstecktes
  Textfeld und `execCommand("copy")`.
- Die fe80-Adresse bekommt ebenfalls einen Knopf. Sie ist ohne
  Interface-Angabe (`%br-client` o. ä.) aber nur von einem Rechner im selben
  Segment nutzbar.

### Pause im Hintergrund-Tab (Firefox)

Liegt ein Kartentab in Firefox 10 Minuten im Hintergrund, lädt er nicht mehr
jede Minute `meshviewer.json` neu; wird er wieder sichtbar, lädt er sofort
einmal nach (Fork, Schlüssel `pauseHiddenAfterMinutes`, in
`konfig-erzeugen.py` für alle Karten 10, bis 17.10.2026 20).

Seit 17.10.2026 gilt das nur für Gecko, also Firefox und Abkömmlinge wie
LibreWolf, Waterfox oder Tor Browser (Schlüssel `pauseHiddenGeckoOnly`).
Erkannt wird Gecko an `Gecko/<Datum>` in der Browserkennung (Chromium und
Safari schreiben nur `like Gecko`) oder an der Gecko-Eigenschaft
`MozAppearance`. Chromium und Safari laden im Hintergrund weiter jede Minute.

Anlass (28.09.2026): Firefox 149 hielt in drei Kartentabs 35, 10 und 11 GB,
dazu 11 GB im GPU-Prozess, der Rechner lagerte aus. `about:memory` zeigte
davon 11,1 GB als `heap/committed/unused-pages/dirty` bei 0,8 GB wirklich
belegtem Speicher: Speicher, den die Seite freigegeben, Firefox aber nicht an
das System zurückgegeben hat. Jede Aktualisierung legt einige zehn MB an und
gibt sie wieder frei (Knotendaten, Kacheln, Listen). Chromium blieb bei
demselben Test über 60 Aktualisierungen konstant bei gut 20 MB Heap. Die Seite
selbst leckt also nicht.

Passender Fehler bei Mozilla, offen:
[Bug 2070900](https://bugzilla.mozilla.org/show_bug.cgi?id=2070900), "The
deferred purge never releases the dirty pages of an arena that keeps reusing
a few of them"; verwandt 2066416, 2067590, 2073270. Holt man einen solchen
Tab nach vorn, gibt Firefox den Speicher nach einer Weile frei; bis dahin
reagiert der Tab einige zehn Sekunden nicht.

- Im Vordergrund lädt die Karte weiter jede Minute, dort wächst der Speicher
  in Firefox langsamer, aber nicht nachweislich gar nicht.
- **Ausbauen, sobald der Fehler behoben ist:** die Zeile
  `'pauseHiddenAfterMinutes': 10` und `'pauseHiddenGeckoOnly': True` in
  `web/konfig-erzeugen.py` entfernen, die Schlüssel im Fork sind optional.
- Prüfen lässt sich die Pause mit einem Browser ohne Oberfläche über CDP:
  `document.hidden` vortäuschen, Intervall verkürzen, Abrufe von
  `meshviewer.json` zählen (so am 28.09.2026 geprüft).

### Graphansicht

Kräfte, Startpositionen und Beschriftung der Graphansicht kommen aus der
Konfiguration (Fork, Schlüssel unter `forceGraph`, gesetzt in
`konfig-erzeugen.py` für alle Karten). Ohne die Schlüssel verhält sich der
Fork wie das Original. Eingestellt am 19.10.2026 mit adorfer, Schritt für
Schritt am Bild der Neanderfunk-Karte.

Ziel: Jede Domain ist eine eigene "Galaxie", die sich mit den anderen nicht
überschneidet. Innerhalb einer Galaxie liegen die Knoten so locker, dass
Gruppen wie ein großes Haus mit vielen Knoten erkennbar und die Namen lesbar
sind. Der leere Raum zwischen den Galaxien bleibt klein.

| Schlüssel | Original | alte Karte | jetzt | Warum |
|---|---|---|---|---|
| `charge` | -30 | -250 | -400 | Mit -30 klebten die Knoten aufeinander. Bei -300 waren Gruppen wieder erkennbar, bei begrenzter Reichweite aber noch zu dicht; -400 gibt den Knoten um ihr Gateway genug Platz. |
| `chargeDistanceMax` | unbegrenzt | unbegrenzt | 600 | Unbegrenzt drücken sich bei starker Abstoßung auch weit entfernte Galaxien gegenseitig weg, der Raum dazwischen wurde zu groß. 300 machte die Galaxien in sich zu dicht. |
| `velocityDecay` | 0.15 | 0.1 | 0.1 | Kurz 0.5 probiert: zu stark gebremst, der Graph erstarrt, bevor er entfaltet ist (die Abkühlung bleibt bei etwa 300 Schritten). 0.1 entspricht der alten Karte (d3 v3 `friction(0.9)`). |
| `vpnLinkStrength` | 0.02 | 0 | 0.3 | Der Zug zum Gateway macht aus jeder Domain eine eigene Galaxie. Das ist gewollt und beim weiteren Einstellen zu erhalten. |
| `vpnLinkDistance` | 0 | 0 | 150 | Mit 0 saßen die Uplinks auf ihrem Gateway und bildeten enge Blüten. Mit 150 (doppelte Mesh-Linklänge 75) liegen sie auf einem Ring darum. |
| `gatewaysOnRim` | aus | - | an | Gateways (`is_gateway`) starten auf einem Kreis um das Netz, nach Domain sortiert, damit sich jede Domain in ihrem Abschnitt entfaltet. Radius `sqrt(Knoten/π)·75·1.41`. Nur Startposition, danach bewegen sie sich frei; der VPN-Zug holt die Gateways einer Domain zusammen. |
| `centerStrength` | 0.02 | - | 0.02 | Zug zur Mitte (`forceX`/`forceY`), nicht verändert. Nächster Hebel, falls der Raum zwischen den Galaxien wieder zu groß wird. |
| `labelSize` | 10 | - | 6.6 | Schriftgröße der Knotennamen in px (Original: Vorgabe des Canvas). Auf 2/3, die Namen überdeckten sich. Sie erscheinen erst ab Zoomstufe 1 und wachsen mit dem Zoom. |
| `offlineLabels` | aus | - | an | Offline-Knoten bekommen ihren Namen. Der Hostname steht in den Daten, das Original zeichnete ihn nur für Online-Knoten. |
| `offlineLabelColor` | - | - | `rgba(232, 160, 152, 0.8)` | Altrosa, in der Farbrichtung der roten Offline-Punkte, blasser als die weißen Online-Namen. Auf dem dunklen Grund wirkt jede helle Farbe kräftig, auch "blasses" Rosa; blasser heißt hier weniger Helligkeit. 60 % Deckkraft war zu dunkel. |

"alte Karte" meint den d3-v3-Graphen der vorherigen Karte; deren Formeln
weichen ab (`gravity` statt `forceX/Y`, `friction` statt `velocityDecay`),
die Zahlen sind nur sinngemäß vergleichbar. Die Kollision (`forceCollide`)
hat im Original Radius 1 und wirkt praktisch nicht; ein Schlüssel dafür
fehlt noch, er wäre der Hebel gegen sich überlappende Knoten, ohne die
Galaxien weiter auseinanderzudrücken.

- Ändern ohne Neubau: Wert in `konfig-erzeugen.py` setzen, das Skript als
  `/usr/local/sbin/karte-en-konfig` installieren und ausführen. Im Browser
  reicht dann normales Neuladen; nach einem Neubau des Forks hart neu laden
  (Service Worker).
- Ein neuer Schlüssel braucht einen Fork-Commit und `web/einrichten.sh`.

### Band der WLAN-Links

Seit 25.10.2026 zeigt die Karte bei WLAN-Links das Band (2.4, 5 oder 6 GHz),
sofern die Knoten die Frequenz ihrer Schnittstelle melden. Anregung war
4830.org (HopGlass, Commits `a6d2829` im hopglass-server und `644e9ad` in
hopglass).

- **Firmware:** respondd meldet in `neighbours` je WLAN-Schnittstelle
  `"wifi": {"<mac>": {"frequency": 5240, ...}}` in MHz (Gluon-Patch
  `respondd-wifi-frequency`, bei Neanderfunk im Next-Zweig). Ältere Knoten
  melden das Feld nicht; dann bleibt alles wie bisher.
- **yanic (Fork):** liest nur die Frequenz ein, nicht die Nachbarwerte
  darunter, und gibt sie je Link als `source_frequency`/`target_frequency`
  aus, analog zu `source_tq`/`target_tq`. Die Frequenz gehört zur
  empfangenden Schnittstelle der jeweiligen Seite.
- **meshviewer (Fork):** Band im Tooltip der Linie, im Linkfenster (dazu die
  Frequenz je Seite) und als Titel des Funk-Symbols in der Nachbarliste. Mit
  `linkBandStyle` (in `konfig-erzeugen.py` an) sind 2.4-GHz-Links auf Karte
  und Graph gestrichelt, 5 und 6 GHz durchgezogen; die Farbe bleibt die
  Linkqualität.
- Bandgrenzen: 2400 bis unter 2500 MHz, 5150 bis unter 5925 MHz, 5925 bis
  unter 7125 MHz. 4830 kennt 6 GHz noch nicht.

### Knoten mit VPN-Uplink

Seit 25.10.2026 sind Knoten mit eigenem VPN-Uplink auf der Karte deutlich zu
erkennen (Variante C, adorfer; Anregung 4830.org, dort ein hellblauer Rand):

- ohne Uplink: voller Punkt, etwas kleiner als bisher (Radius 6 statt 8),
- mit Uplink: voller Punkt, Radius 8, dunkelblauer Rand (`#0B3D66`); neue
  Knoten mit Uplink ebenso, mit grüner Füllung,
- im Tooltip "(VPN-Uplink)" hinter dem Namen (Fork, `uplinkTooltip`).

meshviewer kannte die Unterscheidung schon (`icon["online.uplink"]`,
`icon["new.uplink"]`): ein Ring mit hellem Kern und breitem Rand in derselben
Farbe, der in der Fläche kaum auffiel. Die Werte stehen in
`konfig-erzeugen.py` unter `icon`; ändern ohne Neubau. "Uplink" heißt hier
wie in meshviewer: der Knoten hat selbst einen VPN-Link, also einen Tunnel zum
Supernode, nicht geprüft ist der Weg ins Internet. Die Legende unter "Über"
nimmt dieselben Stile.

### Hinweise zu kleinen Geräten

Nur auf den neander-Karten steht im Infofenster eines Knotens ein Kasten,
wenn sein Modell zu einer dieser Gruppen gehört. Es ist immer nur **ein**
Kasten (adorfer 11.12.2026): Treffen mehrere Gruppen zu, stehen ihre
Kurzfassungen darin als Stichpunkte, und die Farbe kommt von der ersten
zutreffenden Gruppe in dieser Reihenfolge:

- **Rot, Altgeräte** (seit 23.09.2026): 4 MB Flash und 32 MB RAM, mit Link
  zur Router-Austauschaktion. Die Liste ist `ALTGERAETE` plus alle Modelle,
  die in den Daten auf einer `_EOL`-Domain stehen.
- **Gelb, gekürzte Firmware** (seit 11.12.2026): Geräte, denen wegen wenig
  RAM oder Flash Pakete fehlen, die sonst jeder Router bekommt, mit Link zur
  Routerwahl. Die Listen pflegt das Buildsystem in den FirmwareConfigs;
  `konfig-erzeugen.py` liest sie bei jedem Lauf aus dem Release-Zweig auf
  GitHub (`FIRMWARE_ROH`). Seit 11.12.2026 läuft es täglich um 06:15 per
  `karte-konfig.timer`; vorher nur bei Einrichtung und bei geänderten
  Domainnamen (`stammdaten-uebernehmen.py`), neue Modelle in den Daten
  kamen also erst dann in die Listen.
  - `lowmem_dualradio` (64 MB, zwei Funkteile): ohne TLS, WPA3,
    Band-Steering, SQM, sftp, USB
  - `lowmem_singleradio` (64 MB, ein Funkteil): ohne WPA3, Band-Steering,
    USB (64-MB-Geräte bekommen kein USB, auch mit Port und genug Flash)
  - `lowflash` (knappe Factory-Partition): ohne SQM und USB
  - `usb_wenig_flash` aus `usb-geraete.lua` (USB-Port, aber IMAGE_SIZE unter
    10 MB): ohne USB

  Die Karte zeigt damit, was künftige Builds können, und darf dem Feld bis
  zum nächsten Release voraus sein (adorfer 11.12.2026). Klappt der Abruf
  nicht, gilt der letzte Stand aus `/var/lib/karte/firmware-listen.json`,
  beim allerersten Lauf ohne Netz `FIRMWARE_RUECKFALL`. Fehlt eine Liste in
  der Datei oder ist leer, zählt der Abruf als gescheitert. Die Karte merkt
  davon nichts; Checkmk zeigt es als `mapserver-Firmwarelisten` (WARN nach
  drei Tagen ohne neuen Stand oder bei gescheitertem Lauf). Beim nächsten
  Release-Zweig der Firmware `FIRMWARE_ROH` umstellen. `gekuerzt()` sucht zu
  den Imagenamen die Modellnamen, die Knoten wirklich melden: Vergleich ohne
  Groß-/Kleinschreibung und ohne Satzzeichen, also `TP-Link Archer C25 v1`
  gleich `tp-link-archer-c25-v1`. Ein Modell, das erst nach dem letzten Lauf
  auftaucht, bekommt den Kasten mit dem nächsten täglichen Lauf.

- **Blau, voraussichtlich knapp mit Gluon 2026.1** (seit 11.12.2026,
  Auftrag adorfer über das Buildsystem): Images mit höchstens 512 KB freiem
  jffs2-Overlay, gemessen am vollen Testbau 26122515bro (ohne Key). Das sind
  Archer C6 v2 (EU/RU/JP) mit 384 KB, D-Link DIR-505 und NanoStation Loco M
  (XW) mit 448 KB und LibreRouter v1 mit 512 KB. Die Grenze ist eine Setzung
  (adorfer 26.12.2026), die Warngrenze des Buildsystems liegt bei 448 KB. Bis
  26.12.2026 stand hier eine Schätzung aus dem stable-Build 26121002sta mit
  Grenze 1024 KB. Liste `KNAPP_2026` von Hand; Quelle imageslive
  `images2026.1/images-1798209619/buildinfo/overlay-*.txt`. Bei einem neuen
  2026.1-Bau mit anderen Zahlen nachziehen.

Technik: Fork-Zusatz `modelHints` (meshviewer `lib/infobox/node.ts`), je
Gruppe `models`, `text` (allein), `short` (als Stichpunkt) und `className`
(`eol` rot, `deprecated` orange, `hinweis` blau). Die meshviewer-eigenen
Kästen sind aus (`deprecation_enabled: false`); `eol` und `deprecated`
stehen trotzdem in der Konfiguration, weil der Reiter Statistik daraus den
"Veralterungsstatus" zählt (`deprecated` und `end-of-life`). Upstreams
`nodeWarningRules` (#581) passt nicht: ein Kasten je Regel und an die
installierte Gluon-Version gebunden.

### Gerätebilder

Die Knoteninfo zeigt `/pictures-svg/<modell>.svg` (meshviewer
`{MODEL_NORMALIZED}`). Der Vhost sucht der Reihe nach (seit 06.10.2026,
Reihenfolge der ersten beiden seit 23.10.2026 getauscht):

1. ein eigenes Bild in `pictures-eigen/` (SVG oder JPG; Quelle
   `web/geraetebilder/`, siehe `LIESMICH.md` dort). Ein JPG kommt unter der
   `.svg`-Adresse mit `image/jpeg`. Eigene Bilder stehen vorn, weil sie
   bewusst angelegt werden, auch als Ersatz für ein unpassendes Bild aus
   device-pictures (Cudy WR3000: dort weiß, das Gerät ist schwarz),
2. das Bild aus freifunk/device-pictures (`pictures-svg/`, von
   `web/einrichten.sh` per rsync aktuell gehalten),
3. ein Ersatzbild aus `conf.d/karte-geraetebilder.conf`
   (`web/nginx-geraetebilder.conf`): x86-Symbole für VMs, FUTROs und Boards
   ohne Herstellerangabe, dazu Geräte, die device-pictures unter anderem
   Namen führt (seit 21.10.2026 auch GL.iNet GL-AR300M (NOR): die Karte
   fragt `gl.inet-…`, device-pictures hat nur `gl-inet-…`; seit 30.12.2026
   EdgeRouter X KA und X SFP KA, die auf das neue Flash-Layout umgestellten).

Eigene Bilder kommen auch aus der Bildsammlung des Firmware-Selectors
(firmware-selector-config, `ffnef/bilder/`), betreut von der Supernode-Seite;
übernommen werden sie nach `web/geraetebilder/` (erstes: TOTOLINK X5000R,
21.10.2026). Vor der Übernahme prüfen: nur Zeichenelemente, kein Skript,
keine externen Verweise, Urheber und Lizenz im Kopf, `viewBox` vorhanden.

Nach dem Einspielen die Bildadresse von außen abrufen. Am 21.10.2026 kam
eine neue Ersatzregel nach `web/einrichten.sh` noch mit 404, erst ein
zweites `systemctl reload nginx` brachte sie; die Ursache ist offen.

Damit fiel die Lücke von 277 auf 134 Knoten. Welche Modelle noch ein Foto
brauchen, steht in der Router-Werkstatt (`docs/geraetefotos.md`, intern).
Lizenz der device-pictures: CC BY-NC-SA 4.0 mit Ausnahmen, die je Datei im
SVG stehen.

### Kartenebenen

Drei zur Auswahl, CARTO ist die Vorgabe: CARTO hell, OpenStreetMap deutsch
(entsättigt) und **Luftbilder NRW**, die amtlichen Orthophotos, eingebunden
wie auf `map.eulenfunk.de`.

- Die Luftbilder kommen als **WMS**, nicht als Kachelsatz. meshviewer legt von
  sich aus nur Kachelebenen an; unser Fork erkennt eine
  WMS-Ebene daran, dass `layers` gesetzt ist.
- Den WMTS-Host des Landes kennt unser Kachel-Proxy nicht (gemessen: 404),
  den WMS-Host schon. Alles läuft weiter über `tiles.ffdus.de`, aus dem
  Browser geht keine Anfrage direkt zum Land.
- Die Luftbilder tragen bewusst **kein** `karte-dunkel`: ein umgedrehtes
  Luftbild ist unbrauchbar.

### Adresse in der Standortwahl

Die Standortwahl der Karte zeigt zum gewählten Punkt die Adresse. meshviewer
fragte dafür aus dem Browser jeder Besucherin direkt bei
`nominatim.openstreetmap.org`; seit 25.09.2026 geht das über
`/nf/ort/reverse` auf jeder Karte (`web/nginx-geo.conf`, Ort in
`konfig-erzeugen.py`). Weiter gehen nur Breite und Länge auf 5
Nachkommastellen und die Sprache, Cache 30 Tage in `/var/cache/nginx/karte-geo`,
höchstens eine Anfrage je Sekunde an Nominatim. Probe:
`curl -sI 'https://karte.neanderfunk.de/nf/ort/reverse?lat=51.2506&lon=6.9746'`
(zweimal: `X-Cache-Status: HIT`).

Seit 20.12.2026 prüft nginx das Zertifikat von Nominatim, ebenso das von
`idm.ffnef.de` für das Service-Menü (`TLS_PRUEFEN` in `konfig-erzeugen.py`).
Die Tiefe 3 ist nötig: Let's Encrypt liefert vier Glieder bis ISRG Root
X1/X2, mit der nginx-Vorgabe 1 scheitern beide. Das CA-Bündel kommt aus
`ca-certificates` (`/etc/ssl/certs/ca-certificates.crt`). nginx lädt es
beim Start, ohne die Datei scheitert `nginx -t`.

Fällt Nominatim aus oder passt sein Zertifikat nicht, fehlt nur die Adresse
in der Standortwahl. Was schon im Cache liegt, kommt weiter. Die Karte und
die Koordinaten bleiben. Fällt idm aus, geht nur das Service-Menü nicht.

### Erstsichtung aus der alten Karte

Unsere Karte kennt einen Knoten erst, seit wir messen; im Knotenfenster stünde
sonst überall der 20.09.2026. `sammler/erstsichtung-uebernehmen.py` holt die
Erstsichtung aus der `nodes.json` von `map.eulenfunk.de`, derselben Community,
und trägt sie in den Zustand von yanic ein.

- Übernommen wird **nur, was älter ist**. Ein zweiter Lauf ändert nichts, und
  der Zustand wird nie jünger.
- Knoten, die nur die andere Karte kennt, werden **nicht** erfunden.
- yanic hält den Zustand im Speicher und schreibt ihn jede Minute, muss für
  den Lauf also stehen:

```bash
sudo systemctl stop yanic@neander
sudo /usr/local/sbin/karte-erstsichtung
sudo systemctl start yanic@neander
```

Lauf vom 24.09.2026: 1110 von 1110 Knoten bekamen ein älteres Datum, die
älteste Sichtung stammt vom 19.07.2020. Das Skript legt vor dem Schreiben
eine Sicherung an (`<zustand>.vor-erstsichtung`); nach der Prüfung löschen.

**UniFi-APs (25.09.2026, einmalig):** Die Erstsichtung kommt aus dem
Controller, genauer aus der `_id` des Geräts: eine MongoDB-ObjectId, deren
erste 4 Bytes den Zeitpunkt tragen, zu dem der Controller das Gerät angelegt
hat. Wo es `adopted_at` gibt (230 von 615 APs, erst ab 2023), stimmt beides
sekundengenau überein; für die älteren fehlt `adopted_at`, die `_id` hat
alle. Übernommen mit demselben Skript, Quelle eine Datei mit `node_id` und
`firstseen`: 544 APs, älteste Sichtung 22.06.2017. APs, die damals offline waren,
bekommen beim ersten Auftauchen das heutige Datum; bei Bedarf wiederholen
(ändert nur, was älter ist).

**map6 selbst (25.09.2026, einmalig):** Die Knoten `map-neanderfunk-<code>`
aus mesh-announce bekamen als Erstsichtung den ersten Tunnelaufbau je Domain
laut Journal (`karte-en: <code>: td-<code> an bat-<code>`): Neanderfunk
20.09.2026 abends, Essen 25.09.2026 14:21. Für Essen mit
`--zustand /var/lib/yanic/essen.json`.

### Clients und dunkle Knoten

`sammler/clients-zaehlen.py`, alle fünf Minuten als `karte-clients@neander`.
Es zählt aus der Übersetzungstabelle von batman, die uns als Mesh-Mitglied
ohnehin zugestellt wird (48 Abfragen kosten zusammen 0,13 Sekunden):

| Metrik | Bedeutung |
| --- | --- |
| `tt_clients` | Stationen der Domain, ohne die Knoten selbst und ohne das, was Gateways ankündigen (seit 29.10.2026) |
| `tt_gateway` | von Gateways angekündigte Einträge, etwa die Uplink-MAC des DHCP-Checks |
| `tt_eintraege` | alle Einträge der Tabelle |
| `tt_originatoren` | Originatoren im Mesh, **etwa doppelt so viele wie Knoten**, weil jede Mesh-Schnittstelle einzeln zählt |
| `tt_im_mesh` | verschiedene Knoten dahinter |
| `tt_dunkel` | Originatoren, die zu keinem bekannten Knoten gehören |
| `tt_ungeklaert` | davon die, die auch nicht in `bekannte-macs.conf` stehen |

Dazu die Liste `api/<community>/dunkel.json` mit den Merkmalen je MAC.

Zwei Zählweisen für Clients, und beide sind richtig: respondd summiert, was
die antwortenden Knoten melden (unteres Limit), die Tabelle kennt jede Station
der Domain, hält sie aber noch einige Minuten nach dem Abmelden (oberes Limit).
Gemessen am 23.09.2026: 2243 gegen 2945.

**Dunkle Knoten** sind batman-Knoten ohne antwortendes respondd. Wer
Originatoren mit Knoten vergleicht, erfindet sie: 1763 Originatoren sind 1070
Knoten. Richtig gezählt wird über die Mesh-MACs aus `nodes.json`.

Was so ein Knoten ist, sagt die Zahl nicht. Vier Möglichkeiten, nach adorfer:

1. **Gestorbenes respondd.** Der Knoten lebt, redet im Mesh mit, schafft aber
   nicht einmal mehr einen Neustart.
2. **Handgebautes.** Eigenbau mit Tunneldigger und batman, früher gern ein
   Raspberry Pi. Nie ein respondd drauf gewesen.
3. **Absichtlich stumm.** Wer nicht auf der Karte stehen will, schaltet es ab.
4. **Phantom.** Kein Gerät, sondern reflektierte OGMs, typisch bei
   asymmetrischem VLAN-Tagging im lokalen Mesh. Ein Konfigurationsfehler,
   der wie ein Knoten aussieht.

Unterscheiden lassen sie sich an dem, was sie tun:

| Merkmal | Bedeutung |
| --- | --- |
| kündigt MACs an (`ankuendigungen` > 0) | echter Teilnehmer, kein Phantom; ein Phantom trägt nichts in die Tabelle ein |
| kündigt `33:33:00:02:10:01` an | hat eine Firmware mit respondd, hört sogar auf dessen Gruppe: Fall 1 oder 3, nicht 2 |
| antwortet auf ping an Link-Local | IP-Stack lebt |
| in vielen Domains zugleich | keine Ortsinstallation, sondern etwas Betriebliches |
| taucht auf und verschwindet, ohne je etwas anzukündigen | Fall 4 |

Die Liste steht unter `https://karte.neanderfunk.de/nf/dunkel.json`, mit
erster und letzter Sichtung, den Domains, der Zahl der Ankündigungen und dem
nächsten Schritt dorthin. `aktuell` sagt, ob der Eintrag gerade sichtbar ist;
die meisten sind Kurzauftritte von wenigen Stunden. Nach einem Monat ohne
Sichtung fällt ein Eintrag heraus. Stand 23.09.2026 gibt es genau zwei:

- `0a:ed:b7:74:e0:a3` in `22_dusukn`, neun Ankündigungen, **kündigt die
  respondd-Gruppe an**, antwortet aber weder auf respondd noch auf ping. Ein
  Knoten mit passender Firmware, dessen respondd steht: Fall 1.
- `02:a5:a7:99:f0:fa` in **allen 48 Domains**: das ist **eulenmap1**, der
  Collector der alten Karte `map.eulenfunk.de` (adorfer 24.09.2026, per
  `ip a` auf der Maschine bestätigt). Er hängt wie wir in allen Domains,
  anders als wir aber mit **derselben MAC auf allen 49 bat-Schnittstellen**;
  unsere tragen je Domain eine eigene (`02:45:4e:*`).

Bekannte Maschinen dieser Art stehen in `sammler/bekannte-macs.conf`
(ausgespielt nach `/etc/karte-en/bekannte-macs.conf`). Sie zählen weiter als
dunkel, gelten aber nicht als ungeklärt: dafür gibt es `tt_ungeklaert`, und
nur darauf schlägt der Check an.

### Grafana

`https://karte.neanderfunk.de/grafana/`, verlinkt aus dem Knotenfenster
(`VERTIEFUNG` in `web/konfig-erzeugen.py`, Platzhalter `{NODE_ID}`). Dort
stehen Tagesbilanzen als Balken, freie Zeiträume und die Werte aus
`neanderfunk-respondd`.

- Lesend ohne Anmeldung, Anmeldemaske aus, keine Konten. Alles kommt aus
  Dateien: `zeitreihe/grafana/` (systemd-Drop-in, Datenquelle, Dashboard).
- Die Dashboards erzeugt `grafana/dashboard-erzeugen.py`, nicht die Oberfläche:
  Knoten (`nf-knoten`, Link im Knotenfenster), Domain (`nf-domain`),
  Supernode (`nf-supernode`) und Community (`nf-community`, Gesamtsicht,
  verlinkt oben im Reiter Statistik der Karte). In der Gesamtsicht zählt
  der Verkehr nur auf Seite der Gluon-Knoten; die Gateways stehen nur in der
  Gegenprobe, zusammengezählt wäre es verdoppelt; dazu dort "Verkehr nach
  Supernode", der Anteil jedes Supernodes an 100 % (seit 05.11.2026). Das
  Supernode-Dashboard fasst seit 05.11.2026 alle Domaininstanzen eines
  Supernodes zusammen, weil die Domains zwischen den Supernodes wandern. Es
  wählt über den hinteren Teil der `node_id` (`f2beef00<dd><ss>`) und zeigt
  den Namen aus dem Hostnamen, damit der Verlauf Umbenennungen und
  Domainwechsel übersteht.
- Seit 01.01.2027 zwei weitere Dashboards:
  - **Health** (`nf-health`): Eingriffe der Checks (hotfix, linkcheck,
    wifi-blackout) je Check, Knoten, Modell und Firmware, dazu Knoten mit
    mindestens drei Neustarts in 24 Stunden und Knoten mit wenig Speicher.
    Community zeigt davon nur zwei Zahlen und ein Diagramm, das
    Knoten-Dashboard die Zähler des einzelnen Knotens.
  - **Verbindung** (`nf-verbindung`, `?var-a=<node_id>&var-b=<node_id>`):
    Ziel des Grafana-Links im Verbindungsfenster der Karte
    (`VERTIEFUNG_VERBINDUNG` in `web/konfig-erzeugen.py`, `linkInfos` von
    meshviewer).
- Die Eingriffe kommen aus `statistics.neanderfunk.interventions`
  (neanderfunk-respondd ab Version 4). yanic schreibt die Summe je Knoten
  (`node_nf.interventions.reboots`, `.wifi_restarts`, auch 0) und je Check
  `nf_interventions_*` mit Label `check`, erst ab dem ersten Eingriff. Fehlt
  die Summe, kann die Firmware es nicht. Nur Check-Namen aus der Liste in
  `data/interventions.go` des yanic-Forks kommen durch; ein neuer Check fehlt
  sonst ohne Fehlermeldung. Eingriffe im Zeitraum zählt
  `increase_prometheus` über die Summe: Das übliche `increase` von
  VictoriaMetrics rechnet bei einer neu auftauchenden Reihe ab 0, ein
  Knoten, der nach Tagen wiederkommt, brächte alle alten Reboots noch einmal
  mit. Je Check zählen deshalb nur Knoten, deren Summe im selben Fenster
  gestiegen ist.

  Ein Knoten lässt einen Zähler weg, sobald er auf 0 zurückfällt
  (`wifi_restarts` beim Boot, `reboots` beim Firmware-Update). yanic führt ihn
  dann als 0 weiter; sonst bliebe ein Zähler, der danach wieder denselben Wert
  erreicht, in der Reihe unverändert, und der Eingriff ginge verloren. Die
  Liste `last` (letzte Eingriffe mit Stufe und Uptime) liest yanic nicht, sie
  ist für die direkte Abfrage am Knoten.

  Stand 01.01.2027: eingebaut und ausgerollt, mit erfundenen Daten geprüft.
  Noch kein Knoten meldet den Block, die Felder zeigen „noch keine Meldung“.
- Text für leere Tabellen (`noValue`): Grafana schreibt ihn auch in jede
  leere Zelle. Tabellen, in denen einzelne Werte fehlen dürfen, bekommen in
  `merge_tabelle()` deshalb `None`.
- **Nur die Dashboards ausrollen**, ohne `zeitreihe/einrichten.sh` (das
  startet auch VictoriaMetrics, Grafana und yanic neu): als root je Name
  `python3 zeitreihe/grafana/dashboard-erzeugen.py <name>` in eine Datei
  neben dem Ziel schreiben, dann nach `/var/lib/grafana/dashboards/<name>.json`
  umbenennen. Grafana liest sie nach wenigen Sekunden von selbst ein.
- **Abfragen ohne echte Daten prüfen:** eine zweite VictoriaMetrics auf
  `127.0.0.1` mit anderem Port und leerem `-storageDataPath` starten, Reihen
  mit bekanntem Ergebnis über `/api/v1/import` einspielen, die Abfragen aus
  dem erzeugten JSON dagegen laufen lassen, danach beenden und das
  Verzeichnis löschen. So am 01.01.2027 für die Eingriffe, mit den Fällen
  „Knoten kommt nach drei Tagen wieder“ und „gleicher Wert nach einem
  Reboot“.
- Neustarts aus jedem Grund zählt `resets()` über die Laufzeit. Der Neustart
  beim Firmware-Update fehlt dabei, weil die Reihe das Label wechselt.
- Community, Panel „Wohin sind Knoten umgezogen?“ (vorher „Domainwechsel“,
  umgebaut am 18.12.2026 mit Packages): eine Zeile je Knoten, mehrere
  Abfragen, zusammengeführt per `joinByField` über `nodeid`. Quellen sind
  `nf_domainhelper_last_switch_time` (vom Knoten, erst sichtbar, wenn er aus
  der neuen Domain meldet) und `nf_locator_ziel` (Manifest-Einträge des
  Ortungsdienstes, auch für Knoten, die danach nie wieder melden). Die
  Knotenzeit bleibt sichtbar, auch wenn sie falsch ist: „Uhr gestellt =
  nein“ (vor dem 01.11.2026 oder über eine Stunde nach „gesehen“) zeigt einen
  Wechsel ohne NTP. Daneben steht eine Legende (follow R1/R2, island,
  lan_switch, nodeplacer, noch nicht gewechselt). Einheiten in Tabellen nur per Override, nie in
  `defaults`: dort gelten sie auch für Textspalten, und `dateTimeAsIso`
  machte daraus NaN.
- Community, Panel „Echte Domain-Brücken am Kabel (30 Tage)“ (seit
  18.12.2026, adorfer: dort ist der Verlauf interessant): eine Zeile je
  Knoten, Nachbar und Port aus `nf_domainhelper_bridge_age`, Zustand und
  Hinweis aus der jüngsten Reihe, vier Abfragen mit gleichen Labels per
  `merge`. Nur echte Brücken, bei denen sich potentiell zwei Supernodes
  sehen: Hinweise `ohne_vpn` (R1-Fall), `gegenseite_ohne_uplink` und `neu`
  fallen weg; `locate` und `abgeschaltet` bleiben als potentielle drin,
  weil der Knoten dort die Uplinks nicht prüft. Stand 18.12.2026: keine
  einzige im Zeitraum. Achtung bei PromQL: `a * on (x) b` behält nur die
  Labels aus `on`; wer die übrigen braucht, schreibt `group_left ()`.
- Ab 18.12.2026 mittags (yanic-Fork bis b75f79f):
  - Umzugstabelle: Spalte „über“ (`last_switch.via`, domainhelper 0.17,
    Kabel oder WLAN) und „Manifest: Ziel / gelesen / Versuche“ aus
    `nodeinfo.software.nodeplacer` (`nf_nodeplacer_*`). Ein Knoten in 25_hvb
    mit Ziel und Versuchen steckt im Wechsel fest.
  - Brücken: ab domainhelper 0.17 entscheiden `own_vpn`/`peer_uplink`, ob eine
    Brücke echt ist, auch bei `locate` und `abgeschaltet`.
  - „Fremde Gateways an Supernodes (30 Tage)“ aus
    `statistics.neanderfunk.foreign_gateways` der Supernode-Instanzen
    (`nf_foreign_gateways_count`, Tag `peer_domain` = Domainnummer;
    `nf_foreign_gateways_sum_count` 0 bei `{}`, fehlt bei gescheiterter
    Abfrage). Belegt echte Brücken auch hinter Knoten ohne domainhelper.
    Auf allen sieben Supernodes seit 18.12.2026 (sn-ansible 31f285d); am
    selben Tag meldeten alle 48 Instanzen 0, im Einklang mit den Knoten.
  - „Knoten online mit falscher Uhrzeit (über 5 min)“: `node_time.offset`
    aus `statistics.time` (Knotenuhr minus Empfang). Bis 10 s sind normal
    (verzögerte respondd-Antwort), adorfer: erst ab 5 min interessant.
- Alle Tabellen im Community-Dashboard haben Spaltenfilter.
  Multidomain-Firmware (ab RC 26112621sta) meldet als `site` nur `ffnef`,
  die Domain steht im Label `domain`. Seit 27.11.2026 zählen diese Knoten in
  allen Dashboards in der Domain, in der sie gerade funken; vorher fehlten
  sie im Domain-Dashboard ganz, im Supernode-Dashboard bei Clients und
  Verkehr dahinter und im Community-Dashboard bei jeder einzelnen Domain
  (bei "All" waren sie dabei). Community wählt dazu mit zwei or-Zweigen im
  Selektor: `site` enthält den Domaincode, oder `site="ffnef"` und `domain`
  ist der Domaincode. `domain` allein reicht nicht, das Label tragen auch
  die Gateway-Instanzen, die Instanzen des Kartenservers (Debian, ohne
  `site`) und die UniFi-APs. Am 27.11.2026 zählten deshalb von etwa 12 bis
  14:30 Uhr die Kartenserver-Instanzen im Domain-Dashboard als Knoten mit,
  je Domain eine (Laufzeit im Mittel etwas zu hoch).
  "Knoten offline" im Community-Dashboard zählt seit 01.12.2026 nach
  "zuletzt gesehen gewinnt": offline ist, wer in 7 Tagen gesehen wurde und
  jetzt nirgends antwortet, gezählt nur in der Domain, in der er zuletzt war.
  Vorher stand ein Knoten nach einem Domainwechsel sieben Tage lang in der
  alten Domain als offline (am 01.12.2026 10 von 62, Summe der Domains 60
  statt 51 wie bei "All").
  Änderungen in der Oberfläche sind nicht möglich und wären beim nächsten Lauf
  weg.
- nginx reicht `/grafana/` **ohne** Schrägstrich am Ende weiter
  (`proxy_pass http://127.0.0.1:3000;`). Mit Schrägstrich fiele das Präfix
  weg und Grafana leitete endlos auf sich selbst um.
- Fällt Grafana aus, bleibt die Karte samt ihren Diagrammen heil.
- Die `delete`-Abfrage, die yanic einmal am Tag an die Datenbank schickt,
  kennt VictoriaMetrics nicht; die Fehlermeldung im Log ist harmlos.

## HVB-Ortung (locator)

Neue Knoten starten in der versteckten Domain 25_hvb und melden einen
WLAN-Scan an `locator.ffnef.de/hvb/locate`. Der Mapserver bestimmt daraus
die Zieldomain und trägt sie in ein signiertes Manifest ein. Der Knoten holt
es ab und wechselt. Das Konzept mit allen Entscheidungen (E1 bis E14) steht
im Paketfeed:
<https://github.com/Neanderfunk/packages/blob/v2025.1.x/docs/konzept-hvb-ortung.md>,
Abschnitte 4.4 und 4.5. Die Skripte sind in [skripte.md](skripte.md)
beschrieben.

### Ablauf und Zeiten

1. Der Knoten meldet 60 bis 600 s nach dem Start, danach täglich.
   `annahme.py` legt die Meldung sparsam ab (siehe unten).
2. `locator-orten` läuft vor jedem Manifest-Lauf und fragt beaconDB, aber
   nur bei Knoten, die keinen anderen Weg haben.
3. `locator-manifest` läuft alle 10 Minuten. Das Manifest gilt 3 Tage
   (`EXPIRES`). Bleibt der Timer stehen, verfällt es also von selbst.
4. Der Knoten holt das Manifest stündlich, zu einer festen Minute je
   Knoten. Danach wechselt er die Domain und startet neu. Sobald er auf der
   Karte in der Zieldomain steht, nimmt `locator-manifest` ihn wieder
   heraus.

Zwischen Meldung und Wechsel liegt also bis zu gut eine Stunde.

### Wer melden darf

Seit 20.12.2026 nimmt `annahme.py` nur Meldungen an, die vom Knoten selbst
aus dem Mesh von 25_hvb kommen (`ortung.absender_pruefen`). Alle anderen
bekommen 403, nichts wird abgelegt.

- **Nur IPv6.** Über IPv4 käme die Meldung aus dem Heimnetz des Betreibers,
  das lässt sich nicht prüfen. Vom 06. bis 20.12.2026 kamen über IPv4 nur
  Scanner, alle Meldungen und Manifest-Abrufe über IPv6.
- **Aus dem Netz von 25_hvb.** Der Adressplan der Supernodes ist
  `<Block /48>:<Supernode><Domain>::/64`, die Domainnummer steht
  hexadezimal im letzten Byte der vierten Gruppe (25 = `19`). Ein Wechsel
  des Supernodes ändert daran nichts. Die Blöcke stehen in
  `locator/bloecke.conf`. Kommt ein Supernode mit neuem Block dazu, meldet
  der tägliche Stammdaten-Abgleich das als offenen Punkt (WARN); bis zum
  Eintrag bekommen Knoten hinter ihm 403. Bis 22.12.2026 kamen die Blöcke von
  den bat-Schnittstellen auf map6, also aus Router Advertisements, und die
  kann jeder im Mesh fälschen.
- **Hinten die EUI-64 der node_id.** Gluon gibt br-client die primäre MAC,
  die SLAAC-Adresse endet also auf die node_id, mit `ff:fe` in der Mitte und
  gekipptem Bit 0x02 im ersten Byte. Am 20.12.2026 traf das auf alle 9
  gespeicherten Meldungen zu.

Den Absender bestimmt nginx (`locator/nginx-locator.conf`). twin2 setzt
`X-Real-IP`, und dem glaubt nginx nur vom Proxy (`set_real_ip_from` in
`/etc/nginx/locator-proxy.conf`, schreibt `locator/einrichten.sh` aus dem
IPv4-Standard-Gateway). `X-Forwarded-For` taugt nicht: twin2 hängt dort nur
an, den Anfang kann der Absender selbst setzen. Wer map6 direkt anspricht,
behält seine echte Adresse. Meldungen bis 20.12.2026 tragen noch
`x_forwarded_for` statt `absender`.

### Wie viel und was

Seit 20.12.2026 gelten Grenzen für die Menge. Ein Knoten meldet nach dem
Start und dann täglich, nach einem Fehlschlag nach 6 h wieder.

| Grenze | Wo | Darüber |
| --- | --- | --- |
| 1 Meldung je Minute je Absenderadresse, bis zu 5 auf einmal | nginx (`limit_req`) | 429 |
| 24 Meldungen je node_id und UTC-Tag | `annahme.py` | 429 |
| 500 Meldungen je UTC-Tag insgesamt | `annahme.py` | 429 |

Bei 64 KB je Meldung und 14 Tagen bleiben so höchstens etwa 450 MB liegen.
Der Knoten nimmt 429 wie jeden Fehlschlag und meldet nach 6 h wieder.

Die Annahme prüft außerdem die Typen der Felder, die die Auswertung liest
(`ortung.pruefen`): etwa `mesh_id` als Zeichenkette, `signal` als endliche
Zahl, `exit_ip` und `uplink` als Objekte. JSON mit `NaN` oder `Infinity`
wird abgelehnt (400). Vorher kam eine Meldung mit falschem Typ durch und
brach danach jeden Lauf von Auswertung und Manifest ab, bis sie nach 14
Tagen gelöscht war. Das Manifest wäre in der Zeit nach 3 Tagen verfallen.

Die Auswertung verlässt sich darauf nicht allein:

- Sie prüft jede abgelegte Meldung beim Lesen noch einmal. Was nicht passt,
  wird übersprungen und mit Dateinamen im Journal genannt.
- Scheitert ein Knoten trotzdem, fehlt nur er, nicht der ganze Lauf.
- Steuerzeichen aus den Meldungen gibt `locator-auswertung` als `?` aus.
  `--json` ist reines ASCII.
- Die Antwort von beaconDB wird genauso behandelt. Eine Genauigkeit `NaN`
  hätte sonst jede Stufe verfehlt und den Knoten nach 21_dias geschickt.

### Reihenfolge der Wege

| Stufe | Weg | greift, wenn |
| --- | --- | --- |
| 1 | LAN-Mesh (`lan_switch`) | der Knoten schaltet selbst um; der Mapserver zeigt es nur an |
| 2 | E11 | ein Mesh-Punkt einer unserer Domains ab -75 dBm oder zwei Mesh-Punkte derselben Domain mit beliebigem Pegel |
| 3 | Position aus eingetragenen Koordinaten | die Wizard-Koordinaten ergeben über die Domainflächen ein Ziel |
| 4 | Position aus beaconDB | mindestens 2 fremde BSSIDs, beaconDB kennt sie, Genauigkeit bis 5 km |
| 5 | E14, schwacher Mesh-Punkt | ein einzelner Mesh-Punkt bis einschließlich -88 dBm, der stärkste gewinnt |
| 6 | Klärung von Hand | `locator-manifest --hand`; ein Handeintrag geht allen anderen Wegen vor |

Stufe 5 greift erst, wenn 3 und 4 nichts Brauchbares ergeben haben. Solange
die Ortung bei beaconDB noch aussteht, wird gewartet. Für alle Wege gilt
außerdem E12: Der Knoten muss gehen dürfen. Ziele aus einer Position (Stufe 3
und 4) sind nie LVR- oder Unterkunfts-Domains. Ziele aus dem Mesh (Stufe 2
und 5) dürfen es sein.

Nicht verwechseln: Die Firmware hat für ihren Inselmodus eine eigene Schwelle
(-80 dBm). Die ist von der Ortung unabhängig.

### Werkzeuge

```
sudo locator-auswertung                         je Knoten: letzte Meldung, Mesh-Punkte, Weg und Ziel, E12; am Ende die Monatszähler
sudo locator-manifest --trocken                 zeigt das Manifest, ohne es zu schreiben
sudo locator-manifest --hand <id> <ziel> [<h>]  Ziel von Hand, geht vor (Vorgabe 72 h)
sudo locator-manifest --halten <id> [<h>]       Knoten bleibt aus dem Manifest (Vorgabe 72 h)
sudo locator-manifest --hand-weg <id>           hebt --hand und --halten auf
sudo locator-manifest --hand-liste
```

`--halten` ist zum Ausprobieren gedacht. Steht ein Knoten schon im
Manifest, lässt sich so ein anderer Weg testen, etwa eine neue Meldung an
beaconDB, ohne dass er vorher wechselt. Wichtig ist der Zeitpunkt: Hat der
Knoten das Manifest schon geholt, hilft Halten nicht mehr.

### Was gespeichert wird

- **Meldungen**: ohne SSIDs, ein Freifunk-Netz trägt nur das Merkmal
  `freifunk`. Koordinaten werden auf ein 200-m-Raster gerundet. Nach
  14 Tagen werden sie gelöscht (`locator-aufraeumen`).
- **Positionen** von beaconDB: im 200-m-Raster, ebenfalls 14 Tage.
- **An beaconDB** gehen nur fremde BSSIDs mit Pegel, keine node_id, keine
  SSIDs, keine Freifunk-BSSIDs. Die Ortung über die IP ist abgeschaltet.
- **Zeitreihe `nf_locator_ziel`** mit node_id, Ziel und Weg je
  Manifest-Eintrag, alle 10 Minuten, solange er im Manifest steht. Ohne
  Ort und ohne WLAN-Daten. Sie speist das Grafana-Panel „Wohin sind Knoten
  umgezogen?“.
- **Monatszähler** in `/var/lib/locator/zaehler/monate.json`, ohne
  Knotenbezug: Treffer, zu ungenau, unbekannt, zu wenige WLANs und nicht
  erreichbar. "Unbekannt" heißt: mindestens 2 fremde BSSIDs, aber beaconDB
  weiß nichts. Der Zähler soll zeigen, ob sich ein zweiter Anbieter lohnen
  würde.

Google Geolocation ist nicht eingebaut. Auch Google braucht mindestens zwei
BSSIDs. Es ist zurückgestellt (Stand 16.12.2026): Den bisher einzigen Fall,
in dem beaconDB nichts wusste, hat Stufe 5 gelöst.

### Erfahrungen

- **beaconDB ist lückenhaft.** Vom Start am 20.11.2026 bis Mitte Dezember
  wurde beaconDB nie gefragt: Die Knoten ohne anderen Weg sahen weniger als
  zwei fremde WLANs. Der erste Fall mit genug Netzen kam am 15.12.2026 aus
  einem Wohngebiet: Von 19 bzw. 24 BSSIDs kannte beaconDB keine einzige.
  Deshalb gibt es Stufe 5. Derselbe Knoten hörte die Ortsdomain mit
  -83 dBm. Er wechselte darüber noch in derselben Nacht in die richtige
  Ortsdomain.

## Sicherheit

Geprüft am 24.09.2026, von außen über IPv6 und per `ss` auf der Maschine.

**Was von außen erreichbar ist:** nginx auf Port 80, sshd auf einem eigenen Port (nur
Schlüssel, kein root) und der Checkmk-Agent auf 6556. Der Agent gibt dort ohne
Registrierung seine volle Ausgabe im Klartext heraus, Prozessliste und
Unit-Liste eingeschlossen; das ist bewusst so (adorfer). VictoriaMetrics und
Grafana lauschen nur auf `127.0.0.1`, also auf keiner Netzadresse, weder v4
noch v6.

**Das Loch, das es gab:** Grafanas Datenquellen-Proxy reichte anonyme
Anfragen an die Datenbank durch, auch an deren Verwaltung. `delete_series`
antwortete darüber mit 204; jeder im Internet hätte die Zeitreihen löschen
können. Lokal lauschen allein schützt also nicht, sobald ein Dienst davor
Anfragen weiterreicht. Geschlossen in zwei Schichten:

- nginx sperrt `/grafana/api/datasources/proxy/` und die Liste der
  Datenquellen (403). Die Dashboards brauchen beides nicht.
- VictoriaMetrics verlangt für seine zehn Verwaltungsfunktionen einen
  Schlüssel (Drop-in `victoria-metrics-schluessel.conf`, Schlüssel nur auf der
  Maschine in `/etc/victoria-metrics/geheim.env`). Das greift auch auf dem Weg
  über Grafanas Ressourcen-Schnittstelle, die offen bleiben muss: dort
  antwortet die Datenbank jetzt mit 401.

Der Schlüssel steht in der Kommandozeile des Prozesses und ist damit für
lokale Benutzer lesbar. Gegen Angriffe von außen genügt das, gegen einen
kompromittierten lokalen Dienst nicht.

**Pfad-Traversal:** alle `alias`-Orte enden mit Schrägstrich, `/data../`,
`/nf../` und Verwandte fallen auf die Startseite zurück; `..` im Pfad und
kodierte Varianten beantwortet nginx mit 400. `/nf/prom/` lässt nur die
lesenden Pfade durch, alles andere gibt 403, auch mit `..` oder `//` davor.

**Versionsangabe:** map6 verrät seine nginx-Version nicht (`server_tokens off`
steht schon in der `nginx.conf` des Pakets). Die Angabe `nginx/1.26.3`, die man
von außen sieht, kommt vom Proxy auf twin2.

**Daten aus dem Mesh (geprüft am 20.12.2026):** respondd ist nicht
authentifiziert; jeder im Mesh kann beliebige Antworten schicken, mit fremder
node_id, beliebigen Texten und Zahlen. Vorher konnte ein einziges Paket yanic
beenden (Entpacken ohne Grenze, rekursive JSON-Prüfung, nil-Einträge, Panic
in der Ausgabe an VictoriaMetrics), und eine gefälschte Clientzahl fror den
Browser-Tab jedes Besuchers ein. Seitdem:

- Seit 22.12.2026: Als Altgerät gilt auf der Karte nur, was in `ALTGERAETE`
  steht (`web/konfig-erzeugen.py`); vorher reichte ein Knoten mit gefälschter
  `_EOL`-Domain, um ein Modell überall zu markieren. Router Advertisements
  aus dem Mesh nimmt die VM nicht mehr an, siehe
  [hintergrund.md](hintergrund.md).
- yanic-Fork `6c9b3de`: entpackt höchstens 1 MiB, keine rekursive Prüfung,
  kein Panic in der Influx-Ausgabe, NaN/Inf-Felder fallen weg, Tags höchstens
  256 Byte.
- yanic-Fork `f61a2bb`: Texte gekürzt, Listen und Maps gedeckelt, Clients
  höchstens 10000, node_id nur 12 Hexziffern, Zuordnung MAC → Knoten
  stündlich neu. Die Grenzen liegen weit über den echten Werten.
- yanic@-Unit: `MemoryHigh=768M`, `MemoryMax=1G` (Betrieb 18 bis 86 MB).
- meshviewer-Fork `2a1956b`: höchstens 500 Clientkreise je Knoten.

XSS fand die Prüfung nicht: der meshviewer gibt Knotentexte als Text oder
maskiert aus, Links haben ein festes Schema oder sind kodiert, yanic schreibt
JSON mit maskiertem `<`, `>`, `&`. Checkmk gibt keine Knotentexte aus,
`owner` verwirft VictoriaMetrics beim Empfang. Ebenso sauber (Durchsicht
20.12.2026): das Service-Menü (`html.escape`, eigene CSP ohne JavaScript),
`konfig-erzeugen.py` (nur eigene Texte in HTML, Modellnamen nur zum Abgleich)
und Grafana (nur eingebaute Panels, keine Datenlinks mit Label-Werten,
HTML-Bereinigung an).

**Schutz darunter (seit 20.12.2026):** Karte, Grafana und Service-Menü teilen
sich die Origin `karte.neanderfunk.de`. Ein Skript, das doch einmal in die
Karte käme, könnte im Namen einer angemeldeten Person Service-Aktionen
auslösen; die Prüfung der Origin hilft dann nicht.

- **CSP an der Karte:** `location = /index.html` sendet je Karte eine
  `Content-Security-Policy`, abgeleitet aus ihrer `config.json` (`csp()` in
  `konfig-erzeugen.py`). Skripte nur vom eigenen Host und nicht inline,
  Styles inline erlaubt (`eigenes.css` steht als `<style>` in der Seite),
  Bilder zusätzlich von den Kachelhosts, Verbindungen zusätzlich zu den Hosts
  von Zeitreihen, Overrides und Daten. Kein `frame-ancestors`: Communities
  dürfen die Karte einbetten.
- **Erprobt vor dem Ausrollen** in Headless-Chromium gegen die echten Seiten,
  die Kopfzeile per Playwright eingespielt: Kacheln, Knotenfenster mit
  Diagrammen und Gerätebild, Standortwahl mit Adresse, Luftbilder, Statistik,
  Graph auf `karte.neanderfunk.de`, `lvr.karte.neanderfunk.de` und
  `hamburg.map.freifunk.space`, null Verstöße. Gegenprobe mit gestrichenem
  Kachelhost: keine Kacheln, 154 Verstöße.
- **nosniff:** `X-Content-Type-Options` auf Server-Ebene und in jeder Location
  mit eigenem `add_header`, auch in `zeitreihe/nginx-prom.conf`. nginx erbt
  `add_header` nicht in solche Locations; `web/test_konfig.py` prüft das.
- **IP-Links:** meshviewer-Fork `ebf9124`, ein Link nur aus echten IPv4- und
  IPv6-Adressen, mit `rel="noopener noreferrer"`. Vorher wurde jeder Eintrag
  der Adressliste ein Link, auch `evil.example`.

**Von außen an yanic:** gar nicht. Alle Sockets hängen an der link-local-Adresse
ihrer bat-Schnittstelle (`ss -u -a -n -p`, 106 von 106 am 20.12.2026). Ein
Paket an unsere globale Adresse in einer Domain (2a03:…, über den Supernode
von außen erreichbar) weist der Kernel mit „port unreachable“ ab, an die
link-local-Adresse nimmt er es an (Gegenprobe). Fälschen kann also nur, wer im
Mesh hängt, als Knoten oder Client.

**Port 1001 (mesh-announce, unifi_respondd):** beide lauschen auf allen
Adressen und beantworten nur Fragen, die über bat-* ankommen. Fragen an unsere
Domain-Adressen leiten die Supernodes aber aus dem Internet herein: 54
Anfragen mit 1836 Byte von außen ergaben 565 Antwortpakete mit rund 304 KB
über ens18, mit gefälschtem Absender ein Verstärker gegen Dritte. Seitdem:

- `karte-respondd-filter.service` (`sammler/respondd-filter.nft`, eingespielt
  von `mesh-announce-einrichten.sh`): Antworten von Port 1001 gehen nur über
  bat-* und lo hinaus. Gemessen vorher: 183 von 183 echten Antworten über
  bat-*. Gegenprobe danach: dieselbe Probe von außen, 565 Pakete im
  Filterzähler, nichts über ens18.
- unifi_respondd-Fork `96f7bd8`: ein Paket ohne UTF-8 oder eine Einzelanfrage
  alten Stils („nodeinfo“ ohne GET) beendete den Dienst, auch von außen.
  Jetzt erst die Schnittstelle, dann nur „GET …“.

## Neustart der Maschine

Alles kommt von selbst hoch: Module über `modules-load.d`, acht Tunnel-Units
und yanic sind `enabled`. Der Zwischenstand in `/var/lib/yanic/<community>.json`
sorgt dafür, dass die Historie und die Offline-Knoten erhalten bleiben. Eine
Minute nach dem Start stehen wieder Daten.

## Aktualisieren

**Eigene Forks (seit 25.09.2026).** yanic, meshviewer und unifi_respondd kommen aus
unseren Forks in der Neanderfunk-Organisation, jeweils Zweig `neanderfunk`:
Upstream-Stand plus unsere Änderungen, **je Funktion ein Commit**, erklärt in
`NEANDERFUNK.md` im Fork.

| Fork | Upstream | Basis |
| --- | --- | --- |
| [Neanderfunk/meshviewer](https://github.com/Neanderfunk/meshviewer) | freifunk/meshviewer | `6c68e3d` (18.09.2026), per Merge nachgezogen bis `744cd2a` (12.11.2026) |
| [Neanderfunk/unifi_respondd](https://github.com/Neanderfunk/unifi_respondd) | freifunkMUC/unifi_respondd | `6976651` (18.09.2026), am 28.09.2026 aktueller Upstream-Stand |
| [Neanderfunk/yanic](https://github.com/Neanderfunk/yanic) | FreifunkBremen/yanic (Codeberg) | `v1.9.0`, per Merge nachgezogen bis `89bd94c` (04.05.2026) |

Bis dahin waren es Patchdateien in diesem Repo. adorfers Regel: kleine
Ergänzungen als Patch, sobald bestehende Logik umgebaut wird oder
Frontend-Code dazukommt, ein eigenes Repo. Beides war erreicht. Die Forks
behalten die Lizenz des Originals (AGPL-3.0 bzw. GPL-3.0); beim meshviewer
erfüllt der öffentliche Fork zugleich die AGPL-Pflicht, den Quelltext der
ausgelieferten Fassung zugänglich zu machen.

**Node 24 für den Bau (seit 14.11.2026).** Upstream-meshviewer baut mit Node
24, vitest und vite-plugin-checker verlangen mindestens Node 22.22. Debian
trixie hat nur Node 20, daher kommt `nodejs` auf map6 aus dem Repo von
NodeSource (`node_24.x`, per Pin vor dem Debian-Paket); dessen npm ersetzt das
Debian-Paket `npm`.

Upstream nachziehen: im Fork `git fetch upstream`, dann **per Merge**, nicht
per Rebase: auf die Commits der Forks verweisen veröffentlichte Links
(Forenbeitrag zur Karte, 28.09.2026), ein Rebase änderte ihre IDs und
bräuchte einen Force-Push. Tests laufen lassen, pushen, dann hier
`sudo ./web/einrichten.sh` bzw. `sudo ./sammler/einrichten.sh`. yanic kam
als letzter dazu, mit den Umbauten für die Accesspoints (Clients der APs
beim Router abziehen, Links von beiden Seiten); vorher zwei Patchdateien in
`sammler/patches/`, jetzt die ersten beiden Commits im Fork.

**Arbeitskopie auf der VM zuerst.** Die Einrichtungsskripte installieren
Generatoren und Konfiguration aus dem Verzeichnis, in dem sie liegen
(`~/mapserver` auf map6). Ist diese Kopie älter als das Repo, holt ein Lauf
die alte Fassung zurück, auch wenn die neue vorher einzeln installiert war
(so am 28.09.2026 mit `konfig-erzeugen.py`, der Startausschnitt war kurz
wieder ganz Europa). Also vor jedem Skriptlauf die Kopie auf den Stand des
Repos bringen, etwa von der Arbeitskopie aus:

```bash
git archive HEAD | ssh -p 62954 ad-claude@map6.freifunk.space 'tar -x -C ~/mapserver'
```

**meshviewer** neu bauen, wenn es Neues gibt:

```bash
sudo ./web/einrichten.sh
```

Das holt den Zweig `neanderfunk` des Forks, baut und ersetzt den Build. Alle
`config.json` und die nginx-Site werden dabei neu erzeugt, die
Startausschnitte also an die aktuellen Knotenkoordinaten angepasst.

**yanic** kommt aus dem Fork, Zweig `neanderfunk` (`YANIC_QUELLE`,
`YANIC_ZWEIG` in `sammler/einrichten.sh`). Neue Commits im Fork: Tests
(`go test ./...`), pushen, dann auf map6 entweder `sammler/einrichten.sh`
laufen lassen (erzeugt auch Konfiguration und Timer neu) oder, wenn sich nur
der Code geändert hat, nur neu bauen und die betroffene Instanz neu starten
(so am 18.12.2026):

```bash
[ "$(hostname)" = map.freifunk.space ] || exit 1
git -C /usr/local/src/yanic fetch -q origin "+refs/heads/neanderfunk:refs/remotes/origin/neanderfunk"
git -C /usr/local/src/yanic checkout -q --force origin/neanderfunk
( cd /usr/local/src/yanic && GOFLAGS=-mod=mod go build -o /usr/local/bin/yanic.neu . )
mv /usr/local/bin/yanic.neu /usr/local/bin/yanic
systemctl restart yanic@neander
```

Keine alten Binaries daneben aufheben: zurück geht es mit einem Bau des
vorigen Commits, und die VM wird auf dem PBS gesichert. Dasselbe gilt für
Kopien der Konfiguration vor einer Änderung; nach der Prüfung löschen
(22.12.2026: rund 130 MB davon entfernt).

Die übrigen Instanzen nehmen die neue Fassung bei ihrem nächsten Neustart.
Neue Felder brauchen in VictoriaMetrics ein bis zwei Minuten, bis sie in
Abfragen auftauchen.

**Grafana** kommt aus der Paketquelle apt.grafana.com und ist seit
24.10.2026 auf die Hauptversion 13 festgenagelt
(`/etc/apt/preferences.d/grafana`, Quelle `zeitreihe/grafana/apt-pin`).
Unter "stable" liefert die Quelle auch die nächste Hauptversion, und ein
`dist-upgrade` hätte sie ohne Rückfrage eingespielt; Hauptversionen haben
schon Dashboards und Marker gebrochen. Eine neue Hauptversion von Hand:
Zahl in `apt-pin` ändern, `zeitreihe/einrichten.sh` laufen lassen,
Dashboards prüfen. `apt-cache policy grafana` zeigt, was erlaubt ist
(500) und was gesperrt (-1).

**Tunneldigger** ist auf einen Commit festgenagelt (`TD_COMMIT`). Der Client
ändert sich selten; ein Wechsel unterbricht alle acht Tunnel für wenige
Sekunden.

**Debian** normal per `apt`, auch per Ansible von außen. Ein Kernelwechsel
bedeutet einen Neustart und damit eine Lücke von etwa einer Minute in den
Daten.

- Ob ein Neustart aussteht, zeigt `/var/run/reboot-required` hier nicht:
  Debian legt die Datei ohne needrestart oder unattended-upgrades nicht an.
  Stattdessen `uname -r` mit dem neuesten installierten `linux-image-*`
  vergleichen.
- Läuft gerade ein apt (etwa ein Ansible-Lauf), bricht `web/einrichten.sh`
  gleich im Schritt "Pakete" an der dpkg-Sperre ab (`E: Sperre
  /var/lib/dpkg/lock-frontend`) und richtet nichts ein. Abwarten, bis apt
  fertig ist, dann erneut starten; den fremden Lauf nicht abbrechen. Wer ihn
  gestartet hat, steht in `/var/log/apt/history.log` (`Requested-By`) und im
  Journal.

## Ressourcen

Im Leerlauf belegt die Installation rund 370 MB Arbeitsspeicher und etwa
4,3 GB Platte, davon der größte Teil Quellen und `node_modules`. Die Last
liegt unter 1. Der Spitzenbedarf entsteht nur beim meshviewer-Build.

Das Journal ist begrenzt: `/etc/systemd/journald.conf.d/90-groesse.conf` mit
`SystemMaxUse=1G`, `SystemKeepFree=2G` und `MaxRetentionSec=4week`, gesetzt
am 22.10.2026 beim Sicherheitsrundgang. Name und Inhalt sind der Standard
aller Neanderfunk-Hosts, eine Ansible-Rolle (`log_hygiene`) soll dieselbe
Datei anlegen; deshalb keinen anderen Namen wählen, sonst stehen zwei
Drop-ins nebeneinander. Vorher galt die Vorgabe von systemd, 10 % der Platte
bis höchstens 4 GB, belegt waren 684 MB. Kein Einrichtungsskript dieses
Repos legt die Datei an, bei einem Neuaufbau von Hand setzen.
