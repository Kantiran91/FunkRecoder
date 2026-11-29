# FunkRecoder

FunkRecoder ist eine Desktopanwendung für kontinuierliche, vollständig lokale Live-Transkription auf Deutsch. Mikrofon-Audio verlässt den Rechner nicht; es gibt keine API-Schlüssel und keine Telemetrie. Standardmäßig werden weder Audio noch Transkriptionen dauerhaft gespeichert.

## Funktionen

- Silero-VAD mit 300 ms Vorlauf, einstellbarer Sprechpause (Standard: 1,2 s) und Restpuffer-Verarbeitung beim Stoppen
- vorläufige Transkription während des Sprechens und finalisierte, automatisch interpunktierte Whisper-Abschnitte
- Whisper `small` als Standard; `tiny`, `base`, `medium`, `large-v3`, Distil-Modelle oder eine lokale Modell-Quelle
- automatische CUDA-Erkennung und CPU/INT8-Fallback
- editierbare Tabelle, Mehrfachauswahl, Suche, Kopieren, Löschen und automatisches Scrollen
- lokale FwDV-800/810-orientierte Auswertung von Sender, Empfänger und Nachricht
- getrennte Ansichten für die regelbasierte Auswertung und das unveränderte Originaltranskript
- Erkennung von allgemeinem Funk, mündlichen Kommentaren und besonderen Nachrichtenformen
- nach Bundesland und Organisation strukturierte, erweiterbare Funkrufnamenpläne
- lokales Rufnamenverzeichnis sowie optionales GGUF-Analysemodell für unklare Übertragungen
- TXT-, CSV- und JSON-Export; optionale SQLite-Speicherung im App-Datenordner
- System-Tray, globale konfigurierbare Hotkeys und optionaler Windows-Autostart
- getrennte Threads für PortAudio, VAD und Whisper; begrenzte Queues verhindern unkontrollierten Speicheranstieg

## Schnellstart aus dem Quellcode

Unterstützt werden Python 3.10 bis 3.13. Python 3.11 wird für den Windows-Build empfohlen; der mitgelieferte macOS-VS-Code-Task verwendet Python 3.13.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m localvoice
```

## Start mit VS Code

1. Den Ordner `FunkRecoder` in VS Code öffnen und die empfohlenen Python-Erweiterungen installieren.
2. `Terminal` → `Task ausführen` → **FunkRecoder: Umgebung einrichten** einmalig ausführen.
3. In **Ausführen und Debuggen** die Konfiguration **FunkRecoder starten** wählen und `F5` drücken.

Alternativ kann der Task **FunkRecoder: Starten** verwendet werden. Tests sind über **FunkRecoder: Tests** beziehungsweise den Testing-Bereich verfügbar. Falls VS Code nach dem Setup nicht automatisch den Interpreter auswählt, über **Python: Select Interpreter** die Datei `.venv/bin/python` (macOS/Linux) beziehungsweise `.venv\\Scripts\\python.exe` (Windows) auswählen.

Beim ersten Start einer Aufnahme lädt Faster-Whisper das ausgewählte Modell (standardmäßig `small`) in den Hugging-Face-Cache. Das kann je nach Verbindung einige Minuten dauern. Unter **Einstellungen → Modell** kann das ausgewählte Modell über **Ausgewähltes Modell jetzt herunterladen** bewusst vorab geladen werden. Alternativ steht die Kommandozeile bereit:

```bash
python download_model.py small
```

Danach funktioniert die Erkennung offline, solange der Cache nicht gelöscht und das Modell nicht gewechselt wird. Die Audiodaten werden als Mono-Float32 mit 16 kHz verarbeitet. Ein Gerät, das 16 kHz nicht direkt unterstützt, muss über die Betriebssystem-Audioeinstellungen entsprechend bereitgestellt werden.

## Bedienung

1. Optional unter **Einstellungen** Mikrofon, Modell, Hardware und Pausendauer wählen.
2. **Aufnahme starten** drücken. Die Modellinitialisierung beim ersten Mal abwarten.
3. Während des Sprechens erscheint der vorläufige Text. Nach einer Pause wird ein editierbarer Abschnitt angelegt.
4. Abschnitte einzeln oder gemeinsam kopieren, suchen, bearbeiten oder exportieren.

Unter **Einstellungen → Audio & Erkennung** wird das Bundesland für den passenden
Funkrufnamenplan gewählt. Der Tab **Auswertung** zeigt Uhrzeit, Sender, Empfänger,
Nachricht und besondere Formen und lässt sich nach allgemeinem Funk oder mündlichen
Kommentaren filtern. Der Tab **Original-Transkription** enthält ausschließlich Uhrzeit und
unveränderten Whisper-Text. Beide Fassungen bleiben für den Export erhalten.

Rufnamen und häufige Erkennungsvarianten können unter **Einstellungen → Rufnamen**
lokal gepflegt werden. Die regelbasierte Analyse benötigt kein weiteres Modell. Für den
optionalen GGUF-Fallback muss `llama-cpp-python` in der Laufzeitumgebung installiert und
unter **Einstellungen → Modell** eine lokale GGUF-Datei ausgewählt werden.

GGUF-Modelle können auch direkt im Modell-Tab nachgeladen werden. Dafür steht ein
kompaktes Llama-3.2-1B-Preset bereit; alternativ können Repository und Dateiname eines
anderen Hugging-Face-GGUF-Modells eingetragen werden. Der Download läuft im Hintergrund,
wird im App-Datenordner unter `models` abgelegt und nach erfolgreichem Abschluss
automatisch als lokales Analysemodell aktiviert.

Standard-Hotkeys sind `Strg+Alt+R` für Start/Stopp und `Strg+Alt+C` zum Kopieren des letzten Abschnitts. Unter macOS muss dem Terminal bzw. der App für globale Hotkeys gegebenenfalls Bedienungshilfen-Zugriff erteilt werden. Aufnahmeberechtigung für das Mikrofon ist auf macOS ebenfalls erforderlich.

Die Konfiguration, Logdatei und optionale Datenbank liegen unter:

- Windows: `%LOCALAPPDATA%\FunkRecoder`
- macOS: `~/Library/Application Support/FunkRecoder`
- Linux: `$XDG_DATA_HOME/FunkRecoder` beziehungsweise `~/.local/share/FunkRecoder`

Beim ersten Start nach dem Umbenennen werden vorhandene Daten aus dem bisherigen `LocalVoice`-Ordner automatisch in den neuen Ordner kopiert.

## Portable Windows-EXE bauen

Auf einem Windows-10/11-x64-Rechner mit installiertem Python 3.11 und Visual-C++-Laufzeit:

```bat
build.bat
```

Das Skript erstellt eine virtuelle Umgebung, installiert Abhängigkeiten, führt die Tests aus und erzeugt `dist\FunkRecoder.exe`. Python muss auf dem Zielrechner nicht installiert sein. Das Modell ist absichtlich nicht in der EXE eingebettet, da allein `small` rund 0,5 GB benötigt und der Benutzer weitere Modelle wählen kann. Für eine wirklich offline auslieferbare Kombination zuerst `python download_model.py small` auf dem Zielrechner ausführen oder den zugehörigen Hugging-Face-Cache separat verteilen.

PyInstaller baut zielplattformabhängig; eine Windows-EXE muss daher unter Windows (oder in einer Windows-VM/CI) erzeugt werden. Für macOS kann analog ausgeführt werden:

```bash
python -m PyInstaller --noconfirm --clean FunkRecoder.spec
```

## GitHub Releases

Ein Push eines Tags im exakten Format `v.x.y.z`, beispielsweise `v1.2.0.0`, startet `.github/workflows/release.yml`. Der Workflow testet die Anwendung, baut Pakete für Windows x64 und macOS ARM64 und veröffentlicht beide automatisch als GitHub Release:

```bash
git tag v1.2.0.0
git push origin v1.2.0.0
```

## Tests

```bash
python -m pytest -q
python -m compileall -q localvoice tests
```

Die automatisierten Tests prüfen SQLite-CRUD, alle Exportformate, Restpuffer-Finalisierung des Segmentierers sowie Whisper-Parameter und Textzusammenführung ohne Modell- oder Mikrofonzugriff.

### Tatsächlicher Teststand in der Entwicklungsumgebung

Am 28. November 2026 wurden in der bereitgestellten macOS-Umgebung ausgeführt:

- `python3 -m compileall -q localvoice tests main.py download_model.py`: **bestanden**
- eigenständiger SQLite-/TXT-/CSV-/JSON-Smoke-Test: **bestanden**
- `python3 -m pytest -q`: **nicht ausführbar**, weil in der Umgebung weder `pytest` noch die Laufzeitabhängigkeiten installiert sind

Ein echter Mikrofon-/Silero-/Whisper-End-to-End-Test und der Windows-PyInstaller-Build sind deshalb auf einem Zielsystem nach Installation von `requirements-dev.txt` auszuführen. `build.bat` bricht bei einem fehlgeschlagenen Test ab und erzeugt erst danach die EXE.

## Bekannte Einschränkungen

- Der erste Modelldownload benötigt Internet; danach ist das jeweilige Modell offline nutzbar.
- Vorschautext ist eine erneute Transkription des laufenden Abschnitts und kann sich bis zur Finalisierung ändern. Finale Texte werden nur einmal angelegt.
- CPU-Latenz hängt stark von Modell und Rechner ab. Für schwächere CPUs sind `base` oder `tiny` sinnvoll.
- CUDA setzt einen kompatiblen NVIDIA-Treiber sowie die von der installierten CTranslate2-Version benötigten CUDA-/cuDNN-Laufzeitbibliotheken voraus. Schlägt die Initialisierung fehl, lädt FunkRecoder automatisch CPU/INT8.
- Globale Hotkeys benötigen unter macOS Bedienungshilfen-Rechte. Windows-Autostart wird nur unter Windows eingerichtet.
- In dieser Quelle wird kein Audio gespeichert. Die optionale SQLite-Funktion speichert ausschließlich finalisierten Text und Metadaten.
