# backtest_bot_pro_v15.py
# The Multi-Timeframe Scalper (MTFA + Dynamic Exits)

import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import warnings

warnings.filterwarnings('ignore')

# ---------------- USER INPUT ----------------

print("--- NIFTY MTFA SCALPER ---")
DAYS = int(input("Enter backtest period (Max 50 days): "))
DAYS = min(DAYS, 50)
INITIAL_CAPITAL = float(input("Enter capital (₹): "))

# ---------------- SETTINGS ----------------

LOT_SIZE = 25
MAX_LOTS = 2
DELTA = 0.5
BROKERAGE_FEE = 40.0

TARGET_1_POINTS = 20  # Quick 20 points to lock in safety
STOPLOSS_POINTS = 20  # Initial risk

SYMBOL = "^NSEI"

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

    # 5-Minute Trend
    df["EMA9"] = ema(df["Close"], 9)
    df["EMA21"] = ema(df["Close"], 21)
    df["EMA50"] = ema(df["Close"], 50)

    # Proxy for 15-Minute Trend (9 * 3 = 27, 21 * 3 = 63)
    df["MTF_EMA_FAST"] = ema(df["Close"], 27)
    df["MTF_EMA_SLOW"] = ema(df["Close"], 63)

    df["RSI"] = rsi(df["Close"], 14)

    df["Prev_EMA9"] = df["EMA9"].shift(1)
    df["Prev_EMA21"] = df["EMA21"].shift(1)

    return df.dropna()


# ---------------- DOWNLOAD ----------------

print(f"\nFetching 5-Minute Options Data for Nifty 50...")
df = yf.download(
    SYMBOL, start=DOWNLOAD_START.strftime("%Y-%m-%d"), end=END_DATE.strftime("%Y-%m-%d"),
    interval="5m", auto_adjust=True, progress=False
)

if df.empty: raise Exception("Failed to download Nifty data.")
market = prepare(df)

# ---------------- BACKTEST ----------------

all_dates = market.index[market.index >= pd.Timestamp(END_DATE - timedelta(days=DAYS), tz='Asia/Kolkata')]

cash = INITIAL_CAPITAL
position = None
trades = []
traded_today = None

print(f"Running MTFA Scalper across {len(all_dates)} intervals...\n")

for current_time in all_dates:
    current_date = current_time.date()
    hour = current_time.hour
    minute = current_time.minute

    force_exit = (hour == 15 and minute >= 15)
    row = market.loc[current_time]

    if traded_today != current_date:
        traded_today = None

    # SELL LOGIC (Managing the Trade)
    if position is not None:
        high_price = float(row["High"])
        low_price = float(row["Low"])
        close_price = float(row["Close"])

        # Check Trend Reversal for Dynamic Exit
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

        # Target 1 Logic (Sell 1 Lot)
        if pts_gained >= TARGET_1_POINTS and not position["t1_hit"] and position["lots"] > 1:
            option_profit = (TARGET_1_POINTS * DELTA) * LOT_SIZE
            net_profit = option_profit - BROKERAGE_FEE
            cash += net_profit

            trades.append([
                current_time.strftime("%Y-%m-%d %H:%M"), f"NIFTY {position['type']}",
                "SELL (TARGET 1)", f"Idx Move: {TARGET_1_POINTS}pts", LOT_SIZE, round(net_profit, 2)
            ])
            position["lots"] -= 1
            position["t1_hit"] = True

        # Dynamic Target 2, Stoploss, or 3:15 PM Exit
        exit_reason = ""
        idx_exit_price = 0

        if pts_current_low <= current_sl_pts:
            idx_exit_price = position["entry_idx_price"] + current_sl_pts if position["type"] == "CALL" else position[
                                                                                                                 "entry_idx_price"] - current_sl_pts
            exit_reason = "BREAK-EVEN" if position["t1_hit"] else "STOPLOSS"
        elif trend_reversed and position["t1_hit"]:
            idx_exit_price = close_price
            exit_reason = "DYNAMIC TREND EXIT"
        elif force_exit:
            idx_exit_price = close_price
            exit_reason = "3:15 EXIT"

        if exit_reason != "":
            if position["type"] == "CALL":
                idx_points_captured = idx_exit_price - position["entry_idx_price"]
            else:
                idx_points_captured = position["entry_idx_price"] - idx_exit_price

            option_points = idx_points_captured * DELTA
            gross_profit = option_points * (position["lots"] * LOT_SIZE)
            net_profit = gross_profit - BROKERAGE_FEE

            cash += net_profit

            trades.append([
                current_time.strftime("%Y-%m-%d %H:%M"), f"NIFTY {position['type']}",
                f"SELL ({exit_reason})", f"Idx Move: {idx_points_captured:.1f}pts", (position["lots"] * LOT_SIZE),
                round(net_profit, 2)
            ])
            position = None

    # BUY LOGIC
    valid_time_to_buy = (hour == 9 and minute >= 30) or (hour > 9 and hour < 14)

    if position is None and valid_time_to_buy and traded_today != current_date:
        idx_price = float(row["Close"])

        # MTFA Confluence: 5-min signal MUST align with 15-min proxy trend
        call_signal = (
                row["EMA9"] > row["EMA21"] and row["Prev_EMA9"] <= row["Prev_EMA21"]
                and row["RSI"] > 55 and idx_price > row["EMA50"]
                and row["MTF_EMA_FAST"] > row["MTF_EMA_SLOW"]  # 15-min Trend is UP
        )

        put_signal = (
                row["EMA9"] < row["EMA21"] and row["Prev_EMA9"] >= row["Prev_EMA21"]
                and row["RSI"] < 45 and idx_price < row["EMA50"]
                and row["MTF_EMA_FAST"] < row["MTF_EMA_SLOW"]  # 15-min Trend is DOWN
        )

        trade_type = "CALL" if call_signal else ("PUT" if put_signal else "")

        if trade_type != "":
            position = {
                "type": trade_type,
                "entry_idx_price": idx_price,
                "lots": MAX_LOTS,
                "highest_reached": idx_price,
                "t1_hit": False
            }
            traded_today = current_date

            trades.append(
                [current_time.strftime("%Y-%m-%d %H:%M"), f"NIFTY {trade_type}", "BUY", f"Idx: {idx_price:.1f}",
                 MAX_LOTS * LOT_SIZE, 0])

# ---------------- REPORT ----------------

trades_df = pd.DataFrame(trades, columns=["DateTime", "Contract", "Action", "Details", "Qty", "NetProfit"])

net_total_profit = cash - INITIAL_CAPITAL
roi = (net_total_profit / INITIAL_CAPITAL) * 100

sells_df = trades_df[trades_df["Action"].str.contains("SELL")]
wins = len(sells_df[sells_df["NetProfit"] > 0])
total_sells = len(sells_df)
win_rate = wins / total_sells * 100 if total_sells else 0

print("\n===== NIFTY PRO TRADES =====")
if len(trades_df):
    print(trades_df.to_string(index=False))
else:
    print("No trades generated.")

print("\n===== OPTIONS TRADER SUMMARY =====")
print(f"Initial Capital : ₹{INITIAL_CAPITAL:,.2f}")
print(f"Final Value     : ₹{cash:,.2f}")
print(f"Net Real Profit : ₹{net_total_profit:,.2f} (After all ₹40 fees)")
print(f"ROI             : {roi:.2f}%")
print(f"Sell Executions : {total_sells}")
print(f"Execution Win % : {win_rate:.2f}%")
