# eBay.de Apple-Schnäppchen-Scanner: Einrichtung

**So funktioniert es:** Alle 30 Minuten durchsucht ein Programm auf GitHub (kostenlos, läuft ohne deinen Computer) alle eBay.de-Auktionen für **iPhone, iPad, MacBook und Apple Watch**. Für jede Auktion wird das genaue Modell erkannt (z. B. „iPhone 15 Pro 256GB“) und mit den aktuellen Sofortkauf-Preisen desselben Modells verglichen. Lohnt sich der Kauf, bekommst du **ca. 45–75 Minuten vor Auktionsende** eine Nachricht aufs Handy:

```
🔥 JETZT BIETEN – endet gleich!
📱 iPhone 15 Pro 256GB  ·  🟢🟢 Sehr gut
Apple iPhone 15 Pro 256GB Titan Natur – sehr guter Zustand

💶 Aktuell: 455,00 € (12 Gebote) + 6,99 € Versand
⏰ Endet: Do 10.12. 13:20 Uhr (in 50 Min)
🏷 Zustand: Gebraucht

📊 Wiederverkauf: ~638 €  (Spanne 619 €–699 €, 7 Vergleichsangebote)
💰 Gewinn beim aktuellen Preis: +138 € (30 %)
🎯 Max. Gebot (≥ 50 € / 15 % Gewinn): 515 €

👤 verkaeufer1 (99.5 %, 250 Bewertungen)
🔢 Artikelnr.: 100000000001
[ 🛒 Auf eBay öffnen ]
```

**Dein Ablauf:** Nachricht kommt → auf „Auf eBay öffnen“ tippen → Fotos und Beschreibung kurz prüfen → das **Max. Gebot** als Höchstgebot eintragen. Fertig.

Einrichtung: einmalig ca. 30 Minuten. Du brauchst 3 kostenlose Konten.

---

## Schritt 1: eBay-Entwicklerzugang (API-Schlüssel)

1. Registrieren: **https://developer.ebay.com/signin?tab=register**
   Kontotyp „Individual“ (Privatperson). Die Freischaltung kann bis zu einem Werktag dauern, eine Bestätigung kommt per Mail.
2. Danach einloggen und hier die Schlüssel anlegen: **https://developer.ebay.com/my/keys**
   - Einen beliebigen Namen eingeben, z. B. `apple-deals`.
   - In der Spalte **Production** auf **„Create a keyset“** klicken.
3. eBay fragt jetzt nach „Marketplace Account Deletion“-Benachrichtigungen. Wähle die Ausnahme:
   **„Not persisting eBay data“** bzw. „I do not persist eBay user data“ (Ausnahme beantragen) und bestätige. Das stimmt hier, denn der Scanner speichert keine Nutzerdaten.
4. Notiere dir aus dem **Production**-Keyset:
   - **App ID (Client ID)** → wird `EBAY_CLIENT_ID`
   - **Cert ID (Client Secret)** → wird `EBAY_CLIENT_SECRET`

> Nicht die „Sandbox“-Schlüssel nehmen, die liefern nur Testdaten.

## Schritt 2: Telegram-Bot (für die Benachrichtigungen)

1. Telegram aufs Handy installieren, falls noch nicht vorhanden.
2. In Telegram **@BotFather** suchen → `/newbot` senden → einen Namen und einen Benutzernamen vergeben (muss auf `bot` enden, z. B. `meine_apple_deals_bot`).
3. BotFather schickt dir einen **Token** (z. B. `7123456789:AAH...`) → wird `TELEGRAM_BOT_TOKEN`
4. Öffne deinen neuen Bot in Telegram und schreib ihm `/start`.
5. Im Browser aufrufen (Token einsetzen):
   `https://api.telegram.org/bot<DEIN_TOKEN>/getUpdates`
   Dort steht `"chat":{"id":123456789,...`. Diese Zahl ist deine **Chat-ID** → wird `TELEGRAM_CHAT_ID`

## Schritt 3: GitHub (hier läuft der Scanner automatisch)

1. Konto erstellen: **https://github.com/signup**
2. Neues Repository anlegen: **https://github.com/new**
   Name z. B. `apple-deals`, **Private** auswählen → „Create repository“.
3. Dateien hochladen: auf der Repository-Seite **„uploading an existing file“** anklicken, dann den **Inhalt** des entpackten ZIP-Ordners (inklusive `.github`-Ordner) hineinziehen → „Commit changes“.
   *Tipp:* Wird der Ordner `.github` beim Hochladen ausgeblendet (versteckter Ordner), sag mir Bescheid. Ich kann das Repository auch direkt für dich befüllen.
4. Zugangsdaten hinterlegen: Repository → **Settings → Secrets and variables → Actions → „New repository secret“**. Lege vier Secrets an:

   | Name | Wert |
   |---|---|
   | `EBAY_CLIENT_ID` | App ID aus Schritt 1 |
   | `EBAY_CLIENT_SECRET` | Cert ID aus Schritt 1 |
   | `TELEGRAM_BOT_TOKEN` | Token aus Schritt 2 |
   | `TELEGRAM_CHAT_ID` | Chat-ID aus Schritt 2 |

## Schritt 4: Testen

1. Repository → Reiter **Actions** → falls gefragt, „I understand… enable workflows“ bestätigen.
2. Links **„eBay Apple Deals“** → rechts **„Run workflow“** → Haken bei *„Nur Telegram-Testnachricht senden“* → Run.
   → Du solltest „✅ Der eBay-Apple-Scanner ist verbunden“ auf Telegram bekommen.
3. Nochmal „Run workflow“, diesmal **ohne** Haken: Das ist der erste echte Suchlauf. Im Protokoll (auf den Lauf klicken → „scan“ → „Auktionen durchsuchen“) siehst du, wie viele Auktionen gefunden wurden.

Ab jetzt läuft alles automatisch alle 30 Minuten, auch wenn dein Handy oder Computer aus ist.

---

## So wird gerechnet

- **Wiederverkauf (~)**: Der Scanner sucht aktuelle Sofortkauf-Angebote **genau desselben Modells** (gleiche Speichergröße, gleicher Chip usw., gebraucht oder generalüberholt, aus Deutschland) inklusive Versand. Davon nimmt er den unteren Bereich (30. Perzentil). Damit rechnet er mit dem Preis, zu dem du **schnell** verkaufst, nicht mit dem teuersten Angebot. Dazu kommen 5 % Sicherheitsabschlag.
- **Gewinn** = Wiederverkauf − Sicherheitsabschlag − Gebühren − dein Versand beim Weiterverkauf − (Kaufpreis + Versand zu dir).
- **Max. Gebot** = der höchste Betrag, bei dem du noch **mindestens 50 € und mindestens 15 %** Gewinn machst. Diesen Betrag trägst du bei eBay als Höchstgebot ein. eBay bietet dann automatisch nur so viel wie nötig.
- **Bewertung**: 🟢 ab 15 %, 🟢🟢 ab 25 %, 🟢🟢🟢 ab 40 % Gewinn beim aktuellen Preis.
- ⚠️ erscheint, wenn im Titel z. B. die Speichergröße fehlt. Dann bitte selbst nachsehen.

**Automatisch aussortiert:** Defekt, iCloud-/Aktivierungssperre, Bastler/Ersatzteile, Attrappen, leere Verpackungen, Zubehör („Hülle für iPhone…“), nur Abholung, Verkäufer unter 97 % positiv oder mit weniger als 5 Bewertungen. Formulierungen wie „iCloud frei“ oder „simlockfrei“ werden richtig als positiv erkannt.

## Anpassen (`config.toml`)

Direkt auf GitHub: Datei `config.toml` anklicken → Stift-Symbol → ändern → „Commit changes“. Die wichtigsten Einstellungen:

| Einstellung | Standard | Bedeutung |
|---|---|---|
| `mindestgewinn_eur` | 50 | ab wie viel € Gewinn gemeldet wird |
| `mindestgewinn_prozent` | 15 | ab wie viel % Gewinn |
| `letzter_aufruf_minuten` | 75 | wie lange vor Ende gemeldet wird |
| `vorab_melden` | false | `true` = zusätzlich schon Stunden vorher melden (viel mehr Nachrichten) |
| `verkaufsgebuehr_prozent` | 0 | privat 0 %, **gewerblich ca. 11 % eintragen** |
| `max_preis` (je Suche) | | Obergrenze für das aktuelle Gebot |

Den Suchrhythmus änderst du in `.github/workflows/deals.yml` (`*/30` = alle 30 Minuten). Bei einem **privaten** Repository sind 2.000 Minuten im Monat kostenlos. Alle 30 Minuten verbraucht etwa 1.450 Minuten. Bei einem häufigeren Rhythmus das Repository auf **Public** stellen (dann unbegrenzt; deine Zugangsdaten bleiben trotzdem geheim).

## Wichtige Hinweise

- **Die Schätzung ist eine Schätzung.** Sie beruht auf aktuellen Angebotspreisen. Die Verkaufspreise vergangener Auktionen gibt eBay über die API nur an zugelassene Partner heraus. Vor dem Bieten immer kurz Fotos und Beschreibung prüfen (Akkuzustand, Kratzer, Lieferumfang).
- **Gewerblich oder privat:** Wer regelmäßig Geräte kauft, um sie mit Gewinn weiterzuverkaufen, gilt schnell als gewerblicher Händler (Gewerbeanmeldung, Steuern, eBay-Gebühren für gewerbliche Verkäufer). Im Zweifel kurz beim Steuerberater nachfragen. Bei gewerblichem Verkauf `verkaufsgebuehr_prozent` anpassen.
- **Bieten in letzter Sekunde:** Wenn du lieber automatisch in den letzten Sekunden bieten willst, trag die Artikelnummer und das Max. Gebot bei einem Sniper-Dienst ein, z. B. **Gixen** (gixen.com, kostenlos). Die Artikelnummer kannst du in Telegram durch Antippen kopieren.
