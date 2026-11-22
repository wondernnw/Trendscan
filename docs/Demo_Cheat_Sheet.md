# TrendScan-Demo – Spickzettel (Di, 24.11.)

**Ziel:** dem Team zeigen, wie TrendScan das Trend Scouting unterstützt, und Feedback einholen. Etwa 15 Minuten plus Fragen.

---

## Vor der Sitzung (Di, ca. 12:00)

- [ ] Die Sammlung um 09:00 ist heute gelaufen. Prüfen: Die Fundliste in der App zeigt Artikel von heute.
- [ ] App neu starten: `streamlit run app.py`
- [ ] **Trend Scouting** → *Create a report for a special period*
  - Zeitraum: **18.11.2026 – 24.11.2026**
  - **Send by email: aus**
  - Dauert etwa 1 Minute, inklusive Selbstprüfung.
- [ ] **Quellenscanning** → *Create a report for a special period*
  - Zeitraum: **01.11.2026 – 24.11.2026**
  - Send by email: aus
- [ ] Beide Berichte überfliegen. Je Bericht **ein** starkes Beispiel zum Zeigen auswählen (ein Trendsignal, eine neue Ausgabe).
- [ ] Die Suche einmal mit einem Begriff ausprobieren, der sicher im Bericht steht (z. B. *Tokenisierung*).
- [ ] Andere Fenster schließen, die Seitenleiste offen lassen. **Admin nur öffnen, wenn jemand fragt.**

---

## Ablauf

### 1. Warum (1 Min.)
- Scouting heißt heute: viele Quellen, Handarbeit, und man übersieht leicht etwas.
- TrendScan sammelt täglich, gleicht jeden Fund mit **unserem Trendradar** ab und schreibt zwei Berichte.
- **Es unterstützt die Entdeckung und ersetzt nicht das Urteil.** Was ein Trend wird, entscheidet das Team.

### 2. Zwei Funktionen (2 Min.) → Seitenleiste, *Function*
| | **Trend Scouting** | **Quellenscanning** |
|---|---|---|
| Frage | Was bewegt sich diese Woche in der Technologie? | Haben unsere Quellen etwas Neues veröffentlicht? |
| Grundlage | Nachrichtenportale aus unserem Portfolio + Websuche (Bing News, 84 Qualitätsseiten) | Berichte, Radare, Journals und Institutionen aus unserem Portfolio |
| Bericht | wöchentlich, freitags 12:00 | monatlich, am 1. um 12:00 |

- Eine stille **Sammlung jeden Tag um 09:00** bedient beide Funktionen.
- **⏰ Schedules** kurz zeigen. *Nichts speichern.*
- Quellenliste: `Quellenportfolio_Tech_Trend_Scouting.md` mit **32 Quellen**; die Spalte *Funktion* zeigt, in welchen Bericht jede Quelle einfließt.

### 3. Trend-Scouting-Bericht (5 Min.) → **📄 Report**
1. **Executive Summary** und **Auf einen Blick** (Anzahl je Themenfeld).
2. **Wichtigste Technologieentwicklungen**: Fakten, Einschätzung und Reifegrad stehen getrennt.
3. **Mögliche Trendsignale (zu prüfen)** ← *der Kern*
   - „Kein Bezug zu bestehenden Radartrends“ = ein Thema, das noch nicht auf dem Radar steht.
   - „Teilaspekt von …“ = ein neuer Aspekt eines bestehenden Trends.
4. **Empfehlungen**: *Vertiefen / Fürs Trendradar prüfen / Beobachten*.
5. Auf eine Quellenangabe **[n]** klicken; sie öffnet die Originalquelle.
6. Erwähnen, nicht öffnen: Der **Technische Anhang** am Ende zeigt Methode, Suchprotokoll und Selbstprüfung.

**Selbstprüfung in einem Satz:** Vor dem Bericht sucht Gemini nach wichtigen Entwicklungen der Woche, die noch fehlen, und TrendScan sucht gezielt danach.

### 4. Quellenscanning-Bericht (3 Min.) → *Function* umschalten
1. **Auf einen Blick**: neue Veröffentlichungen, neue Ausgaben, nicht erreichbare Quellen.
2. **Neue Veröffentlichungen**: das Wichtigste zuerst; alles Weitere nach Quelle zugeklappt.
3. „Keine neue Ausgabe (seltener Takt, erwartbar)“: Eine ruhige Quelle ist keine Lücke, denn viele erscheinen nur jährlich.
4. **Scanabdeckung → Bitte manuell prüfen**: 5 Websites sperren automatische Zugriffe (IMF, WEF, …). Sie stehen mit Link zur manuellen Prüfung im Bericht.

### 5. Funde und Verlauf (2 Min.)
- **🔎 Findings**: Filter nach Zeitraum, Themenfeld und Relevanz (Finanzmärkte / Zentralbanken); die Reiter zeigen Trendsignale und alle Funde. Download als **.csv** für Excel.
- **Ältere Berichte:** erst Jahr, dann Bericht wählen. **🔍 Search in all reports** findet ein Thema in allen Berichten.

### 6. Feedback einholen (2 Min.)
- Sind die Trendsignale nützlich? Zu viele, zu wenige?
- Fehlen Quellen, oder können wir welche weglassen?
- Wer soll die Berichte per E-Mail bekommen?

---

## Mögliche Fragen – kurze Antworten

| Frage | Antwort |
|---|---|
| Was geht an Gemini? | Nur öffentliche Artikel und die **Namen und Kurzbeschreibungen** der Trends. Keine internen Notizen. Kostenloses Kontingent. |
| Wie verlässlich ist die Einordnung? | Sie ist eine erste Sortierung, kein Urteil. Sie beruht auf Titel und Teaser. „Warum wichtig“ ist als Einschätzung gekennzeichnet, und die verlinkte Quelle ist immer zum Prüfen da. |
| Warum Bing und nicht Google? | Google erlaubt keine automatisierte Suche (robots.txt und Nutzungsbedingungen). Bing News bietet einen RSS-Feed, der für Programme gedacht ist. |
| Was, wenn der Laptop um 09:00 aus ist? | Die Sammlung wird beim nächsten Anmelden nachgeholt. Die Feeds behalten ihre neuesten Einträge, es geht nichts verloren. |
| Können wir Quellen ergänzen? | Ja. Erst in die Quellenliste eintragen (mit *Funktion*), dann in die Konfiguration. |
| Warum steht bei manchen Quellen „manuell prüfen“? | Diese Websites sperren automatische Zugriffe, und TrendScan respektiert das. |
| Ersetzt das unser Scouting? | Nein. Es übernimmt das Routine-Lesen, damit das Team mehr Zeit für die Bewertung hat. |

---

## Wenn etwas schiefgeht
- **Gemini pausiert oder antwortet nicht**, während ein Bericht erstellt wird: die mittags vorbereiteten Berichte zeigen; genau dafür sind sie da.
- **Die App zeigt einen alten Stand:** den Browser-Tab neu laden oder `streamlit run app.py` neu starten.
- **Jemand möchte einen Bericht live sehen:** Ein Sonderzeitraum dauert etwa 1 Minute. *Send by email* **aus** lassen.

## Nach der Demo
- Optional: die Demo-Berichte über ⚙️ Admin → *Delete a report* löschen. Die Funde bleiben erhalten.
- Die regulären Berichte kommen automatisch: **Trend Scouting am Fr, 27.11., Quellenscanning am 1.12.**
