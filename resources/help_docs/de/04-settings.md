# Einstellungen

Zahnrad in der Kopfzeile. Abschnitte links: Darstellung, Zugänge, Runtime, Hilfe-Chatbot, MCP-Server, Daten, Über. Ungespeicherte Felder beim Wechsel: Dialog Bleiben / Verwerfen. Speichern in den Einstellungen erzeugt keine Benachrichtigung; ein Fehler beim Speichern schon.

## Darstellung

Hell, Dunkel oder System — gilt für die ganze App inklusive Kopfzeile. **Sprache** ist ein Dropdown mit Flagge: Deutsch, English, Español. Der Name in Klammern ist die Übersetzung in der aktuell gewählten Sprache.

Schalter **Hilfe-Schaltfläche**: blendet die Sprechblase unten rechts ein oder aus. Die **Konfiguration** des Chatbots bleibt unter **Hilfe-Chatbot**, auch wenn die Blase aus ist.

## Zugänge

Benannte Geheimnisse für Cloud-Modelle, Websuche und manche MCP-Rezepte. Anlegen: Name, Art, Secret **einmal**. Danach nur noch die **Maske**. Bearbeiten kann das Secret ersetzen (leer = unverändert).

Arten unter anderem: xAI, OpenAI, Claude, Gemini, OpenAI-kompatibel, Websuche, GitHub, Azure, GitLab, Slack, Notion, Atlassian, Linear, Postgres, Token.

**Löschen** ist gesperrt, solange Hilfe-Profil, ein Netz (LLM/Tool) oder ein MCP-Server den Zugang nutzt. Zuerst die Zuordnung entfernen.

## Runtime

**Ollama-Laufzeit:** Im Betrieb **Eigene Laufzeit** (Standard) kopiert die App das installierte Ollama in ihren Ordner und startet die Kopie auf eigenem Port (meist 11435) mit demselben Modellordner. Die Karte zeigt Zustand, Version, Port und die Version des installierten Ollama. Die Karte zeigt auch die neueste Ollama-Version: Agentus fragt beim Start und dann stündlich bei GitHub nach. Ist sie neuer als das installierte Ollama, meldet Agentus das einmal per Benachrichtigung. **Herunterladen und installieren** lädt den offiziellen Installer (etwa 2 GB), prüft seine Prüfsumme, installiert Ollama für deinen Benutzer ohne Administratorrechte und übernimmt die neue Version in die Kopie; sie gilt nach dem nächsten Neustart. Während der Installation ist Ollama kurz nicht erreichbar. Den Download kannst du anhalten und später fortsetzen. Die Ollama-App aktualisiert sich nur selbst, solange sie läuft. Ist die installierte Version neuer, meldet Agentus das per Benachrichtigung und hier in der Karte. **Übernehmen und neu starten** kopiert die neue Version, startet sie einmal zur Probe, schließt Agentus und öffnet es wieder. Startet die neue Version danach nicht, nutzt die App wieder die alte. Während ein Lauf oder ein Modell-Download läuft, geht das nicht. Findet die App kein installiertes Ollama oder startet die Kopie nicht, nutzt sie die Adresse unten. Im Betrieb **Externes Ollama** nutzt die App nur die Adresse. Ein Wechsel des Betriebs gilt nach einem Neustart.

**Ollama-Basis-URL** (bei externem Ollama die Adresse, sonst die Ausweichadresse). **Verbindung prüfen** und die **Modellliste** laufen über die App. Die Liste teilt sich in **Normale Modelle** und **Embedding-Modelle**. Ein Modell gilt als Embedding, wenn der Name `embed` enthält. Eine leere Gruppe zeigt **Keine**.

Ohne erreichbares Ollama bleiben lokale LLM-Knoten und die Standard-Hilfe stehen. Modelle installierst du mit Ollama selbst oder beim Setup; die App **pullt** zur Laufzeit nicht still. Eine OpenAI-kompatible Basis-URL wird hier nicht mehr angeboten.

## Hilfe-Chatbot

Einzige Stelle für das Hilfe-Widget. Unvollständig ohne Chat-Provider und Chat-Modell.

- Chat-Provider und Chat-Modell (Default Ollama / `llama3.2:1b`)
- optional Cloud-Zugang
- **Embedding-Provider und -Modell** (Default Ollama / `nomic-embed-text`) — das ist **nicht** das Chat-Modell
- optionales Spar-Modell (Fallback, Default dasselbe kleine Chat-Modell)
- Websuche an/aus plus Such-Zugang; ohne Zugang bleibt der Chat konfiguriert, die Suche ist aus
- Verbindung prüfen, Verlauf löschen, **Index neu aufbauen**, Onboarding erneut zeigen

Nach Wechsel des Embedding-Modells oder nach neuen Dateien im Hilfe-Korpus: **Index neu aufbauen**. Der Lauf geht weiter, auch wenn du die Einstellungen verlässt. Ein zweiter Klick startet keinen zweiten Index. Der Korpus ist der Ordner für Hilfe-Dokumente im Datenordner, nicht das Netz-Wissen. Es gelten dieselben Dateitypen wie beim Knowledge-Knoten. Neue mitgelieferte Anleitungen überschreiben Dateien, die schon dort liegen, nicht von selbst.

Die Hilfe antwortet in der Oberflächensprache. Kann das Modell die Sprache nicht, antwortet es auf Englisch. Sie nennt keine Dokumenttitel aus den Anleitungen. Nur eine Websuche zeigt Quellen, und zwar Titel und Adresse. Interne Denkblöcke des Modells erscheinen nicht. Die Hilfe nutzt **keine** MCP-Server und **kein** Knowledge der Graphen.

## Architekt

Eigene Einstellungen des Architekten; das Chat-Modell wählst du im Modul selbst.

- **Websuche:** an/aus, Anbieter und Zugang bzw. SearXNG-Adresse, getrennt vom Hilfe-Chat.
- **Ordnerpfade an Cloud-Modelle:** aus per Vorgabe. Dann sieht ein Cloud-Modell beim Einlesen keine Ordnerpfade; sie bleiben im Netz unverändert.
- **Beispiele:** eigene Netze als Beispiele (nur gültige), Embedding-Anbieter und -Modell (ohne Vorgabe; ohne Modell Stichwortsuche), Status und **Index neu aufbauen**.
- **Begrenzungen:** Werkzeugaufrufe pro Antwort (5–100), Websuchen (0–200) und Hub-Abfragen (0–300) pro Sitzung.

## MCP-Server

Vorlagen (**Rezepte**) für externe Tools. Rezepte sind keine mitgelieferten Programme. Viele brauchen Node/`npx`, Docker oder `uvx` auf dem PC plus einen **Zugang**.

Standard: Server **inaktiv**. Die App startet MCP-Prozesse nicht beim Öffnen, sondern wenn ein Lauf einen verbundenen **MCP-Knoten** braucht.

**Einrichten:** Rezept wählen, Zugänge der passenden Art zuordnen. Excel aktivierst du ohne Ordner; den Ordner setzt du am MCP-Knoten im Editor. Git braucht den Wurzelordner hier. Lokale Dateien im Netz laufen über das Werkzeug **Dateizugriff**, nicht über ein MCP-Rezept. Speichern legt den Server an und aktiviert ihn. **Probe** spricht `tools/list`. „Runtime fehlt“, wenn Node/Docker/`uvx` nicht da ist. Das Setup legt `uvx` neben die App, falls es fehlt.

Was welches Rezept braucht:

| Rezept | Zugang | Sonst |
|--------|--------|--------|
| GitHub | PAT, Art **GitHub** | offizieller Server, Download beim ersten Start |
| GitLab | PAT, Art **GitLab** | lokal `npx` |
| Azure | Token/PAT, Art **Azure** | lokal `npx` |
| Slack | Bot-Token, Art **Slack** | lokal `npx` |
| Notion | Integration-Token, Art **Notion** | lokal `npx` |
| Atlassian | Cloud-Token, Art **Atlassian** | remote |
| Linear | API-Key, Art **Linear** | remote HTTP |
| Context7 | API-Key, Art **Token** | remote HTTP |
| Sentry | Auth-Token, Art **Token** | lokal `npx` |
| Postgres | Verbindungszeichenfolge, Art **Postgres** (nicht die App-SQLite) | lokal `npx` |
| Excel | keiner | Wurzelordner **am MCP-Knoten** im Editor; lokal `npx` |
| Git | keiner | **Wurzelordner** in den Einstellungen; `uvx` aus dem Setup |
| Playwright | keiner | lokal `npx` plus Browser |

Zugänge legst du unter **Zugänge** an, nicht im Rezept-Dialog. Ohne passenden Zugang bleibt der Server ungültig.

Oder **eigener Server** (Befehl, Argumente oder URL). Unbekannte Befehle nur verwenden, wenn du ihnen vertraust.

Löschen entfernt die Server-Konfiguration, nicht Ollama und nicht Zugänge. Im Netz verbindest du den Server über den Palette-Knoten **MCP**, nicht über die Werkzeug-Art.

## Daten

Zeigt den **Datenordner** und den Zustand der Stores: Einstellungen, Hilfe, Workspace, Historie — ohne SQL-Ansicht und ohne Secrets.

Ordner **wechseln** nur, wenn kein Netz startet, läuft oder stoppt. Laufwerks- oder Systemwurzeln sind ungültig. Optional Inhalt in den neuen Ordner kopieren; der alte Ordner bleibt liegen. Liegen im Zielordner schon Daten, kopiert die App nicht darüber, sondern meldet das. Scheitert der Wechsel, bleibt der bisherige Ordner aktiv.

**Portabel** oder ein von außen vorgegebener Ordner: Pfad **schreibgeschützt**.

**Versionen pro Netz:** 5 bis 500 (Default 50). Wird die Zahl gesenkt, räumt das nächste Speichern eines Netzes auf; Version 1, angeheftete und die aktuelle Version bleiben.

**Aufbewahrung der Historie:** 30 / 90 / 365 Tage oder unbegrenzt (Default 90). Die Historie-Seite kann ältere Einträge passend bereinigen.

## Über

UI- und API-Version, grober Ollama-Status, ob Stores erreichbar sind. Keine Geheimnisse, keine internen Dateipfade mit Benutzername in der Fläche, die du teilen würdest.

**App-Log:** Die App schreibt Fehler und Meldungen außerhalb eines Laufs in `agentus.log` (zum Beispiel ein nicht gespeichertes Laufgedächtnis, abgestürzte Werkzeuge, die eigene Ollama-Kopie, MCP-Fehler). Die Datei wechselt bei 5 MB, drei ältere bleiben. Geheimnisse werden maskiert. **Ordner öffnen** zeigt den Ordner im Explorer, ohne den Pfad hier anzuzeigen.
