"""Probability Theory Engine for COIN Bot (Binance Futures).

Combines three mathematically grounded estimators on top of all existing setups:
1. Beta-Binomial Bayesian posterior win probability P_bayes(win | setup, symbol, history)
2. Geometric Brownian Motion (GBM) drift-adjusted first-passage barrier touch probability
   for reaching the +10.5% TP target before an equal adverse excursion (-10.5%)
3. Expected Value (EV in USDT per 100 USDT trade at 1x) and Fractional Kelly sizing advisory

Also updates probability annotations in real time on every scan without silently
discarding valid setup history when samples are still sparse.
"""
from __future__ import annotations

import math
from typing import Any

from coin_config import (
    BINANCE_MAKER_FEE,
    BINANCE_SLIPPAGE,
    BINANCE_TAKER_FEE,
    FIXED_TP_PCT,
    PROB_GATE_STRICT,
    PROB_MIN_PCT,
    TRADE_ALLOCATION_USDT,
)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bayesian_win_prob(
    wins: int,
    losses: int,
    *,
    prior_alpha: float = 5.0,
    prior_beta: float = 5.0,
    regime_likelihood_ratio: float = 1.0,
) -> tuple[float, float, float]:
    """Return (posterior_p, ci_low, ci_high) using Beta-Binomial conjugate update + Bayes factor."""
    a = max(0.5, prior_alpha + max(0, int(wins)))
    b = max(0.5, prior_beta + max(0, int(losses)))
    base_p = a / (a + b)

    # Apply Bayes odds update for current market regime/confluence
    lr = _clamp(float(regime_likelihood_ratio), 0.55, 1.85)
    odds = (base_p / max(1e-9, 1.0 - base_p)) * lr
    post_p = odds / (1.0 + odds)

    # Normal approximation 90% credible interval around posterior mean
    n_eff = a + b
    std = math.sqrt(max(1e-9, post_p * (1.0 - post_p) / (n_eff + 1.0)))
    return (
        _clamp(post_p, 0.05, 0.95),
        _clamp(post_p - 1.645 * std, 0.01, 0.99),
        _clamp(post_p + 1.645 * std, 0.01, 0.99),
    )


def gbm_barrier_touch_prob(
    closes: list[float],
    side: int,
    *,
    tp_pct: float = FIXED_TP_PCT,
    adverse_pct: float = FIXED_TP_PCT,
    horizon_bars: int = 96,
) -> float:
    """Estimate P(price hits +tp_pct before -adverse_pct) from closed log returns.

    Uses the classic gambler's ruin / Brownian motion hitting probability:
      for drift nu = mu - 0.5 * sigma^2:
      if |nu| ~ 0 -> P = b / (a + b)
      else        -> P = (1 - exp(-2 * nu * b / sigma^2)) / (1 - exp(-2 * nu * (a + b) / sigma^2))
    where a = ln(1 + tp_pct) and b = -ln(1 - adverse_pct) oriented along `side`.
    """
    if len(closes) < 16 or side not in (-1, 1):
        return 0.50
    rets: list[float] = []
    for i in range(1, len(closes)):
        p0, p1 = float(closes[i - 1]), float(closes[i])
        if p0 > 0 and p1 > 0 and math.isfinite(p0) and math.isfinite(p1):
            rets.append(math.log(p1 / p0))
    if len(rets) < 12:
        return 0.50

    sample = rets[-min(len(rets), horizon_bars):]
    n = len(sample)
    mean_r = sum(sample) / n
    var_r = sum((r - mean_r) ** 2 for r in sample) / max(1, n - 1)
    sigma2 = max(var_r, 1e-8)

    # Orient drift in the trade direction and damp extremes so noisy memecoins stay calibrated
    raw_nu = side * (mean_r - 0.5 * sigma2)
    nu = _clamp(raw_nu, -0.008, 0.008)

    a = math.log(1.0 + max(0.005, tp_pct))
    b = -math.log(max(0.05, 1.0 - max(0.005, adverse_pct)))

    k = (2.0 * nu) / sigma2
    if abs(k * (a + b)) < 1e-4:
        return _clamp(b / (a + b), 0.10, 0.90)

    # Bound exponent for numerical stability
    kb = _clamp(k * b, -20.0, 20.0)
    kab = _clamp(k * (a + b), -20.0, 20.0)
    denom = 1.0 - math.exp(-kab)
    if abs(denom) < 1e-9:
        return _clamp(b / (a + b), 0.10, 0.90)
    prob = (1.0 - math.exp(-kb)) / denom
    return _clamp(prob, 0.10, 0.90)


def _extract_regime_lr(context: dict[str, Any], side: int) -> tuple[float, list[str]]:
    """Compute a modest Bayes factor from existing bot signals without overfitting."""
    lr = 1.0
    notes: list[str] = []

    h1_bias = context.get("h1_bias") or context.get("trend_bias") or 0
    if h1_bias == side:
        lr *= 1.15
        notes.append("H1 за трендом")
    elif h1_bias == -side:
        lr *= 0.88
        notes.append("H1 проти тренду")

    rvol = float(context.get("rvol") or 0.0)
    if rvol >= 1.5:
        lr *= 1.10
        notes.append(f"RVOL {rvol:.2f}×")
    elif 0 < rvol < 0.85:
        lr *= 0.92

    eff = float(context.get("trend_efficiency") or 0.0)
    if eff >= 0.55:
        lr *= 1.08
        notes.append("Висока ефективність тренду")

    setup = str(context.get("setup") or context.get("family") or "").upper()
    if any(k in setup for k in ("LIQUIDITY_SWEEP", "FAILED_BREAKOUT", "BREAKOUT_RETEST")):
        lr *= 1.08
        notes.append("Сильний тип сетапу")

    btc_side = context.get("btc_bias") or 0
    if btc_side == side:
        lr *= 1.06
        notes.append("BTC підтримує")
    elif btc_side == -side:
        lr *= 0.90
        notes.append("BTC проти")

    return _clamp(lr, 0.60, 1.75), notes


def evaluate_setup_probability(
    *,
    symbol: str,
    side: int,
    closes: list[float],
    setup_name: str = "",
    history: list[dict[str, Any]] | None = None,
    context: dict[str, Any] | None = None,
    allocation_usdt: float = TRADE_ALLOCATION_USDT,
    tp_pct: float = FIXED_TP_PCT,
) -> dict[str, Any]:
    """Compute unified Probability Theory metrics for a trading candidate."""
    ctx = dict(context or {})
    if setup_name and "setup" not in ctx:
        ctx["setup"] = setup_name

    wins = 0
    losses = 0
    for h in history or []:
        if not isinstance(h, dict):
            continue
        same_sym = str(h.get("symbol") or "").upper() == str(symbol or "").upper()
        same_setup = bool(setup_name) and str(h.get("setup") or h.get("v167_route") or "") == setup_name
        if not (same_sym or same_setup):
            continue
        pnl = float(h.get("net_usd") or 0.0)
        if pnl > 0:
            wins += 1
        elif pnl < 0:
            losses += 1

    lr, notes = _extract_regime_lr(ctx, side)
    p_bayes, ci_lo, ci_hi = bayesian_win_prob(wins, losses, regime_likelihood_ratio=lr)
    p_gbm = gbm_barrier_touch_prob(closes, side, tp_pct=tp_pct, adverse_pct=tp_pct)

    # Weighted blend: Bayesian posterior (55%) + GBM hitting probability (45%)
    p_win = _clamp(0.55 * p_bayes + 0.45 * p_gbm, 0.05, 0.95)
    p_loss = 1.0 - p_win

    # Binance round-trip fee drag (maker entry + taker/maker exit + slippage)
    round_trip_fee = allocation_usdt * (BINANCE_MAKER_FEE + BINANCE_TAKER_FEE + BINANCE_SLIPPAGE)
    gross_tp_usdt = allocation_usdt * tp_pct
    net_tp_usdt = gross_tp_usdt - round_trip_fee

    # Because there is no hard SL before BE, use symmetric target distance (10.5%) as EV risk baseline
    ref_loss_usdt = gross_tp_usdt + round_trip_fee
    ev_usdt = p_win * net_tp_usdt - p_loss * ref_loss_usdt

    # Kelly criterion (informational fraction of allocation)
    b_ratio = net_tp_usdt / max(1e-6, ref_loss_usdt)
    kelly_raw = (p_win * b_ratio - p_loss) / max(1e-6, b_ratio)
    kelly_pct = _clamp(kelly_raw * 100.0, 0.0, 100.0)

    prob_pct = round(p_win * 100.0, 1)
    passed = (prob_pct >= PROB_MIN_PCT) if PROB_GATE_STRICT else True

    if prob_pct >= 62.0 and ev_usdt > 0:
        verdict = "ВИСОКА ЙМОВІРНІСТЬ"
    elif prob_pct >= 52.0 and ev_usdt >= 0:
        verdict = "ПОЗИТИВНЕ ОЧІКУВАННЯ"
    elif prob_pct >= 45.0:
        verdict = "НЕЙТРАЛЬНО"
    else:
        verdict = "НИЗЬКА ЙМОВІРНІСТЬ"

    return {
        "model": "COIN_PROB_BAYES_GBM_V1",
        "p_win_pct": prob_pct,
        "p_bayes_pct": round(p_bayes * 100.0, 1),
        "p_gbm_pct": round(p_gbm * 100.0, 1),
        "ci90_low_pct": round(ci_lo * 100.0, 1),
        "ci90_high_pct": round(ci_hi * 100.0, 1),
        "ev_usdt": round(ev_usdt, 2),
        "kelly_pct": round(kelly_pct, 1),
        "sample_n": wins + losses,
        "wins": wins,
        "losses": losses,
        "bayes_factor": round(lr, 3),
        "factors": notes,
        "net_tp_usdt": round(net_tp_usdt, 2),
        "verdict_ua": verdict,
        "gate_passed": passed,
        "gate_strict": PROB_GATE_STRICT,
        "min_prob_pct": PROB_MIN_PCT,
    }
