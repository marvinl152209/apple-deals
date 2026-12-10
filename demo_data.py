"""Beispieldaten für `python deals.py --demo` (kein eBay-Zugang nötig)."""
from datetime import timedelta


def _item(i, title, price, ship, end, bids=3, cond="3000", fb=99.5, fbn=250, auction=True):
    return {
        "itemId": f"v1|1{i:011d}|0", "legacyItemId": f"1{i:011d}", "title": title,
        "currentBidPrice" if auction else "price": {"value": str(price), "currency": "EUR"},
        "price": {"value": str(price), "currency": "EUR"},
        "bidCount": bids, "conditionId": cond, "itemEndDate": end,
        "buyingOptions": ["AUCTION"] if auction else ["FIXED_PRICE"],
        "shippingOptions": [{"shippingCost": {"value": str(ship), "currency": "EUR"}}],
        "seller": {"username": f"verkaeufer{i}", "feedbackPercentage": str(fb), "feedbackScore": fbn},
        "itemWebUrl": f"https://www.ebay.de/itm/1{i:011d}",
    }


class DemoAPI:
    calls = 0

    def __init__(self, now):
        self.now = now

    def _t(self, minutes):
        return (self.now + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    def search(self, q, filters, category=None, sort=None, limit=200, offset=0):
        self.calls += 1
        auction = any("AUCTION" in f for f in filters)
        if auction:
            data = {
                "iPhone": [
                    _item(1, "Apple iPhone 15 Pro 256GB Titan Natur – sehr guter Zustand", 455, 6.99, self._t(50), 12),
                    _item(2, "iPhone 14 128GB Mitternacht DEFEKT Display", 120, 5, self._t(90)),
                    _item(3, "Apple iPhone 13 mini 128 GB blau", 330, 5.49, self._t(200), 4),
                    _item(4, "iPhone 15 Pro Max 512GB iCloud gesperrt", 300, 5, self._t(100)),
                ],
                "iPad": [_item(5, "Apple iPad Air 11\" M2 128GB WiFi Space Grau", 340, 6, self._t(160), 9)],
                "MacBook": [
                    _item(6, "Apple MacBook Air 13\" M2 8GB RAM 256GB SSD Mitternacht", 520, 0, self._t(240), 15),
                    _item(7, "MacBook Pro 14\" M3 Pro 18GB 512GB", 1450, 0, self._t(300), 20),
                ],
                "Apple Watch": [_item(8, "Apple Watch Series 9 45mm GPS Aluminium Mitternacht", 140, 4.99, self._t(30), 6)],
            }
            return {"itemSummaries": data.get(q, [])}
        # Vergleichspreise (Sofortkauf)
        comps = {
            "iPhone 15 Pro 256GB": [629, 649, 659, 679, 699, 619, 640],
            "iPhone 13 mini 128GB": [339, 349, 359, 369, 379],
            "iPad Air 11 M2 128GB": [449, 469, 479, 499, 459],
            "MacBook Air M2 13 8GB 256GB": [649, 679, 699, 719, 659, 689],
            "MacBook Pro M3 Pro 14 18GB 512GB": [1599, 1649, 1699, 1749],
            "Apple Watch Series 9 45mm": [219, 229, 239, 249, 225],
        }
        titles = {
            "iPhone 15 Pro 256GB": "Apple iPhone 15 Pro 256GB Schwarz",
            "iPhone 13 mini 128GB": "iPhone 13 mini 128GB Rot",
            "iPad Air 11 M2 128GB": "iPad Air 11 Zoll M2 128GB WLAN",
            "MacBook Air M2 13 8GB 256GB": "MacBook Air 13\" M2 8GB RAM 256GB",
            "MacBook Pro M3 Pro 14 18GB 512GB": "MacBook Pro 14\" M3 Pro 18GB RAM 512GB",
            "Apple Watch Series 9 45mm": "Apple Watch Series 9 45mm Aluminium",
        }
        for k, prices in comps.items():
            if k.replace(" ", "") in q.replace(" ", "") or q.replace(" ", "") in k.replace(" ", ""):
                return {"itemSummaries": [
                    _item(100 + j, titles[k], p, 0, self._t(10000), auction=False)
                    for j, p in enumerate(prices)]}
        return {"itemSummaries": []}
