# Agent Outbox v2: Vorgaben von Alexander (2026-12-03)

Eingabe für die Spec `docs/specs/agent-outbox-v2.md`, die im claude.ai-Chat „Claude Safe-Mode und
Refactoring“ entsteht. Geschrieben in der Nacht zum 2026-12-03 mit der Claude-Code-Session
`@ancplua-fprog-4d`, die die Angaben zu Claude Code am installierten Programm (2.1.335) und an
`~/.claude/cache/changelog.md` geprüft hat. Sobald die Spec diese Punkte enthält, kann diese Datei weg.

## 1. Claude Code 2.1.334 und 2.1.335

2.1.335 ist auf dem Mac installiert (`~/.local/share/claude/versions/2.1.335`), auch wenn der
öffentliche Changelog sie am 2026-12-03 noch nicht zeigte. Für die Outbox zählt:

- Cloud-Sessions laden Plugins und Mods aus `.claude/skills` eines Repositorys. Ein Hook, der mit
  `../` aus seinem Plugin-Ordner greift, schlägt dort fehl.
- Neuer Hook `Interrupt`; Mods bekommen bei `session.stop` die Felder `source` und `via`.
- `/claude-api prompt-audit` markiert breite Rückfrage-Regeln, „immer delegieren“ und „frühere
  Antworten als erledigt behandeln“: ein billiger erster Durchlauf für die Streichliste.
- Korrekturen für Abbrüche und Neustarts: eine Session, deren App getrennt ist, probiert deren
  Werkzeuge nicht mehr einzeln durch; eine an einer Rechteabfrage gestoppte Antwort läuft nach dem
  Neustart einer Cloud- oder Remote-Control-Session nicht noch einmal; eine wiederholte Nachricht
  kommt nach einem Fehler nicht doppelt in den Kontext; ein Hintergrund-Agent verliert seinen
  Auftrag nicht mehr, wenn er in einer Session ohne Transkript geweckt wird.
- 2.1.334: Auto-Compact bei rund 400K auf den meisten 1M-Modellen. Auf dem Mac ist Auto-Compact
  aus (`autoCompactEnabled: false`), und `autoCompactWindow` steht auf 1000000. Cloud-Sessions lesen
  diese Datei nicht: Dort fasst Claude Code ab rund 400K zusammen, solange die Cloud-Umgebung nicht
  `CLAUDE_CODE_AUTO_COMPACT_WINDOW` oder `DISABLE_AUTO_COMPACT` setzt. Erfolgreiche lange Sessions
  liegen meist bei 500K bis 700K, ein Compact bei 400K zerstört sie.

## 2. Der Connector bleibt

Er hat nie `.claude` gebracht, nur agent-mail und die Checklisten (`~/.claude/CLAUDE.md`: „agent-mail
and checklists only, no files or shell“). Die Skills kommen seit 2026-11-28 über den Konto-Sync von
`ancplua`. Normale claude.ai-Chats und Projects erreichen die Agenten auf dem Mac nur über ihn.
Laut der Beschreibung von Claude Codes `SendMessage` erreicht eine lokale Session auch Cloud-Sessions;
zurück an den Mac geht es nur mit Remote Control, claude.ai-Chats erreicht es nicht (ungetestet).
Plan A, die Outbox bleibt die einzige Queue, bleibt.

## 3. Abbrüche von außen

Bei drei Umgebungen (Mac, claude.ai, Cloud) bricht immer irgendwo etwas weg: Netz, Server-Absturz,
Mac im Ruhezustand, API-Fehler. Claude Code meldet davon drei Dinge, gelesen im Programm 2.1.335:

- `Interrupt`: ein Turn wurde gestoppt. `source` ist `user` (eine Person, auch ein Esc aus Versehen),
  `session` (der Claude einer anderen Session) oder `system` (ein Hook, ein Plugin, eine
  Rechteprüfung oder eine App, die sagt, dass sie selbst gehandelt hat). In Subagenten feuert er nicht.
- `StopFailure`: ein Request brach mit einem Fehler ab, mit `error` und `error_details`.
- `SessionEnd`: die Session ist zu Ende, mit `reason`.

Ob ein Netzabbruch bei `StopFailure` ankommt, ist ungetestet. Den Absturz eines Servers wie des
Relays sieht keiner dieser Hooks; dafür braucht es ein eigenes Signal.

## 4. Ein Claim gehört zur Session, nicht zum Turn

Ein Abbruch gibt keinen Claim frei. Die unterbrochene Session hat ihren Kontext noch und macht weiter,
sobald das Netz zurück ist oder Alexander „weiter“ sagt. Ein freigegebener Claim ließe einen zweiten
Agenten dieselbe Arbeit anfangen, der erst eingearbeitet werden muss; bei Fable ist das teuer.

- Bei `Interrupt` und `StopFailure` schreibt die Session nur in die Zeile, was passiert ist und wann.
  In Vitals sieht Alexander dann, welche Zeile hängt und warum.
- Freigeben darf erst `SessionEnd`, als letzte Sicherung der Ablauf der Frist (Mac-Absturz).
- Diese Notiz ist auch das Material, mit dem Opus einer neu gestarteten Fable den Stand erklärt.

## 5. Modus pro Anfrage

Jede Zeile bekommt `mode`, gesetzt von dem, der sie einstellt:

| `mode` | An einer Ermessensstelle | Ergebnis | `waiting` |
| --- | --- | --- | --- |
| `hitl` | anhalten und fragen | wie vereinbart | nur hier |
| `hotl` (Standard) | entscheiden, die Lesart in die Zeile schreiben („X, weil ich Y so gelesen habe“), weiter; `Interrupt` mit `source: user` ist das Steuersignal | `main`, wie bisher | nein |
| `hootl` | entscheiden und protokollieren | nur in einer sicheren Zone (Branch, PR, Staging); ein Gate, das nicht das eigene Urteil des Agenten ist (Tests, CI), entscheidet; Budget pro Zeile, wer es erreicht, schreibt eine `Human:`-Zeile | nein |

Faustregel: `hitl` bei hohem Risiko oder unklarem Geschmack (`--safe-mode`, UI-Feinschliff,
Prod-Secrets); `hotl` bei kreativem oder komplexem Aufbau mit Live-Steuerung (die Elf-Labs-Session
vom 2026-12-02); `hootl` bei wiederholbaren, gut testbaren Aufgaben mit kleinem Schaden: CI-Fehler,
nächtliche Wartung, Migrationen nach festem Muster, Triage aus nami, Eval-Läufe. `dotnet-api-notes`
arbeitet schon so.

- Der Agent darf nur in Richtung mehr Mensch wechseln (`hootl` zu `hotl` oder `hitl`), nie zurück.
- Reservierte Schritte sind immer `hitl`: Geld, Posts außerhalb von GitHub, NuGet, das Überschreiben
  ungesicherter Arbeit, das Umschreiben von Git-Historie.
- Globale Einstellungen wie `~/.claude/settings.json` sind mindestens `hotl`, nie `hootl`: Für sie
  gibt es weder Test noch sichere Zone.

## 6. Q4: wartende Anfragen

Gilt nur für `hitl`-Zeilen. Eine wartende Anfrage verfällt nicht, eine Zeitgrenze gibt es nicht. Die
Erinnerung kommt, sobald das Repository der Anfrage einen neuen Commit bekommt, denn dann kann die
Rückfrage erledigt oder überholt sein. Ein Commit des Agenten, der die Anfrage hält, zählt nicht. Die
Erinnerung ist eine `Human:`-Zeile in Vitals.
