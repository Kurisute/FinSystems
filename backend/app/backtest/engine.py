from __future__ import annotations

from dataclasses import dataclass
import math
import statistics
from typing import Any
import numpy as np

from app.core.symbols import default_lot_size, normalize_symbol, price_limit_pct
from app.providers.market_provider import market_provider


@dataclass
class PendingOrder:
    action: str               # "BUY", "SELL", "TARGET_PCT"
    value: float              # shares for BUY/SELL, target ratio (0..1) for TARGET_PCT
    signal_date: str
    reason: str = ""


class Strategy:
    """Base class for user-defined quantitative strategies."""

    def __init__(self, params: dict[str, Any] | None = None) -> None:
        self.params: dict[str, Any] = params or {}
        self._bars_seen: list[dict[str, Any]] = []
        self._pending_orders: list[PendingOrder] = []
        self.position: int = 0
        self.available_position: int = 0
        self.cash: float = 0.0
        self.portfolio_value: float = 0.0
        self.avg_cost: float = 0.0

    def on_init(self) -> None:
        """Override to initialize custom indicators or parameters."""

    def on_bar(self, bar: dict[str, Any]) -> None:
        """Override to generate trading orders on each bar."""
        raise NotImplementedError("Strategy must implement on_bar(self, bar)")

    def history(self, field: str = "close", length: int = 20) -> list[float]:
        subset = self._bars_seen[-length:] if length > 0 else []
        return [float(b[field]) for b in subset if field in b]

    def buy(self, shares: int, reason: str = "策略买入") -> None:
        if shares > 0:
            self._pending_orders.append(
                PendingOrder("BUY", float(shares), self._bars_seen[-1]["trade_date"], reason)
            )

    def sell(self, shares: int, reason: str = "策略卖出") -> None:
        if shares > 0:
            self._pending_orders.append(
                PendingOrder("SELL", float(shares), self._bars_seen[-1]["trade_date"], reason)
            )

    def order_target_percent(self, target_pct: float, reason: str = "目标仓位调整") -> None:
        clamped = max(0.0, min(1.0, float(target_pct)))
        self._pending_orders.append(
            PendingOrder("TARGET_PCT", clamped, self._bars_seen[-1]["trade_date"], reason)
        )


def _calc_fees(market: str, side: str, notional: float, commission_rate: float) -> float:
    if notional <= 0:
        return 0.0
    if market == "CN":
        comm = max(5.0, notional * commission_rate)
        stamp = notional * 0.0005 if side == "SELL" else 0.0  # A股卖出单边印花税 0.05%
        transfer = notional * 0.00001
        return round(comm + stamp + transfer, 2)
    else:
        comm = max(15.0, notional * commission_rate)
        stamp = notional * 0.0010  # 港股买卖双边印花税 0.10%
        levy = notional * 0.000085
        return round(comm + stamp + levy, 2)


def _compile_strategy_class(code: str) -> type[Strategy]:
    namespace: dict[str, Any] = {
        "Strategy": Strategy,
        "math": math,
        "statistics": statistics,
        "np": np,
    }
    exec(compile(code, "<user_strategy>", "exec"), namespace)
    target_cls: type[Strategy] | None = None
    for obj in namespace.values():
        if isinstance(obj, type) and issubclass(obj, Strategy) and obj is not Strategy:
            target_cls = obj
            break
    if target_cls is None:
        raise ValueError("策略代码中未找到继承自 `Strategy` 的策略类（如 `class CustomStrategy(Strategy):`）")
    return target_cls


def run_backtest(
    symbol: str,
    code: str,
    params: dict[str, Any] | None = None,
    start_date: str = "2023-01-01",
    end_date: str = "2026-12-31",
    initial_cash: float = 1_000_000.0,
    commission_rate: float | None = None,
    slippage_bps: float = 5.0,
    adjust: str = "hfq",
) -> dict[str, Any]:
    p = normalize_symbol(symbol)
    bars = market_provider.fetch_klines(
        symbol=p.symbol,
        period="day",
        adjust=adjust,
        count=1500,
        start_date=start_date,
        end_date=end_date,
    )
    bars = [b for b in bars if start_date <= b["trade_date"] <= end_date]
    if len(bars) < 15:
        raise ValueError(f"标的 {p.symbol} 在区间 {start_date} ~ {end_date} 内的有效日K线不足（仅 {len(bars)} 根）")

    strategy_cls = _compile_strategy_class(code)
    strat = strategy_cls(params=params or {})
    strat.on_init()

    lot_size = default_lot_size(p.market, p.symbol)
    limit_pct = price_limit_pct(p.symbol)
    eff_comm = commission_rate if commission_rate is not None else (0.00025 if p.market == "CN" else 0.0003)
    slip_ratio = slippage_bps / 10_000.0

    cash = float(initial_cash)
    position = 0
    locked_today_shares = 0
    avg_cost = 0.0
    total_fees = 0.0

    trades: list[dict[str, Any]] = []
    equity_curve: list[dict[str, Any]] = []
    pending_queue: list[PendingOrder] = []

    first_close = float(bars[0]["close"])
    peak_equity = initial_cash
    closed_trade_pnls: list[float] = []

    for idx, bar in enumerate(bars):
        t_date = bar["trade_date"]
        open_px = float(bar["open"])
        high_px = float(bar["high"])
        low_px = float(bar["low"])
        close_px = float(bar["close"])
        prev_close = float(bars[idx - 1]["close"]) if idx > 0 else open_px

        # New trading day: unlock T+1 shares bought on previous trading day
        locked_today_shares = 0

        # 1. Execute orders signaled on previous bar at today's open price
        if pending_queue and open_px > 0:
            for order in pending_queue:
                available_to_sell = position - locked_today_shares if p.market == "CN" else position
                current_eq_open = cash + position * open_px

                if order.action == "TARGET_PCT":
                    desired_val = current_eq_open * order.value
                    diff_val = desired_val - (position * open_px)
                    if diff_val > 0:
                        raw_shares = int((diff_val / (open_px * (1.0 + slip_ratio))) // lot_size) * lot_size
                        side = "BUY"
                        qty = raw_shares
                    else:
                        raw_sell = int(round(abs(diff_val) / open_px))
                        if order.value == 0.0:
                            qty = available_to_sell
                        else:
                            qty = min(available_to_sell, (raw_sell // lot_size) * lot_size)
                        side = "SELL"
                elif order.action == "BUY":
                    side = "BUY"
                    qty = (int(order.value) // lot_size) * lot_size
                else:
                    side = "SELL"
                    qty = min(available_to_sell, int(order.value))

                if qty <= 0:
                    continue

                # Check A-share one-word limit-up / limit-down unfillable condition
                if limit_pct is not None and prev_close > 0:
                    up_limit = round(prev_close * (1.0 + limit_pct), 2)
                    dn_limit = round(prev_close * (1.0 - limit_pct), 2)
                    if side == "BUY" and low_px == high_px and open_px >= up_limit * 0.998:
                        continue
                    if side == "SELL" and low_px == high_px and open_px <= dn_limit * 1.002:
                        continue

                if side == "BUY":
                    exec_px = round(open_px * (1.0 + slip_ratio), 4)
                    # Clamp qty if cash cannot cover notional + fees
                    while qty >= lot_size:
                        notional = qty * exec_px
                        fee = _calc_fees(p.market, "BUY", notional, eff_comm)
                        if notional + fee <= cash:
                            break
                        qty -= lot_size
                    if qty < lot_size:
                        continue
                    notional = qty * exec_px
                    fee = _calc_fees(p.market, "BUY", notional, eff_comm)
                    new_total_cost = avg_cost * position + notional + fee
                    position += qty
                    if p.market == "CN":
                        locked_today_shares += qty
                    avg_cost = new_total_cost / position
                    cash -= notional + fee
                    total_fees += fee
                    trades.append(
                        {
                            "trade_date": t_date,
                            "signal_date": order.signal_date,
                            "side": "BUY",
                            "price": round(exec_px, 3),
                            "shares": qty,
                            "notional": round(notional, 2),
                            "fee": fee,
                            "realized_pnl": None,
                            "reason": order.reason,
                        }
                    )
                elif side == "SELL" and qty > 0:
                    exec_px = round(open_px * (1.0 - slip_ratio), 4)
                    notional = qty * exec_px
                    fee = _calc_fees(p.market, "SELL", notional, eff_comm)
                    realized = (exec_px - avg_cost) * qty - fee
                    closed_trade_pnls.append(realized)
                    position -= qty
                    if position == 0:
                        avg_cost = 0.0
                    cash += notional - fee
                    total_fees += fee
                    trades.append(
                        {
                            "trade_date": t_date,
                            "signal_date": order.signal_date,
                            "side": "SELL",
                            "price": round(exec_px, 3),
                            "shares": qty,
                            "notional": round(notional, 2),
                            "fee": fee,
                            "realized_pnl": round(realized, 2),
                            "reason": order.reason,
                        }
                    )
            pending_queue.clear()

        # 2. Update portfolio mark-to-market at today's close & invoke strategy.on_bar
        equity_close = cash + position * close_px
        peak_equity = max(peak_equity, equity_close)
        drawdown_pct = ((equity_close - peak_equity) / peak_equity * 100.0) if peak_equity > 0 else 0.0
        benchmark_equity = initial_cash * (close_px / first_close) if first_close > 0 else initial_cash

        strat._bars_seen.append(bar)
        strat.position = position
        strat.available_position = position - locked_today_shares if p.market == "CN" else position
        strat.cash = cash
        strat.portfolio_value = equity_close
        strat.avg_cost = avg_cost
        strat._pending_orders.clear()

        strat.on_bar(bar)
        if strat._pending_orders:
            pending_queue.extend(strat._pending_orders)

        equity_curve.append(
            {
                "trade_date": t_date,
                "equity": round(equity_close, 2),
                "benchmark": round(benchmark_equity, 2),
                "cash": round(cash, 2),
                "position": position,
                "close": close_px,
                "drawdown_pct": round(drawdown_pct, 3),
            }
        )

    # 3. Compute comprehensive performance metrics
    final_equity = equity_curve[-1]["equity"]
    total_return_pct = (final_equity / initial_cash - 1.0) * 100.0
    bench_return_pct = (equity_curve[-1]["benchmark"] / initial_cash - 1.0) * 100.0
    n_days = len(equity_curve)
    years = max(n_days / 252.0, 1.0 / 252.0)
    cagr_pct = ((final_equity / initial_cash) ** (1.0 / years) - 1.0) * 100.0 if final_equity > 0 else -100.0
    max_dd_pct = min(pt["drawdown_pct"] for pt in equity_curve)

    daily_rets: list[float] = []
    for i in range(1, len(equity_curve)):
        prev_eq = equity_curve[i - 1]["equity"]
        curr_eq = equity_curve[i]["equity"]
        daily_rets.append((curr_eq / prev_eq - 1.0) if prev_eq > 0 else 0.0)

    rf_daily = 0.02 / 252.0
    if len(daily_rets) >= 2:
        mean_r = statistics.mean(daily_rets)
        std_r = statistics.stdev(daily_rets)
        ann_vol_pct = std_r * math.sqrt(252.0) * 100.0
        sharpe = ((mean_r - rf_daily) / std_r * math.sqrt(252.0)) if std_r > 1e-9 else 0.0
        downside = [min(0.0, r - rf_daily) for r in daily_rets]
        down_std = math.sqrt(sum(d * d for d in downside) / len(downside))
        sortino = ((mean_r - rf_daily) / down_std * math.sqrt(252.0)) if down_std > 1e-9 else 0.0
    else:
        ann_vol_pct, sharpe, sortino = 0.0, 0.0, 0.0

    calmar = (cagr_pct / abs(max_dd_pct)) if max_dd_pct < -1e-6 else 0.0
    wins = [x for x in closed_trade_pnls if x > 0]
    losses = [abs(x) for x in closed_trade_pnls if x <= 0]
    win_rate_pct = (len(wins) / len(closed_trade_pnls) * 100.0) if closed_trade_pnls else 0.0
    profit_factor = (sum(wins) / sum(losses)) if sum(losses) > 0 else (99.0 if wins else 0.0)

    metrics = {
        "market": p.market,
        "currency": p.currency,
        "settlement_rule": "T+1 (A股交收)" if p.market == "CN" else "T+0 (港股交收)",
        "lot_size": lot_size,
        "trading_days": n_days,
        "initial_cash": round(initial_cash, 2),
        "final_equity": round(final_equity, 2),
        "total_return_pct": round(total_return_pct, 2),
        "benchmark_return_pct": round(bench_return_pct, 2),
        "alpha_pct": round(total_return_pct - bench_return_pct, 2),
        "annualized_return_pct": round(cagr_pct, 2),
        "annualized_volatility_pct": round(ann_vol_pct, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "sharpe_ratio": round(sharpe, 2),
        "sortino_ratio": round(sortino, 2),
        "calmar_ratio": round(calmar, 2),
        "total_trades": len(trades),
        "closed_roundtrips": len(closed_trade_pnls),
        "win_rate_pct": round(win_rate_pct, 1),
        "profit_factor": round(profit_factor, 2),
        "total_fees": round(total_fees, 2),
    }

    return {
        "symbol": p.symbol,
        "metrics": metrics,
        "equity_curve": equity_curve,
        "trades": trades,
    }
