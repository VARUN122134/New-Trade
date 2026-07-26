# New Trade — NIFTY Options Backtesting Suite

Suite of Python scripts for backtesting NIFTY options trading strategies using Multi-Timeframe Analysis (MTFA) with EMA crossovers and RSI confirmation.

## Tech Stack

- **Python 3**
- **yfinance** — market data
- **pandas** — data manipulation
- **numpy** — numerical operations

## Scripts

| File | Description |
|---|---|
| `v16.py` | Strategy v16 parameter set |
| `v18.py` | Strategy v18 parameter set |
| `300.py` | 300-series configuration |

## Data

- `NIFTY 50.csv` — historical price data
- `15minute/` — 15-min candle data folder
- `5minute/` — 5-min candle data folder

## Features

- EMA 9/21 crossover with RSI confirmation (>55 for calls, <45 for puts)
- Multi-Timeframe Analysis: 5-min signals with 15-min trend confirmation
- Target 1 profit booking
- Trailing stop-loss with breakeven
- Dynamic trend reversal exit
- Grid optimization across 4 parameter sets
- Indian market hours filter (9:15 AM – 3:30 PM)
- Detailed trade logging to CSV

## Setup

```bash
cd "E:\New Trade"
pip install yfinance pandas numpy
```

## How to Run

```bash
python v16.py
python v18.py
python 300.py
```

Output logs are saved as CSV files in the same directory for analysis.

## Author

**Varun C**
