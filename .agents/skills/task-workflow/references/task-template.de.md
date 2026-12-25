# Vorlagen für Task-Dokumente (deutsche Übersetzung)

Nur zum Lesen und Verstehen. Task-Dokumente werden auf Englisch nach [`task-template.md`](./task-template.md) geschrieben. Bei Abweichungen gilt die englische Fassung. Beide Dateien immer zusammen ändern.

Ablage: `.agents/tasks/<kebab-case-name>.md`. Jedes Paket muss ohne den Chatverlauf verständlich sein.

## Kurzform (eine oder zwei Dateien, kein neues Verhalten zu entwerfen)

```markdown
# AI-Task (Kurzform): <Titel>

- **Status:** offen | läuft | erledigt
- **Ziel:** <was und warum, 1 bis 2 Sätze>
- **Dateien:** <Pfade>
- **Änderung:** <genau, mit alten und neuen Werten>
- **Rollen:** <nur die nötigen, z. B. developer → tester → deployment>
- **Übersprungen:** <Rolle: Grund>
- **Prüfbefehl:** `<Befehl>` → <erwartetes Ergebnis>
- **Rollback:** <Schritt>

## Fortschritt

| Rolle | Status | Loops | Ergebnis |
|---|---|---|---|

- [ ] <Akzeptanzkriterium>
```

## Vollständige Form

```markdown
# AI-Task: <Titel>

> Umsetzung nach dem Skill `task-workflow`. Dieses Dokument ist die einzige Spezifikation.

## 1. Ziel und Entscheidungen
<Ziel, dann Tabelle: Thema | Entscheidung des Nutzers>

## 2. Fortschritt (pflegt nur der Orchestrator)
| # | Paket | Rolle | Status | Loops (max. 3) | Ergebnis / offene Frage | Datum |
|---|---|---|---|---|---|---|
| 1 | Tests zuerst | tester | offen | 0/3 | | |
| 2 | Umsetzung | developer | offen | 0/3 | | |
| 3 | Prüfung | tester | offen | 0/3 | | |
| 4 | Doku und Memory-Liste | documentation | offen | 0/3 | | |
| 5 | Memory schreiben (Freigabe 1) | documentation | offen | 0/3 | | |
| 6 | Deployment und Commit (Freigabe 2) | deployment | offen | 0/3 | | |

Status: offen, läuft, DONE, FAILED, BLOCKED, SKIPPED (mit Grund), wartet auf Freigabe

## 3. Spezifikation
<Verhalten, Inputs, Zustände, bekannte Fallen. In Unterabschnitte teilen, damit jedes Paket nur seine Zeilen braucht>

## 4. Testmatrix
<bestehende Szenarien, die sich ändern, und neue Fälle>

## 5. Pakete
### Paket n: <Name>
- **Rolle:**
- **Lesen:** <Abschnitte dieses Dokuments, weitere Dateien>
- **Dateien:** <was geändert werden darf>
- **Prüfbefehl:** `<Befehl>` → <erwartetes Ergebnis>
- **Fertig, wenn:**

## 6. Deployment und Rollback
<Vorbedingungen, Sicherung, Schritte, Prüfung live, genaue Rollback-Schritte, Commit-Nachricht>

## 7. Nicht enthalten

## 8. Akzeptanzkriterien
- [ ] ...
- [ ] Kosten mit `tools/session_cost.ps1` gemessen: <Orchestrator-Kontext, Web-Aufrufe>
```
