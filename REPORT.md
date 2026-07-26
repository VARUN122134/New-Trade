# New Trade — NIFTY Options Backtesting Suite

**Author:** Varun C  
**Date:** July 2026  
**Version:** 1.0.0

---

## Table of Contents

1. [Introduction](#introduction)
2. [System Architecture](#system-architecture)
3. [Technology Stack](#technology-stack)
4. [Features in Detail](#features-in-detail)
5. [Implementation Details](#implementation-details)
6. [Usage Guide](#usage-guide)
7. [Results & Conclusion](#results--conclusion)
8. [Future Scope](#future-scope)
9. [References](#references)

---

## Introduction

### Problem Statement

Retail options traders lack systematic, backtested strategies. Most trading decisions are based on intuition rather than data. This project aims to build a quantitative backtesting engine for NIFTY options using widely accepted technical indicators.

### Objectives

- Implement EMA 9/21 crossover with RSI filter for trade signals
- Validate signal quality using Multi-Timeframe Analysis (5-min + 15-min)
- Backtest across multiple parameter configurations for robustness
- Log every trade with detailed entry/exit rationale
- Operate within Indian market trading hours

---

## System Architecture

```
┌──────────────────────────────────────────┐
│          Data Acquisition Layer           │
│  yfinance → NIFTY 50 historical OHLCV    │
│  Resampled to 5-min and 15-min candles   │
└──────────────────┬───────────────────────┘
                   │
┌──────────────────▼───────────────────────┐
│         Signal Generation Layer          │
│  EMA 9/21 crossover detection            │
│  RSI (14-period) confirmation            │
│  5-min signal + 15-min trend filter      │
└──────────────────┬───────────────────────┘
                   │
┌──────────────────▼───────────────────────┐
│        Trade Execution Layer             │
│  Entry at signal + 1 candle              │
│  Target 1, trailing stop, breakeven      │
│  Trend reversal exit                     │
└──────────────────┬───────────────────────┘
                   │
┌──────────────────▼───────────────────────┐
│          Logging & Analytics             │
│  Trade journal CSV                       │
│  Win rate, P&L, Sharpe (analysis)        │
└──────────────────────────────────────────┘
```

---

## Technology Stack

| Technology | Purpose |
|---|---|
| **Python 3** | Core scripting language |
| **yfinance** | Free NIFTY 50 historical data |
| **pandas** | Candle resampling, signal calculations, CSV I/O |
| **numpy** | Vectorized EMA/RSI computations |

---

## Features in Detail

### 1. EMA 9/21 Crossover

Fast EMA (9 periods) crossing above slow EMA (21 periods) generates a **call** signal; crossing below generates a **put** signal. EMAs are recalculated on each new candle.

### 2. RSI Confirmation

RSI (14-period) acts as a filter:
- **Call signal** only if RSI > 55 ( bullish momentum)
- **Put signal** only if RSI < 45 (bearish momentum)
- Prevents whipsaw entries in ranging markets

### 3. Multi-Timeframe Analysis (MTFA)

- Primary signal on **5-min** chart
- Trend direction confirmed on **15-min** chart
- If 15-min trend disagrees with 5-min signal, the trade is skipped
- Reduces false signals during intraday noise

### 4. Risk Management

- **Target 1**: First profit target booked immediately
- **Trailing Stop**: Moves stop-loss to breakeven after Target 1 hit, then trails at 1 ATR
- **Breakeven**: Once price moves favorably, stop-loss is raised to entry price
- **Trend Reversal Exit**: If EMA crossover reverses, position is exited immediately

### 5. Grid Optimization

Four parameter sets tested per script:
- EMA fast: 8–10 | EMA slow: 20–22
- RSI threshold: 50–60 / 40–50
- ATR multiplier: 1.0–2.0

### 6. Market Hours Filter

Trades only considered between 9:15 AM and 3:30 PM IST. Any signal outside these hours is discarded.

### 7. Trade Logging

Each trade is logged to CSV with:
- Entry time, price, side (CE/PE)
- Exit time, price, reason
- P&L, duration, parameter set ID

---

## Implementation Details

- **Data resampling**: `pandas.DataFrame.resample('5min')` and `resample('15min')`
- **EMA**: `df['ema9'] = df['close'].ewm(span=9).mean()`
- **RSI**: Custom function using Wilder's smoothing method
- **Vectorization**: All signal calculations are vectorized for performance
- **Caching**: Downloaded data cached locally to avoid redundant yfinance requests

---

## Usage Guide

1. Ensure `NIFTY 50.csv` exists or let yfinance download it
2. Run any script:
   ```
   python v16.py
   ```
3. Monitor console output for trade signals
4. Review generated CSV for detailed trade log
5. Analyze results using any spreadsheet tool

---

## Results & Conclusion

The MTFA approach with EMA + RSI produces a reasonable signal-to-noise ratio for NIFTY options during trending intraday sessions. Grid optimization helps identify robust parameter sets. The logging system enables detailed post-hoc analysis of every trade.

---

## Future Scope

- Add machine learning for dynamic parameter tuning
- Incorporate options Greeks (delta, IV) for premium pricing
- Live trading integration with broker APIs (Zerodha, Angel)
- Multi-index backtesting (BANKNIFTY, FINNIFTY)
- Web dashboard for visual analysis
- Walk-forward optimization

---

## References

- yfinance Docs: https://github.com/ranaroussi/yfinance
- Pandas Documentation: https://pandas.pydata.org
- NIFTY 50 Data: https://www.nseindia.com
- Wilder's RSI: J. Welles Wilder, "New Concepts in Technical Trading Systems"
