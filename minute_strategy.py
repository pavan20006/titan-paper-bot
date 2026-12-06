"""Replay the previous-candle BTC strategy on consecutive 1-minute OHLC bars."""

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path

MINUTE = timedelta(minutes=1)
SIZE = Decimal("0.1")
LEVERAGE = 20
MIN_STOP_FRACTION = Decimal("0.0003")


@dataclass(frozen=True)
class Candle:
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True)
class Bracket:
    side: str
    entry: Decimal
    stop: Decimal
    target: Decimal


def bracket_for_fill(side, entry, stop, liquidation):
    """Compute the target using the fill and validate the actual stop and liquidation."""
    if side == "long":
        risk = entry - stop
        target = entry + 2 * risk
        liquidation_is_beyond_stop = liquidation < stop
    else:
        risk = stop - entry
        target = entry - 2 * risk
        liquidation_is_beyond_stop = liquidation > stop
    if risk < entry * MIN_STOP_FRACTION or not liquidation_is_beyond_stop or target <= 0:
        return None
    return Bracket(side, entry, stop, target)


def read_candles(path):
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        fields = ("timestamp", "open", "high", "low", "close")
        if not set(fields).issubset(reader.fieldnames or []):
            raise ValueError("CSV must contain timestamp,open,high,low,close")

        prior = None
        for row in reader:
            now = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
            if now.utcoffset() is None or now.second or now.microsecond:
                raise ValueError("Use timezone-aware candle opening timestamps on the minute")
            if prior is not None and now - prior != MINUTE:
                raise ValueError("Expected consecutive one-minute candles")

            prices = [Decimal(row[field]) for field in fields[1:]]
            if any(not price.is_finite() or price <= 0 for price in prices):
                raise ValueError("OHLC prices must be finite and positive")
            opening, high, low, close = prices
            if low > min(opening, close) or high < max(opening, close):
                raise ValueError("OHLC prices are inconsistent")
            yield Candle(now, opening, high, low, close)
            prior = now


def replay(candles, fee_rate):
    trades = []
    previous = None
    position = None
    opened_at = None
    for candle in candles:
        if position is None and previous is not None and previous.close != previous.open:
            side = "long" if previous.close > previous.open else "short"
            stop = previous.low if side == "long" else previous.high
            # Paper-only isolated liquidation estimate, excluding maintenance margin.
            direction = 1 if side == "long" else -1
            liquidation = candle.open * (1 - Decimal(direction) / LEVERAGE)
            position = bracket_for_fill(side, candle.open, stop, liquidation)
            opened_at = candle.timestamp

        if position is not None:
            long = position.side == "long"
            stop_hit = candle.low <= position.stop if long else candle.high >= position.stop
            target_hit = candle.high >= position.target if long else candle.low <= position.target
            gap_to_stop = candle.open <= position.stop if long else candle.open >= position.stop
            gap_to_target = candle.open >= position.target if long else candle.open <= position.target
            if stop_hit or target_hit:
                # If both levels are touched after the open, OHLC cannot determine which came first.
                if gap_to_stop:
                    reason, exit_price = "stop", candle.open
                elif gap_to_target:
                    reason, exit_price = "target", position.target
                elif stop_hit:
                    reason, exit_price = "stop", position.stop
                else:
                    reason, exit_price = "target", position.target
                notional = SIZE * (position.entry + exit_price)
                gross = SIZE * (exit_price - position.entry) * (1 if long else -1)
                trades.append({
                    "opened_at": opened_at.isoformat(),
                    "exit_candle": candle.timestamp.isoformat(),
                    "side": position.side,
                    "entry": str(position.entry),
                    "stop": str(position.stop),
                    "target": str(position.target),
                    "exit": str(exit_price),
                    "reason": reason,
                    "volume_usdcx": str(notional),
                    "net_pnl_usdcx": str(gross - notional * fee_rate),
                })
                position = None
        previous = candle
    if previous is None:
        raise ValueError("No candles supplied")

    return {
        "mode": "paper",
        "size_btc": str(SIZE),
        "leverage": LEVERAGE,
        "margin_mode": "isolated",
        "closed_trade_volume_usdcx": str(sum(Decimal(t["volume_usdcx"]) for t in trades)),
        "net_realized_pnl_usdcx": str(sum(Decimal(t["net_pnl_usdcx"]) for t in trades)),
        "trades": trades,
        "open_position": None if position is None else {
            "opened_at": opened_at.isoformat(),
            "side": position.side,
            "entry": str(position.entry),
            "stop": str(position.stop),
            "target": str(position.target),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True, type=Path)
    parser.add_argument("--fee-bps", type=Decimal, default=Decimal(4))
    args = parser.parse_args()
    if not args.fee_bps.is_finite() or not 0 <= args.fee_bps <= 100:
        parser.error("--fee-bps must be between 0 and 100")
    try:
        report = replay(read_candles(args.csv), args.fee_bps / 10000)
    except (OSError, InvalidOperation, ValueError, TypeError, AttributeError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
