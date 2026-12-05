"""Replay testnet strategy variants against hourly cryptocurrency prices."""

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from itertools import groupby
import json
import math
from pathlib import Path

SYMBOLS = ("BTC", "ETH", "SOL")
HOUR = timedelta(hours=1)


@dataclass
class Position:
    quantity: float
    entry: float
    margin: float
    opened: datetime


class PaperAccount:
    def __init__(self, fee, leverage):
        self.cash = 0.0
        self.fee = fee
        self.leverage = leverage
        self.positions = {}
        self.stats = dict(faucet=0, volume=0.0, fills=0, fees=0.0, liquidations=0)

    def fill(self, notional):
        fee = notional * self.fee
        self.stats["volume"] += notional
        self.stats["fills"] += 1
        self.stats["fees"] += fee
        return fee

    def open(self, symbol, side, margin, price, now):
        margin = min(margin, self.cash / (1 + self.leverage * self.fee))
        if margin < 1:
            return
        notional = margin * self.leverage
        self.positions[symbol] = Position(side * notional / price, price, margin, now)
        self.cash -= margin + self.fill(notional)

    def close(self, symbol, price):
        position = self.positions.pop(symbol)
        fee = self.fill(abs(position.quantity) * price)
        collateral = position.margin + position.quantity * (price - position.entry) - fee
        self.stats["liquidations"] += int(collateral <= 0)
        self.cash += max(0.0, collateral)

    def round_trip(self, price, margin, now):
        self.open("SOL", 1, margin, price, now)
        if "SOL" in self.positions:
            self.close("SOL", price)


def read_prices(path):
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"timestamp", *SYMBOLS}.issubset(reader.fieldnames or []):
            raise ValueError("CSV must contain timestamp,BTC,ETH,SOL")
        previous = None
        for row in reader:
            now = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
            if now.tzinfo is None or now.minute or now.second or now.microsecond:
                raise ValueError("Use timezone-aware timestamps on the hour")
            now = now.astimezone(timezone.utc)
            if previous is not None and now - previous != HOUR:
                raise ValueError("Expected consecutive hourly timestamps")
            previous = now
            prices = {symbol: float(row[symbol]) for symbol in SYMBOLS}
            if any(not math.isfinite(price) or price <= 0 for price in prices.values()):
                raise ValueError("Prices must be finite and positive")
            yield now, prices


def demo_prices():
    start = datetime(2026, 10, 27, tzinfo=timezone.utc)
    for hour in range(37 * 24):
        yield start + hour * HOUR, {
            symbol: base * (1 + 0.08 * math.sin(hour / (29 + index * 9) + index))
            for index, (symbol, base) in enumerate(zip(SYMBOLS, (70_000, 3_000, 150)))
        }


def replay(rows, mode, fee, leverage, daily_faucet, hold_hours, trips):
    account = PaperAccount(fee, leverage)
    yesterday = None
    prior = None
    for index, (now, prices) in enumerate(rows):
        week = index // 168
        if now.date() != yesterday:
            account.cash += daily_faucet
            account.stats["faucet"] += daily_faucet
            yesterday = now.date()

        for symbol, position in list(account.positions.items()):
            price = prices[symbol]
            move = (price - position.entry) / position.entry
            signed_move = math.copysign(1, position.quantity) * move
            if (signed_move <= -0.02 or signed_move >= 0.04
                    or signed_move <= -1 / leverage
                    or now - position.opened >= hold_hours * HOUR):
                account.close(symbol, price)

        if mode != "volume" and prior is not None:
            symbols = ("BTC", "ETH") if mode == "mixed" else SYMBOLS
            available = [symbol for symbol in symbols if symbol not in account.positions]
            if available:
                budget = account.cash * (0.78 if mode == "mixed" else 0.95)
                for symbol in available:
                    change = prices[symbol] / prior[symbol] - 1
                    if abs(change) >= 0.001:
                        account.open(symbol, 1 if change > 0 else -1,
                                     budget / len(available), prices[symbol], now)

        if mode != "trend":
            for _ in range(trips):
                account.round_trip(prices["SOL"], account.cash * 0.25, now)
        prior = prices
        equity = account.cash + sum(
            max(0, pos.margin + pos.quantity * (prices[symbol] - pos.entry))
            for symbol, pos in account.positions.items()
        )
        yield week, dict(account.stats, equity=equity)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Use synthetic prices")
    source.add_argument("--csv", type=Path, help="Read hourly prices from a CSV")
    parser.add_argument("--mode", choices=("trend", "mixed", "volume"), default="mixed")
    parser.add_argument("--fee-bps", type=float, default=5)
    parser.add_argument("--leverage", type=float, default=10)
    parser.add_argument("--hold-hours", type=int, default=24)
    parser.add_argument("--faucet", type=float, default=10_000)
    parser.add_argument("--trips-per-hour", type=int, default=1)
    args = parser.parse_args()
    if not (0 <= args.fee_bps <= 100 and 1 <= args.leverage <= 50
            and math.isfinite(args.faucet) and 0 <= args.faucet <= 1e9
            and 1 <= args.hold_hours <= 168 and 1 <= args.trips_per_hour <= 60):
        parser.error("Strategy parameters are out of range")

    previous = {}
    reports = []
    try:
        rows = demo_prices() if args.demo else read_prices(args.csv)
        snapshots = replay(rows, args.mode, args.fee_bps / 10000, args.leverage,
                           args.faucet, args.hold_hours, args.trips_per_hour)
        for week, group in groupby(snapshots, key=lambda snapshot: snapshot[0]):
            for _, stats in group:
                pass
            report = {key: round(value - previous.get(key, 0), 2)
                      for key, value in stats.items() if key != "equity"}
            reports.append(dict(week=week + 1, equity=round(stats["equity"], 2), **report))
            previous = stats
    except (OSError, ValueError, TypeError) as error:
        parser.error(str(error))
    if not reports:
        parser.error("No prices supplied")
    print(json.dumps(dict(mode=args.mode, source="synthetic" if args.demo else "csv",
                          weekly=reports), indent=2))


if __name__ == "__main__":
    main()
