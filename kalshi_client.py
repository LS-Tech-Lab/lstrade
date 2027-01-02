"""
NUEVO (17/12/2026, pedido del usuario): cliente de la API PÚBLICA de Kalshi
(datos de mercado, sin autenticación) y feed de precio spot de BTC/ETH.

Este módulo es solo lectura: el bot de Kalshi opera en SIMULADO (paper), no
envía órdenes ni usa credenciales de Kalshi. Si algún día opera con dinero real,
las órdenes requieren firma RSA y van en otro módulo.

Fuente de los endpoints y campos: https://docs.kalshi.com (GET /markets,
GET /markets/{ticker}, GET /series/{ticker}). Los precios vienen como texto en
dólares ("0.5600") en campos *_dollars.
"""
import logging
import time

import requests

log = logging.getLogger(__name__)

# Los docs recomiendan external-api.kalshi.com; api.elections.kalshi.com sigue
# sirviendo TODOS los mercados (el nombre es histórico). Se prueban en orden.
DEFAULT_BASES = (
    "https://external-api.kalshi.com/trade-api/v2",
    "https://api.elections.kalshi.com/trade-api/v2",
)


class KalshiClient:
    def __init__(self, config=None, session=None):
        base = getattr(config, "KALSHI_API_BASE", None) if config else None
        self.bases = ([base] if base else []) + [b for b in DEFAULT_BASES if b != base]
        self.session = session or requests.Session()
        self.session.headers.update({"Accept": "application/json", "User-Agent": "lstrade-kalshi-paper/1.0"})
        self._fee_cache = {}
        self.stats = {"ok": 0, "fail": 0}

    def _get(self, path, params=None, timeout=10):
        """GET con respaldo entre hosts. Devuelve el JSON o None si todo falló."""
        last_err = None
        for base in self.bases:
            try:
                resp = self.session.get(f"{base}{path}", params=params, timeout=timeout)
                if resp.status_code == 404:
                    self.stats["ok"] += 1
                    return {"_not_found": True}
                resp.raise_for_status()
                self.stats["ok"] += 1
                return resp.json()
            except Exception as e:  # red, 5xx, JSON inválido...
                last_err = e
        self.stats["fail"] += 1
        log.warning(f"Kalshi GET {path} falló en todos los hosts: {last_err}")
        return None

    def get_markets_closing_between(self, series_ticker, min_close_ts, max_close_ts, limit=1000):
        """Mercados de una serie que vencen en [min_close_ts, max_close_ts] (epoch seg).

        Con status vacío, Kalshi permite filtrar por min/max_close_ts: devuelve solo los
        mercados cercanos al vencimiento en vez de toda la escalera abierta (mucho más
        liviano). El filtro por status activo lo hace el motor.
        """
        out, cursor = [], None
        for _ in range(3):  # tope defensivo de páginas
            params = {"series_ticker": series_ticker, "min_close_ts": int(min_close_ts),
                      "max_close_ts": int(max_close_ts), "limit": limit}
            if cursor:
                params["cursor"] = cursor
            body = self._get("/markets", params=params)
            if body is None:
                return None
            out.extend(body.get("markets") or [])
            cursor = body.get("cursor")
            if not cursor:
                break
        return out

    def get_market(self, ticker):
        """Mercado por ticker; None si falló la request; {} si no existe."""
        body = self._get(f"/markets/{ticker}")
        if body is None:
            return None
        if body.get("_not_found"):
            return {}
        return body.get("market") or {}

    def get_fee_multiplier(self, series_ticker):
        """Multiplicador de comisión del tomador de la serie (1.0 por defecto).

        GET /series/{ticker} trae fee_type y fee_multiplier. Si falla, se asume el
        estándar (1.0): es el supuesto conservador frente a una serie con comisión 0.
        """
        if series_ticker in self._fee_cache:
            return self._fee_cache[series_ticker]
        mult = 1.0
        body = self._get(f"/series/{series_ticker}")
        if body and not body.get("_not_found"):
            series = body.get("series") or {}
            try:
                if series.get("fee_type") == "fee_free":
                    mult = 0.0
                elif series.get("fee_multiplier") is not None:
                    mult = float(series["fee_multiplier"])
            except (TypeError, ValueError):
                mult = 1.0
        self._fee_cache[series_ticker] = mult
        return mult


class SpotFeed:
    """Precio spot y velas de 1 min de BTC/ETH en USD.

    Kalshi liquida contra el índice CF Benchmarks (BRTI/ETHUSD_RTI); Coinbase es un
    proxy cercano. En Vercel (IPs de cloud) Coinbase/Kraken/OKX a veces fallan o
    devuelven datos viejos — se prueban varias fuentes en orden hasta obtener
    velas frescas.
    """
    COINBASE = "https://api.exchange.coinbase.com"
    KRAKEN = "https://api.kraken.com"
    OKX = "https://www.okx.com"
    BITSTAMP = "https://www.bitstamp.net/api/v2"
    BYBIT = "https://api.bybit.com"
    BINANCE_US = "https://api.binance.us"
    PAIRS = {"BTC": ("BTC-USD", "XBTUSD"), "ETH": ("ETH-USD", "ETHUSD")}
    OKX_PAIRS = {"BTC": "BTC-USDT", "ETH": "ETH-USDT"}
    BITSTAMP_PAIRS = {"BTC": "btcusd", "ETH": "ethusd"}
    BYBIT_PAIRS = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}
    BINANCE_US_PAIRS = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}

    def __init__(self, session=None, cache_seconds=20):
        self.session = session or requests.Session()
        self.session.headers.update({"Accept": "application/json", "User-Agent": "lstrade-spot-feed/1.1"})
        self.cache_seconds = cache_seconds
        self._cache = {}
        self.last_source = None  # nombre de la fuente del último get_closes_1m ok

    def get_closes_1m(self, asset, n=300):
        """Cierres de velas de 1 min en orden ascendente [(ts, close), ...] o None."""
        hit = self._cache.get(asset)
        if hit and time.time() - hit[0] < self.cache_seconds:
            self.last_source = hit[2] if len(hit) > 2 else self.last_source
            return hit[1]
        cb_pair, kr_pair = self.PAIRS.get(asset, (None, None))
        if cb_pair is None:
            return None
        sources = (
            ("coinbase", lambda: self._coinbase(cb_pair)),
            ("kraken", lambda: self._kraken(kr_pair)),
            ("okx", lambda: self._okx(self.OKX_PAIRS.get(asset))),
            ("bitstamp", lambda: self._bitstamp(self.BITSTAMP_PAIRS.get(asset))),
            ("bybit", lambda: self._bybit(self.BYBIT_PAIRS.get(asset))),
            ("binance_us", lambda: self._binance_us(self.BINANCE_US_PAIRS.get(asset))),
        )
        errors = []
        for name, fn in sources:
            try:
                candles = fn()
            except Exception as e:
                errors.append(f"{name}:{e}")
                continue
            if not candles:
                errors.append(f"{name}:empty")
                continue
            # Preferir series cuya última vela no esté muy vieja (>5 min = mala)
            age = time.time() - candles[-1][0]
            if age > 300:
                errors.append(f"{name}:stale_{int(age)}s")
                continue
            candles = candles[-n:]
            self._cache[asset] = (time.time(), candles, name)
            self.last_source = name
            log.info(f"SpotFeed {asset}: {name} ({len(candles)} velas, age={age:.0f}s)")
            return candles
        log.warning(f"SpotFeed {asset}: todas las fuentes fallaron — {'; '.join(errors[:8])}")
        self.last_source = None
        return None

    def _coinbase(self, pair):
        if not pair:
            return None
        try:
            resp = self.session.get(f"{self.COINBASE}/products/{pair}/candles",
                                    params={"granularity": 60}, timeout=8)
            resp.raise_for_status()
            rows = resp.json()  # [time, low, high, open, close, volume], más nuevo primero
            out = sorted(((int(r[0]), float(r[4])) for r in rows if r[4]), key=lambda x: x[0])
            return out or None
        except Exception as e:
            log.warning(f"Coinbase candles {pair} falló: {e}")
            return None

    def _kraken(self, pair):
        if not pair:
            return None
        try:
            resp = self.session.get(f"{self.KRAKEN}/0/public/OHLC",
                                    params={"pair": pair, "interval": 1}, timeout=8)
            resp.raise_for_status()
            result = resp.json().get("result") or {}
            key = next((k for k in result if k != "last"), None)
            rows = result.get(key) or []  # [time, open, high, low, close, vwap, volume, count]
            out = sorted(((int(r[0]), float(r[4])) for r in rows if r[4]), key=lambda x: x[0])
            return out or None
        except Exception as e:
            log.warning(f"Kraken OHLC {pair} falló: {e}")
            return None

    def _okx(self, pair):
        if not pair:
            return None
        try:
            resp = self.session.get(f"{self.OKX}/api/v5/market/candles",
                                    params={"instId": pair, "bar": "1m", "limit": 300}, timeout=8)
            resp.raise_for_status()
            rows = resp.json().get("data") or []  # [ts_ms, o, h, l, c, ...]
            out = sorted(((int(r[0]) // 1000, float(r[4])) for r in rows if len(r) > 4 and r[4]), key=lambda x: x[0])
            return out or None
        except Exception as e:
            log.warning(f"OKX candles {pair} falló: {e}")
            return None

    def _bitstamp(self, pair):
        if not pair:
            return None
        try:
            # OHLC: https://www.bitstamp.net/api/v2/ohlc/{pair}/
            resp = self.session.get(
                f"{self.BITSTAMP}/ohlc/{pair}/",
                params={"step": 60, "limit": 300},
                timeout=8,
            )
            resp.raise_for_status()
            rows = ((resp.json() or {}).get("data") or {}).get("ohlc") or []
            # {timestamp, open, high, low, close, volume}
            out = sorted(
                ((int(r["timestamp"]), float(r["close"])) for r in rows if r.get("close")),
                key=lambda x: x[0],
            )
            return out or None
        except Exception as e:
            log.warning(f"Bitstamp OHLC {pair} falló: {e}")
            return None

    def _bybit(self, pair):
        if not pair:
            return None
        try:
            resp = self.session.get(
                f"{self.BYBIT}/v5/market/kline",
                params={"category": "spot", "symbol": pair, "interval": "1", "limit": 200},
                timeout=8,
            )
            resp.raise_for_status()
            rows = ((resp.json() or {}).get("result") or {}).get("list") or []
            # Bybit: [startMs, open, high, low, close, volume, turnover] — más nuevo primero
            out = sorted(
                ((int(r[0]) // 1000, float(r[4])) for r in rows if len(r) > 4 and r[4]),
                key=lambda x: x[0],
            )
            return out or None
        except Exception as e:
            log.warning(f"Bybit kline {pair} falló: {e}")
            return None

    def _binance_us(self, pair):
        if not pair:
            return None
        try:
            resp = self.session.get(
                f"{self.BINANCE_US}/api/v3/klines",
                params={"symbol": pair, "interval": "1m", "limit": 300},
                timeout=8,
            )
            resp.raise_for_status()
            rows = resp.json() or []
            # [openTime, o, h, l, c, ...]
            out = sorted(
                ((int(r[0]) // 1000, float(r[4])) for r in rows if len(r) > 4 and r[4]),
                key=lambda x: x[0],
            )
            return out or None
        except Exception as e:
            log.warning(f"Binance.US kline {pair} falló: {e}")
            return None
