"""Cliente de solo lectura para Binance Web3 Wallet Prediction (SAPI).

Fase 1 paper/señales: lista mercados, detalle y order book.
NO coloca órdenes. Requiere BINANCE_API_KEY + BINANCE_API_SECRET
(los endpoints /sapi/v1/w3w/wallet/prediction/* van firmados).
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import time
from typing import Any, Optional
from urllib.parse import urlencode

import requests

log = logging.getLogger(__name__)

BASE = "https://api.binance.com"


def _clean_cred(v: str) -> str:
    """Quita espacios, saltos y comillas que suelen pegarse al copiar en Vercel."""
    s = (v or "").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        s = s[1:-1].strip()
    return "".join(s.split())  # sin whitespace interno accidental


class BinancePredictionClient:
    def __init__(self, config=None, session=None):
        self.base = (getattr(config, "BINANCE_API_BASE", None) or BASE).rstrip("/")
        self.api_key = _clean_cred(getattr(config, "BINANCE_API_KEY", None) or "")
        self.api_secret = _clean_cred(getattr(config, "BINANCE_API_SECRET", None) or "")
        self.session = session or requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "User-Agent": "lstrade-binance-prediction/1.1",
        })
        if self.api_key:
            self.session.headers["X-MBX-APIKEY"] = self.api_key
        self._time_offset_ms = 0  # serverTime - localTime
        self._time_synced = False

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.api_secret)

    def diagnostics(self) -> dict:
        """Info segura (sin secretos) para depurar -1022 en el cron."""
        return {
            "key_len": len(self.api_key),
            "secret_len": len(self.api_secret),
            "key_prefix": self.api_key[:4] + "…" if len(self.api_key) >= 4 else None,
            "time_offset_ms": self._time_offset_ms,
            "base": self.base,
        }

    def sync_time(self) -> int:
        """Alinea timestamp con /api/v3/time (mitiga -1021/-1022 por reloj)."""
        try:
            resp = self.session.get(f"{self.base}/api/v3/time", timeout=8)
            resp.raise_for_status()
            server = int(resp.json()["serverTime"])
            local = int(time.time() * 1000)
            self._time_offset_ms = server - local
            self._time_synced = True
            log.info("Binance time offset=%sms", self._time_offset_ms)
            return self._time_offset_ms
        except Exception as e:
            log.warning("sync_time falló: %s", e)
            return self._time_offset_ms

    def _timestamp_ms(self) -> int:
        if not self._time_synced:
            self.sync_time()
        return int(time.time() * 1000) + int(self._time_offset_ms)

    def _signed_query(self, params: Optional[dict] = None) -> str:
        """HMAC-SHA256 sobre query string exacta (sin signature), keys ordenadas."""
        p = {str(k): str(v) for k, v in dict(params or {}).items()}
        p["timestamp"] = str(self._timestamp_ms())
        p.setdefault("recvWindow", "60000")
        query = urlencode(sorted(p.items()))
        sig = hmac.new(
            self.api_secret.encode("utf-8"),
            query.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return f"{query}&signature={sig}"

    def _get(self, path: str, params: Optional[dict] = None) -> Any:
        if not self.configured:
            raise RuntimeError("BINANCE_API_KEY / BINANCE_API_SECRET no configurados")
        url = f"{self.base}{path}?{self._signed_query(params)}"
        resp = self.session.get(url, timeout=15)
        if resp.status_code >= 400:
            body = (resp.text or "")[:400]
            log.warning("Binance prediction GET %s → %s %s", path, resp.status_code, body)
            # Reintento una vez si parece reloj desfasado
            if resp.status_code == 400 and ("-1021" in body or "-1022" in body) and not getattr(self, "_retried_time", False):
                self._retried_time = True
                self.sync_time()
                url2 = f"{self.base}{path}?{self._signed_query(params)}"
                resp2 = self.session.get(url2, timeout=15)
                if resp2.status_code < 400:
                    return resp2.json()
                body = (resp2.text or "")[:400]
                resp = resp2
            raise requests.HTTPError(
                f"{resp.status_code} Client Error: {body} for url: {path}",
                response=resp,
            )
        return resp.json()

    def ping_signed(self) -> dict:
        """Prueba de firma con endpoint liviano (category list)."""
        self.sync_time()
        data = self._get("/sapi/v1/w3w/wallet/prediction/category/list")
        return {"ok": True, "diagnostics": self.diagnostics(), "sample": str(data)[:120]}

    def list_markets(
        self,
        *,
        l1_category: Optional[str] = None,
        l2_category: Optional[str] = None,
        sort_by: str = "END_DATE",
        order_by: str = "ASC",
        offset: int = 0,
        limit: int = 50,
    ) -> list:
        params: dict[str, Any] = {
            "sortBy": sort_by,
            "orderBy": order_by,
            "offset": offset,
            "limit": limit,
        }
        if l1_category:
            params["l1Category"] = l1_category
        if l2_category:
            params["l2Category"] = l2_category
        data = self._get("/sapi/v1/w3w/wallet/prediction/market/list", params)
        if isinstance(data, dict):
            return data.get("marketTopics") or data.get("data") or []
        return data if isinstance(data, list) else []

    def search_markets(self, keyword: str, limit: int = 20) -> list:
        # Docs oficiales: query (required) + topK (1–50). keyword/limit devolvían 400.
        data = self._get(
            "/sapi/v1/w3w/wallet/prediction/market/search",
            {"query": keyword, "topK": min(50, max(1, int(limit)))},
        )
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return data.get("marketTopics") or data.get("data") or data.get("list") or []
        return []

    def market_detail(self, market_topic_id: int | str) -> dict:
        data = self._get(
            "/sapi/v1/w3w/wallet/prediction/market/detail",
            {"marketTopicId": int(market_topic_id)},
        )
        return data if isinstance(data, dict) else {}

    def order_book(self, token_id: str, limit: int = 20) -> dict:
        data = self._get(
            "/sapi/v1/w3w/wallet/prediction/order-book",
            {"tokenId": str(token_id), "limit": limit},
        )
        return data if isinstance(data, dict) else {}

    def last_trade_price(self, token_id: str) -> Optional[float]:
        try:
            data = self._get(
                "/sapi/v1/w3w/wallet/prediction/order-book/last-trade-price",
                {"tokenId": str(token_id)},
            )
            if isinstance(data, dict):
                for k in ("price", "lastPrice", "chance"):
                    if data.get(k) is not None:
                        return float(data[k])
            if isinstance(data, (int, float, str)):
                return float(data)
        except Exception as e:
            log.debug("last_trade_price %s: %s", token_id, e)
        return None


def _norm(s: str) -> str:
    return (s or "").lower().replace("-", " ").replace("_", " ")


def is_btc_15m_topic(topic: dict) -> bool:
    """Heurística: BTC + 15m / 15 min en título, slug o question."""
    blob = " ".join(
        str(topic.get(k) or "")
        for k in ("slug", "title", "translatedTitle", "question", "marketTopicTitle")
    )
    n = _norm(blob)
    has_btc = "btc" in n or "bitcoin" in n
    has_15 = (
        "15m" in n.replace(" ", "")
        or "15 min" in n
        or "15-minute" in n
        or "15 minute" in n
        or "up or down 15" in n
        or "updown 15" in n.replace(" ", "")
    )
    has_updown = "up" in n and "down" in n
    return has_btc and has_15 and (has_updown or "updown" in n.replace(" ", ""))


def pick_active_btc_15m(topics: list, now_ms: Optional[int] = None) -> Optional[dict]:
    """Elige el topic BTC 15m activo más cercano a cerrar."""
    now_ms = now_ms or int(time.time() * 1000)
    candidates = []
    for t in topics or []:
        if not is_btc_15m_topic(t):
            continue
        status = str(t.get("status") or t.get("tradingStatus") or "").upper()
        # Preferir abiertos / tradeable
        if status in ("CLOSED", "RESOLVED", "SETTLED", "CANCELLED"):
            continue
        end = t.get("endDate") or t.get("endTime") or t.get("closeTime")
        try:
            end_ms = int(end) if end is not None else None
            if end_ms and end_ms < 10_000_000_000:  # segundos → ms
                end_ms *= 1000
        except (TypeError, ValueError):
            end_ms = None
        if end_ms is not None and end_ms < now_ms - 60_000:
            continue
        candidates.append((end_ms or 10**18, t))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0])
    return candidates[0][1]


def extract_up_down_tokens(detail: dict) -> tuple[Optional[dict], Optional[dict]]:
    """Devuelve (outcome_up, outcome_down) desde market detail."""
    markets = detail.get("markets") or detail.get("outcomes") or []
    if not isinstance(markets, list):
        markets = []
    # A veces outcomes anidados en markets[0]
    if markets and isinstance(markets[0], dict) and markets[0].get("outcomes"):
        markets = markets[0]["outcomes"]
    up = down = None
    for m in markets:
        if not isinstance(m, dict):
            continue
        title = _norm(str(m.get("marketTitle") or m.get("title") or m.get("name") or m.get("outcome") or ""))
        token = m.get("tokenId") or m.get("outcomeTokenId") or m.get("id")
        row = {
            "token_id": str(token) if token is not None else None,
            "title": m.get("marketTitle") or m.get("title") or m.get("name"),
            "chance": _safe_float(m.get("chance") or m.get("price") or m.get("lastPrice")),
            "winner": m.get("winner"),
            "raw": m,
        }
        if title in ("up", "yes") or title.startswith("up"):
            up = row
        elif title in ("down", "no") or title.startswith("down"):
            down = row
    if up is None or down is None:
        # Fallback: dos outcomes en orden
        rows = []
        for m in markets[:2]:
            if not isinstance(m, dict):
                continue
            token = m.get("tokenId") or m.get("outcomeTokenId") or m.get("id")
            rows.append({
                "token_id": str(token) if token is not None else None,
                "title": m.get("marketTitle") or m.get("title"),
                "chance": _safe_float(m.get("chance") or m.get("price")),
                "winner": m.get("winner"),
                "raw": m,
            })
        if len(rows) == 2:
            up, down = rows[0], rows[1]
    return up, down


def best_ask_from_book(book: dict) -> Optional[float]:
    """Mejor ask (precio a pagar por 1 share)."""
    if not book:
        return None
    asks = book.get("asks") or book.get("ask") or book.get("a") or []
    if isinstance(asks, dict):
        asks = asks.get("orders") or []
    levels = []
    for a in asks:
        if isinstance(a, (list, tuple)) and len(a) >= 1:
            levels.append(_safe_float(a[0]))
        elif isinstance(a, dict):
            levels.append(_safe_float(a.get("price") or a.get("p")))
    levels = [x for x in levels if x is not None and 0 < x < 1]
    return min(levels) if levels else None


def best_bid_from_book(book: dict) -> Optional[float]:
    bids = book.get("bids") or book.get("bid") or book.get("b") or []
    if isinstance(bids, dict):
        bids = bids.get("orders") or []
    levels = []
    for b in bids:
        if isinstance(b, (list, tuple)) and len(b) >= 1:
            levels.append(_safe_float(b[0]))
        elif isinstance(b, dict):
            levels.append(_safe_float(b.get("price") or b.get("p")))
    levels = [x for x in levels if x is not None and 0 < x < 1]
    return max(levels) if levels else None


def _safe_float(v) -> Optional[float]:
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None
