# PJ WLED — Waveshare ESP32-S3-ETH R4

**R4 — R2-Netzwerkfix und R3-LED-Persistenz unverändert. Zwei RMT-Ausgänge mit verdoppeltem Puffer gegenüber R3; Hardwaretest ausstehend.**

Eigenständige, reproduzierbar auf eine Sourcerevision festgelegte WLED-Konfiguration. Anders als die bisher getesteten 0.15.x-Dual-Interface-Builds wird nicht der separate W5500-Hardware-Socket-Stack verwendet, sondern der native SPI-Ethernet-Treiber von Arduino-ESP32 3.x / ESP-IDF 5 (lwIP). Das Ethernet-Webinterface ist daher grundsätzlich vorgesehen.

## Technische Daten

| Einstellung | Wert |
|---|---|
| Source | https://github.com/coliniuliano/WLED |
| Branch | w5500-ethernet-espidf5 (nur zur Orientierung; Build ist gepinnt) |
| Commit | 8afcb4a099356df251f650e0b9dc170b30e101ff |
| Basis | WLED 17.0.0-devV5 |
| Plattform | Tasmota Arduino 3.3.8 / IDF 5.5.4, laut gepinntem Upstream |
| Hardware | Waveshare ESP32-S3-ETH / ESP32-S3-POE-ETH, 16 MB Flash, 8 MB Octal PSRAM |
| SPI-Ethernet | W5500, SPI2, 20 MHz |
| MISO / MOSI / SCLK / CS | GPIO12 / GPIO11 / GPIO13 / GPIO14 |
| IRQ / RESET | GPIO10 / GPIO9 |
| WLED Ethernet Type | W5500 SPI module (16) |
| Standard-LED-GPIO | GPIO2, im WLED-UI änderbar |
| WLAN | weiterhin verfügbar, AP-Rescue des Forks aktiviert |
| Netzwerk | separates Ethernet-IP-Setup; DHCP oder manuelle IP |
| OTA | 2 App-Slots à 3 MB |
| Physischer DMX-Eingang | nicht eingebaut; Art-Net/sACN über Netzwerk vorgesehen |

Gezielter Core-Patch (pj-network-persistence.patch) auf exakt derselben gepinnten R1-Revision: Netzwerkänderungen an Ethernet-Typ/IP und mDNS lösen den Neustart erst nach erfolgreichem Schreiben der beiden JSON-Einstellungsdateien aus. Fehler beim Schreiben verhindern den Neustart und werden im Sekundentakt erneut versucht. WiFi-POST bestätigt nur die Annahme der Änderungen. Ethernet wird beim neuen Boot mit den gespeicherten Werten initialisiert. Ein benutzerdefinierter mDNS-Name wird nicht überschrieben; kein Factory Reset, keine erzwungene Formatierung oder Partitionsmigration in der R4-Änderung. Kein ArduinoOTA-Zwang, kein UDP-Debug-Broadcast. Die manuelle OTA-Funktion des WLED-Webinterfaces bleibt vorgesehen. Das normale WLED-16-MB-Profil einschließlich seiner Usermods bleibt bis auf den nicht benötigten physischen DMX-Eingang erhalten.

**Wichtig:** Der aktuelle Fork unterstützt im Standard-Framework **kein automatisches 169.254.x.x-Link-Local-Fallback**. Für ein Lichtnetz ohne DHCP muss im Webinterface eine freie statische Ethernet-IP plus passende Subnetzmaske gesetzt werden. Keine automatische IP-Adresse eines fremden Netzes erraten.

## Windows: Build per Doppelklick

1. ZIP an einen kurzen Pfad entpacken, z.B. C:\PJ-WLED.
2. Falls noch nicht vorhanden, Git, Python 3.10–3.13 (3.12 empfohlen) und Node.js >=20 installieren:
   - https://git-scm.com/download/win
   - https://www.python.org/downloads/
   - https://nodejs.org/
3. Alle drei Programme müssen über PATH erreichbar sein. Nach einer Installation ggf. das Terminal neu öffnen.
4. BUILD-WINDOWS.cmd doppelklicken.
5. Die erste Kompilierung kann 15–40 Minuten oder länger dauern. Mehrere GB freier Speicher sowie Internetzugriff auf GitHub, PyPI, npm und PlatformIO werden benötigt.

Der Wrapper legt eine eigene Python-Umgebung an, installiert PlatformIO 6.1.19 und esptool 4.8.1, lädt den fixierten WLED-Commit, baut und testet die Webassets, kompiliert das Firmwareprofil und erstellt mit esptool das zusammengeführte Flash-Abbild. Er schreibt nichts auf angeschlossene Geräte.

## Linux / macOS

Git, Python 3.12 und Node.js >=20 müssen vorhanden sein.

    python3 build.py

## GitHub Actions (Alternative ohne lokalen Compiler)

Bei einem eigenen, leeren Repository diese Paketdateien einschließlich des versteckten Ordners .github hochladen bzw. committen. Der mitgelieferte Workflow baut unter Ubuntu 24.04 bei einem Push der Build-Dateien oder manuell über Actions → PJ WLED Waveshare ESP32-S3-ETH R4 → Run workflow.

Der Workflow benötigt keine zusätzlichen Secrets und hat nur lesenden Repository-Zugriff. Nach Erfolg unter dem Workflow-Lauf die BIN-Artefakte herunterladen. GitHub Actions muss für dieses Repository aktiviert sein; die üblichen GitHub Actions Minutenlimits gelten.

## Nur nach erfolgreichem Build

Im Ordner dist bzw. im GitHub-Actions-Artefakt liegen:

- PJ-WLED-Waveshare-S3-ETH-R4_FULL.bin — zusammengeführtes USB-Flashabbild, Adresse 0x0.
- PJ-WLED-Waveshare-S3-ETH-R4_OTA.bin — Anwendungsimage für das manuelle WLED-OTA-Update.
- SHA256SUMS.txt — Prüfsummen.
- BUILD-METADATA.json — Source-ID, GPIO-Profil, Partitionslayout, Größen und Hashes.

Das Build-Skript prüft die ESP32-S3-Image-Kennung, beide 3-MB-App-Slots, die korrekten Partitionen, die Integrität des zusammengeführten Images und die Größen. Nur wenn alle Checks bestehen, erscheint der BUILD PASS und wird der dist-Ordner abgelegt. logs/build.log enthält die Buildausgabe.

**BUILD PASS bedeutet nicht, dass die Firmware auf physischer Hardware validiert ist.**

## Installation und erste LAN-Prüfung

- Konfiguration und Presets der alten Firmware sichern. Nicht die gesamte alte Netzwerkkonfiguration unverändert übernehmen; die Ethernet-Typ-ID 13 des vorherigen Community-Builds kann hier eine andere Bedeutung haben.
- Bevorzugt: FULL-Image per USB flashen. Für eine saubere Ersteinrichtung alte Einstellungen löschen; ein vollständiges Löschen entfernt Firmware und alle gespeicherten Nutzerdaten. Nur durchführen, wenn eine funktionierende Recovery-Möglichkeit per USB vorhanden ist.
- OTA-Image nur verwenden, wenn das bestehende Partitionslayout kompatibel ist und ein USB-Recoveryweg zur Verfügung steht. Niemals das FULL-Image per Manual OTA hochladen.
- Im neuen WLED-UI: Config → WiFi & Network → Ethernet Type → **W5500 SPI module**, nicht Gledopto und nicht das alte Waveshare-Type-13-Profil.
- LAN über DHCP mit einem Router prüfen. Falls kein DHCP-Server im Lichtnetz vorhanden ist: freie statische LAN-IP, passende Netzmaske und ggf. Gateway konfigurieren.
- LAN-IP im Router oder im Webinterface prüfen und mit Browser sowie Ping testen.
- WLAN zunächst eingeschaltet lassen. Danach sACN/Art-Net/DDP vom Zuspieler an die tatsächliche Ethernet-IP senden.
- Prüfen, ob ein Neustart und LAN-Hotplug wieder Verbindung herstellen. Vor dem Produktionseinsatz mehrere Stunden unter realer Pixel- und Netzwerklast testen.

Das Profil setzt GPIO2 als anfänglichen LED-Datenausgang. Den tatsächlichen, vom Nutzer verdrahteten GPIO und die Pixelzahl im WLED-Webinterface konfigurieren. GPIO9–14 und GPIO33–37 nicht für Pixel-Ausgänge einsetzen. Weitere onboard belegte Pins gemäß Waveshare-Dokumentation beachten.

## Nachvollziehbarkeit und Grenzen

- Offizielles Board-Pinout: https://docs.waveshare.com/ESP32-S3-ETH/Development-Environment-Setup-Arduino
- Herstellerbeispiel ESP-IDF und W5500: https://docs.waveshare.com/ESP32-S3-ETH/Development-Environment-Setup-ESP-IDF
- Fork/Dokumentation: https://github.com/coliniuliano/WLED/tree/8afcb4a099356df251f650e0b9dc170b30e101ff
- WLED-Lizenz/Quellen: Lizenz und Credits bleiben im gepinnten WLED-Checkout erhalten. Bei Weiterverteilung der kompilierten Firmware die Upstream-Lizenzbedingungen beachten.

Offline-Prüfung des Wrappers: python build.py --self-test.

Die Offline-Selbsttests erzeugen keine Firmware. Ein erfolgreicher CI-Build bestätigt Kompilierbarkeit, nicht den physischen Netzwerk- oder Persistenztest.

## R4 - Hardware-Abnahme

1. Sicherung von Konfiguration und Presets anlegen. OTA nur bei kompatibler bestehender Partitionstabelle und USB-Recoveryweg.
2. Nach R4-OTA mit der aktuellen IP öffnen. Den bestehenden mDNS-Wert notieren.
3. Ethernet Type 16 auswählen, statische IP/Gateway/Subnetz nur falls benötigt ändern; Save & Connect.
4. Warten, erneut per IP öffnen und prüfen, ob alle Werte einschließlich mDNS erhalten sind.
5. Strom kurz trennen, wieder starten; erneut kontrollieren. Danach LAN und WLAN separat testen.
6. Bei Fehlern /json/info (fs, err) prüfen und den vorhandenen Flash-Aufbau per USB lesend verifizieren. Kein ungeprüftes Löschen.

## R4 - LED-Abnahme GPIO 2 und 17

- Beide GPIOs sind eigenständige Ausgänge, nicht Daten-/Clock-Paar. Keine fest verdrahtete GPIO-Vorgabe; vorhandene Einstellungen bleiben erhalten.
- Der R2-Netzwerkpatch wird byteidentisch weiterverwendet.
- Die LED-Einstellungen werden als vollständiger Satz Bus-Konfigurationen übergeben; ein atomarer Status trennt Empfangen, Anwenden und Speichern, und blockiert konkurrierende Web-Speicheranforderungen.
- NeoPixelBus Core3 (76afe832f74b0738a3fa1bba0caf389ade9e7693): R3 hat 48 Symbole je TX allokiert; R4 erhöht auf 96 (zwei 48-Symbol-Blöcke pro Ausgang, maximal zwei RMT-Ausgänge). Damit verdoppelt sich die nominale Puffer-Refill-Zeit von 30 auf 60 µs bei WS281x 800 kHz. Das Flackern an GPIO 17 in R3 auch bei statischer Farbe ist ein Hinweis auf mögliche Interrupt-Latenz, kein bestätigter Signalbefund. R4 testet isoliert diese Hypothese. Fehlgeschlagene Initialisierungen werden protokolliert, ohne andere Ausgänge zu blockieren; Encoder wird beim Entfernen freigegeben.
- R4 erzeugt keine neue fixe Start-Konfiguration. Config -> LED Preferences: zwei Ausgänge, gewünschte Typen/Längen, GPIO 2 und GPIO 17, vorzugsweise RMT für den ersten Test; Save zeigt "LED settings queued".
- Nach 10 s prüfen, dann jeden Ausgang separat per Segment/LED-Bereich testen, anschließend Neustart und erneuter Test. Test mit 140 + 130 LEDs, statischer Farbe, Effekten, Ethernet/DDP/Art-Net und Neustart; zusätzlich Laufzeit-/Signalqualitätsprüfung. Falls das Flackern bestehen bleibt: einzelne Ausgänge getrennt testen, dann bei ausgeschaltetem Controller Datenleitungen/Strips tauschen, Signalpegel/Masse kontrollieren und ggf. RMT-DMA bzw. alternativen Treiber separat untersuchen.
- Hardware-Voraussetzungen: keine andere Peripherie auf GPIO 2/17, gemeinsame Masse und geeignete Versorgung/Signalpegel der Pixelstrips. Die R2-WLAN-/LAN-Einstellungen werden nicht zurückgesetzt.
