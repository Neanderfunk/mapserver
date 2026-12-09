# Einrichtung

Von einer leeren VM zum laufenden Kartenserver. Drei Grundschichten, danach
Zusätze, jeweils mit eigenem Skript.

## Voraussetzungen

- Debian 13 (trixie), getestet mit Kernel 6.12. Die Module `l2tp_eth`,
  `l2tp_netlink`, `batman_adv` und `tun` (für fastd) liegen dort in-tree, es
  muss nichts gebaut werden.
  Das gilt für den Standard-Kernel `linux-image-amd64`, nicht für den der
  Cloud-Images (`linux-image-cloud-amd64`): dem fehlt batman-adv.
- root per `sudo`.
- Ausgehendes UDP zu den Brokern bzw. fastd-Servern der Communities. IPv4
  genügt, auch hinter NAT: beide Tunnelarten bauen von innen auf und halten
  die Sitzung per Keepalive offen.
- Eine öffentliche Adresse für den Webteil, oder einen Proxy davor.
- Für 48 Domains mit Zeitreihen und Grafana: 2 CPUs, gut 2 GB RAM. Den
  Spitzenbedarf macht der `npm install` des meshviewer.

## Die Schichten

| Schicht | Skript | Was danach läuft |
| --- | --- | --- |
| Tunnel und Mesh | `tunnel/einrichten.sh` | je Domain `karte-en-tunnel@<code>` (Tunneldigger oder fastd), Watchdog |
| Collector | `sammler/einrichten.sh` | je Community `yanic@<community>`, Adressbuch, Clientzählung |
| Web | `web/einrichten.sh` | meshviewer, nginx mit je Community einer Gesamtkarte, Ortskarten nur ausserhalb von `ORTSKARTEN_AUS`, weitere Namen aus `namen.conf` |
| Zeitreihen (optional) | `zeitreihe/einrichten.sh` | VictoriaMetrics, Grafana, `/nf/prom/` |
| UniFi (optional) | `sammler/unifi-einrichten.sh` | `unifi-respondd`, Zuordnung AP → Router |
| Eigene Antwort | `sammler/mesh-announce-einrichten.sh` | `mesh-announce`: map6 als Knoten in jedem Mesh |
| Überwachung | `checkmk/installieren.sh` | Local Checks für den Checkmk-Agenten |
| Service-Menü (neander) | `service/einrichten.sh` | `karte-service`: Aktionen hinter Authentik, siehe unten |
| Maschine | `vm/` | `/etc/network/interfaces`, IPv6-Nachbartabelle; von Hand, siehe `vm/README.md` |

```bash
sudo ./tunnel/einrichten.sh
sudo ./sammler/einrichten.sh
sudo ./web/einrichten.sh
```

Das Arbeitsverzeichnis muss dabei das Projektverzeichnis sein, die Skripte
finden ihre Dateien über den eigenen Pfad.

**Achtung bei laufendem Betrieb:** `tunnel/einrichten.sh` und
`sammler/einrichten.sh` schalten Tunnel bzw. Collector **aller** Einträge in
`domains.conf` ein. Ausgenommen sind seit 25.10.2026 die Communities aus
`/etc/karte-en/standby.conf` (heute EN); bis dahin liefen auch sie wieder
an. Für eine neue Domain oder Community trotzdem die Einzelschritte unten
nehmen.
`web/einrichten.sh` berücksichtigt `standby.conf` und lädt nginx nur nach
bestandenem `nginx -t` neu. Die neue Site-Datei liegt dann aber schon da:
scheitert der Test, vor dem nächsten Neustart der Maschine beheben, sonst
startet nginx nicht (so am 22.09.2026 knapp vermieden, Hash-Größe).

## Was die Grundskripte tun

### tunnel/einrichten.sh

1. Pakete: `batctl`, Build-Werkzeuge und Bibliotheken für den
   Tunneldigger-Client, `fastd`. Die mitgelieferten fastd-Units bleiben aus.
2. Baut den C-Client aus `wlanslovenija/tunneldigger` auf einen festen Commit
   (`TD_COMMIT` im Skript) nach `/usr/local/bin/tunneldigger`.
3. Legt `/etc/modules-load.d/karte-en.conf` an und lädt die Module.
4. Installiert `/etc/karte-en/domains.conf` und `/etc/karte-en/fastd.conf`,
   Hook, Starter, Unit-Vorlage und Watchdog. Erzeugt je Community mit
   fastd-Domains einmalig einen Schlüssel (`/etc/karte-en/fastd/<community>.secret`,
   öffentlicher Teil in `.pub`).
5. Aktiviert und startet je Domain eine Instanz und zeigt den Stand.

### sammler/einrichten.sh

1. Pakete: `golang-go`, `git`.
2. Baut yanic aus dem Fork `Neanderfunk/yanic` (Zweig `neanderfunk`) nach
   `/usr/local/bin/yanic` und lässt vorher dessen Tests laufen.
3. Legt den Systembenutzer `yanic` und die Ausgabeverzeichnisse an.
4. Je Community: `/etc/yanic-<community>.conf` aus der Domaintabelle
   (`karte-en-yanic-conf`, aus `sammler/yanic-conf.py`) und `yanic@<community>`.
   Die Unit erzeugt die Konfiguration bei jedem Start neu, nur mit den
   batman-Instanzen, die gerade existieren.
5. Adressbuch und Clientzählung für neander.

Die yanic-Konfiguration wird erzeugt, nicht gepflegt. Änderungen gehören in
`yanic-conf.py` (etwa die Abfragegruppe je Community, `ABFRAGE`) oder in die
Domaintabelle.

### web/einrichten.sh

1. Pakete: `nodejs`, `npm`, `git`, `nginx`.
2. Baut den Fork `Neanderfunk/meshviewer` (Zweig `neanderfunk`) nach
   `/var/www/karte-en/meshviewer`. Ein Build für alle Vhosts.
3. Holt `github.com/freifunk/device-pictures` und liefert die Bilder lokal aus.
4. Erzeugt je Vhost eine `config.json` und die nginx-Site
   (`karte-en-konfig`, aus `web/konfig-erzeugen.py`), dazu `conf.d`-Dateien
   (Hash-Größe, Adress-Proxy für die Standortwahl, gzip auch für JSON und JS).
5. `nginx -t`, Neuladen, Probe per HTTP.

## Die Domaintabelle

`tunnel/domains.conf` ist die einzige Stelle, an der die Domains stehen. Alles
andere wird daraus erzeugt. Die Spalten erklärt der Kopf der Datei; wichtig:

- `community` ist der Namensraum: `<community>.map.freifunk.space`, eine
  yanic-Instanz je Community.
- `code` ist der Domaincode und zugleich Instanzname der Unit und Suffix der
  Interfaces (`td-<code>`, `bat-<code>`). Über alle Communities eindeutig.
- `id` muss eindeutig sein und bleibt danach unverändert: sie wird zur
  lokalen Tunnel-ID und zum letzten Byte unserer MACs, also zu unserer
  Kennung im fremden Mesh. Vergeben: EN 1-8, Neanderfunk 64 plus
  Domainnummer, Essen 129, Hildesheim 130 (reserviert), Wuppertal 131,
  Hamburg 132 bis 135, Freifunk Nord 136, Troisdorf (nur `tdf`) 137.
- `host` ist der Namensteil der Ortskarte unter `<community>.map.freifunk.space`
  (nur für Communities mit Ortskarten, Neanderfunk hat keine mehr).

fastd-Domains stehen zusätzlich in `tunnel/fastd.conf` (Methoden, Peers mit
Schlüsseln), siehe `docs/betrieb.md`, Abschnitt "fastd-Domains".

### Eine Domain oder Community hinzufügen

1. Zeile(n) in `tunnel/domains.conf`, bei fastd auch in `tunnel/fastd.conf`;
   für eine neue Community den Klartextnamen in `NAMEN` in
   `web/konfig-erzeugen.py`. Die Abfragegruppe erst messen
   (`werkzeug/respondd-probe.py`, `ff05::2:1001`, `ff02::2:1001`,
   `ff02::1`) und bei Bedarf in `ABFRAGE` in `sammler/yanic-conf.py`.
2. Auf der VM einzeln einspielen:
   ```bash
   sudo install -m 0644 tunnel/domains.conf tunnel/fastd.conf /etc/karte-en/
   sudo install -m 0755 tunnel/tunnel-start.sh /usr/local/sbin/karte-en-tunnel
   # nur bei einer neuen fastd-Community: Schluessel erzeugen, siehe tunnel/einrichten.sh
   sudo systemctl enable --now karte-en-tunnel@<code>
   sudo install -m 0755 sammler/yanic-conf.py /usr/local/sbin/karte-en-yanic-conf
   sudo systemctl enable --now yanic@<community>      # neue Community
   sudo systemctl restart yanic@<community>           # neue Domain einer bestehenden
   sudo install -m 0755 web/konfig-erzeugen.py /usr/local/sbin/karte-en-konfig
   sudo karte-en-konfig && sudo nginx -t && sudo systemctl reload nginx
   ```
   mesh-announce nimmt die neue batman-Instanz beim nächsten Watchdog-Lauf
   von selbst auf, Checkmk die neue Domain ebenso.
3. Namen auf dem Proxy (twin2) eintragen, adorfer.

## Proxy und Zertifikat

Die VM spricht nur HTTP auf Port 80. TLS und die öffentlichen Namen liegen auf
dem Proxy davor (bei uns `twin2.ffdus.de`, gepflegt von adorfer). Dort braucht
es je Name einen Eintrag und ein Let's-Encrypt-Zertifikat. Welche Namen und
Zertifikate dort liegen, steht in `docs/uebergabe.md` unter "Namen". Ein Name
ohne Karte zeigt die Vorgabeseite der VM mit der Kartenliste.

## Service-Menü und Authentik

Das Service-Menü (`service/`, Beschreibung in `docs/betrieb.md`) braucht
außerhalb der VM eine Application in Authentik (idm.ffnef.de), angelegt von
adorfer am 26.09.2026:

- Proxy-Provider "Neanderfunk Map", Modus **Forward auth (single
  application)**, External host `https://karte.neanderfunk.de` (bis 05.11.2026
  `https://neander.map.freifunk.space`)
- Application `neanderfunk-mapserver` mit diesem Provider, am **Embedded
  Outpost**; wer darf, regelt eine Bindung (Gruppe) an der Application
- Probe von der VM: der Outpost antwortet für einen unbekannten Host mit 404,
  für den bekannten ohne `X-Original-URL` mit 500 (so seit spätestens
  05.11.2026; früher 401). Aussagekräftiger ist der Weg über nginx:
  `/nf/service/` ohne Anmeldung leitet auf `/outpost.goauthentik.io/start`,
  von dort auf `idm.ffnef.de/application/o/authorize/` und weiter in den
  Anmeldeflow. Steht der External host falsch, endet es vorher mit 500.
  ```bash
  curl -s -o /dev/null -w '%{http_code}\n' -H 'Host: idm.ffnef.de' \
    -H 'X-Forwarded-Host: karte.neanderfunk.de' \
    https://idm.ffnef.de/outpost.goauthentik.io/auth/nginx
  ```

Auf der VM, in dieser Reihenfolge:

1. `sudo ./service/einrichten.sh`: Benutzer `karte-service`, Verzeichnis
   `/var/lib/karte/service` (karte-service:yanic, 2775), Dienst.
2. yanic neu bauen und neu starten (Fork mit `aliases_path` und
   `remove_dir`, siehe `sammler/einrichten.sh`); die Unit `yanic@` braucht
   `SupplementaryGroups=yanic` und Schreibrecht auf das Verzeichnis, sonst
   bleiben Löschaufträge liegen ("Auftrag nicht loeschbar" im Journal).
3. `sudo ./web/einrichten.sh`: meshviewer mit Zahnrad, nginx mit Anmeldung
   nur im Vhost `karte.neanderfunk.de`.

