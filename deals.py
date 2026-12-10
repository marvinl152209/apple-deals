#!/usr/bin/env python3
"""
eBay.de Apple-Auktions-Scanner

Sucht laufende Auktionen (iPhone, iPad, MacBook, Apple Watch), erkennt das genaue
Modell, vergleicht mit aktuellen Sofortkauf-Preisen desselben Modells, schätzt den
Wiederverkaufsgewinn und das maximale sinnvolle Gebot und meldet gute Angebote per
Telegram.

Benötigt nur die Python-Standardbibliothek (Python 3.11+).

Umgebungsvariablen:
  EBAY_CLIENT_ID, EBAY_CLIENT_SECRET   eBay Production Keyset (App ID / Cert ID)
  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID Telegram-Bot (optional; ohne = Ausgabe in der Konsole)

Aufruf:
  python deals.py            normaler Lauf
  python deals.py --demo     Testlauf mit Beispieldaten (ohne eBay, ohne Telegram)
  python deals.py --test-telegram   schickt eine Testnachricht
"""
from __future__ import annotations

import base64
import html
import json
import os
import re
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
STATE_FILE = HERE / "state.json"
CONFIG_FILE = HERE / "config.toml"
API = "https://api.ebay.com"
BERLIN = ZoneInfo("Europe/Berlin")

# eBay-Zustands-IDs
COND_USED_LIKE = "1000|1500|1750|2010|2020|2030|2500|2750|3000|4000|5000|6000"
COND_NAMES = {
    "1000": "Neu", "1500": "Neu (sonstige)", "1750": "Neu mit Fehlern",
    "2010": "Generalüberholt – Hervorragend", "2020": "Generalüberholt – Sehr gut",
    "2030": "Generalüberholt – Gut", "2500": "Generalüberholt (Verkäufer)",
    "2750": "Wie neu", "3000": "Gebraucht", "4000": "Sehr gut", "5000": "Gut",
    "6000": "Akzeptabel", "7000": "Defekt / Ersatzteile",
}


# --------------------------------------------------------------------------
# eBay API
# --------------------------------------------------------------------------
class EbayAPI:
    def __init__(self, client_id: str, client_secret: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self.token: str | None = None
        self.token_exp = 0.0
        self.calls = 0

    def _get_token(self) -> str:
        if self.token and time.time() < self.token_exp - 120:
            return self.token
        auth = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()
        body = urllib.parse.urlencode({
            "grant_type": "client_credentials",
            "scope": "https://api.ebay.com/oauth/api_scope",
        }).encode()
        req = urllib.request.Request(
            f"{API}/identity/v1/oauth2/token", data=body, method="POST",
            headers={"Authorization": f"Basic {auth}",
                     "Content-Type": "application/x-www-form-urlencoded"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
        self.token = data["access_token"]
        self.token_exp = time.time() + int(data.get("expires_in", 7200))
        return self.token

    def search(self, q: str, filters: list[str], category: str | None = None,
               sort: str | None = None, limit: int = 200, offset: int = 0) -> dict:
        params = {"q": q, "filter": ",".join(filters), "limit": str(limit), "offset": str(offset)}
        if category:
            params["category_ids"] = category
        if sort:
            params["sort"] = sort
        url = f"{API}/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {self._get_token()}",
            "X-EBAY-C-MARKETPLACE-ID": "EBAY_DE",
            "Accept-Language": "de-DE",
            "Content-Language": "de-DE",
        })
        for attempt in range(3):
            try:
                self.calls += 1
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors="replace")[:500]
                if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(3 * (attempt + 1))
                    continue
                raise RuntimeError(f"eBay API Fehler {e.code}: {msg}") from None
        return {}


# --------------------------------------------------------------------------
# Modellerkennung
# --------------------------------------------------------------------------
def _norm(title: str) -> str:
    t = title.lower()
    t = t.replace("”", '"').replace("“", '"').replace("''", '"').replace("zoll", '"')
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    t = re.sub(r"[()\[\]|/,;+]", " ", t)
    return re.sub(r"\s+", " ", t)


def _gb_values(t: str) -> list[tuple[int, bool]]:
    """Alle 'xx GB'-Angaben: (Wert, explizit als RAM markiert?)"""
    out = []
    for m in re.finditer(r"\b(\d{1,4})\s?gb\b", t):
        after = t[m.end():m.end() + 14]
        out.append((int(m.group(1)), bool(re.match(r"\s?(ram|arbeitsspeicher|unified|ddr|memory|speicher ram)", after))))
    return out


def _storage(t: str) -> str | None:
    m = re.search(r"\b(1|2|4|8)\s?tb\b", t)
    if m:
        return f"{m.group(1)}TB"
    cands = [v for v, is_ram in _gb_values(t) if not is_ram and v in (16, 32, 64, 128, 256, 512)]
    return f"{max(cands)}GB" if cands else None


def _ram(t: str) -> int | None:
    vals = _gb_values(t)
    for v, is_ram in vals:
        if is_ram:
            return v
    plain = [v for v, _ in vals if v in (8, 16, 18, 24, 32, 36, 48, 64, 96, 128)]
    st = _storage(t)
    if plain and st:
        smallest = min(plain)
        if f"{smallest}GB" != st:
            return smallest
    return None


def model_key(title: str) -> tuple[str | None, bool]:
    """Gibt (Modell-Schlüssel, vollständig?) zurück. None = nicht bewertbar."""
    t = _norm(title)

    if "apple watch" in t or re.search(r"\bwatch\s+(series|ultra|se)\b", t):
        size = re.search(r"\b(38|40|41|42|44|45|46|49)\s?mm\b", t)
        if m := re.search(r"\bultra\s?(\d)?\b", t):
            name = f"Apple Watch Ultra {m.group(1) or '1'}"
        elif m := re.search(r"\bse\b\s?(\d\.?\s?gen|2022|2023|2024|2)?", t):
            gen = "2" if m.group(1) else ""
            name = f"Apple Watch SE {gen}".strip()
        elif m := re.search(r"\b(?:series|serie|s)\s?(\d{1,2})\b", t):
            name = f"Apple Watch Series {m.group(1)}"
        else:
            return None, False
        cell = " Cellular" if re.search(r"cellular|lte|gps\s?\+\s?cell", t) else ""
        if size:
            return f"{name} {size.group(1)}mm{cell}", True
        return name + cell, False

    if "iphone" in t:
        m = re.search(r"iphone\s?(\d{1,2}|se|xs|xr|x)\s?(pro\s?max|pro|plus|max|mini|e)?\b", t)
        if not m:
            return None, False
        gen = m.group(1).upper() if m.group(1) in ("se", "xs", "xr", "x") else m.group(1)
        var = (m.group(2) or "").replace("  ", " ")
        var = re.sub(r"pro\s?max", "Pro Max", var).title() if var else ""
        if gen == "XS" and "max" in t:
            var = "Max"
        name = f"iPhone {gen} {var}".strip()
        if gen == "SE":
            y = re.search(r"\b(2016|2020|2022)\b|\b([23])\.?\s?gen", t)
            if y:
                name += {"2016": " 2016", "2020": " 2020", "2022": " 2022", "2": " 2020", "3": " 2022"}[y.group(1) or y.group(2)]
        st = _storage(t)
        return (f"{name} {st}", True) if st else (name, False)

    if "ipad" in t:
        line = ""
        if m := re.search(r"ipad\s?(pro|air|mini)", t):
            line = m.group(1).title()
        name = f"iPad {line}".strip()
        chip = re.search(r"\bm([1-5])\b", t)
        size = re.search(r"\b(13|12\.9|11|10\.9|10\.2|10\.5|9\.7|8\.3|7\.9)\s?\"?", t)
        gen = re.search(r"\b(\d{1,2})\.?\s?(gen|generation)\b", t) or re.search(r"\b(\d{1,2})(st|nd|rd|th)\s?gen", t)
        parts = [name]
        if line in ("Pro", "Air") and size:
            parts.append(size.group(1).replace(".", ","))
        if chip:
            parts.append(f"M{chip.group(1)}")
        elif gen:
            parts.append(f"{gen.group(1)}. Gen")
        if re.search(r"cellular|lte|\b5g\b|wifi\s?\+\s?cell|sim", t):
            parts.append("Cellular")
        st = _storage(t)
        if st:
            parts.append(st)
        complete = bool(st) and bool(chip or gen)
        return " ".join(parts), complete

    if "macbook" in t:
        line = "Air" if "air" in t else ("Pro" if re.search(r"macbook\s?pro", t) else "")
        name = f"MacBook {line}".strip()
        chip = re.search(r"\bm([1-5])\s?(pro|max|ultra)?\b", t)
        size = re.search(r"\b(13|14|15|16)(\.\d)?(?!\s?(gb|tb|\d))\s?\"?", t)
        ram = _ram(t)
        if not chip:
            # Intel-Macs: nur mit Jahr bewerten, sehr streuende Preise
            y = re.search(r"\b(201[5-9]|2020)\b", t)
            if not y:
                return None, False
            parts = [name, "Intel", y.group(1)]
        else:
            parts = [name, f"M{chip.group(1)}" + (f" {chip.group(2).title()}" if chip.group(2) else "")]
        if size:
            parts.append(f'{size.group(1)}"')
        if ram:
            parts.append(f"{ram}GB RAM")
        st = _storage(t)
        if st:
            parts.append(st)
        return " ".join(parts), bool(chip and size and st and ram)

    return None, False


def search_query_for(key: str) -> str:
    q = key.replace('"', "").replace(" RAM", "").replace(" Cellular", "")
    q = q.replace(". Gen", "").replace(" Gen", "")
    return q


# --------------------------------------------------------------------------
# Hilfsfunktionen
# --------------------------------------------------------------------------
def money(x: float) -> str:
    s = f"{x:,.0f}".replace(",", ".")
    return f"{s} €"


def money2(x: float) -> str:
    s = f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{s} €"


def percentile(values: list[float], p: float) -> float:
    v = sorted(values)
    if not v:
        return 0.0
    k = (len(v) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def parse_dt(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def shipping_cost(item: dict) -> float | None:
    opts = item.get("shippingOptions") or []
    costs = []
    for o in opts:
        c = o.get("shippingCost")
        if c and c.get("value") is not None:
            costs.append(float(c["value"]))
    return min(costs) if costs else None


def item_price(item: dict) -> float:
    p = item.get("currentBidPrice") or item.get("price") or {}
    return float(p.get("value", 0))


# Positive Formulierungen, die ein Ausschlusswort enthalten ("iCloud frei" ist gut!)
OK_PHRASES = [
    "icloud frei", "icloud-frei", "icloudfrei", "icloud abgemeldet", "ohne icloud", "keine icloud",
    "kein icloud", "icloud entfernt", "icloud ausgeloggt", "simlock frei", "simlockfrei",
    "simlock-frei", "ohne simlock", "kein simlock", "frei von simlock", "nicht defekt",
    "keine defekte", "ohne defekt", "nie defekt", "keine sperre", "nicht gesperrt",
]

ACCESSORY_RE = re.compile(
    r"(^|\s)(für|fuer|for|passend für|kompatibel( mit)?|compatible( with)?)\s+(apple\s+)?(iphone|ipad|macbook|watch)"
    r"|^(hülle|huelle|case|cover|schutzhülle|tasche|sleeve|armband|band|panzerglas|schutzglas|folie|"
    r"ladekabel|ladegerät|netzteil|tastatur|keyboard|pencil|stift|akku|display|ersatz|backcover|gehäuse)\b")


def is_junk(title: str, words: list[str]) -> str | None:
    if ACCESSORY_RE.search(title.lower().strip()):
        return "Zubehör"
    t = " " + title.lower() + " "
    for ok in OK_PHRASES:
        t = t.replace(ok, " ")
    for w in words:
        if w.lower() in t:
            return w
    return None


def fmt_remaining(delta: timedelta) -> str:
    mins = int(delta.total_seconds() // 60)
    if mins < 60:
        return f"{mins} Min"
    h, m = divmod(mins, 60)
    return f"{h} Std {m} Min"


# --------------------------------------------------------------------------
# Kernlogik
# --------------------------------------------------------------------------
@dataclass
class Deal:
    item: dict
    key: str
    complete: bool
    price: float
    ship_in: float
    resale: float
    resale_net: float
    profit: float
    profit_pct: float
    max_bid: float
    n_comps: int
    comp_low: float
    comp_high: float
    end: datetime


class Scanner:
    def __init__(self, api, cfg: dict, state: dict, now: datetime):
        self.api = api
        self.cfg = cfg
        self.state = state
        self.now = now
        self.state.setdefault("gemeldet", {})
        self.state.setdefault("preise", {})
        self.log: list[str] = []

    # ---- Wiederverkaufswert über Sofortkauf-Angebote desselben Modells ----
    def resale_value(self, key: str, category: str) -> tuple[float, int, float, float] | None:
        cache = self.state["preise"].get(key)
        max_age = self.cfg["bewertung"]["cache_stunden"] * 3600
        if cache and self.now.timestamp() - cache["ts"] < max_age:
            if cache["n"] == 0:
                return None
            return cache["wert"], cache["n"], cache["min"], cache["max"]

        junk = self.cfg["ausschluss"]["woerter"]
        data = self.api.search(
            search_query_for(key),
            ["buyingOptions:{FIXED_PRICE}", f"conditionIds:{{{COND_USED_LIKE}}}",
             "priceCurrency:EUR", "price:[30..]", "itemLocationCountry:DE"],
            category=category, limit=100)
        prices = []
        for it in data.get("itemSummaries", []):
            title = it.get("title", "")
            if is_junk(title, junk):
                continue
            k, _ = model_key(title)
            if k != key:
                continue
            ship = shipping_cost(it) or 0.0
            prices.append(item_price(it) + ship)
        # Ausreißer (Tippfehler, Fake-Preise) entfernen
        if len(prices) >= 6:
            med = percentile(prices, 50)
            prices = [p for p in prices if 0.4 * med <= p <= 2.0 * med]
        n = len(prices)
        if n < self.cfg["bewertung"]["min_vergleichsangebote"]:
            self.state["preise"][key] = {"ts": self.now.timestamp(), "n": 0}
            return None
        wert = percentile(prices, self.cfg["bewertung"]["perzentil"])
        self.state["preise"][key] = {"ts": self.now.timestamp(), "n": n, "wert": wert,
                                     "min": min(prices), "max": max(prices)}
        return wert, n, min(prices), max(prices)

    def evaluate(self, it: dict, category: str) -> Deal | None:
        cfg = self.cfg
        title = it.get("title", "")
        if "AUCTION" not in (it.get("buyingOptions") or []):
            return None
        if it.get("conditionId") == "7000":
            return None
        if bad := is_junk(title, cfg["ausschluss"]["woerter"]):
            self.log.append(f"  – ausgeschlossen ({bad}): {title}")
            return None
        seller = it.get("seller") or {}
        try:
            fb_pct = float(seller.get("feedbackPercentage", 100))
            fb_n = int(seller.get("feedbackScore", 0))
        except (TypeError, ValueError):
            fb_pct, fb_n = 100.0, 0
        if fb_pct < cfg["verkaeufer"]["min_bewertung_prozent"] or fb_n < cfg["verkaeufer"]["min_bewertungen_anzahl"]:
            return None
        key, complete = model_key(title)
        if not key:
            return None
        ship_in = shipping_cost(it)
        if ship_in is None:
            return None  # vermutlich nur Abholung
        rv = self.resale_value(key, category)
        if not rv:
            self.log.append(f"  ? zu wenig Vergleichspreise für «{key}»")
            return None
        resale, n, lo, hi = rv
        g = cfg["gebuehren"]
        resale_adj = resale * (1 - g["sicherheitsabschlag_prozent"] / 100)
        resale_net = (resale_adj * (1 - g["verkaufsgebuehr_prozent"] / 100)
                      - g["verkaufsgebuehr_fix_eur"] - g["versand_weiterverkauf_eur"])
        price = item_price(it)
        cost = price + ship_in
        profit = resale_net - cost
        profit_pct = profit / cost * 100 if cost > 0 else 0
        a = cfg["allgemein"]
        # Max. Gebot: höchster Preis, bei dem beide Gewinnziele noch erfüllt sind
        max_by_eur = resale_net - a["mindestgewinn_eur"] - ship_in
        max_by_pct = resale_net / (1 + a["mindestgewinn_prozent"] / 100) - ship_in
        max_bid = min(max_by_eur, max_by_pct)
        return Deal(it, key, complete, price, ship_in, resale, resale_net, profit,
                    profit_pct, max_bid, n, lo, hi, parse_dt(it["itemEndDate"]))

    def scan(self) -> list[tuple[Deal, str]]:
        a = self.cfg["allgemein"]
        until = self.now + timedelta(hours=a["endet_innerhalb_stunden"])
        found: list[tuple[Deal, str]] = []
        for s in self.cfg["suche"]:
            filters = [
                "buyingOptions:{AUCTION}",
                f"conditionIds:{{{COND_USED_LIKE}}}",
                "priceCurrency:EUR",
                f"price:[1..{s['max_preis']}]",
                "itemLocationCountry:DE",
                f"itemEndDate:[{self.now.strftime('%Y-%m-%dT%H:%M:%SZ')}..{until.strftime('%Y-%m-%dT%H:%M:%SZ')}]",
            ]
            items = []
            for page in range(3):
                data = self.api.search(s["begriff"], filters, category=s["kategorie"],
                                       sort="endingSoonest", limit=200, offset=page * 200)
                items += data.get("itemSummaries", [])
                if not data.get("next"):
                    break
            self.log.append(f"{s['name']}: {len(items)} Auktionen enden in den nächsten {a['endet_innerhalb_stunden']} Std")
            for it in items:
                d = self.evaluate(it, s["kategorie"])
                if not d:
                    continue
                ok = d.profit >= a["mindestgewinn_eur"] and d.profit_pct >= a["mindestgewinn_prozent"]
                if not ok:
                    continue
                stage = self._stage(d)
                if stage:
                    found.append((d, stage))
        found.sort(key=lambda x: x[0].end)
        return found

    def _stage(self, d: Deal) -> str | None:
        iid = d.item["itemId"]
        done = self.state["gemeldet"].get(iid, {})
        remaining = d.end - self.now
        last_call = remaining <= timedelta(minutes=self.cfg["allgemein"]["letzter_aufruf_minuten"])
        if last_call and not done.get("final"):
            return "final"
        if self.cfg["allgemein"].get("vorab_melden", False) and not done.get("neu") and not done.get("final"):
            return "neu"
        return None

    def mark(self, d: Deal, stage: str):
        iid = d.item["itemId"]
        entry = self.state["gemeldet"].setdefault(iid, {"ende": d.item["itemEndDate"]})
        entry[stage] = self.now.timestamp()
        if stage == "final":
            entry["neu"] = entry.get("neu", self.now.timestamp())

    def prune(self):
        cutoff = self.now - timedelta(days=2)
        self.state["gemeldet"] = {k: v for k, v in self.state["gemeldet"].items()
                                  if parse_dt(v["ende"]) > cutoff}
        max_age = self.cfg["bewertung"]["cache_stunden"] * 3600
        self.state["preise"] = {k: v for k, v in self.state["preise"].items()
                                if self.now.timestamp() - v["ts"] < max_age}


# --------------------------------------------------------------------------
# Nachrichten
# --------------------------------------------------------------------------
ICONS = {"iPhone": "📱", "iPad": "📲", "MacBook": "💻", "Apple Watch": "⌚"}


def format_message(d: Deal, stage: str, now: datetime, cfg: dict) -> str:
    it = d.item
    icon = next((v for k, v in ICONS.items() if d.key.startswith(k)), "🍏")
    end_local = d.end.astimezone(BERLIN)
    weekday = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"][end_local.weekday()]
    bids = it.get("bidCount", 0)
    seller = it.get("seller") or {}
    cond = COND_NAMES.get(str(it.get("conditionId")), it.get("condition", "?"))
    head = "🔥 <b>JETZT BIETEN – endet gleich!</b>\n" if stage == "final" else ""
    if d.profit_pct >= 40:
        rating = "🟢🟢🟢 Top-Deal"
    elif d.profit_pct >= 25:
        rating = "🟢🟢 Sehr gut"
    else:
        rating = "🟢 Gut"
    warn = "" if d.complete else "\n⚠️ <i>Modell nicht eindeutig (z. B. Speicher fehlt im Titel), bitte prüfen</i>"
    lines = [
        f"{head}{icon} <b>{html.escape(d.key)}</b>  ·  {rating}",
        f"<i>{html.escape(it.get('title', ''))}</i>",
        "",
        f"💶 Aktuell: <b>{money2(d.price)}</b> ({bids} Gebote) + {money2(d.ship_in)} Versand",
        f"⏰ Endet: {weekday} {end_local:%d.%m. %H:%M} Uhr (in {fmt_remaining(d.end - now)})",
        f"🏷 Zustand: {html.escape(cond)}",
        "",
        f"📊 Wiederverkauf: ~<b>{money(d.resale)}</b>  (Spanne {money(d.comp_low)}–{money(d.comp_high)}, {d.n_comps} Vergleichsangebote)",
        f"💰 Gewinn beim aktuellen Preis: <b>+{money(d.profit)}</b> ({d.profit_pct:.0f} %)",
        f"🎯 Max. Gebot (≥ {money(cfg['allgemein']['mindestgewinn_eur'])} / {cfg['allgemein']['mindestgewinn_prozent']} % Gewinn): <b>{money(max(d.max_bid, 0))}</b>",
        "",
        f"👤 {html.escape(seller.get('username', '?'))} ({seller.get('feedbackPercentage', '?')} %, {seller.get('feedbackScore', '?')} Bewertungen)",
        f"🔢 Artikelnr.: <code>{item_number(it)}</code>{warn}",
    ]
    return "\n".join(lines)


def item_number(it: dict) -> str:
    if it.get("legacyItemId"):
        return str(it["legacyItemId"])
    parts = it["itemId"].split("|")
    return parts[1] if len(parts) > 1 else it["itemId"]


def send_telegram(text: str, url: str | None, token: str, chat_id: str):
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
               "disable_web_page_preview": True}
    if url:
        payload["reply_markup"] = json.dumps({"inline_keyboard": [[
            {"text": "🛒 Auf eBay öffnen", "url": url},
        ]]})
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=urllib.parse.urlencode(payload).encode(), method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        r.read()
    time.sleep(0.5)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except json.JSONDecodeError:
            pass
    return {}


def main(argv: list[str]) -> int:
    with open(CONFIG_FILE, "rb") as f:
        cfg = tomllib.load(f)
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    if "--test-telegram" in argv:
        send_telegram("✅ Der eBay-Apple-Scanner ist verbunden. Gute Deals kommen hierher.", None, tg_token, tg_chat)
        print("Testnachricht gesendet.")
        return 0

    now = datetime.now(timezone.utc).replace(microsecond=0)
    if "--demo" in argv:
        from demo_data import DemoAPI
        api = DemoAPI(now)
        state: dict = {}
        tg_token = tg_chat = ""
    else:
        cid = os.environ.get("EBAY_CLIENT_ID", "").strip()
        sec = os.environ.get("EBAY_CLIENT_SECRET", "").strip()
        if not cid or not sec:
            print("Fehler: EBAY_CLIENT_ID und EBAY_CLIENT_SECRET fehlen.", file=sys.stderr)
            STATE_FILE.write_text(json.dumps(load_state()))
            return 1
        api = EbayAPI(cid, sec)
        state = load_state()

    sc = Scanner(api, cfg, state, now)
    try:
        deals = sc.scan()
    finally:
        sc.prune()
        if "--demo" not in argv:
            STATE_FILE.write_text(json.dumps(sc.state))

    print("\n".join(sc.log))
    print(f"\n{len(deals)} Meldung(en), {getattr(api, 'calls', 0)} API-Aufrufe\n")
    for d, stage in deals:
        text = format_message(d, stage, now, cfg)
        url = d.item.get("itemWebUrl")
        if tg_token and tg_chat:
            try:
                send_telegram(text, url, tg_token, tg_chat)
            except Exception as e:  # noqa: BLE001
                print(f"Telegram-Fehler: {e}", file=sys.stderr)
                continue
        else:
            print(re.sub(r"<[^>]+>", "", text))
            print(f"Link: {url}\n" + "-" * 60)
        sc.mark(d, stage)
    if "--demo" not in argv:
        STATE_FILE.write_text(json.dumps(sc.state))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
