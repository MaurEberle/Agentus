# Architekt

Der **Architekt** ist ein Chat-Agent, der mit dir ein Netz entwirft: Agenten, Prompts, Modelle und Werkzeuge. Auf Wunsch legt er es an oder ändert ein bestehendes. Er kennt die Knotentypen, Felder und Werkzeuge der installierten App-Version. Der Hilfe-Chatbot erklärt dagegen die App selbst; beide sind getrennt.

## Starten

Der Architekt startet nie von selbst. Im Modul **Architekt** wählst du Anbieter, Zugang (bei Cloud) und Chat-Modell und klickst **Sitzung starten**.

- **Ollama-Modelle** brauchen Werkzeugaufrufe und mindestens 4B Parameter; kleinere oder solche ohne Werkzeuge sind gesperrt. Bis 14B gibt es einen Hinweis.
- **GPU:** Gestartet wird nur, wenn das Modell (und ein lokales Embedding-Modell für die Beispiele) in den freien Grafikspeicher passt. Reichen Grafik- und Arbeitsspeicher zusammen, bietet die App **Trotzdem starten (langsam)** an.
- **Läuft ein Netz**, warnt die App deutlich, bevor sie startet.
- **Hilfe-Chatbot:** Laufen Architekt und Hilfe-Chat beide lokal, pausiert der Hilfe-Chat während der Sitzung. Der Architekt hat Vorrang.
- Solange der Architekt an einer Antwort arbeitet, zeigt der Chat **Denkt nach**, nach ein paar Sekunden mit der verstrichenen Zeit.
- Das **Zahnrad** neben **Sitzung starten** führt zu den Einstellungen des Architekten: Websuche, Beispiele, Ordnerpfade für Cloud-Modelle und Begrenzungen.
- **Sitzung beenden** bricht eine laufende Antwort ab und entlädt das Ollama-Modell. Nach **15 Minuten** ohne Eingabe endet die Sitzung von selbst; Verlauf, Steckbrief und Entwurf bleiben, Fortsetzen startet neu.

## Steckbrief und Entwurf

- **Netz:** Über dem Steckbrief setzt du **Name** und **Beschreibung** des Netzes selbst, auch bevor es einen Entwurf gibt. Der Architekt übernimmt sie; gespeichert wird beim Verlassen des Feldes, Esc verwirft. Setzt du nichts, gibt der Architekt jedem Entwurf selbst einen Namen und eine kurze Beschreibung; ohne beides ist der Entwurf nicht gültig. Liest du ein Netz ein, stehen dort zunächst dessen Name und Beschreibung.
- **Tags:** Unter Name und Beschreibung stehen die Tags des Netzes. Ist das Netz fertig, vergibt der Architekt zwei bis fünf Tags, vorrangig solche, die deine anderen Netze schon tragen, und in derselben Schreibweise; neue nur, wo keiner passt. Ohne Tags schlägt er den Abschluss nicht vor. Über **Tags wählen** öffnest du die Tag-Wolke mit allen Tags deiner Netze: Klicken setzt oder entfernt einen Tag, ein neuer Begriff im Suchfeld wird mit Enter oder **„…“ hinzufügen** angelegt. Das ✕ an einem Tag entfernt ihn. Deine Tags behält der Architekt.
- **Steckbrief:** **Ziel** (mit Eingabe, Ergebnis und Rahmen), Quellen, Modelle und Werkzeuge, jeder Punkt als eigener Eintrag zum Aufklappen. Der Architekt füllt ihn im Gespräch; Ziel und Quellen änderst du mit dem Stift selbst (Strg+Enter speichert). **Modelle** und **Werkzeuge** zeigen als kleine Karten, was der Entwurf nutzt, etwa Modell, lokal oder Cloud, MoE und Kontext, Suchanbieter oder Ordner; beim Überfahren steht, welcher Agent sie nutzt. Diese beiden ändert nur der Architekt. Darunter stehen unter **Prompts** die Prompts des Chefs und der Agenten aus dem Entwurf, formatiert zum Lesen; auch sie änderst du mit dem Stift, und der Architekt arbeitet in seinem nächsten Zug mit deiner Fassung weiter.
- **Entwurf:** rechts als Graph. Das Abzeichen **gültig** oder **N Fehler** zeigt die Prüfung; ein Klick darauf listet Fehler und Hinweise. Fehler korrigiert der Architekt selbst; nach drei vergeblichen Versuchen fragt er dich.
- **Werkzeuge und MCP-Server:** Der Architekt kennt die eingebauten Werkzeuge und die unter **Einstellungen → MCP-Server** eingerichteten Server mit ihren Werkzeugen. Können mehrere Wege dasselbe, fragt er dich vorher, etwa bei Excel: Der MCP-Server Excel schreibt echte .xlsx-Dateien, der Dateizugriff nur Text wie CSV. Einen ausgeschalteten Server musst du erst einschalten. Hängt die Arbeit vom heutigen Datum ab (Reisen, Fristen, aktuelle Preise), bindet er das Werkzeug **Datum/Zeit** an und lässt die Agenten zuerst das Datum bestimmen.
- **Modelle:** Der Architekt trägt den genauen Namen des installierten Modells ein, erkennt MoE-Modelle und stellt Kontextlänge und die Verteilung auf GPU und Arbeitsspeicher so ein wie der Editor. Ein Modell, das nicht installiert ist oder auf mehrere passt, ist ein Fehler im Entwurf.
- **Zugänge:** Der Architekt kennt die Zugänge unter **Einstellungen → Zugänge**, nur mit Name und Art. Passt genau einer, trägt er ihn selbst ein. Er fragt nur bei einer echten Wahl: mehrere passende Zugänge, oder lokales und Cloud-Modell kämen beide in Frage. Fehlt ein Zugang, sagt er, welchen du anlegen musst, oder schlägt eine Lösung ohne vor (lokales Modell, SearXNG). Haben mehrere Zugänge denselben Namen, nimmt der Entwurf den, dessen Art zum Knoten passt; bleibt es offen, nennt die Prüfung alle mit Art und ID. Hat eine Websuche einen Zugang, aber keinen Anbieter, wird der Anbieter aus der Art des Zugangs gesetzt.
- **Ordner:** Ordner für Dateizugriff, Terminal, ZIP und Wissen erfragt der Architekt bei dir, als vollständigen Pfad zu einem Ordner, den es schon gibt. Er erfindet keine Pfade.
- **Sprache:** Chef und Agenten antworten in deiner Sprache, auch mit englischen Prompts. Eine feste Sprache schreibt der Architekt nur dort in einen Prompt, wo ein Ergebnis immer in dieser Sprache sein muss, etwa eine deutsche PDF.
- **Bauanleitungen:** linear, Orchestrator, Wissens-Chat, Router-Triage. Der Architekt liest die passende, bevor er entwirft.

## Netze einlesen

**Netz einlesen …** wählt ein gespeichertes Netz, **zum Ändern** oder **als Vorlage** (dann entsteht am Ende ein neues Netz). Das geht auch in einem leeren Chat, bevor die Sitzung läuft. Bittet der Architekt selbst darum, erscheint über der Eingabe eine Karte; eingelesen wird erst nach deinem Klick.

Beim Ändern zeigt die Vorschau neue Knoten grün und geänderte gelb; **N Änderungen** unter dem Netznamen listet sie auf.

**Cloud-Modelle:** Sie sehen Aufbau und Prompts eines Netzes nur, wenn du es ausdrücklich einliest. Ordnerpfade bleiben ihnen verborgen, außer du erlaubst es unter **Einstellungen → Architekt**.

## Abschließen

Ist der Entwurf gültig, schlägt der Architekt den Abschluss vor, oder du klickst **Abschließen …**. Der Abschlussdialog zeigt Zusammenfassung, Aufbau, bei Änderungen die Unterschiede zur gespeicherten Version und riskante Bausteine (Terminal ohne Einschränkung, Dateizugriff mit Löschen, HTTP mit Zugang).

Optionen: **Als aktiv setzen**, **Prompts in die Bibliothek übernehmen** (aus per Vorgabe), **Danach im Editor öffnen**. Gespeichert wird erst mit **Anlegen** bzw. **Änderungen übernehmen**, und zwar als neue Version mit Quelle „Architekt“.

- **Läuft das Netz**, wird nicht übernommen.
- **Wurde das Netz seit dem Einlesen woanders gespeichert**, meldet der Dialog das: **Neu einlesen** verwirft den Entwurf, **Trotzdem übernehmen** legt ihn als neue Version obenauf.
- **Zurück zum Stand davor:** Jede Übernahme ist eine eigene Version. Den Stand davor holst du im Editor unter **Versionen** zurück.

## Recherche

- **Websuche:** eigene Einstellungen unter **Einstellungen → Architekt**, getrennt vom Hilfe-Chat; aus per Vorgabe.
- **Hugging Face:** Der Architekt sucht passende GGUF-Modelle und liest Quants, Größen und Lizenz. Herunterladen musst du selbst unter **Modelle → Hub**.
- **Begrenzungen:** Werkzeugaufrufe pro Antwort, Websuchen und Hub-Abfragen pro Sitzung. 0 schaltet Websuche bzw. Hub-Suche ab.

## Beispiele

Der Architekt sucht Beispielnetze, die zum Steckbrief passen. Mitgelieferte Beispiele kommen mit einem späteren Update. **Eigene Netze als Beispiele nutzen** (Einstellungen → Architekt) nimmt nur gültige Netze; Cloud-Modelle sehen dabei keine Prompts. Ohne Embedding-Modell sucht der Architekt über Stichworte.

## Sitzungen

Links stehen die Sitzungen mit Verlauf, Steckbrief und Entwurf. **Neu** öffnet einen leeren Chat: Läuft gerade eine Sitzung, startet die neue sofort mit demselben Modell, das geladen bleibt; sonst wählst du ein Modell und startest. Das **Download-Symbol** exportiert eine Sitzung als Markdown, der **Papierkorb** löscht sie; angelegte Netze bleiben.
