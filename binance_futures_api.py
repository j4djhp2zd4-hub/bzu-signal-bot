"""Public Perpetual Futures API adapter for COIN Bot.

Priority order (automatic per-cycle fallback on HTTP 451/403 geo-block or error):
1. Binance USD-M Futures  (https://fapi.binance.com)      — primary (EU/UA/local)
2. Bybit V5 Linear Perp   (https://api.bybit.com)         — closest parity with Binance & exact 1000PEPEUSDT
3. MEXC Futures           (https://api.mexc.com)          — reliable on GitHub Actions US runners
                                                            (maps 1000PEPEUSDT -> PEPE_USDT with 1000x price scaling if needed)

No API keys required for market data / PAPER mode.
"""
from __future__ import annotations

import json
import logging
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from threading import Lock
from typing import Any

BINANCE_BASE = (os.getenv("BINANCE_FUTURES_BASE") or "https://fapi.binance.com").rstrip("/")
BYBIT_BASE = (os.getenv("BYBIT_API_BASE") or "https://api.bybit.com").rstrip("/")
MEXC_BASE = (os.getenv("MEXC_FUTURES_BASE") or "https://api.mexc.com").rstrip("/")

FORCE_SOURCE = (os.getenv("COIN_DATA_SOURCE") or "AUTO").strip().upper()

INTERVAL_MAP = {
    "Min1": "1m", "Min5": "5m", "Min15": "15m", "Min60": "1h", "Hour4": "4h",
    "1m": "1m", "5m": "5m", "15m": "15m", "1h": "1h", "4h": "4h",
}
BYBIT_INTERVAL_MAP = {
    "Min1": "1", "Min5": "5", "Min15": "15", "Min60": "60", "Hour4": "240",
    "1m": "1", "5m": "5", "15m": "15", "1h": "60", "4h": "240",
}
MEXC_INTERVAL_MAP = {
    "Min1": "Min1", "Min5": "Min5", "Min15": "Min15", "Min60": "Min60", "Hour4": "Hour4",
    "1m": "Min1", "5m": "Min5", "15m": "Min15", "1h": "Min60", "4h": "Hour4",
}

_lock = Lock()
_next_req = 0.0
_active_source: str = "BINANCE"
_active_base: str = BINANCE_BASE
# Tracks per-symbol MEXC resolution: sym -> (mexc_symbol, price_multiplier)
_mexc_symbol_cache: dict[str, tuple[str, float]] = {}


def active_source() -> str:
    return _active_source


def active_base_url() -> str:
    return _active_base


def _set_source(name: str, base: str) -> None:
    global _active_source, _active_base
    _active_source = name
    _active_base = base


def normalize_symbol(symbol: str) -> str:
    """Convert MEXC-style 'SOL_USDT' or lowercase 'fartcoin' to Binance 'FARTCOINUSDT'."""
    s = str(symbol or "").strip().upper().replace("_", "").replace("-", "").replace("/", "")
    if s and not s.endswith("USDT"):
        s += "USDT"
    return s


def binance_url(symbol: str) -> str:
    return f"https://www.binance.com/en/futures/{normalize_symbol(symbol)}"


def _to_mexc_candidates(symbol: str) -> list[tuple[str, float]]:
    """Return candidate (mexc_symbol, price_mult) pairs so 1000PEPEUSDT matches Binance scale."""
    sym = normalize_symbol(symbol)
    if sym.endswith("USDT"):
        base = sym[:-4]
    else:
        base = sym
    out = [(f"{base}_USDT", 1.0)]
    if base.startswith("1000") and len(base) > 4:
        out.append((f"{base[4:]}_USDT", 1000.0))
    return out


def _http_json(url: str, timeout: float = 8.0) -> Any:
    global _next_req
    with _lock:
        time.sleep(max(0.0, _next_req - time.monotonic()))
        _next_req = time.monotonic() + 0.08
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "COIN-Scanner/1.1", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _is_geo_or_access_error(exc: Exception) -> bool:
    if isinstance(exc, urllib.error.HTTPError) and exc.code in (403, 451, 418, 429):
        return True
    msg = str(exc)
    return any(k in msg for k in ("451", "403", "restricted", "access denied"))


def _source_order() -> list[str]:
    if FORCE_SOURCE == "BYBIT":
        return ["BYBIT", "MEXC", "BINANCE"]
    if FORCE_SOURCE == "MEXC":
        return ["MEXC", "BYBIT", "BINANCE"]
    if FORCE_SOURCE == "BINANCE":
        return ["BINANCE"]
    return ["BINANCE", "BYBIT", "MEXC"]


# ------------------------------------------------------------------ BINANCE
def _binance_tickers(fetcher, want: set[str] | None) -> dict[str, dict[str, Any]]:
    t24_rows = fetcher(f"{BINANCE_BASE}/fapi/v1/ticker/24hr")
    book_rows = fetcher(f"{BINANCE_BASE}/fapi/v1/ticker/bookTicker")
    prem_rows = fetcher(f"{BINANCE_BASE}/fapi/v1/premiumIndex")
    books = {str(r["symbol"]).upper(): r for r in (book_rows or []) if isinstance(r, dict) and r.get("symbol")}
    prems = {str(r["symbol"]).upper(): r for r in (prem_rows or []) if isinstance(r, dict) and r.get("symbol")}
    now_ms = int(time.time() * 1000)
    out: dict[str, dict[str, Any]] = {}
    for row in t24_rows or []:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or "").upper()
        if not sym or (want and sym not in want):
            continue
        bk = books.get(sym) or {}
        pm = prems.get(sym) or {}
        last_p = float(row.get("lastPrice") or pm.get("markPrice") or 0.0)
        bid = float(bk.get("bidPrice") or last_p or 0.0)
        ask = float(bk.get("askPrice") or last_p or 0.0)
        if last_p <= 0 or bid <= 0 or ask <= 0:
            continue
        if bid > ask:
            bid, ask = ask, bid
        ts = min(int(bk.get("time") or row.get("closeTime") or now_ms), now_ms)
        out[sym] = {
            "symbol": sym,
            "lastPrice": str(last_p),
            "bid1": str(bid),
            "ask1": str(ask),
            "riseFallRate": float(row.get("priceChangePercent") or 0.0) / 100.0,
            "volume24": float(row.get("quoteVolume") or row.get("volume") or 0.0),
            "fundingRate": float(pm.get("lastFundingRate") or 0.0),
            "holdVol": 0.0,
            "markPrice": float(pm.get("markPrice") or last_p),
            "timestamp": ts,
            "data_source": "BINANCE",
        }
    return out


def _binance_ticks(fetcher, contract_specs, want: set[str] | None) -> dict[str, float]:
    payload = fetcher(f"{BINANCE_BASE}/fapi/v1/exchangeInfo")
    rows = payload.get("symbols") if isinstance(payload, dict) else []
    out: dict[str, float] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or "").upper()
        if not sym or (want and sym not in want):
            continue
        tick, step, min_qty, max_qty, min_notional = None, 1.0, 0.0, math.inf, 5.0
        for flt in row.get("filters") or []:
            ft = flt.get("filterType")
            if ft == "PRICE_FILTER":
                try:
                    tick = float(flt.get("tickSize"))
                except (TypeError, ValueError):
                    pass
            elif ft == "LOT_SIZE":
                try:
                    step = float(flt.get("stepSize") or 1.0)
                    min_qty = float(flt.get("minQty") or 0.0)
                    max_qty = float(flt.get("maxQty") or math.inf)
                except (TypeError, ValueError):
                    pass
            elif ft == "MIN_NOTIONAL":
                try:
                    min_notional = float(flt.get("notional") or 5.0)
                except (TypeError, ValueError):
                    pass
        if tick and math.isfinite(tick) and tick > 0:
            out[sym] = tick
        if contract_specs is not None:
            contract_specs[sym] = {
                "symbol": sym, "contractSize": 1.0,
                "volUnit": step if step > 0 else 1.0,
                "minVol": min_qty if min_qty > 0 else step,
                "maxVol": max_qty if math.isfinite(max_qty) and max_qty > 0 else 1e9,
                "minNotional": min_notional, "priceUnit": tick or 0.0001, "maxLeverage": 1.0,
            }
    return out


def _binance_klines(sym: str, interval: str, bars_needed: int, now_ms: int, fetcher) -> list[dict[str, Any]]:
    b_int = INTERVAL_MAP.get(interval, "15m")
    step_ms = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400}.get(b_int, 900) * 1000
    limit = max(20, min(1500, int(bars_needed) + 10))
    params = urllib.parse.urlencode({"symbol": sym, "interval": b_int, "limit": limit})
    rows = fetcher(f"{BINANCE_BASE}/fapi/v1/klines?{params}")
    bars: dict[int, dict[str, Any]] = {}
    for r in rows or []:
        if not isinstance(r, list) or len(r) < 6:
            continue
        try:
            ts = int(r[0])
            if ts + step_ms > now_ms:
                continue
            o, h, l, c, v = float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
            if all(math.isfinite(x) for x in (o, h, l, c, v)) and l > 0 and l <= min(o, c) <= max(o, c) <= h:
                bars[ts] = {"ts": ts, "open": o, "high": h, "low": l, "close": c, "volume": max(0.0, v)}
        except (TypeError, ValueError):
            continue
    return [bars[k] for k in sorted(bars)]


# ------------------------------------------------------------------ BYBIT V5
def _bybit_tickers(fetcher, want: set[str] | None) -> dict[str, dict[str, Any]]:
    payload = fetcher(f"{BYBIT_BASE}/v5/market/tickers?category=linear")
    rows = ((payload or {}).get("result") or {}).get("list") or []
    now_ms = int(time.time() * 1000)
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or "").upper()
        if not sym or (want and sym not in want):
            continue
        last_p = float(row.get("lastPrice") or row.get("markPrice") or 0.0)
        bid = float(row.get("bid1Price") or last_p or 0.0)
        ask = float(row.get("ask1Price") or last_p or 0.0)
        if last_p <= 0 or bid <= 0 or ask <= 0:
            continue
        if bid > ask:
            bid, ask = ask, bid
        out[sym] = {
            "symbol": sym,
            "lastPrice": str(last_p),
            "bid1": str(bid),
            "ask1": str(ask),
            "riseFallRate": float(row.get("price24hPcnt") or 0.0),
            "volume24": float(row.get("turnover24h") or 0.0),
            "fundingRate": float(row.get("fundingRate") or 0.0),
            "holdVol": float(row.get("openInterest") or 0.0),
            "markPrice": float(row.get("markPrice") or last_p),
            "timestamp": now_ms,
            "data_source": "BYBIT_FALLBACK",
        }
    return out


def _bybit_ticks(fetcher, contract_specs, want: set[str] | None) -> dict[str, float]:
    payload = fetcher(f"{BYBIT_BASE}/v5/market/instruments-info?category=linear&limit=1000")
    rows = ((payload or {}).get("result") or {}).get("list") or []
    out: dict[str, float] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or "").upper()
        if not sym or (want and sym not in want):
            continue
        pf = row.get("priceFilter") or {}
        lf = row.get("lotSizeFilter") or {}
        try:
            tick = float(pf.get("tickSize") or 0.0001)
            step = float(lf.get("qtyStep") or 1.0)
            min_qty = float(lf.get("minOrderQty") or step)
            max_qty = float(lf.get("maxOrderQty") or 1e9)
            min_notional = float(lf.get("minNotionalValue") or 5.0)
        except (TypeError, ValueError):
            continue
        if tick > 0:
            out[sym] = tick
        if contract_specs is not None:
            contract_specs[sym] = {
                "symbol": sym, "contractSize": 1.0, "volUnit": step,
                "minVol": min_qty, "maxVol": max_qty, "minNotional": min_notional,
                "priceUnit": tick, "maxLeverage": 1.0,
            }
    return out


def _bybit_klines(sym: str, interval: str, bars_needed: int, now_ms: int, fetcher) -> list[dict[str, Any]]:
    by_int = BYBIT_INTERVAL_MAP.get(interval, "15")
    step_ms = {"1": 60, "5": 300, "15": 900, "60": 3600, "240": 14400}.get(by_int, 900) * 1000
    limit = max(20, min(1000, int(bars_needed) + 10))
    params = urllib.parse.urlencode({"category": "linear", "symbol": sym, "interval": by_int, "limit": limit})
    payload = fetcher(f"{BYBIT_BASE}/v5/market/kline?{params}")
    rows = ((payload or {}).get("result") or {}).get("list") or []
    bars: dict[int, dict[str, Any]] = {}
    for r in rows:
        if not isinstance(r, list) or len(r) < 6:
            continue
        try:
            ts = int(r[0])
            if ts + step_ms > now_ms:
                continue
            o, h, l, c, v = float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
            if all(math.isfinite(x) for x in (o, h, l, c, v)) and l > 0 and l <= min(o, c) <= max(o, c) <= h:
                bars[ts] = {"ts": ts, "open": o, "high": h, "low": l, "close": c, "volume": max(0.0, v)}
        except (TypeError, ValueError):
            continue
    return [bars[k] for k in sorted(bars)]


# ------------------------------------------------------------------ MEXC FALLBACK
def _mexc_tickers(fetcher, want: set[str] | None) -> dict[str, dict[str, Any]]:
    payload = fetcher(f"{MEXC_BASE}/api/v1/contract/ticker")
    rows = payload.get("data") if isinstance(payload, dict) else []
    by_sym = {str(r.get("symbol") or "").upper(): r for r in (rows or []) if isinstance(r, dict)}
    now_ms = int(time.time() * 1000)
    target_syms = list(want) if want else []
    out: dict[str, dict[str, Any]] = {}
    if not target_syms:
        return out
    for sym in target_syms:
        for mexc_sym, mult in _to_mexc_candidates(sym):
            row = by_sym.get(mexc_sym)
            if not row:
                continue
            last_p = float(row.get("lastPrice") or row.get("fairPrice") or 0.0) * mult
            bid = float(row.get("bid1") or 0.0) * mult or last_p
            ask = float(row.get("ask1") or 0.0) * mult or last_p
            if last_p <= 0 or bid <= 0 or ask <= 0:
                continue
            if bid > ask:
                bid, ask = ask, bid
            _mexc_symbol_cache[sym] = (mexc_sym, mult)
            ts = int(row.get("timestamp") or now_ms)
            if ts < 10_000_000_000:
                ts *= 1000
            out[sym] = {
                "symbol": sym,
                "lastPrice": str(last_p),
                "bid1": str(bid),
                "ask1": str(ask),
                "riseFallRate": float(row.get("riseFallRate") or 0.0),
                "volume24": float(row.get("volume24") or 0.0),
                "fundingRate": float(row.get("fundingRate") or 0.0),
                "holdVol": float(row.get("holdVol") or 0.0),
                "markPrice": float(row.get("fairPrice") or 0.0) * mult or last_p,
                "timestamp": min(ts, now_ms),
                "data_source": "MEXC_FALLBACK",
                "mexc_mapped_symbol": mexc_sym,
                "price_mult": mult,
            }
            break
    return out


def _mexc_ticks(fetcher, contract_specs, want: set[str] | None) -> dict[str, float]:
    payload = fetcher(f"{MEXC_BASE}/api/v1/contract/detail")
    rows = payload.get("data") if isinstance(payload, dict) else []
    by_sym = {str(r.get("symbol") or "").upper(): r for r in (rows or []) if isinstance(r, dict)}
    out: dict[str, float] = {}
    for sym in (want or set()):
        for mexc_sym, mult in _to_mexc_candidates(sym):
            row = by_sym.get(mexc_sym)
            if not row:
                continue
            _mexc_symbol_cache[sym] = (mexc_sym, mult)
            try:
                tick = float(row.get("priceUnit") or 0.0001) * mult
                cs = float(row.get("contractSize") or 1.0)
                min_vol = float(row.get("minVol") or 1.0)
                max_vol = float(row.get("maxVol") or 1e9)
            except (TypeError, ValueError):
                continue
            if tick > 0:
                out[sym] = tick
            if contract_specs is not None:
                contract_specs[sym] = {
                    "symbol": sym, "contractSize": cs, "volUnit": 1.0,
                    "minVol": min_vol, "maxVol": max_vol, "minNotional": 5.0,
                    "priceUnit": tick, "maxLeverage": 1.0,
                }
            break
    return out


def _mexc_klines(sym: str, interval: str, bars_needed: int, now_ms: int, fetcher) -> list[dict[str, Any]]:
    m_int = MEXC_INTERVAL_MAP.get(interval, "Min15")
    step_sec = {"Min1": 60, "Min5": 300, "Min15": 900, "Min60": 3600, "Hour4": 14400}.get(m_int, 900)
    step_ms = step_sec * 1000
    end_sec = now_ms // 1000
    start_sec = end_sec - (bars_needed + 10) * step_sec
    cands = [_mexc_symbol_cache[sym]] if sym in _mexc_symbol_cache else _to_mexc_candidates(sym)
    for mexc_sym, mult in cands:
        url = f"{MEXC_BASE}/api/v1/contract/kline/{urllib.parse.quote(mexc_sym)}?interval={m_int}&start={start_sec}&end={end_sec}"
        payload = fetcher(url)
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            continue
        times = data.get("time") or []
        opens = data.get("open") or []
        highs = data.get("high") or []
        lows = data.get("low") or []
        closes = data.get("close") or []
        vols = data.get("vol") or []
        n = min(len(times), len(opens), len(highs), len(lows), len(closes), len(vols))
        if n == 0:
            continue
        _mexc_symbol_cache[sym] = (mexc_sym, mult)
        bars: dict[int, dict[str, Any]] = {}
        for i in range(n):
            try:
                t_raw = int(times[i])
                ts = t_raw * 1000 if t_raw < 10_000_000_000 else t_raw
                if ts + step_ms > now_ms:
                    continue
                o = float(opens[i]) * mult
                h = float(highs[i]) * mult
                l = float(lows[i]) * mult
                c = float(closes[i]) * mult
                v = float(vols[i]) / mult
                if all(math.isfinite(x) for x in (o, h, l, c, v)) and l > 0 and l <= min(o, c) <= max(o, c) <= h:
                    bars[ts] = {"ts": ts, "open": o, "high": h, "low": l, "close": c, "volume": max(0.0, v)}
            except (TypeError, ValueError):
                continue
        if bars:
            return [bars[k] for k in sorted(bars)]
    return []


# ------------------------------------------------------------------ PUBLIC API
def fetch_all_tickers(fetcher=_http_json, symbols: list[str] | None = None) -> dict[str, dict[str, Any]]:
    want = {normalize_symbol(s) for s in symbols} if symbols else None
    last_exc: Exception | None = None
    for src in _source_order():
        try:
            if src == "BINANCE":
                out = _binance_tickers(fetcher, want)
                if out:
                    _set_source("BINANCE", BINANCE_BASE)
                    return out
            elif src == "BYBIT":
                out = _bybit_tickers(fetcher, want)
                if out:
                    _set_source("BYBIT_FALLBACK", BYBIT_BASE)
                    logging.warning("COIN data feed: using BYBIT_FALLBACK (Binance unavailable)")
                    return out
            elif src == "MEXC":
                out = _mexc_tickers(fetcher, want)
                if out:
                    _set_source("MEXC_FALLBACK", MEXC_BASE)
                    logging.warning("COIN data feed: using MEXC_FALLBACK (Binance/Bybit unavailable)")
                    return out
        except Exception as exc:
            last_exc = exc
            logging.warning("COIN ticker feed %s failed (%s); trying fallback", src, exc)
    if last_exc:
        raise last_exc
    return {}


def fetch_contract_ticks(fetcher=_http_json, contract_specs: dict[str, Any] | None = None, symbols: list[str] | None = None) -> dict[str, float]:
    want = {normalize_symbol(s) for s in symbols} if symbols else None
    last_exc: Exception | None = None
    for src in _source_order():
        try:
            if src == "BINANCE":
                out = _binance_ticks(fetcher, contract_specs, want)
                if out:
                    _set_source("BINANCE", BINANCE_BASE)
                    return out
            elif src == "BYBIT":
                out = _bybit_ticks(fetcher, contract_specs, want)
                if out:
                    _set_source("BYBIT_FALLBACK", BYBIT_BASE)
                    return out
            elif src == "MEXC":
                out = _mexc_ticks(fetcher, contract_specs, want)
                if out:
                    _set_source("MEXC_FALLBACK", MEXC_BASE)
                    return out
        except Exception as exc:
            last_exc = exc
            logging.warning("COIN contract-tick feed %s failed (%s); trying fallback", src, exc)
    if last_exc:
        raise last_exc
    return {}


def fetch_klines_raw(symbol: str, interval: str, bars_needed: int, now_ms: int, fetcher=_http_json) -> list[dict[str, Any]]:
    sym = normalize_symbol(symbol)
    # Try the currently active source first to avoid wasting requests on a 451 endpoint
    order = _source_order()
    cur = _active_source.replace("_FALLBACK", "")
    if cur in order:
        order.remove(cur)
        order.insert(0, cur)
    for src in order:
        try:
            if src == "BINANCE":
                bars = _binance_klines(sym, interval, bars_needed, now_ms, fetcher)
            elif src == "BYBIT":
                bars = _bybit_klines(sym, interval, bars_needed, now_ms, fetcher)
            else:
                bars = _mexc_klines(sym, interval, bars_needed, now_ms, fetcher)
            if bars:
                return bars
        except Exception as exc:
            if not _is_geo_or_access_error(exc):
                logging.debug("COIN klines %s/%s failed: %s", src, sym, exc)
    return []


def fetch_funding_history(symbol: str, limit: int = 40, fetcher=_http_json) -> list[dict[str, Any]]:
    sym = normalize_symbol(symbol)
    if _active_source == "BINANCE":
        try:
            rows = fetcher(f"{BINANCE_BASE}/fapi/v1/fundingRate?symbol={urllib.parse.quote(sym)}&limit={int(limit)}")
            if isinstance(rows, list):
                return [{"settleTime": int(r.get("fundingTime") or 0), "fundingRate": float(r.get("fundingRate") or 0.0)} for r in rows if isinstance(r, dict)]
        except Exception:
            pass
    if _active_source in ("BYBIT_FALLBACK", "BINANCE"):
        try:
            payload = fetcher(f"{BYBIT_BASE}/v5/market/funding/history?category=linear&symbol={urllib.parse.quote(sym)}&limit={min(200, int(limit))}")
            rows = ((payload or {}).get("result") or {}).get("list") or []
            return [{"settleTime": int(r.get("fundingRateTimestamp") or 0), "fundingRate": float(r.get("fundingRate") or 0.0)} for r in rows if isinstance(r, dict)]
        except Exception:
            pass
    return []