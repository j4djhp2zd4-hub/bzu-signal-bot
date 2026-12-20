"""COIN Bot — central configuration for Binance Futures PAPER trading.

All strategy setups from the base bot remain active; this module configures:
- Bot identity & exchange (COIN / Binance USD-M Futures)
- 11 active perpetual futures pairs
- Risk rules: 1x leverage only, NO stop loss (until BE is armed), fixed +10.5% TP on 100 USDT
- Concurrency: max 2 unprotected trades at once; locked-in BE frees a slot for a new trade
- Probability theory overlay (Bayesian + GBM + Expected Value)
"""
from __future__ import annotations
import os

BOT_NAME = os.getenv("COIN_BOT_NAME", "COIN")
EXCHANGE_NAME = "BINANCE"
EXCHANGE_LABEL = "Binance Futures"
BINANCE_BASE = (os.getenv("BINANCE_FUTURES_BASE") or "https://fapi.binance.com").rstrip("/")
BINANCE_WS_URL = "wss://fstream.binance.com"

# 11 active Binance USD-M perpetual futures pairs
COIN_INSTRUMENTS: tuple[dict, ...] = (
    {
        "symbol": "FARTCOINUSDT",
        "short": "FARTCOIN",
        "label": "Fartcoin (FARTCOIN)",
        "cluster": "CRYPTO",
        "cluster_ua": "КРИПТА",
        "fee_tag": "Binance 0.02% / 0.05%",
        "min_stop_pct": 0.0080,
        "max_stop_pct": 0.0600,
        "atr_mult": 1.60,
        "min_rvol": 1.20,
        "min_rr": 1.80,
        "max_rr": 4.00,
        "use_btc_filter": True,
        "binance_url": "https://www.binance.com/en/futures/FARTCOINUSDT",
        "mexc_url": "https://www.binance.com/en/futures/FARTCOINUSDT",
    },
    {
        "symbol": "1000PEPEUSDT",
        "short": "1000PEPE",
        "label": "1000PEPE (PEPE)",
        "cluster": "CRYPTO",
        "cluster_ua": "КРИПТА",
        "fee_tag": "Binance 0.02% / 0.05%",
        "min_stop_pct": 0.0070,
        "max_stop_pct": 0.0500,
        "atr_mult": 1.55,
        "min_rvol": 1.20,
        "min_rr": 1.80,
        "max_rr": 4.00,
        "use_btc_filter": True,
        "binance_url": "https://www.binance.com/en/futures/1000PEPEUSDT",
        "mexc_url": "https://www.binance.com/en/futures/1000PEPEUSDT",
    },
    {
        "symbol": "MEGAUSDT",
        "short": "MEGA",
        "label": "MEGA",
        "cluster": "CRYPTO",
        "cluster_ua": "КРИПТА",
        "fee_tag": "Binance 0.02% / 0.05%",
        "min_stop_pct": 0.0080,
        "max_stop_pct": 0.0600,
        "atr_mult": 1.60,
        "min_rvol": 1.20,
        "min_rr": 1.80,
        "max_rr": 4.00,
        "use_btc_filter": True,
        "binance_url": "https://www.binance.com/en/futures/MEGAUSDT",
        "mexc_url": "https://www.binance.com/en/futures/MEGAUSDT",
    },
    {
        "symbol": "IDOLUSDT",
        "short": "IDOL",
        "label": "IDOL",
        "cluster": "CRYPTO",
        "cluster_ua": "КРИПТА",
        "fee_tag": "Binance 0.02% / 0.05%",
        "min_stop_pct": 0.0080,
        "max_stop_pct": 0.0600,
        "atr_mult": 1.60,
        "min_rvol": 1.20,
        "min_rr": 1.80,
        "max_rr": 4.00,
        "use_btc_filter": True,
        "binance_url": "https://www.binance.com/en/futures/IDOLUSDT",
        "mexc_url": "https://www.binance.com/en/futures/IDOLUSDT",
    },
    {
        "symbol": "LAYERUSDT",
        "short": "LAYER",
        "label": "LAYER",
        "cluster": "CRYPTO",
        "cluster_ua": "КРИПТА",
        "fee_tag": "Binance 0.02% / 0.05%",
        "min_stop_pct": 0.0070,
        "max_stop_pct": 0.0550,
        "atr_mult": 1.55,
        "min_rvol": 1.20,
        "min_rr": 1.80,
        "max_rr": 4.00,
        "use_btc_filter": True,
        "binance_url": "https://www.binance.com/en/futures/LAYERUSDT",
        "mexc_url": "https://www.binance.com/en/futures/LAYERUSDT",
    },
    {
        "symbol": "AGTUSDT",
        "short": "AGT",
        "label": "AGT",
        "cluster": "CRYPTO",
        "cluster_ua": "КРИПТА",
        "fee_tag": "Binance 0.02% / 0.05%",
        "min_stop_pct": 0.0080,
        "max_stop_pct": 0.0600,
        "atr_mult": 1.60,
        "min_rvol": 1.20,
        "min_rr": 1.80,
        "max_rr": 4.00,
        "use_btc_filter": True,
        "binance_url": "https://www.binance.com/en/futures/AGTUSDT",
        "mexc_url": "https://www.binance.com/en/futures/AGTUSDT",
    },
    {
        "symbol": "SAHARAUSDT",
        "short": "SAHARA",
        "label": "Sahara (SAHARA)",
        "cluster": "CRYPTO",
        "cluster_ua": "КРИПТА",
        "fee_tag": "Binance 0.02% / 0.05%",
        "min_stop_pct": 0.0075,
        "max_stop_pct": 0.0550,
        "atr_mult": 1.55,
        "min_rvol": 1.20,
        "min_rr": 1.80,
        "max_rr": 4.00,
        "use_btc_filter": True,
        "binance_url": "https://www.binance.com/en/futures/SAHARAUSDT",
        "mexc_url": "https://www.binance.com/en/futures/SAHARAUSDT",
    },
    {
        "symbol": "ALPINEUSDT",
        "short": "ALPINE",
        "label": "Alpine (ALPINE)",
        "cluster": "CRYPTO",
        "cluster_ua": "КРИПТА",
        "fee_tag": "Binance 0.02% / 0.05%",
        "min_stop_pct": 0.0065,
        "max_stop_pct": 0.0500,
        "atr_mult": 1.50,
        "min_rvol": 1.20,
        "min_rr": 1.80,
        "max_rr": 4.00,
        "use_btc_filter": True,
        "binance_url": "https://www.binance.com/en/futures/ALPINEUSDT",
        "mexc_url": "https://www.binance.com/en/futures/ALPINEUSDT",
    },
    {
        "symbol": "AKEUSDT",
        "short": "AKE",
        "label": "AKE",
        "cluster": "CRYPTO",
        "cluster_ua": "КРИПТА",
        "fee_tag": "Binance 0.02% / 0.05%",
        "min_stop_pct": 0.0080,
        "max_stop_pct": 0.0600,
        "atr_mult": 1.60,
        "min_rvol": 1.20,
        "min_rr": 1.80,
        "max_rr": 4.00,
        "use_btc_filter": True,
        "binance_url": "https://www.binance.com/en/futures/AKEUSDT",
        "mexc_url": "https://www.binance.com/en/futures/AKEUSDT",
    },
    {
        "symbol": "BANKUSDT",
        "short": "BANK",
        "label": "BANK",
        "cluster": "CRYPTO",
        "cluster_ua": "КРИПТА",
        "fee_tag": "Binance 0.02% / 0.05%",
        "min_stop_pct": 0.0080,
        "max_stop_pct": 0.0600,
        "atr_mult": 1.60,
        "min_rvol": 1.20,
        "min_rr": 1.80,
        "max_rr": 4.00,
        "use_btc_filter": True,
        "binance_url": "https://www.binance.com/en/futures/BANKUSDT",
        "mexc_url": "https://www.binance.com/en/futures/BANKUSDT",
    },
    {
        "symbol": "BTRUSDT",
        "short": "BTR",
        "label": "BTR",
        "cluster": "CRYPTO",
        "cluster_ua": "КРИПТА",
        "fee_tag": "Binance 0.02% / 0.05%",
        "min_stop_pct": 0.0080,
        "max_stop_pct": 0.0600,
        "atr_mult": 1.60,
        "min_rvol": 1.20,
        "min_rr": 1.80,
        "max_rr": 4.00,
        "use_btc_filter": True,
        "binance_url": "https://www.binance.com/en/futures/BTRUSDT",
        "mexc_url": "https://www.binance.com/en/futures/BTRUSDT",
    },
)

ACTIVE_SYMBOLS: tuple[str, ...] = tuple(item["symbol"] for item in COIN_INSTRUMENTS)
MACRO_SYMBOL = "BTCUSDT"

# Risk parameters requested by user
LEVERAGE = 1
MIN_LEVERAGE = 1
MAX_LEVERAGE = 1
TRADE_ALLOCATION_USDT = 100.0
FIXED_TP_PCT = 0.105  # +10.5% on 100 USDT notional = 10.50 USDT gross
TARGET_TP_USDT = TRADE_ALLOCATION_USDT * FIXED_TP_PCT  # 10.50 USDT
NO_STOP_LOSS = os.getenv("COIN_NO_STOP_LOSS", "1").lower() in ("1", "true", "yes", "on")
DISABLE_TIME_EXIT = os.getenv("COIN_DISABLE_TIME_EXIT", "1").lower() in ("1", "true", "yes", "on")

# Concurrency rule:
# Max 2 unprotected trades at the same time; if a trade has a locked-in BE (зафіксований Б/У),
# it no longer occupies an unprotected risk slot and a new trade may be opened.
MAX_UNPROTECTED_TRADES = int(os.getenv("COIN_MAX_UNPROTECTED", "2"))
MAX_TOTAL_POSITIONS = len(ACTIVE_SYMBOLS)
INITIAL_BALANCE_USDT = float(os.getenv("COIN_INITIAL_BALANCE", "200.0"))

# Binance Futures standard fee assumptions (USDT-M)
BINANCE_MAKER_FEE = float(os.getenv("BINANCE_MAKER_FEE_RATE", "0.0002"))
BINANCE_TAKER_FEE = float(os.getenv("BINANCE_TAKER_FEE_RATE", "0.0005"))
BINANCE_SLIPPAGE = float(os.getenv("BINANCE_SLIPPAGE_RATE", "0.0002"))

# Breakeven (Б/У) arming threshold for COIN mode (1x, no SL):
# Once price moves favorably by +BE_ARM_PCT (default +2.5%), lock BE stop at entry + buffer.
BE_ARM_PCT = float(os.getenv("COIN_BE_ARM_PCT", "0.025"))
BE_LOCK_BUFFER_PCT = float(os.getenv("COIN_BE_LOCK_BUFFER_PCT", "0.0025"))

# Probability theory overlay settings
PROB_MIN_PCT = float(os.getenv("COIN_MIN_PROB_PCT", "48.0"))
PROB_GATE_STRICT = os.getenv("COIN_PROB_GATE_STRICT", "0").lower() in ("1", "true", "yes", "on")


def fixed_tp_price(entry: float, side: int) -> float:
    """Exact +10.5% take-profit price at 1x leverage."""
    if side == 1:
        return entry * (1.0 + FIXED_TP_PCT)
    return entry * (1.0 - FIXED_TP_PCT)


def be_lock_price(entry: float, side: int) -> float:
    """Strictly profitable breakeven lock price covering Binance round-trip fees."""
    if side == 1:
        return entry * (1.0 + BE_LOCK_BUFFER_PCT)
    return entry * (1.0 - BE_LOCK_BUFFER_PCT)


def summary_dict() -> dict:
    return {
        "bot_name": BOT_NAME,
        "exchange": EXCHANGE_NAME,
        "exchange_label": EXCHANGE_LABEL,
        "symbols": list(ACTIVE_SYMBOLS),
        "leverage": LEVERAGE,
        "no_stop_loss": NO_STOP_LOSS,
        "trade_allocation_usdt": TRADE_ALLOCATION_USDT,
        "fixed_tp_pct": round(FIXED_TP_PCT * 100, 2),
        "target_tp_usdt": round(TARGET_TP_USDT, 2),
        "max_unprotected_trades": MAX_UNPROTECTED_TRADES,
        "max_total_positions": MAX_TOTAL_POSITIONS,
        "be_arm_pct": round(BE_ARM_PCT * 100, 2),
        "be_lock_buffer_pct": round(BE_LOCK_BUFFER_PCT * 100, 2),
        "probability_theory": True,
        "prob_min_pct": PROB_MIN_PCT,
        "prob_gate_strict": PROB_GATE_STRICT,
        "initial_balance_usdt": INITIAL_BALANCE_USDT,
    }
