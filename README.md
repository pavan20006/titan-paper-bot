# Titan Paper Trading Bot uses

An offline Python simulator for BTC, ETH, and SOL perpetual futures. Replay trading strategies using synthetic or CSV price data, including a one-minute BTC strategy with a 1:2 risk-to-reward target. The bot reports simulated fills, fees, and trading volume.

Run with Python 3.10 or newer. The runner works offline and requires no dependencies.

```sh
python3 bot.py --demo --mode mixed
python3 bot.py --demo --mode volume --trips-per-hour 4
python3 bot.py --csv prices.csv --mode trend --hold-hours 48
```

Use this CSV format with one consecutive row per hour:

```csv
timestamp,BTC,ETH,SOL
2026-10-27T00:00:00Z,70000,3000,150
2026-10-27T01:00:00Z,70100,3010,151
```

- `trend` opens directional positions from the previous hourly price change.
- `mixed` uses BTC and ETH for directional positions and SOL for round trips.
- `volume` runs SOL round trips. Each trip takes two fills at the hourly mark and incurs two simulated fees.

The runner automatically credits paper funds once per UTC day. Open positions use
isolated margin and are marked to market at the end of each reporting week.
Weeks are consecutive 168-hour blocks from the first supplied price. Dollar
metrics use simulated USDC. Use `--help` for available settings.

The model samples exits hourly and assumes fills at the supplied price, with
no slippage, funding, order-book effects or maintenance margin. Its weekly
reports show volume, fees, fills, paper faucet credits, liquidations and equity.
Titan account onboarding, faucet calls, order placement, points and rank require
a separate testnet integration.

## One-minute BTC candle strategy

```sh
python3 minute_strategy.py --csv examples/btc-1m.csv
```

The synthetic example opens at 44,100, sets the stop at 43,950, and exits
at the 44,400 target. Replace the example file with your own data for a replay.

Supply consecutive BTC candles with timezone-aware opening timestamps and the
columns `timestamp,open,high,low,close`. A green closed candle signals a long,
a red one signals a short, and a doji is skipped. The simulated position is
0.1 BTC at 20× isolated leverage. The previous candle's low or high sets the
stop, and the target is twice the risk from the simulated fill.

The replay enters at the next candle's opening price. If both exits are
touched within a candle and neither triggered at its open, it assumes the
stop went first. The default simulated taker fee is 4 bps per fill. The
liquidation check is an approximation that excludes maintenance margin,
and the replay does not model a collateral balance, funding, or exchange
liquidations. Positions still open at the end are reported separately.

For a future live adapter, verify the exact isolated liquidation price using
Titan, recompute the target from the confirmed fill, and verify both
exchange-side reduce-only exits. This replay places no Titan orders.
