# TrendScan-Demo – Spickzettel (Di, 24.11.)

**Ziel:** dem Team zeigen, wie TrendScan das Trend Scouting unterstützt, und Feedback einholen. Etwa 15 Minuten plus Fragen.

---

## Vorbereitung

**Mo, 23.11. abends**
- [ ] Mac **ans Netzteil** und über Nacht nicht zuklappen. Auf Akku schläft der Mac ein, und die Sammlung um 09:00 dauert dann Stunden statt etwa 10 Minuten.

**Di, 24.11., ca. 12:00**
- [ ] App neu starten: `streamlit run app.py`
- [ ] **Statusleiste** oben auf der Startseite prüfen: *Today's collection* zeigt **✅ Completed**.
  - Zeigt sie **⏳ Not yet run**: Der Sonderbericht im nächsten Schritt sammelt vorher selbst. Er dauert dann 3–8 Minuten statt 1 Minute.
- [ ] **Trend Scouting** → *Create a report for a special period*
  - Zeitraum: **18.11.2026 – 24.11.2026**
  - **Send by email: aus**
  - Dauert etwa 1 Minute, inklusive Selbstprüfung.
- [ ] **Quellenscanning** → *Create a report for a special period*
  - Zeitraum: **01.11.2026 – 24.11.2026**
  - Send by email: aus
- [ ] Beide Berichte überfliegen und je **ein** starkes Beispiel zum Zeigen auswählen:
  - Trend Scouting: eine Karte mit **Vertiefen**-Frage; falls vorhanden, ein 🌱 Trendsignal.
  - Quellenscanning: eine Veröffentlichung unter **Lesenswert**.
- [ ] Bei einem Bericht **⬇️ Report (.html)** herunterladen und im Browser öffnen. So sieht der E-Mail-Anhang aus.
- [ ] Die Suche einmal mit einem Begriff ausprobieren, der sicher im Bericht steht (z. B. *Tokenisierung*).
- [ ] Andere Fenster schließen, die Seitenleiste offen lassen. **Admin nur öffnen, wenn jemand fragt.**

---

## Ablauf

### 1. Warum (1 Min.)
- Scouting heißt heute: viele Quellen, Handarbeit, und man übersieht leicht etwas.
- TrendScan sammelt täglich, gleicht jeden Fund mit **unserem Trendradar** ab und schreibt zwei Berichte.
- **Es unterstützt die Entdeckung und ersetzt nicht das Urteil.** Was ein Trend wird, entscheidet das Team.

### 2. Zwei Funktionen und der tägliche Ablauf (2 Min.) → Startseite
| | **Trend Scouting** | **Quellenscanning** |
|---|---|---|
| Frage | Was bewegt sich diese Woche in der Technologie? | Haben unsere Quellen etwas Neues veröffentlicht? |
| Grundlage | Täglich aktualisierte Nachrichtenquellen aus unserem Portfolio + Websuche (Bing News, 84 Qualitätsseiten) | Berichte, Radare, Journals und Institutionen aus unserem Portfolio |
| Bericht | wöchentlich, freitags 12:00 | monatlich, am 1. um 12:00 |

- **Statusleiste** oben zeigen: Ist die Sammlung heute gelaufen? Wie viele neue Funde kamen dazu? Wann kommt der nächste Bericht?
- **ℹ️ How TrendScan works** aufklappen. Vier Schritte: **Sammeln** (täglich 09:00, für beide Funktionen) → **Einordnen** (Gemini) → **Bericht** (per E-Mail) → **Das Team entscheidet**.
- Quellenliste `Quellenportfolio_Tech_Trend_Scouting.md`: **32 Quellen**; ganz oben die **Übersicht nach Funktion**. Regel: täglich aktualisierte Quellen gehören ins Trend Scouting, seltener erscheinende ins Quellenscanning.

### 3. Trend-Scouting-Bericht (5 Min.) → **📄 Report**
1. **Executive Summary** und **Auf einen Blick**: relevante Funde, mögliche Trendsignale, Themen zum Vertiefen, Anzahl je Themenfeld.
2. **Trends und Entwicklungen** ← *der Kern*. Jedes Thema steht **genau einmal**, als Karte:
   - *Was ist passiert* (Fakten mit Quellen)
   - *Warum wichtig* (Einschätzung)
   - *Bezug zum Trend*
   - *Umsetzungsstand* (Forschung, Ankündigung, Pilot, produktive Anwendung)
   - *Branchen-Relevanz* für Finanzmärkte und Zentralbanken
   - wo es sich lohnt: eine **konkrete Frage zum Vertiefen**
3. Zwei Gruppen:
   - **Mögliche Trendsignale – zur Diskussion im Team**: nur **🌱 völlig neue Themen**, ohne Bezug zu bestehenden Radartrends. Steht dort „(0)“, war in dieser Woche nichts wirklich Neues dabei. Das ist ein Ergebnis und kein Fehler.
   - **Entwicklungen in bestehenden Radartrends**: was sich in unseren Trends tut, einschließlich **🌿 Teiltrend** (neuer Aspekt eines Radartrends) und **🌳 Obertrend** (verbindet mehrere Radartrends).
4. **Trend News der Woche**: 1–3 kurze Texte zur internen Veröffentlichung, nur zu Themen mit Funden von mindestens zwei verschiedenen Quellen. Vor dem Veröffentlichen kurz prüfen; Download über **⬇️ Trend News (.md)**.
5. **Buzzwords**: neue Begriffe; Marketing-Begriffe sind markiert.
6. Auf eine Quellenangabe **[n]** klicken: Sie öffnet die Originalquelle.
7. Erwähnen, nicht öffnen: Der **Technische Anhang** am Ende zeigt Methode, Suchprotokoll und Selbstprüfung.

**Selbstprüfung in einem Satz:** Vor dem Bericht fragt TrendScan Gemini, welche wichtigen Entwicklungen der Woche noch fehlen, und sucht gezielt danach.

### 4. Quellenscanning-Bericht (3 Min.) → *Function* umschalten
1. **Auf einen Blick**: neue relevante Veröffentlichungen, neue Ausgaben, mögliche Trendsignale, Anzahl mit Vertiefungsempfehlung.
2. **Lesenswert – Vertiefung empfohlen**: die wenigen Veröffentlichungen, die sich zum genauen Lesen lohnen, jeweils mit einem **konkreten Hinweis, was man vertiefen sollte**.
3. **Weitere relevante Veröffentlichungen**: alle übrigen, jede genau einmal und **zugeklappt**. Die Titelzeile ist sichtbar, ein Klick öffnet die Karte mit *Worum es geht*, *Warum interessant* und *Bezug zum Trend*.
4. **Lesetipp des Monats**: Review von 1–2 lesenswerten Publikationen, aus dem Volltext geschrieben (Kernaussagen, Was ist neu, Grenzen). Ist eine PDF nicht lesbar, steht das dort.
5. **Scanabdeckung**: Sind alle Quellen erreichbar? **Bitte manuell prüfen**: 5 Websites sperren automatische Zugriffe (IMF, WEF, …) und stehen mit Link im Bericht. Ist eine Quelle auffällig lange still, wird sie ebenfalls genannt.

### 5. E-Mail, Funde und Verlauf (2 Min.)
- **E-Mail:** Sie enthält den Kurzüberblick mit drei Kennzahlen. Der vollständige Bericht hängt als **PDF** an (öffnet sich in jeder Mail-Vorschau) und als **HTML-Seite** mit aufklappbaren Abschnitten (öffnet sich per Doppelklick im Browser, auch ohne TrendScan). In Gmail zeigt die Vorschau HTML nur als Quelltext: dort den HTML-Anhang erst herunterladen.
- **🔎 Findings**: Filter nach Zeitraum (Standard: letzte 7 Tage), Themenfeld und Text.
  - Alle Reiter zeigen dieselbe Karte wie der Quellenscanning-Bericht: oben Quelle, Datum und *Worum es geht*; darunter **🤖 Gemini's classification** mit Sektoren, Bezug zum Trend, Neuheitsgrad (🔥 1–3), Warum interessant, Umsetzungsstand, Quellentyp und Branchen-Relevanz. Die Bewertung macht das Team.
  - **🗞 Recent findings**: die relevanten Funde, neueste zuerst.
  - **🗂 All**: alle Funde, auch die als nicht relevant eingestuften; Gruppen per Klick ein- und ausblenden.
  - **🔗 By radar trend**: die relevanten Funde nach Radartrend, nur Trends mit Funden von mindestens zwei verschiedenen Quellen.
  - Die Fundliste gibt es beim Bericht als **.csv** für Excel.
- **Ältere Berichte:** erst Jahr, dann Bericht wählen. **🔍 Search in all reports** findet ein Thema in allen Berichten.

### 6. Feedback einholen (2 Min.)
- Sind die Karten verständlich? Fehlt etwas, oder ist etwas zu viel?
- Sind die Vertiefungsfragen hilfreich?
- Fehlen Quellen, oder können wir welche weglassen?
- Wer soll die Berichte per E-Mail bekommen?

---

## Mögliche Fragen – kurze Antworten

| Frage | Antwort |
|---|---|
| Was geht an Gemini? | Nur öffentliche Artikel und die **Namen und Kurzbeschreibungen** der Trends. Keine internen Notizen. Kostenloses Kontingent. |
| Wie verlässlich ist die Einordnung? | Sie ist eine erste Sortierung, kein Urteil. Sie beruht auf Titel und Teaser. „Warum wichtig“ ist als Einschätzung gekennzeichnet, und die verlinkte Quelle ist immer zum Prüfen da. |
| Warum gibt es (fast) keine Trendsignale? | Als Trendsignal zählt nur ein **völlig neues Thema** ohne Bezug zum Radar. Teiltrends und Obertrends stehen bei den Entwicklungen. Die Regel ist bewusst streng. Außerdem sammeln wir für die Demo erst seit dem 21.11. |
| Was heißt Teiltrend, was Obertrend? | 🌿 **Teiltrend**: ein neuer Aspekt eines Radartrends (z. B. Agentic Payments → KI-Agenten). 🌳 **Obertrend**: ein Thema, das mehrere Radartrends verbindet (z. B. tokenisierte Einlagen → DLT und Open Finance). |
| Warum stehen Fachbegriffe auf Englisch? | Absicht: Begriffe wie *Decision Intelligence* oder *Photonic Computing* bleiben so, wie sie in der Fachwelt und in unserem Radar heißen. |
| Warum Bing und nicht Google? | Google erlaubt keine automatisierte Suche (robots.txt und Nutzungsbedingungen). Bing News bietet einen RSS-Feed, der für Programme gedacht ist. |
| Was, wenn der Laptop um 09:00 aus ist? | Die Sammlung wird beim nächsten Anmelden nachgeholt. Die Feeds behalten ihre neuesten Einträge, es geht nichts verloren. Die Statusleiste zeigt, ob die Sammlung heute gelaufen ist. |
| Können wir Quellen ergänzen? | Ja. Erst in die Quellenliste eintragen (mit *Funktion*), dann in die Konfiguration. Ein Test prüft, dass beides übereinstimmt. |
| Warum steht bei manchen Quellen „manuell prüfen“? | Diese Websites sperren automatische Zugriffe, und TrendScan respektiert das. |
| Ersetzt das unser Scouting? | Nein. Es übernimmt das Routine-Lesen, damit das Team mehr Zeit für die Bewertung hat. |

---

## Wenn etwas schiefgeht
- **Gemini pausiert oder antwortet nicht**, während ein Bericht erstellt wird: die mittags vorbereiteten Berichte zeigen; genau dafür sind sie da.
- **Die Statusleiste zeigt ⚠️ „Took long“:** Der Mac hat während der Sammlung geschlafen. Die Funde sind trotzdem vollständig.
- **Die App zeigt einen alten Stand:** den Browser-Tab neu laden oder `streamlit run app.py` neu starten.
- **Jemand möchte einen Bericht live sehen:** Ein Sonderzeitraum dauert etwa 1 Minute. *Send by email* **aus** lassen.

## Nach der Demo
- Optional: die Demo-Berichte über ⚙️ Admin → *Delete a report* löschen. Die Funde bleiben erhalten.
- Die regulären Berichte kommen automatisch: **Trend Scouting am Fr, 27.11., Quellenscanning am 1.12.**
- Mac freitags und am 1. von 12:00 bis etwa 13:45 am Netz lassen: Ist Gemini um 12:00 überlastet, versucht TrendScan es nach 30 und nach weiteren 60 Minuten erneut und verschickt den Bericht erst dann.
