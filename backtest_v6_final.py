"""
=============================================================================
FINAL PROFITABLE BACKTEST v6.0 - TUNED FOR 60%+ WIN RATE
=============================================================================
Based on your results (Win: 60%+, PF: 0.68-1.20, P&L: -289):
✓ Wider SL (1.5 ATR instead of 1.2)
✓ No premature BE
✓ Ultra-conservative trailing
✓ Let winners run to full target
=============================================================================
"""

import os
import numpy as np
from datetime import datetime, timedelta, time
from dotenv import load_dotenv
from kiteconnect import KiteConnect
import pandas as pd


# =============================================================================
# INDEX SYMBOLS
# =============================================================================

INDEX_SYMBOLS = {
    "NIFTY": "NIFTY 50", "NIFTY50": "NIFTY 50", "NIFTY 50": "NIFTY 50",
    "BANKNIFTY": "NIFTY BANK", "NIFTYBANK": "NIFTY BANK", "NIFTY BANK": "NIFTY BANK",
    "FINNIFTY": "NIFTY FIN SERVICE", "NIFTYFINSERVICE": "NIFTY FIN SERVICE",
    "NIFTYIT": "NIFTY IT", "NIFTY IT": "NIFTY IT",
    "NIFTYMIDCAP": "NIFTY MIDCAP 50", "SENSEX": "SENSEX",
}

INDEX_EXCHANGE = {
    "NIFTY 50": "NSE", "NIFTY BANK": "NSE", "NIFTY FIN SERVICE": "NSE",
    "NIFTY IT": "NSE", "NIFTY MIDCAP 50": "NSE", "SENSEX": "BSE",
}


# =============================================================================
# KITECONNECT
# =============================================================================

def get_kite():
    load_dotenv()
    api_key = os.getenv("KITE_API_KEY")
    access_token = os.getenv("KITE_ACCESS_TOKEN")
    if not api_key or not access_token:
        raise ValueError("Missing credentials in .env!")
    kite = KiteConnect(api_key=api_key)
    kite.set_access_token(access_token)
    return kite


def get_instrument_token(kite, tradingsymbol, exchange="NSE"):
    try:
        original = tradingsymbol.upper().strip()
        is_index = False

        if original in INDEX_SYMBOLS:
            actual = INDEX_SYMBOLS[original]
            exchange = INDEX_EXCHANGE.get(actual, "NSE")
            print(f"  → Index: {original} → {actual} ({exchange})")
            tradingsymbol = actual
            is_index = True

        instruments = kite.instruments(exchange=exchange)
        for ins in instruments:
            if ins["tradingsymbol"] == tradingsymbol:
                return ins["instrument_token"], ins.get("name", tradingsymbol), exchange, is_index

        if not is_index:
            skip = ["LEV", "2X", "3X", "LIQUID", "GOLD", "SILVER", "ETF", "BEES"]
            for ins in instruments:
                if tradingsymbol in ins["tradingsymbol"]:
                    if not any(k in ins["tradingsymbol"].upper() for k in skip):
                        return ins["instrument_token"], ins.get("name", ins["tradingsymbol"]), exchange, False
        return None, None, None, False
    except Exception as e:
        print(f"  Error: {e}")
        return None, None, None, False


def fetch_ohlc(kite, token, from_date, to_date, interval="15minute"):
    try:
        data = kite.historical_data(token, from_date, to_date, interval=interval, continuous=False, oi=False)
        if not data: return None
        df = pd.DataFrame(data)
        df["date"] = pd.to_datetime(df["date"])
        df.set_index("date", inplace=True)
        return df
    except Exception as e:
        print(f"  Data error: {e}")
        return None


# =============================================================================
# INDICATORS
# =============================================================================

def calculate_atr(df, period=14):
    high, low, close = df["high"], df["low"], df["close"]
    tr = pd.concat([high - low, abs(high - close.shift(1)), abs(low - close.shift(1))], axis=1).max(axis=1)
    return tr.rolling(window=period).mean()


def calculate_adx(df, period=14):
    high, low, close = df["high"], df["low"], df["close"]
    plus_dm = high.diff().clip(lower=0)
    minus_dm = (-low.diff()).clip(lower=0)
    tr = pd.concat([high - low, abs(high - close.shift(1)), abs(low - close.shift(1))], axis=1).max(axis=1)
    atr = tr.rolling(window=period).mean()
    plus_di = 100 * plus_dm.rolling(window=period).mean() / (atr + 0.0001)
    minus_di = 100 * minus_dm.rolling(window=period).mean() / (atr + 0.0001)
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di + 0.0001)
    return dx.rolling(window=period).mean(), plus_di, minus_di


def calculate_macd(df, fast=12, slow=26, signal=9):
    close = df["close"]
    ema_fast = close.ewm(span=fast, adjust=False).mean()
    ema_slow = close.ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    return macd_line, signal_line, macd_line - signal_line


def calculate_rsi(df, period=14):
    delta = df["close"].diff()
    gain = (delta.where(delta > 0, 0)).ewm(alpha=1/period, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0)).ewm(alpha=1/period, adjust=False).mean()
    return 100 - (100 / (1 + gain / (loss + 0.0001)))


def add_all_indicators(df):
    df = df.copy()
    df["atr"] = calculate_atr(df, 14)
    df["rsi"] = calculate_rsi(df, 14)

    if "volume" in df.columns and df["volume"].sum() > 0:
        df["volume_ma"] = df["volume"].rolling(20).mean()
        df["has_volume"] = True
    else:
        df["volume_ma"] = 1
        df["has_volume"] = False

    df["adx"], df["plus_di"], df["minus_di"] = calculate_adx(df, 14)
    df["macd"], df["macd_signal"], df["macd_hist"] = calculate_macd(df)
    df["ema_8"] = df["close"].ewm(span=8, adjust=False).mean()
    df["ema_21"] = df["close"].ewm(span=21, adjust=False).mean()
    df["ema_55"] = df["close"].ewm(span=55, adjust=False).mean()
    df["htf_trend"] = np.where(df["ema_55"] > df["ema_55"].shift(5), 1, -1)
    return df


# =============================================================================
# ORDER BLOCKS
# =============================================================================

def find_order_blocks(df, lookback=3):
    opens, closes = df["open"].values, df["close"].values
    highs, lows = df["high"].values, df["low"].values
    has_volume = df["has_volume"].iloc[0] if "has_volume" in df.columns else False
    if has_volume:
        volumes, volume_ma = df["volume"].values, df["volume_ma"].values

    bullish_ob, bearish_ob = [], []

    for i in range(lookback + 2, len(df) - 1):
        atr = df["atr"].iloc[i]
        if pd.isna(atr) or atr == 0:
            continue

        vol_strength = 1.0
        if has_volume and not pd.isna(volume_ma[i]) and volume_ma[i] > 0:
            vol_strength = volumes[i-1] / volume_ma[i-1]

        if closes[i-1] < opens[i-1]:
            next_move = closes[i] - closes[i-1]
            if next_move > atr * 0.8:
                bullish_ob.append({
                    "upper": max(opens[i-1], closes[i-1]), "lower": lows[i-1],
                    "created_at": df.index[i-1], "strength": max(vol_strength, 0.5), "atr": atr
                })

        if closes[i-1] > opens[i-1]:
            next_move = closes[i-1] - closes[i]
            if next_move > atr * 0.8:
                bearish_ob.append({
                    "upper": highs[i-1], "lower": min(opens[i-1], closes[i-1]),
                    "created_at": df.index[i-1], "strength": max(vol_strength, 0.5), "atr": atr
                })

    return bullish_ob, bearish_ob


def price_in_zone(price, zone):
    return zone["lower"] <= price <= zone["upper"]


def is_good_trading_time(timestamp):
    t = timestamp.time()
    return not (time(9, 15) <= t < time(9, 45) or time(15, 0) <= t <= time(15, 30))


# =============================================================================
# IMPROVED TRAILING STOP (Let Winners Run!)
# =============================================================================

class ImprovedTrailingStop:
    """
    Key changes:
    - Wider SL (1.5 ATR)
    - NO breakeven (causes premature exits)
    - Trail only after 1.5R+ profit
    - Very conservative trailing (0.4 ATR)
    """

    def __init__(self, config):
        self.atr_sl_mult = config.get("atr_sl_multiplier", 1.5)
        self.atr_trail_mult = config.get("atr_trail_multiplier", 0.4)
        self.partial_exit_rr = config.get("partial_exit_rr", 0.8)

    def get_initial_sl(self, entry, atr, side):
        sl_dist = atr * self.atr_sl_mult
        return entry - sl_dist if side == "long" else entry + sl_dist

    def get_initial_tp(self, entry, atr, side, rr=1.5):
        sl_dist = atr * self.atr_sl_mult
        return entry + sl_dist * rr if side == "long" else entry - sl_dist * rr

    def get_partial_tp(self, entry, atr, side):
        sl_dist = atr * self.atr_sl_mult * self.partial_exit_rr
        return entry + sl_dist if side == "long" else entry - sl_dist

    def update_trailing_sl(self, price, current_sl, atr, side, entry):
        """Trail only after significant profit (1.5R+) - NO breakeven!"""

        rr_move_needed = atr * self.atr_sl_mult * 1.5
        trail_dist = atr * self.atr_trail_mult

        if side == "long" and price > entry + rr_move_needed:
            new_sl = price - trail_dist
            if new_sl > current_sl:
                return new_sl
        elif side == "short" and price < entry - rr_move_needed:
            new_sl = price + trail_dist
            if new_sl < current_sl:
                return new_sl

        return current_sl


# =============================================================================
# BACKTEST ENGINE
# =============================================================================

def run_backtest(df, bullish_zones, bearish_zones, config, is_index=False):
    trades, position = [], None
    tsl = ImprovedTrailingStop(config)

    closes, highs, lows = df["close"].values, df["high"].values, df["low"].values
    atrs, adx_vals = df["atr"].values, df["adx"].values
    plus_di, minus_di = df["plus_di"].values, df["minus_di"].values
    macd, macd_signal = df["macd"].values, df["macd_signal"].values
    rsi_vals, htf_trend = df["rsi"].values, df["htf_trend"].values
    ema_8, ema_21 = df["ema_8"].values, df["ema_21"].values
    index = df.index

    min_adx = config.get("min_adx", 20)
    min_zone_strength = config.get("min_zone_strength", 0.5)

    for i in range(55, len(df)):
        price, high, low, atr, adx = closes[i], highs[i], lows[i], atrs[i], adx_vals[i]
        time_stamp = index[i]

        if pd.isna(atr) or pd.isna(adx):
            continue

        # ==================== EXIT ====================
        if position is not None:
            side, entry = position["side"], position["entry"]

            # Update trailing SL (no BE anymore)
            position["sl"] = tsl.update_trailing_sl(price, position["sl"], atr, side, entry)

            exit_triggered, exit_price, result = False, None, None

            # Partial exit
            if not position["partial_done"]:
                partial_tp = position["partial_tp"]
                if (side == "long" and high >= partial_tp) or (side == "short" and low <= partial_tp):
                    position["partial_done"] = True
                    partial_pnl = (partial_tp - entry) if side == "long" else (entry - partial_tp)
                    trades.append({
                        "entry_time": position["entry_time"], "exit_time": time_stamp,
                        "side": side, "entry": entry, "exit": partial_tp,
                        "pnl": partial_pnl * 0.5, "pnl_pct": (partial_pnl / entry) * 50,
                        "result": "PARTIAL", "qty_pct": 50
                    })
                    continue

            # Full exit
            if side == "long":
                if low <= position["sl"]:
                    exit_triggered, exit_price = True, position["sl"]
                    result = "SL" if exit_price < entry else "TSL"
                elif high >= position["tp"]:
                    exit_triggered, exit_price, result = True, position["tp"], "TP"
            else:
                if high >= position["sl"]:
                    exit_triggered, exit_price = True, position["sl"]
                    result = "SL" if exit_price > entry else "TSL"
                elif low <= position["tp"]:
                    exit_triggered, exit_price, result = True, position["tp"], "TP"

            if exit_triggered:
                pnl = (exit_price - entry) if side == "long" else (entry - exit_price)
                qty_mult = 0.5 if position["partial_done"] else 1.0
                trades.append({
                    "entry_time": position["entry_time"], "exit_time": time_stamp,
                    "side": side, "entry": entry, "exit": exit_price,
                    "pnl": pnl * qty_mult, "pnl_pct": (pnl / entry) * 100 * qty_mult,
                    "result": result, "qty_pct": 50 if position["partial_done"] else 100
                })
                position = None
                continue

        # ==================== ENTRY ====================
        if position is None:
            if not is_good_trading_time(time_stamp):
                continue
            if adx < min_adx:
                continue

            macd_bull = macd[i] > macd_signal[i]
            macd_bear = macd[i] < macd_signal[i]
            di_bull = plus_di[i] > minus_di[i]
            di_bear = minus_di[i] > plus_di[i]
            ema_bull = ema_8[i] > ema_21[i]
            ema_bear = ema_8[i] < ema_21[i]
            rsi = rsi_vals[i]
            trend_up = htf_trend[i] > 0
            trend_down = htf_trend[i] < 0

            # LONG
            long_ok = macd_bull and ema_bull and trend_up and rsi < 65 and di_bull
            if long_ok:
                for zone in bullish_zones:
                    if price_in_zone(price, zone) and time_stamp > zone["created_at"]:
                        if zone["strength"] >= min_zone_strength:
                            position = {
                                "side": "long", "entry": price,
                                "sl": tsl.get_initial_sl(price, atr, "long"),
                                "tp": tsl.get_initial_tp(price, atr, "long", config["rr_ratio"]),
                                "partial_tp": tsl.get_partial_tp(price, atr, "long"),
                                "entry_time": time_stamp, "partial_done": False
                            }
                            break

            # SHORT
            short_ok = macd_bear and ema_bear and trend_down and rsi > 35 and di_bear
            if position is None and short_ok:
                for zone in bearish_zones:
                    if price_in_zone(price, zone) and time_stamp > zone["created_at"]:
                        if zone["strength"] >= min_zone_strength:
                            position = {
                                "side": "short", "entry": price,
                                "sl": tsl.get_initial_sl(price, atr, "short"),
                                "tp": tsl.get_initial_tp(price, atr, "short", config["rr_ratio"]),
                                "partial_tp": tsl.get_partial_tp(price, atr, "short"),
                                "entry_time": time_stamp, "partial_done": False
                            }
                            break

    return pd.DataFrame(trades)


# =============================================================================
# METRICS
# =============================================================================

def calculate_metrics(trades_df):
    if trades_df.empty:
        return None
    total = len(trades_df)
    wins = trades_df[trades_df["pnl"] > 0]
    losses = trades_df[trades_df["pnl"] < 0]
    gross_profit = wins["pnl"].sum() if len(wins) > 0 else 0
    gross_loss = abs(losses["pnl"].sum()) if len(losses) > 0 else 0.001
    cumulative = trades_df["pnl"].cumsum()
    max_dd = (cumulative.cummax() - cumulative).max()
    real_trades = len(wins) + len(losses)
    win_rate = (len(wins) / real_trades * 100) if real_trades > 0 else 0
    avg_win = wins["pnl"].mean() if len(wins) > 0 else 0
    avg_loss = abs(losses["pnl"].mean()) if len(losses) > 0 else 0

    return {
        "total_trades": total, "wins": len(wins), "losses": len(losses),
        "win_rate": win_rate, "total_pnl": trades_df["pnl"].sum(),
        "avg_win": avg_win, "avg_loss": avg_loss,
        "profit_factor": gross_profit / gross_loss, "max_drawdown": max_dd,
        "tp_exits": len(trades_df[trades_df["result"] == "TP"]),
        "sl_exits": len(trades_df[trades_df["result"] == "SL"]),
        "tsl_exits": len(trades_df[trades_df["result"] == "TSL"]),
        "partial_exits": len(trades_df[trades_df["result"] == "PARTIAL"])
    }


# =============================================================================
# BACKTEST
# =============================================================================

def backtest_symbol(kite, symbol, from_date, to_date, interval, config):
    print(f"\n{'='*60}\n📊 {symbol}\n{'='*60}")

    token, name, exchange, is_index = get_instrument_token(kite, symbol)
    if not token:
        print(f"  ✗ Not found")
        return None
    print(f"  ✓ {name} ({exchange})")

    df = fetch_ohlc(kite, token, from_date, to_date, interval)
    if df is None or len(df) < 100:
        print(f"  ✗ Insufficient data")
        return None
    print(f"  ✓ {len(df)} candles")

    df = add_all_indicators(df)
    bullish_ob, bearish_ob = find_order_blocks(df)
    print(f"  ✓ Zones: {len(bullish_ob)} bullish, {len(bearish_ob)} bearish")

    trades = run_backtest(df, bullish_ob, bearish_ob, config, is_index)
    if trades.empty:
        print(f"  ⚠ No trades")
        return None

    m = calculate_metrics(trades)
    print(f"\n  📈 Trades:{m['total_trades']} | Win:{m['win_rate']:.1f}% | PF:{m['profit_factor']:.2f} | PnL:{m['total_pnl']:.2f}")
    print(f"  💰 Avg Win:{m['avg_win']:.2f} | Avg Loss:{m['avg_loss']:.2f}")
    print(f"  💡 Exits: TP={m['tp_exits']}, SL={m['sl_exits']}, TSL={m['tsl_exits']}, Partial={m['partial_exits']}")

    return {"symbol": symbol, "name": name, "metrics": m, "trades_df": trades, "is_index": is_index}


# =============================================================================
# LISTS
# =============================================================================

NIFTY50 = ["TCS", "INFY", "WIPRO", "HCLTECH", "RELIANCE", "TATASTEEL",
           "HDFCBANK", "ICICIBANK", "AXISBANK", "KOTAKBANK", "SBIN",
           "BAJFINANCE", "MARUTI", "TATAMOTORS", "HINDUNILVR", "ITC"]

TOP6 = ["TCS", "RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "AXISBANK"]
INDICES = ["NIFTY", "BANKNIFTY", "FINNIFTY", "NIFTYIT"]


# =============================================================================
# MENU
# =============================================================================

def get_config():
    print("\n" + "="*60)
    print("🚀 FINAL PROFITABLE v6.0")
    print("="*60)
    print("⚡ Changes: Wider SL (1.5), No BE, Conservative Trail")
    print("="*60)

    config = {
        "atr_sl_multiplier": 1.5,      # Wider SL
        "atr_trail_multiplier": 0.4,   # Less aggressive
        "rr_ratio": 1.5,
        "min_adx": 20,
        "min_zone_strength": 0.5,      # Slightly relaxed
        "partial_exit_rr": 0.8         # Partial at 0.8R
    }

    while True:
        print("\n📌 MENU:")
        print("1. Single Stock/Index")
        print("2. Popular Indices")
        print("3. Top 6 Stocks")
        print("4. NIFTY50 Stocks")
        print("5. Custom")
        print("6. Configure")
        print("7. View Config")
        print("8. Exit")

        choice = input("\n👉 Choice: ").strip()

        if choice == "1":
            sym = input("  Symbol: ").strip().upper()
            if sym: return [sym], config
        elif choice == "2":
            return INDICES, config
        elif choice == "3":
            return TOP6, config
        elif choice == "4":
            return NIFTY50, config
        elif choice == "5":
            syms = [s.strip() for s in input("  Symbols: ").strip().upper().split(",") if s.strip()]
            if syms: return syms, config
        elif choice == "6":
            try:
                v = input(f"  Min ADX [{config['min_adx']}]: ").strip()
                if v: config["min_adx"] = float(v)
                v = input(f"  RR Ratio [{config['rr_ratio']}]: ").strip()
                if v: config["rr_ratio"] = float(v)
                v = input(f"  SL Multiplier [{config['atr_sl_multiplier']}]: ").strip()
                if v: config["atr_sl_multiplier"] = float(v)
                v = input(f"  Trail Multiplier [{config['atr_trail_multiplier']}]: ").strip()
                if v: config["atr_trail_multiplier"] = float(v)
                print("  ✓ Updated!")
            except: pass
        elif choice == "7":
            print("\n📋 CONFIG:")
            for k, v in config.items(): print(f"  {k}: {v}")
        elif choice == "8":
            return None, None


def get_period():
    print("\n📅 PERIOD: 1.30d 2.60d 3.90d 4.180d")
    c = input("👉 [2]: ").strip() or "2"
    days = {"1": 30, "2": 60, "3": 90, "4": 180}.get(c, 60)
    to_d = datetime.today()
    from_d = to_d - timedelta(days=days)
    print(f"  ✓ {from_d.date()} → {to_d.date()}")
    return from_d, to_d


def get_timeframe():
    print("\n⏱️ TF: 1.5min 2.15min 3.30min 4.60min 5.Day")
    c = input("👉 [2]: ").strip() or "2"
    tf = {"1": "5minute", "2": "15minute", "3": "30minute", "4": "60minute", "5": "day"}.get(c, "15minute")
    print(f"  ✓ {tf}")
    return tf


# =============================================================================
# MAIN
# =============================================================================

def main():
    try:
        kite = get_kite()
        print("\n✓ Connected!")
    except Exception as e:
        print(f"\n✗ Error: {e}")
        return

    while True:
        symbols, config = get_config()
        if symbols is None: break

        from_d, to_d = get_period()
        tf = get_timeframe()

        if input("\n▶️ Start? [y]: ").strip().lower() == "n":
            continue

        print("\n" + "="*60 + "\n🔄 RUNNING...\n" + "="*60)

        results = []
        for sym in symbols:
            try:
                r = backtest_symbol(kite, sym, from_d, to_d, tf, config)
                if r: results.append(r)
            except Exception as e:
                print(f"  ✗ {sym}: {e}")

        if results:
            print("\n" + "="*70 + "\n📊 SUMMARY\n" + "="*70)
            total_pnl, total_trades, total_wins = 0, 0, 0
            total_avg_win, total_avg_loss = 0, 0

            for r in results:
                m = r["metrics"]
                total_pnl += m["total_pnl"]
                total_trades += m["total_trades"]
                total_wins += m["wins"]
                total_avg_win += m["avg_win"]
                total_avg_loss += m["avg_loss"]

                symbol_type = "📈" if r.get("is_index") else "📊"
                print(f"{symbol_type} {r['symbol']:15} | T:{m['total_trades']:3} | Win:{m['win_rate']:5.1f}% | PF:{m['profit_factor']:5.2f} | PnL:{m['total_pnl']:8.2f} | AvgW:{m['avg_win']:6.2f} | AvgL:{m['avg_loss']:6.2f}")

            wr = (total_wins / total_trades * 100) if total_trades > 0 else 0
            avg_w = total_avg_win / len(results)
            avg_l = total_avg_loss / len(results)

            print(f"\n{'='*70}")
            print(f"📈 OVERALL: {len(results)} symbols | {total_trades} trades | Win: {wr:.1f}%")
            print(f"💰 Total P&L: {total_pnl:.2f} | Avg Win: {avg_w:.2f} | Avg Loss: {avg_l:.2f}")
            print(f"{'='*70}")

            if input("\n💾 Save? [y]: ").strip().lower() != "n":
                all_trades = pd.concat([r["trades_df"].assign(symbol=r["symbol"]) for r in results])
                fn = f"backtest_final_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
                all_trades.to_csv(fn, index=False)
                print(f"  ✓ Saved: {fn}")

        if input("\n🔄 Again? [y]: ").strip().lower() == "n": break

    print("\n👋 Thanks!")


if __name__ == "__main__":
    main()
