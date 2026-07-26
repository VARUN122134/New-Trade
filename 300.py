# backtest_bot_pro_v17.py
# The Grid Search Optimizer (Stress Testing Parameters)

import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import warnings

warnings.filterwarnings('ignore')

# ---------------- USER INPUT ----------------

print("--- NIFTY MTFA GRID OPTIMIZER ---")
DAYS = int(input("Enter backtest period (Max 50 days): "))
DAYS = min(DAYS, 50)
INITIAL_CAPITAL = 10000.0

# ---------------- SETTINGS ----------------

LOT_SIZE = 25
MAX_LOTS = 2
DELTA = 0.5
BROKERAGE_FEE = 40.0
SYMBOL = "^NSEI"

# The Combinations we are testing (Target_1, Stoploss)
PARAMETER_GRID = [
    {"name": "Fast Scalper", "t1": 10, "sl": 10},
    {"name": "V15 Baseline", "t1": 20, "sl": 20},
    {"name": "Tight Runner", "t1": 30, "sl": 15},
    {"name": "Wide Swing", "t1": 40, "sl": 30}
]

END_DATE = datetime.today()
DOWNLOAD_START = END_DATE - timedelta(days=DAYS + 5)


# ---------------- INDICATORS ----------------

def ema(series, period):
    return series.ewm(span=period, adjust=False).mean()


def rsi(series, period=14):
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    avg_gain = gain.rolling(period).mean()
    avg_loss = loss.rolling(period).mean()
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def prepare(df):
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    if df.index.tzinfo is None:
        df.index = df.index.tz_localize('UTC').tz_convert('Asia/Kolkata')
    else:
        df.index = df.index.tz_convert('Asia/Kolkata')

    df["EMA9"] = ema(df["Close"], 9)
    df["EMA21"] = ema(df["Close"], 21)
    df["EMA50"] = ema(df["Close"], 50)
    df["MTF_EMA_FAST"] = ema(df["Close"], 27)
    df["MTF_EMA_SLOW"] = ema(df["Close"], 63)
    df["RSI"] = rsi(df["Close"], 14)

    df["Prev_EMA9"] = df["EMA9"].shift(1)
    df["Prev_EMA21"] = df["EMA21"].shift(1)
    return df.dropna()


# ---------------- DOWNLOAD ----------------

print(f"\nFetching Data...")
df = yf.download(SYMBOL, start=DOWNLOAD_START.strftime("%Y-%m-%d"), end=END_DATE.strftime("%Y-%m-%d"), interval="5m",
                 auto_adjust=True, progress=False)
if df.empty: raise Exception("Failed to download data.")
market = prepare(df)
all_dates = market.index[market.index >= pd.Timestamp(END_DATE - timedelta(days=DAYS), tz='Asia/Kolkata')]

# ---------------- OPTIMIZER ENGINE ----------------

results = []

print(f"Running Stress Test across {len(PARAMETER_GRID)} parameter sets...\n")

for params in PARAMETER_GRID:
    cash = INITIAL_CAPITAL
    position = None
    trades = 0
    wins = 0
    traded_today = None

    TARGET_1_POINTS = params["t1"]
    STOPLOSS_POINTS = params["sl"]

    for current_time in all_dates:
        current_date = current_time.date()
        hour = current_time.hour
        minute = current_time.minute
        force_exit = (hour == 15 and minute >= 15)
        row = market.loc[current_time]

        if traded_today != current_date:
            traded_today = None

        if position is not None:
            high_price = float(row["High"])
            low_price = float(row["Low"])
            close_price = float(row["Close"])
            trend_reversed = False

            if position["type"] == "CALL":
                position["highest_reached"] = max(position["highest_reached"], high_price)
                pts_gained = position["highest_reached"] - position["entry_idx_price"]
                pts_current_low = low_price - position["entry_idx_price"]
                if row["EMA9"] < row["EMA21"]: trend_reversed = True
            else:
                position["highest_reached"] = min(position["highest_reached"], low_price)
                pts_gained = position["entry_idx_price"] - position["highest_reached"]
                pts_current_low = position["entry_idx_price"] - high_price
                if row["EMA9"] > row["EMA21"]: trend_reversed = True

            current_sl_pts = 0 if position["t1_hit"] else -STOPLOSS_POINTS

            if pts_gained >= TARGET_1_POINTS and not position["t1_hit"] and position["lots"] > 1:
                cash += ((TARGET_1_POINTS * DELTA) * LOT_SIZE) - BROKERAGE_FEE
                position["lots"] -= 1
                position["t1_hit"] = True

            exit_reason = ""
            if pts_current_low <= current_sl_pts:
                idx_exit_price = position["entry_idx_price"] + current_sl_pts if position["type"] == "CALL" else \
                position["entry_idx_price"] - current_sl_pts
                exit_reason = "SL"
            elif trend_reversed and position["t1_hit"]:
                idx_exit_price = close_price
                exit_reason = "TREND"
            elif force_exit:
                idx_exit_price = close_price
                exit_reason = "TIME"

            if exit_reason != "":
                idx_points_captured = (idx_exit_price - position["entry_idx_price"]) if position[
                                                                                            "type"] == "CALL" else (
                            position["entry_idx_price"] - idx_exit_price)
                net_profit = (idx_points_captured * DELTA * position["lots"] * LOT_SIZE) - BROKERAGE_FEE
                cash += net_profit
                trades += 1
                if net_profit > 0 or position["t1_hit"]: wins += 1
                position = None

        valid_time_to_buy = (hour == 9 and minute >= 30) or (hour > 9 and hour < 14)
        if position is None and valid_time_to_buy and traded_today != current_date:
            idx_price = float(row["Close"])
            call_signal = (row["EMA9"] > row["EMA21"] and row["Prev_EMA9"] <= row["Prev_EMA21"] and row[
                "RSI"] > 55 and idx_price > row["EMA50"] and row["MTF_EMA_FAST"] > row["MTF_EMA_SLOW"])
            put_signal = (row["EMA9"] < row["EMA21"] and row["Prev_EMA9"] >= row["Prev_EMA21"] and row[
                "RSI"] < 45 and idx_price < row["EMA50"] and row["MTF_EMA_FAST"] < row["MTF_EMA_SLOW"])
            trade_type = "CALL" if call_signal else ("PUT" if put_signal else "")

            if trade_type != "":
                position = {"type": trade_type, "entry_idx_price": idx_price, "lots": MAX_LOTS,
                            "highest_reached": idx_price, "t1_hit": False}
                traded_today = current_date

    net_profit = cash - INITIAL_CAPITAL
    roi = (net_profit / INITIAL_CAPITAL) * 100
    win_rate = (wins / trades * 100) if trades > 0 else 0
    results.append({"Strategy": params["name"], "T1/SL": f"{TARGET_1_POINTS}/{STOPLOSS_POINTS}", "Trades": trades,
                    "WinRate": f"{win_rate:.1f}%", "NetProfit": round(net_profit, 2), "ROI": f"{roi:.1f}%"})

# ---------------- REPORT ----------------

results_df = pd.DataFrame(results)
results_df = results_df.sort_values(by="NetProfit", ascending=False)

print("===== STRATEGY LEADERBOARD =====")
print(results_df.to_string(index=False))