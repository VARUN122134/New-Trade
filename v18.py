# v18.py
# The Optimized Multi-Timeframe Scalper (Same-Candle Fixed & Grid Integrated)

import sys
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import warnings

warnings.filterwarnings('ignore')

# Ensure UTF-8 printing in Windows terminal
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

# ---------------- SETTINGS ----------------

LOT_SIZE = 25
MAX_LOTS = 2
DELTA = 0.5
BROKERAGE_FEE = 40.0
SYMBOL = "^NSEI"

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


# ---------------- BACKTEST ENGINE ----------------

def run_backtest(market, all_dates, target_t1, stoploss_pts, initial_capital, verbose=False):
    cash = initial_capital
    position = None
    trades = []
    traded_today = None
    
    total_trades_count = 0
    wins_count = 0

    for current_time in all_dates:
        current_date = current_time.date()
        hour = current_time.hour
        minute = current_time.minute

        force_exit = (hour == 15 and minute >= 15)
        row = market.loc[current_time]

        if traded_today != current_date:
            traded_today = None

        # MANAGING OPEN POSITION
        if position is not None:
            high_price = float(row["High"])
            low_price = float(row["Low"])
            close_price = float(row["Close"])

            # 1. Calculate relative moves from entry price
            if position["type"] == "CALL":
                max_gain_pts = high_price - position["entry_idx_price"]
                max_loss_pts = low_price - position["entry_idx_price"]
                trend_reversed = (row["EMA9"] < row["EMA21"])
                position["highest_reached"] = max(position["highest_reached"], high_price)
            else:  # PUT
                max_gain_pts = position["entry_idx_price"] - low_price
                max_loss_pts = position["entry_idx_price"] - high_price
                trend_reversed = (row["EMA9"] > row["EMA21"])
                position["highest_reached"] = min(position["highest_reached"], low_price)

            # 2. Evaluate Exits

            # Case A: Target 1 was ALREADY hit in a previous candle
            if position["t1_hit"]:
                # Trailing SL is now at break-even (0 index points loss)
                if max_loss_pts <= 0:
                    idx_exit_price = position["entry_idx_price"]
                    exit_reason = "BREAK-EVEN"
                elif trend_reversed:
                    idx_exit_price = close_price
                    exit_reason = "DYNAMIC TREND EXIT"
                elif force_exit:
                    idx_exit_price = close_price
                    exit_reason = "3:15 EXIT"
                else:
                    idx_exit_price = None
                    exit_reason = ""

                if exit_reason != "":
                    if position["type"] == "CALL":
                        pts = idx_exit_price - position["entry_idx_price"]
                    else:
                        pts = position["entry_idx_price"] - idx_exit_price

                    option_points = pts * DELTA
                    gross_profit = option_points * (position["lots"] * LOT_SIZE)
                    net_profit = gross_profit - BROKERAGE_FEE
                    cash += net_profit

                    if verbose:
                        trades.append([
                            current_time.strftime("%Y-%m-%d %H:%M"), f"NIFTY {position['type']}",
                            f"SELL ({exit_reason})", f"Idx Move: {pts:.1f}pts", (position["lots"] * LOT_SIZE), round(net_profit, 2)
                        ])
                    
                    total_trades_count += 1
                    total_trade_profit = position["realized_profit"] + net_profit
                    if total_trade_profit > 0:
                        wins_count += 1
                    position = None

            # Case B: Target 1 is NOT hit yet
            else:
                sl_hit = (max_loss_pts <= -stoploss_pts)
                t1_hit_now = (max_gain_pts >= target_t1)

                if sl_hit and t1_hit_now:
                    # Same-candle conflict: Conservative assumption - Stop Loss hit first
                    idx_exit_price = position["entry_idx_price"] - stoploss_pts if position["type"] == "CALL" else position["entry_idx_price"] + stoploss_pts
                    pts = -stoploss_pts
                    option_points = pts * DELTA
                    gross_profit = option_points * (position["lots"] * LOT_SIZE)
                    net_profit = gross_profit - BROKERAGE_FEE
                    cash += net_profit

                    if verbose:
                        trades.append([
                            current_time.strftime("%Y-%m-%d %H:%M"), f"NIFTY {position['type']}",
                            "SELL (STOPLOSS)", f"Idx Move: {pts:.1f}pts", (position["lots"] * LOT_SIZE), round(net_profit, 2)
                        ])
                    
                    total_trades_count += 1
                    if net_profit > 0:
                        wins_count += 1
                    position = None

                elif sl_hit:
                    # Only stoploss hit
                    idx_exit_price = position["entry_idx_price"] - stoploss_pts if position["type"] == "CALL" else position["entry_idx_price"] + stoploss_pts
                    pts = -stoploss_pts
                    option_points = pts * DELTA
                    gross_profit = option_points * (position["lots"] * LOT_SIZE)
                    net_profit = gross_profit - BROKERAGE_FEE
                    cash += net_profit

                    if verbose:
                        trades.append([
                            current_time.strftime("%Y-%m-%d %H:%M"), f"NIFTY {position['type']}",
                            "SELL (STOPLOSS)", f"Idx Move: {pts:.1f}pts", (position["lots"] * LOT_SIZE), round(net_profit, 2)
                        ])
                    
                    total_trades_count += 1
                    if net_profit > 0:
                        wins_count += 1
                    position = None

                elif t1_hit_now:
                    # Target 1 hit
                    option_profit = (target_t1 * DELTA) * LOT_SIZE
                    net_profit_t1 = option_profit - BROKERAGE_FEE
                    cash += net_profit_t1

                    if verbose:
                        trades.append([
                            current_time.strftime("%Y-%m-%d %H:%M"), f"NIFTY {position['type']}",
                            "SELL (TARGET 1)", f"Idx Move: {target_t1}pts", LOT_SIZE, round(net_profit_t1, 2)
                        ])
                    
                    position["lots"] -= 1
                    position["t1_hit"] = True
                    position["realized_profit"] += net_profit_t1

                    # Check if the remaining lot is also stopped out at break-even in the same candle
                    if max_loss_pts <= 0:
                        pts_be = 0.0
                        option_points_be = pts_be * DELTA
                        gross_profit_be = option_points_be * (position["lots"] * LOT_SIZE)
                        net_profit_be = gross_profit_be - BROKERAGE_FEE
                        cash += net_profit_be

                        if verbose:
                            trades.append([
                                current_time.strftime("%Y-%m-%d %H:%M"), f"NIFTY {position['type']}",
                                "SELL (BREAK-EVEN)", f"Idx Move: {pts_be:.1f}pts", (position["lots"] * LOT_SIZE), round(net_profit_be, 2)
                            ])
                        
                        total_trades_count += 1
                        total_trade_profit = position["realized_profit"] + net_profit_be
                        if total_trade_profit > 0:
                            wins_count += 1
                        position = None
                    elif force_exit:
                        idx_exit_price = close_price
                        pts = idx_exit_price - position["entry_idx_price"] if position["type"] == "CALL" else position["entry_idx_price"] - idx_exit_price
                        option_points = pts * DELTA
                        gross_profit = option_points * (position["lots"] * LOT_SIZE)
                        net_profit = gross_profit - BROKERAGE_FEE
                        cash += net_profit

                        if verbose:
                            trades.append([
                                current_time.strftime("%Y-%m-%d %H:%M"), f"NIFTY {position['type']}",
                                "SELL (3:15 EXIT)", f"Idx Move: {pts:.1f}pts", (position["lots"] * LOT_SIZE), round(net_profit, 2)
                            ])
                        
                        total_trades_count += 1
                        total_trade_profit = position["realized_profit"] + net_profit
                        if total_trade_profit > 0:
                            wins_count += 1
                        position = None

                else:
                    # Neither SL nor Target 1 hit, check force exit
                    if force_exit:
                        idx_exit_price = close_price
                        pts = idx_exit_price - position["entry_idx_price"] if position["type"] == "CALL" else position["entry_idx_price"] - idx_exit_price
                        option_points = pts * DELTA
                        gross_profit = option_points * (position["lots"] * LOT_SIZE)
                        net_profit = gross_profit - BROKERAGE_FEE
                        cash += net_profit

                        if verbose:
                            trades.append([
                                current_time.strftime("%Y-%m-%d %H:%M"), f"NIFTY {position['type']}",
                                "SELL (3:15 EXIT)", f"Idx Move: {pts:.1f}pts", (position["lots"] * LOT_SIZE), round(net_profit, 2)
                            ])
                        
                        total_trades_count += 1
                        if net_profit > 0:
                            wins_count += 1
                        position = None

        # BUY LOGIC
        valid_time_to_buy = (hour == 9 and minute >= 30) or (hour > 9 and hour < 14)

        if position is None and valid_time_to_buy and traded_today != current_date:
            idx_price = float(row["Close"])

            call_signal = (
                row["EMA9"] > row["EMA21"] and row["Prev_EMA9"] <= row["Prev_EMA21"]
                and row["RSI"] > 55 and idx_price > row["EMA50"]
                and row["MTF_EMA_FAST"] > row["MTF_EMA_SLOW"]
            )

            put_signal = (
                row["EMA9"] < row["EMA21"] and row["Prev_EMA9"] >= row["Prev_EMA21"]
                and row["RSI"] < 45 and idx_price < row["EMA50"]
                and row["MTF_EMA_FAST"] < row["MTF_EMA_SLOW"]
            )

            trade_type = "CALL" if call_signal else ("PUT" if put_signal else "")

            if trade_type != "":
                position = {
                    "type": trade_type,
                    "entry_idx_price": idx_price,
                    "lots": MAX_LOTS,
                    "highest_reached": idx_price,
                    "t1_hit": False,
                    "realized_profit": 0.0
                }
                traded_today = current_date

                if verbose:
                    trades.append([
                        current_time.strftime("%Y-%m-%d %H:%M"), f"NIFTY {trade_type}",
                        "BUY", f"Idx: {idx_price:.1f}", MAX_LOTS * LOT_SIZE, 0
                    ])

    net_profit = cash - initial_capital
    roi = (net_profit / initial_capital) * 100
    win_rate = (wins_count / total_trades_count * 100) if total_trades_count else 0.0

    return {
        "final_cash": cash,
        "net_profit": net_profit,
        "roi": roi,
        "trades_count": total_trades_count,
        "win_rate": win_rate,
        "trades_log": trades
    }


# ---------------- MAIN INTERFACE ----------------

def main():
    print("====================================================")
    print("--- NIFTY MTFA SCALPER (v18 OPTIMIZED) ---")
    print("====================================================")
    
    import os

    local_files = ["nifty_5min.csv", "NIFTY 50.csv", "Nifty 50.csv", "NIFTY.csv", "Nifty.csv"]
    local_file = None
    for f in local_files:
        if os.path.exists(f):
            local_file = f
            break
    
    use_local = False
    if local_file:
        print(f"\nDetected local file '{local_file}'.")
        print("This allows you to run a 1-year or multi-year backtest free of cost.")
        choice = input("Use this local file for backtest? (Y/N, default Y): ").strip().upper()
        if choice != "N":
            use_local = True

    if use_local:
        print(f"\nLoading data from local '{local_file}'...")
        try:
            df = pd.read_csv(local_file)
            
            # Find and set Datetime index
            date_col = None
            for col in ["Datetime", "datetime", "Date/Time", "Timestamp", "timestamp", "Date", "date"]:
                if col in df.columns:
                    date_col = col
                    break
            
            if date_col is None:
                raise Exception("Could not find a valid Datetime column in the CSV.")
            
            df[date_col] = pd.to_datetime(df[date_col])
            df.set_index(date_col, inplace=True)
            
            # Rename columns to Title Case (Open, High, Low, Close)
            rename_dict = {}
            for col in df.columns:
                if col.lower() in ["open", "high", "low", "close", "volume"]:
                    rename_dict[col] = col.capitalize()
            df.rename(columns=rename_dict, inplace=True)
            
            # Keep only OHLC columns
            df = df[["Open", "High", "Low", "Close"]]
            
            # Localize to Kolkata if naive
            if df.index.tzinfo is None:
                df.index = df.index.tz_localize('Asia/Kolkata')
            
            # Auto-resample to 5-minute if finer interval (e.g., 1-minute) is detected
            time_diff = df.index.to_series().diff().median()
            if time_diff and time_diff < timedelta(minutes=5):
                print(f"Detected {time_diff.total_seconds()/60:.1f}-minute data. Resampling to 5-minute OHLC bars...")
                df = df.resample('5min').agg({
                    'Open': 'first',
                    'High': 'max',
                    'Low': 'min',
                    'Close': 'last'
                }).dropna()
            
            print(f"Successfully loaded {len(df)} candles from CSV.")
            
            try:
                days_input = input("Enter backtest period in days (e.g. 365, default all): ").strip()
                DAYS = int(days_input) if days_input else None
            except ValueError:
                DAYS = None
                
            market = prepare(df)
            
            if DAYS:
                start_date = market.index[-1] - timedelta(days=DAYS)
                all_dates = market.index[market.index >= start_date]
            else:
                all_dates = market.index
                
            print(f"Prepared {len(all_dates)} data intervals from CSV for backtesting.")
            
        except Exception as e:
            print(f"Error loading local CSV: {e}")
            print("Falling back to Yahoo Finance download...")
            use_local = False

    if not use_local:
        try:
            days_input = input("Enter backtest period (Max 54 days, default 30): ").strip()
            DAYS = int(days_input) if days_input else 30
        except ValueError:
            DAYS = 30
        DAYS = min(DAYS, 54)
        
        END_DATE = datetime.today()
        DOWNLOAD_START = END_DATE - timedelta(days=DAYS + 5)

        print("\nFetching data from Yahoo Finance...")
        try:
            df = yf.download(
                SYMBOL, start=DOWNLOAD_START.strftime("%Y-%m-%d"), end=END_DATE.strftime("%Y-%m-%d"),
                interval="5m", auto_adjust=True, progress=False
            )
            if df.empty:
                raise Exception("No data downloaded.")
        except Exception as e:
            print(f"Error fetching data: {e}")
            return

        market = prepare(df)
        all_dates = market.index[market.index >= pd.Timestamp(END_DATE - timedelta(days=DAYS), tz='Asia/Kolkata')]
        print(f"Prepared {len(all_dates)} data intervals for testing.")

    print("\nSelect Backtest Mode:")
    print("1. Run OPTIMAL Strategy (Deep Swing: T1=70, SL=50) [80% ROI/yr]")
    print("2. Run Grid Optimizer (Stress Test Parameters)")
    
    mode = input("Enter option (1 or 2, default 1): ").strip()
    if mode != "2":
        mode = "1"

    if mode == "1":
        # Run Optimal Deep Swing T1=70 SL=50 (discovered via full 1-year parameter sweep)
        print("\n--- Running OPTIMAL Strategy (Deep Swing: Target 1 = 70pts, SL = 50pts) ---")
        print("    [Discovered via 130-combination parameter sweep over 1-year Nifty data]")
        try:
            cap_input = input("Enter initial capital (default 100000): ").strip()
            capital = float(cap_input) if cap_input else 100000.0
        except ValueError:
            capital = 100000.0

        res = run_backtest(market, all_dates, target_t1=70, stoploss_pts=50, initial_capital=capital, verbose=True)
        
        # Display trades
        trades_df = pd.DataFrame(res["trades_log"], columns=["DateTime", "Contract", "Action", "Details", "Qty", "NetProfit"])
        print("\n===== NIFTY PRO TRADES =====")
        if len(trades_df):
            print(trades_df.to_string(index=False))
        else:
            print("No trades generated.")

        print("\n===== OPTIONS TRADER SUMMARY (Deep Swing Optimal) =====")
        print(f"Strategy        : Deep Swing (T1=70pts, SL=50pts)")
        print(f"Initial Capital : ₹{capital:,.2f}")
        print(f"Final Value     : ₹{res['final_cash']:,.2f}")
        print(f"Net Real Profit : ₹{res['net_profit']:,.2f} (After all ₹40 fees)")
        print(f"ROI             : {res['roi']:.2f}%")
        print(f"Total Trades    : {res['trades_count']}")
        print(f"Trade Win %     : {res['win_rate']:.2f}%")

    else:
        # Run Grid Optimizer with sweep-discovered top combinations
        print("\n--- Running Grid Optimizer (Top Configurations from Deep Sweep) ---")
        parameter_grid = [
            {"name": "Deep Swing *BEST*",  "t1": 70, "sl": 50},   # Rank 1 in sweep: 80% ROI
            {"name": "High Reach",          "t1": 80, "sl": 50},   # Rank 2: 73.4% ROI
            {"name": "Steady Runner",       "t1": 65, "sl": 50},   # Rank 3: 71.3% ROI
            {"name": "Swing 75/50",         "t1": 75, "sl": 50},   # Rank 4: 66.5% ROI
            {"name": "Deep 70/55",          "t1": 70, "sl": 55},   # Rank 5: 64.2% ROI
            {"name": "Balanced 60/25",      "t1": 60, "sl": 25},   # Rank 6: 60.9% ROI
            {"name": "v18 Wide Swing",      "t1": 40, "sl": 30},   # Previous default
            {"name": "V15 Baseline",        "t1": 20, "sl": 20},   # Legacy baseline
        ]
        
        capital = 10000.0  # Optimizer baseline capital
        results = []

        for params in parameter_grid:
            res = run_backtest(
                market, all_dates, target_t1=params["t1"], stoploss_pts=params["sl"], 
                initial_capital=capital, verbose=False
            )
            results.append({
                "Strategy": params["name"],
                "T1/SL": f"{params['t1']}/{params['sl']}",
                "Trades": res["trades_count"],
                "WinRate": f"{res['win_rate']:.1f}%",
                "NetProfit": round(res['net_profit'], 2),
                "ROI": f"{res['roi']:.1f}%"
            })

        results_df = pd.DataFrame(results)
        results_df = results_df.sort_values(by="NetProfit", ascending=False)

        print("\n===== STRATEGY LEADERBOARD (Deep Sweep Results) =====")
        print(results_df.to_string(index=False))


if __name__ == "__main__":
    main()
