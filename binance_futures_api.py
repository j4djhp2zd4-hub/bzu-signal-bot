"""Public Binance USD-M Futures REST API adapter for COIN Bot.

No API keys required for market data / PAPER mode.
Normalizes Binance Futures responses into the exact dictionary structures
expected by the scanner, lifecycle, microstructure and dashboard layers.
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

INTERVAL_MAP = {
    "Min1": "1m",
    "Min5": "5m",
    "Min15": "15m",
    "Min60": "1h",
    "Hour4": "4h",
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "1h": "1h",
    "4h": "4h",
}

_lock = Lock()
_next_req = 0.0


def normalize_symbol(symbol: str) -> str:
    """Convert MEXC-style 'SOL_USDT' or lowercase 'fartcoin' to Binance 'FARTCOINUSDT'."""
    s = str(symbol or "").strip().upper().replace("_", "").replace("-", "").replace("/", "")
    if s and not s.endswith("USDT"):
        s += "USDT"
    return s


def binance_url(symbol: str) -> str:
    return f"https://www.binance.com/en/futures/{normalize_symbol(symbol)}"


def _http_json(url: str, timeout: float = 8.0) -> Any:
    global _next_req
    with _lock:
        time.sleep(max(0.0, _next_req - time.monotonic()))
        _next_req = time.monotonic() + 0.08
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "COIN-BinanceScanner/1.0", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_all_tickers(fetcher=_http_json, symbols: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """Combine 24hr stats, bookTicker (bid/ask), and premiumIndex (fundingRate) from Binance USD-M."""
    t24_rows = fetcher(f"{BINANCE_BASE}/fapi/v1/ticker/24hr")
    book_rows = fetcher(f"{BINANCE_BASE}/fapi/v1/ticker/bookTicker")
    prem_rows = fetcher(f"{BINANCE_BASE}/fapi/v1/premiumIndex")

    want = {normalize_symbol(s) for s in symbols} if symbols else None

    books: dict[str, dict[str, Any]] = {}
    if isinstance(book_rows, list):
        for r in book_rows:
            if isinstance(r, dict) and r.get("symbol"):
                books[str(r["symbol"]).upper()] = r

    prems: dict[str, dict[str, Any]] = {}
    if isinstance(prem_rows, list):
        for r in prem_rows:
            if isinstance(r, dict) and r.get("symbol"):
                prems[str(r["symbol"]).upper()] = r

    out: dict[str, dict[str, Any]] = {}
    now_ms = int(time.time() * 1000)
    if isinstance(t24_rows, list):
        for row in t24_rows:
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
            # Binance priceChangePercent is e.g. "5.12" for +5.12%; scanner expects decimal ratio 0.0512
            pct_raw = float(row.get("priceChangePercent") or 0.0)
            ts = int(bk.get("time") or row.get("closeTime") or now_ms)
            if ts > now_ms + 5000:
                ts = now_ms
            out[sym] = {
                "symbol": sym,
                "lastPrice": str(last_p),
                "bid1": str(bid),
                "ask1": str(ask),
                "riseFallRate": pct_raw / 100.0,
                "volume24": float(row.get("quoteVolume") or row.get("volume") or 0.0),
                "fundingRate": float(pm.get("lastFundingRate") or 0.0),
                "holdVol": 0.0,
                "markPrice": float(pm.get("markPrice") or last_p),
                "timestamp": ts,
            }
    return out


def fetch_contract_ticks(fetcher=_http_json, contract_specs: dict[str, Any] | None = None, symbols: list[str] | None = None) -> dict[str, float]:
    """Fetch exchangeInfo from Binance USD-M Futures and populate tick sizes + contract specs."""
    payload = fetcher(f"{BINANCE_BASE}/fapi/v1/exchangeInfo")
    rows = payload.get("symbols") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return {}
    want = {normalize_symbol(s) for s in symbols} if symbols else None
    out: dict[str, float] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or "").upper()
        if not sym or (want and sym not in want):
            continue
        if row.get("contractType") not in ("PERPETUAL", "TRADIFI_PERPETUAL", None):
            continue
        tick = None
        step = 1.0
        min_qty = 0.0
        max_qty = math.inf
        min_notional = 5.0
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
            # Force maxLeverage=1.0 for COIN bot risk rule
            contract_specs[sym] = {
                "symbol": sym,
                "contractSize": 1.0,
                "volUnit": step if step > 0 else 1.0,
                "minVol": min_qty if min_qty > 0 else step,
                "maxVol": max_qty if math.isfinite(max_qty) and max_qty > 0 else 1e9,
                "minNotional": min_notional,
                "priceUnit": tick or 0.0001,
                "maxLeverage": 1.0,
            }
    return out


def fetch_klines_raw(symbol: str, interval: str, bars_needed: int, now_ms: int, fetcher=_http_json) -> list[dict[str, Any]]:
    """Fetch closed klines from Binance USD-M Futures REST API."""
    b_interval = INTERVAL_MAP.get(interval, "15m")
    step_sec = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400}.get(b_interval, 900)
    step_ms = step_sec * 1000
    limit = max(20, min(1500, int(bars_needed) + 10))
    sym = normalize_symbol(symbol)
    params = urllib.parse.urlencode({"symbol": sym, "interval": b_interval, "limit": limit})
    rows = fetcher(f"{BINANCE_BASE}/fapi/v1/klines?{params}")
    if not isinstance(rows, list):
        return []
    bars: dict[int, dict[str, Any]] = {}
    for r in rows:
        if not isinstance(r, list) or len(r) < 6:
            continue
        try:
            ts = int(r[0])
            if ts + step_ms > now_ms:
                continue  # keep only closed candles
            o, h, l, c, v = float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
            if all(math.isfinite(x) for x in (o, h, l, c, v)) and l > 0 and l <= min(o, c) <= max(o, c) <= h:
                bars[ts] = {"ts": ts, "open": o, "high": h, "low": l, "close": c, "volume": max(0.0, v)}
        except (TypeError, ValueError):
            continue
    return [bars[k] for k in sorted(bars)]


def fetch_funding_history(symbol: str, limit: int = 40, fetcher=_http_json) -> list[dict[str, Any]]:
    sym = normalize_symbol(symbol)
    try:
        rows = fetcher(f"{BINANCE_BASE}/fapi/v1/fundingRate?symbol={urllib.parse.quote(sym)}&limit={int(limit)}")
        if not isinstance(rows, list):
            return []
        return [
            {
                "settleTime": int(r.get("fundingTime") or 0),
                "fundingRate": float(r.get("fundingRate") or 0.0),
            }
            for r in rows
            if isinstance(r, dict)
        ]
    except Exception as exc:
        logging.debug("Binance funding history error for %s: %s", sym, exc)
        return []


def collect_microstructure(symbols: list[str], fetcher=_http_json) -> dict[str, dict[str, Any]]:
    """Lightweight public depth + recent trades snapshot normalized for signal gate."""
    out: dict[str, dict[str, Any]] = {}
    now_ms = int(time.time() * 1000)
    for raw_sym in symbols:
        sym = normalize_symbol(raw_sym)
        try:
            depth = fetcher(f"{BINANCE_BASE}/fapi/v1/depth?symbol={urllib.parse.quote(sym)}&limit=20", timeout=5.0)
            trades = fetcher(f"{BINANCE_BASE}/fapi/v1/trades?symbol={urllib.parse.quote(sym)}&limit=60", timeout=5.0)
            bids = depth.get("bids") or []
            asks = depth.get("asks") or []
            if not bids or not asks:
                continue
            bid1 = float(bids[0][0])
            ask1 = float(asks[0][0])
            mid = (bid1 + ask1) / 2.0
            spread_bps = ((ask1 - bid1) / mid) * 10000.0 if mid > 0 else 0.0
            bid_qty = sum(float(x[1]) for x in bids[:10])
            ask_qty = sum(float(x[1]) for x in asks[:10])
            tot_qty = bid_qty + ask_qty
            depth_imbalance = (bid_qty - ask_qty) / tot_qty if tot_qty > 0 else 0.0
            buy_vol = 0.0
            sell_vol = 0.0
            trade_cnt = 0
            if isinstance(trades, list):
                for t in trades:
                    q = float(t.get("qty") or 0.0)
                    if t.get("isBuyerMaker"):
                        sell_vol += q
                    else:
                        buy_vol += q
                    trade_cnt += 1
            tot_t = buy_vol + sell_vol
            trade_imbalance = (buy_vol - sell_vol) / tot_t if tot_t > 0 else 0.0
            out[sym] = {
                "symbol": sym,
                "ts": now_ms,
                "bid1": bid1,
                "ask1": ask1,
                "spread_bps": round(spread_bps, 3),
                "depth_qty_imbalance": round(depth_imbalance, 4),
                "depth_count_imbalance": round(depth_imbalance, 4),
                "trade_imbalance": round(trade_imbalance, 4),
                "trade_count": trade_cnt,
                "source": "BINANCE_FUTURES_PUBLIC",
            }
        except Exception as exc:
            logging.debug("Binance microstructure unavailable for %s: %s", sym, exc)
    return out
