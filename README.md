# Titan strategy paper bot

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
