"""
=============================================================================
MODULAR TRADING SYSTEM v7.0 - Professional Architecture
=============================================================================
Refactored with separate modules for:
  • models.py - Data structures and enums
  • brokers.py - Broker implementations (Zerodha/KiteConnect, Paper Trading)
  • strategies.py - Trading strategies (Order Block Strategy, extensible)
  • engine.py - Trading engine (core orchestration)
  • utils.py - Configuration and utilities
  
Supports: Live Trading | Paper Trading | Backtesting
=============================================================================
"""

import os
from datetime import datetime
from dotenv import load_dotenv

# Import from separate modules
from models import TradeMode, OrderSide
from brokers import KiteBroker, PaperBroker
from strategies import OrderBlockStrategy
from engine import TradingEngine
from utils import ConfigManager, StrategyPresets, EnginePresets, NIFTY50, TOP6, INDICES

# For backwards compatibility, also import these if needed in old code
from brokers import BrokerInterface
from strategies import StrategyInterface
from models import (
    OrderType, OrderStatus, Tick, Order, Position, Signal
)


# =============================================================================
# LEGACY: Zerodha KiteBroker (Now in brokers.py)
# Re-exporting for compatibility
# =============================================================================


# =============================================================================
# MAIN RUNNER
# =============================================================================

def run_trading_system():
        """Start trading engine"""
        print(f"\n{'='*60}")
        print(f"[START] Starting Trading Engine - {self.mode.value.upper()} MODE")
        print(f"{'='*60}")
        
        if not self.broker.connect():
            print("[ERROR] Failed to connect to broker")
            return False
        
        self.is_running = True
        
        # Map short index names to full Kite symbol names for all symbols
        mapped_symbols = [INDEX_SYMBOLS.get(s, s) for s in symbols]
        
        # Load historical data
        print("\n[CHART] Loading historical data...")
        for symbol, mapped_symbol in zip(symbols, mapped_symbols):
            self._load_historical_data(mapped_symbol, symbol)
        
        if self.mode in [TradeMode.LIVE, TradeMode.PAPER]:
            # Subscribe to live data
            print("\n[LIVE] Subscribing to live data...")
            self.broker.subscribe_live_data(mapped_symbols, self._on_tick)
            
            # Start processing thread
            t = threading.Thread(target=self._process_ticks, daemon=True)
            t.start()
            self._threads.append(t)
        
        elif self.mode == TradeMode.BACKTEST:
            # Run backtest
            self._run_backtest(symbols)
        
        print(f"\n[OK] Trading engine started for {len(symbols)} symbols")
        return True

    def stop(self):
        """Stop trading engine"""
        self.is_running = False
        print("\n[STOP] Stopping trading engine...")
        for t in self._threads:
            t.join(timeout=2)
        print("[OK] Engine stopped")

    def _load_historical_data(self, symbol: str, original_symbol: str = None):
        """Load initial historical data"""
        if original_symbol is None:
            original_symbol = symbol
            
        to_date = datetime.now()
        from_date = to_date - timedelta(days=self.config.get('history_days', 90))
        interval = self.config.get('interval', '15minute')
        
        df = self.broker.get_historical_data(symbol, from_date, to_date, interval)
        if df is not None and len(df) > 0:
            df.attrs['symbol'] = original_symbol
            df = self.strategy._add_indicators(df)
            self.market_data[original_symbol] = df
            print(f"  [OK] {original_symbol}: {len(df)} candles loaded")
        else:
            print(f"  [FAIL] {original_symbol}: Failed to load data")

    def _on_tick(self, tick: Tick):
        """Handle incoming tick from websocket"""
        self.tick_queue.put(tick)

    def _process_ticks(self):
        """Process tick queue"""
        while self.is_running:
            try:
                tick = self.tick_queue.get(timeout=1)
                self._handle_tick(tick)
            except queue.Empty:
                continue

    def _handle_tick(self, tick: Tick):
        """Process single tick"""
        symbol = tick.symbol
        
        # Update market data
        if symbol in self.market_data:
            # Update latest candle (simplified - in production, aggregate by timeframe)
            df = self.market_data[symbol]
            last_idx = df.index[-1]
            
            # If same minute/period, update; else create new row
            current_period = tick.timestamp.replace(second=0, microsecond=0)
            if current_period == last_idx.replace(second=0, microsecond=0):
                df.at[last_idx, 'high'] = max(df.at[last_idx, 'high'], tick.high)
                df.at[last_idx, 'low'] = min(df.at[last_idx, 'low'], tick.low)
                df.at[last_idx, 'close'] = tick.close
                df.at[last_idx, 'volume'] += tick.volume
            else:
                # New candle: append and recompute indicators incrementally
                new_row = {'open': tick.open, 'high': tick.high, 'low': tick.low, 'close': tick.close, 'volume': tick.volume}
                new_idx = current_period
                df.loc[new_idx] = new_row
                df = self.strategy._add_indicators(df)
                df.attrs['symbol'] = symbol
                self.market_data[symbol] = df
        if self.mode == TradeMode.PAPER and isinstance(self.broker, object):
            # Paper broker's process_tick will be handled externally if provided
            try:
                if hasattr(self.broker, 'process_tick'):
                    self.broker.process_tick(tick)
            except Exception:
                pass
        
        # Check for exit signals
        if symbol in self.active_positions:
            self._check_exits(symbol, tick.last_price)
        
        # Check for entry signals (throttle)
        if symbol not in self.active_positions:
            self._check_entries(symbol, tick.last_price)

    def _apply_slippage(self, entry_price: float, side: OrderSide) -> float:
        slippage_pct = self.config.get('slippage_pct', 0.0005)
        if side == OrderSide.LONG:
            return entry_price * (1 + slippage_pct)
        else:
            return entry_price * (1 - slippage_pct)
                                 
    def _check_entries(self, symbol: str, current_price: float):
        """Check for entry signals"""
        if symbol not in self.market_data:
            return
        
        df = self.market_data[symbol]
        signal = self.strategy.analyze(df, current_price)
        
        if signal:
            # apply slippage consistently
            slipped_entry = self._apply_slippage(signal.entry_price, signal.side)
            signal.entry_price = slipped_entry
            # attach partial_tp if provided by strategy
            if 'partial_tp' in signal.metadata:
                signal.metadata['partial_tp'] = signal.metadata.get('partial_tp')
            self._execute_entry(signal)

    def _execute_entry(self, signal: Signal):
        """Execute entry order"""
        print(f"\n[SIGNAL] SIGNAL: {signal.symbol} {signal.side.value} @ {signal.entry_price:.2f}")
        print(f"   SL: {signal.stop_loss:.2f} | TP: {signal.take_profit:.2f}")
        
        # Create entry order
        entry_order = Order(
            order_id="",
            symbol=signal.symbol,
            side=signal.side,
            order_type=OrderType.MARKET,
            quantity=signal.quantity,
            metadata={'signal': signal}
        )
        
        # Place order
        order_id = self.broker.place_order(entry_order)
        if order_id:
            self.pending_orders[order_id] = entry_order
            
            # Create position
            position = Position(
                symbol=signal.symbol,
                side=signal.side.value.lower(),
                quantity=signal.quantity,
                entry_price=signal.entry_price,
                current_price=signal.entry_price,
                entry_time=signal.timestamp,
                stop_loss=signal.stop_loss,
                take_profit=signal.take_profit,
                partial_done=False, 
                partial_tp=signal.metadata.get('partial_tp'),
                metadata=signal.metadata
            )
            self.active_positions[signal.symbol] = position
            
            # Place SL order
            sl_order = Order(
                order_id="",
                symbol=signal.symbol,
                side=OrderSide.SELL if signal.side == OrderSide.LONG else OrderSide.BUY,
                order_type=OrderType.STOP_LOSS_MARKET,
                quantity=signal.quantity,
                trigger_price=signal.stop_loss,
                parent_order_id=order_id
            )
            self.broker.place_order(sl_order)

    def _check_exits(self, symbol: str, current_price: float):
        """Check exit conditions"""
        if symbol not in self.active_positions:
            return
        
        position = self.active_positions[symbol]
        position.update_pnl(current_price)
        
        # Get ATR for trailing
        if symbol in self.market_data:
            df = self.market_data[symbol]
            atr = df['atr'].iloc[-1] if 'atr' in df.columns else 0
            
            # Update trailing stop
            if not pd.isna(atr) and atr > 0:
                position = self.strategy.update_stops(position, current_price, atr)
        
        # Check stop loss
        exit_triggered = False
        exit_reason = ''
        # PARTIAL TAKE
        if not position.partial_done and position.partial_tp is not None:
            if position.side == 'long' and current_price >= position.partial_tp:
                # Close 50% at partial_tp
                qty = position.quantity * 0.5
                pnl = (position.partial_tp - position.entry_price) * qty
                print(f"   [PARTIAL] PARTIAL EXIT: {symbol} 50% @ {position.partial_tp:.2f} | P&L: {pnl:.2f}")
                position.quantity -= qty
                position.partial_done = True
                # continue to keep rest with same TP
                return
            elif position.side == 'short' and current_price <= position.partial_tp:
                qty = position.quantity * 0.5
                pnl = (position.entry_price - position.partial_tp) * qty
                print(f"   [PARTIAL] PARTIAL EXIT: {symbol} 50% @ {position.partial_tp:.2f} | P&L: {pnl:.2f}")
                position.quantity -= qty
                position.partial_done = True
                return
        # STOP LOSS
        if position.stop_loss is not None:
            if (position.side == 'long' and current_price <= position.stop_loss) or \
               (position.side == 'short' and current_price >= position.stop_loss):
                exit_triggered = True
                exit_reason = "Stop Loss"
        
        # Check take profit
        if position.take_profit:
            if (position.side == 'long' and current_price >= position.take_profit) or \
               (position.side == 'short' and current_price <= position.take_profit):
                exit_triggered = True
                exit_reason = "Take Profit"
        
        if exit_triggered:
            position.update_pnl(exit_price)
            print(f"\n[EXIT] EXIT: {symbol} {position.side} @ {exit_price:.2f}")
            print(f"   Reason: {exit_reason}")
            print(f"   P&L: {position.pnl:.2f} ({position.pnl_pct:.2f}%)")
            del self.active_positions[symbol]
            self._execute_exit(symbol, current_price, exit_reason)
    def _execute_exit(self, symbol: str, exit_price: float, reason: str):
        """Execute exit order"""
        if symbol not in self.active_positions:
            return
        
        position = self.active_positions[symbol]
        
        # Create exit order
        exit_order = Order(
            order_id="",
            symbol=symbol,
            side=OrderSide.SELL if position.side == 'long' else OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=position.quantity
        )
        
        order_id = self.broker.place_order(exit_order)
        
        # Calculate final P&L
        position.update_pnl(exit_price)
        
        print(f"\n[EXIT] EXIT: {symbol} {position.side} @ {exit_price:.2f}")
        print(f"   Reason: {reason}")
        print(f"   P&L: {position.pnl:.2f} ({position.pnl_pct:.2f}%)")
        
        # Remove position
        del self.active_positions[symbol]

    def _run_backtest(self, symbols: List[str]):
        """Run backtest mode with detailed logging"""
        print("\n[WAIT] Running backtest...")
        
        all_trades = []
        debug_mode = self.config.get('debug', False)
        
        for symbol in symbols:
            if symbol not in self.market_data:
                continue
            
            # Reset strategy state for each new symbol
            self.strategy.reset()
            
            df = self.market_data[symbol]
            print(f"\n[CHART] Backtesting {symbol}...")
            print(f"   Data points: {len(df)} candles")
            
            if len(df) < 55:
                print(f"   [WARNING] Insufficient data (need 55+, have {len(df)})")
                continue
            
            position = None
            index = df.index
            trades = []
            signals_checked = 0
            signals_generated = 0
            
            for i in range(55, len(df)):
                row = df.iloc[i]
                current_price = row['close']
                timestamp = row.name
                time_stamp = index[i]
                
                # Check exits
                if position:
                    exit_triggered = False
                    exit_price = None
                    exit_reason = ""
                    
                    # Update trailing stop
                    atr = row['atr']
                    if not pd.isna(atr) and atr > 0:
                        position = self.strategy.update_stops(position, current_price, atr)
                    
                    # Partial take check
                    if not position.partial_done and position.partial_tp is not None:
                        if (position.side == 'long' and row['high'] >= position.partial_tp) or (position.side == 'short' and row['low'] <= position.partial_tp):
                            qty_pct = 0.5
                            pnl = (position.partial_tp - position.entry_price) * qty_pct if position.side == 'long' else (position.entry_price - position.partial_tp) * qty_pct
                            trades.append({
                                'entry_time': position.entry_time, 
                                'exit_time': timestamp, 
                                'symbol': symbol, 
                                'side': position.side, 
                                'entry': position.entry_price, 
                                'exit': position.partial_tp, 
                                'pnl': pnl, 
                                'pnl_pct': (pnl / position.entry_price) * 50,
                                'result': 'PARTIAL',
                                'qty_pct': 50
                            })
                            position.partial_done = True
                            continue
                    
                    # Full exit by SL/TP
                    exit_triggered = False
                    exit_price = None
                    if position.stop_loss is not None:
                        if (position.side == 'long' and row['low'] <= position.stop_loss) or \
                           (position.side == 'short' and row['high'] >= position.stop_loss):
                            exit_triggered = True
                            exit_price = position.stop_loss
                            exit_reason = "SL" if exit_price < position.entry_price else "TSL"
                    
                    # Check TP
                    if position.take_profit is not None and not exit_triggered:
                        if (position.side == 'long' and row['high'] >= position.take_profit) or \
                           (position.side == 'short' and row['low'] <= position.take_profit):
                            exit_triggered = True
                            exit_price = position.take_profit
                            exit_reason = "TP"
                    
                    if exit_triggered:
                        qty_mult = 0.5 if position.partial_done else 1.0
                        pnl = (exit_price - position.entry_price) * qty_mult if position.side == 'long' else (position.entry_price - exit_price) * qty_mult
                        trades.append({
                            'entry_time': position.entry_time,
                            'exit_time': timestamp,
                            'symbol': symbol,
                            'side': position.side,
                            'entry': position.entry_price,
                            'exit': exit_price,
                            'pnl': pnl,
                            'pnl_pct': (pnl / position.entry_price) * 100 * qty_mult,
                            'result': exit_reason,
                            'qty_pct': 50 if position.partial_done else 100
                        })
                        position = None
                
                # Check entries
                if not position:
                    signals_checked += 1
                    signal = self.strategy.analyze(df.iloc[:i+1], current_price)
                    if signal:
                        signals_generated += 1
                        position = Position(
                            symbol=symbol,
                            side=signal.side.value.lower(),
                            quantity=signal.quantity,
                            entry_price=signal.entry_price,
                            current_price=signal.entry_price,
                            entry_time=timestamp,
                            stop_loss=signal.stop_loss,
                            take_profit=signal.take_profit,
                            partial_tp=signal.metadata.get('partial_tp')
                        )
                        print(f"   [ENTRY] ENTRY: {position.side.upper()} @ {signal.entry_price:.2f} | SL: {signal.stop_loss:.2f} | TP: {signal.take_profit:.2f}")
            
            # Close any open position at end
            if position:
                position.update_pnl(df.iloc[-1]['close'])
                trades.append({
                    'entry_time': position.entry_time,
                    'exit_time': df.index[-1],
                    'symbol': symbol,
                    'side': position.side,
                    'entry': position.entry_price,
                    'exit': df.iloc[-1]['close'],
                    'pnl': position.pnl,
                    'pnl_pct': position.pnl_pct,
                    'result': 'EOD'
                })
                print(f"   ⏰ Position closed at end: P&L: {position.pnl:.2f}")
            
            # Summary for symbol
            print(f"   Signals checked: {signals_checked} | Signals generated: {signals_generated}")
            
            if trades:
                trades_df = pd.DataFrame(trades)
                # Count unique trades by entry_time (handles partials + final exits)
                unique_by_entry = trades_df.groupby('entry_time').agg({'pnl': 'sum'}).reset_index()
                wins = len(unique_by_entry[unique_by_entry['pnl'] > 0])
                total = len(unique_by_entry)
                win_rate = (wins / total * 100) if total > 0 else 0
                total_pnl = unique_by_entry['pnl'].sum()
                
                print(f"   [RESULT] Trades: {total} | Win Rate: {win_rate:.1f}% | P&L: {total_pnl:.2f}")
                all_trades.extend(trades)
            else:
                print(f"   [WARN] No trades executed")
                if signals_generated == 0:
                    print(f"   [INFO] Tip: Strategy conditions may be too strict or market not trending")
        
        # Overall summary
        if all_trades:
            print(f"\n{'='*70}")
            print("[SUMMARY] BACKTEST RESULTS")
            print(f"{'='*70}")
            
            df_all = pd.DataFrame(all_trades)
            
            # Count unique trades by entry_time (don't double-count partials)
            unique_entries = df_all.groupby('entry_time').agg({
                'pnl': 'sum',  # Sum P&L for partial + final exits
                'symbol': 'first',
                'side': 'first',
                'entry': 'first'
            }).reset_index()
            
            # Calculate metrics on unique trades
            wins = len(unique_entries[unique_entries['pnl'] > 0])
            losses = len(unique_entries[unique_entries['pnl'] < 0])
            total = len(unique_entries)
            win_rate = (wins / total * 100) if total > 0 else 0
            total_pnl = unique_entries['pnl'].sum()
            avg_win = unique_entries[unique_entries['pnl'] > 0]['pnl'].mean() if wins > 0 else 0
            avg_loss = abs(unique_entries[unique_entries['pnl'] < 0]['pnl'].mean()) if losses > 0 else 0
            
            profit_factor = (wins * abs(avg_win)) / (losses * avg_loss) if losses > 0 and avg_loss > 0 else 0
            
            print(f"Total Trades: {total}")
            print(f"Wins: {wins} | Losses: {losses}")
            print(f"Win Rate: {win_rate:.2f}%")
            print(f"Total P&L: {total_pnl:.2f}")
            print(f"Avg Win: {avg_win:.2f} | Avg Loss: {avg_loss:.2f}")
            if profit_factor > 0:
                print(f"Profit Factor: {profit_factor:.2f}")
            print(f"{'='*70}")
            
            # Save results (keep detailed records for analysis)
            filename = f"backtest_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            df_all.to_csv(filename, index=False)
            print(f"\n[OK] Results saved to {filename}")
        else:
            print(f"\n{'='*70}")
            print("[WARNING] NO TRADES GENERATED")
            print(f"{'='*70}")
            print("\nPossible reasons:")
            print("1. [FAIL] Insufficient data (need 55+ candles)")
            print("2. [FAIL] Strategy conditions too strict (ADX, RSI, MACD alignment)")
            print("3. [FAIL] No order blocks detected in the price action")
            print("4. [FAIL] Market not trending during this period")
            print("\nSuggestions:")
            print("• Try a longer backtest period (90+ days)")
            print("• Lower min_adx threshold (try 15 instead of 20)")
            print("• Test on different symbols or timeframes")
            print("• Check if market was in consolidation during this period")
            print(f"{'='*70}")


# =============================================================================
# PREDEFINED STOCK LISTS
# =============================================================================

NIFTY50 = [
    "TCS", "INFY", "WIPRO", "HCLTECH", "RELIANCE", "TATASTEEL",
    "HDFCBANK", "ICICIBANK", "AXISBANK", "KOTAKBANK", "SBIN",
    "BAJFINANCE", "MARUTI", "TATAMOTORS", "HINDUNILVR", "ITC"
]

TOP6 = ["TCS", "RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "AXISBANK"]

INDICES = ["NIFTY", "BANKNIFTY", "FINNIFTY", "NIFTYIT"]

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
# CONFIGURATION MANAGER
# =============================================================================

class ConfigManager:
    """Manage strategy and system configurations"""
    
    @staticmethod
    def get_default_strategy_config() -> Dict[str, Any]:
        """Original strategy config - DO NOT MODIFY WITHOUT TESTING"""
        return {
            'atr_sl_multiplier': 1.5,      # Wider SL (tested)
            'atr_trail_multiplier': 0.4,   # Conservative trailing
            'rr_ratio': 1.5,                # Risk:Reward ratio
            'min_adx': 20,                  # Minimum ADX for entry
            'min_zone_strength': 0.5,       # Order block quality
            'partial_exit_rr': 0.8          # Partial exit at 0.8R
        }
    
    @staticmethod
    def get_default_engine_config() -> Dict[str, Any]:
        return {
            'history_days': 90,
            'interval': '15minute',
            'max_positions': 3,
            'position_size': 1,
            'risk_per_trade': 0.02,  # 2% risk
            'slippage_pct': 0.0005  # 0.05% slippage default
        }
    
    @staticmethod
    def get_stock_lists() -> Dict[str, List[str]]:
        """Get predefined stock lists"""
        return {
            'NIFTY50': NIFTY50,
            'TOP6': TOP6,
            'INDICES': INDICES
        }


# =============================================================================
# MAIN RUNNER
# =============================================================================

def run_trading_system():
    """Main entry point with full menu system"""
    import os
    from dotenv import load_dotenv
    
    load_dotenv()
    
    print("\n" + "="*70)
    print("[START] MODULAR TRADING SYSTEM v6.0 - PROFITABLE BACKTEST")
    print("="*70)
    print("[FEATURES] Features: Order Blocks + Multi-Indicator Strategy")
    print("[OK] Wider SL (1.5 ATR) | [OK] No Breakeven | [OK] Conservative Trailing")
    print("="*70)
    
    # Select mode
    print("\n[SELECT] TRADING MODE:")
    print("1. Backtest (Historical data simulation)")
    print("2. Paper Trading (Real-time with fake money)")
    print("3. Live Trading (Real money - BE CAREFUL!)")
    
    mode_choice = input("\n[INPUT] Choice [1]: ").strip() or "1"
    
    if mode_choice == "1":
        mode = TradeMode.BACKTEST
        print("[OK] Mode: BACKTEST")
    elif mode_choice == "2":
        mode = TradeMode.PAPER
        print("[OK] Mode: PAPER TRADING")
    else:
        mode = TradeMode.LIVE
        print("[OK] Mode: LIVE TRADING [WARNING]")
        confirm = input("\n[WARNING] Are you sure? This uses REAL MONEY! [yes/no]: ").strip().lower()
        if confirm != "yes":
            print("Cancelled. Stay safe!")
            return
    
    # Initialize broker
    api_key = os.getenv("KITE_API_KEY")
    access_token = os.getenv("KITE_ACCESS_TOKEN")
    
    if not api_key or not access_token:
        print("\n[ERROR] Missing credentials in .env file")
        print("Please add:\n  KITE_API_KEY=your_key\n  KITE_ACCESS_TOKEN=your_token")
        return
    
    real_broker = KiteBroker(api_key, access_token)
    
    if mode == TradeMode.PAPER:
        initial_capital = float(input("\n[CAPITAL] Initial Capital [100000]: ").strip() or "100000")
        broker = PaperBroker(real_broker, initial_capital)
        print(f"[OK] Paper trading account: INR {initial_capital:,.2f}")
    else:
        broker = real_broker
    
    # Configure strategy
    print("\n" + "="*70)
    print("[CONFIG] STRATEGY CONFIGURATION")
    print("="*70)
    
    strategy_config = ConfigManager.get_default_strategy_config()
    
    print("\nCurrent Strategy Settings:")
    print(f"  • ATR SL Multiplier: {strategy_config['atr_sl_multiplier']}")
    print(f"  • ATR Trail Multiplier: {strategy_config['atr_trail_multiplier']}")
    print(f"  • Risk:Reward Ratio: {strategy_config['rr_ratio']}")
    print(f"  • Minimum ADX: {strategy_config['min_adx']}")
    print(f"  • Min Zone Strength: {strategy_config['min_zone_strength']}")
    
    if input("\n[CONFIG] Customize strategy? [n]: ").strip().lower() == 'y':
        try:
            val = input(f"  ATR SL Multiplier [{strategy_config['atr_sl_multiplier']}]: ").strip()
            if val: strategy_config['atr_sl_multiplier'] = float(val)
            
            val = input(f"  ATR Trail Multiplier [{strategy_config['atr_trail_multiplier']}]: ").strip()
            if val: strategy_config['atr_trail_multiplier'] = float(val)
            
            val = input(f"  Risk:Reward Ratio [{strategy_config['rr_ratio']}]: ").strip()
            if val: strategy_config['rr_ratio'] = float(val)
            
            val = input(f"  Minimum ADX [{strategy_config['min_adx']}]: ").strip()
            if val: strategy_config['min_adx'] = float(val)
            
            val = input(f"  Min Zone Strength [{strategy_config['min_zone_strength']}]: ").strip()
            if val: strategy_config['min_zone_strength'] = float(val)
            
            print("  [OK] Strategy configured!")
        except Exception as e:
            print(f"  [ERROR] Invalid input, using defaults: {e}")
    
    strategy = OrderBlockStrategy(strategy_config)
    
    # Configure engine
    engine_config = ConfigManager.get_default_engine_config()
    
    if mode == TradeMode.BACKTEST:
        print("\n" + "="*70)
        print("[BACKTEST] BACKTEST PERIOD")
        print("="*70)
        print("1. 30 days")
        print("2. 60 days")
        print("3. 90 days")
        print("4. 180 days")
        
        period_choice = input("\n[INPUT] Choice [2]: ").strip() or "2"
        days_map = {"1": 30, "2": 60, "3": 90, "4": 180}
        engine_config['history_days'] = days_map.get(period_choice, 60)
        
        print("\n[TIME] TIMEFRAME:")
        print("1. 5 minute")
        print("2. 15 minute")
        print("3. 30 minute")
        print("4. 60 minute")
        print("5. Day")
        
        tf_choice = input("\n[INPUT] Choice [2]: ").strip() or "2"
        intervals = {"1": "5minute", "2": "15minute", "3": "30minute", "4": "60minute", "5": "day"}
        engine_config['interval'] = intervals.get(tf_choice, "15minute")
        
        print(f"\n[OK] Backtest: {engine_config['history_days']} days @ {engine_config['interval']}")
    
    # Select symbols
    print("\n" + "="*70)
    print("[CHART] SELECT SYMBOLS TO TRADE")
    print("="*70)
    print("1. Single Stock/Index")
    print("2. Popular Indices (NIFTY, BANKNIFTY, FINNIFTY, NIFTYIT)")
    print("3. Top 6 Stocks (TCS, RELIANCE, HDFCBANK, ICICIBANK, INFY, AXISBANK)")
    print("4. NIFTY 50 Stocks (16 major stocks)")
    print("5. Custom List (comma-separated)")
    
    sym_choice = input("\n[INPUT] Choice [1]: ").strip() or "1"
    
    if sym_choice == "1":
        symbol = input("  Enter Symbol: ").strip().upper()
        symbols = [symbol] if symbol else ["NIFTY 50"]
    elif sym_choice == "2":
        symbols = INDICES.copy()
        print(f"  [OK] Selected: {', '.join(symbols)}")
    elif sym_choice == "3":
        symbols = TOP6.copy()
        print(f"  [OK] Selected: {', '.join(symbols)}")
    elif sym_choice == "4":
        symbols = NIFTY50.copy()
        print(f"  [OK] Selected: {len(symbols)} stocks")
        print(f"     {', '.join(symbols[:5])}...")
    elif sym_choice == "5":
        custom = input("  Enter symbols (comma-separated): ").strip().upper()
        symbols = [s.strip() for s in custom.split(",") if s.strip()]
        if not symbols:
            symbols = ["NIFTY 50"]
        print(f"  [OK] Selected: {', '.join(symbols)}")
    else:
        symbols = ["NIFTY 50"]
    
    # Create engine
    engine = TradingEngine(broker, strategy, mode, engine_config)
    
    # Summary
    print("\n" + "="*70)
    print("[SUMMARY] CONFIGURATION SUMMARY")
    print("="*70)
    print(f"Mode: {mode.value.upper()}")
    print(f"Symbols: {len(symbols)} - {symbols[:3]}{'...' if len(symbols) > 3 else ''}")
    print(f"Strategy: Order Block + Multi-Indicator")
    print(f"Timeframe: {engine_config.get('interval', '15minute')}")
    if mode == TradeMode.BACKTEST:
        print(f"Period: {engine_config['history_days']} days")
    if mode == TradeMode.PAPER:
        print(f"Capital: ₹{broker.initial_capital:,.2f}")
    print("="*70)
    
    # Start
    start_input = input(f"\n[START] Start trading? [y]: ").strip().lower()
    if start_input == 'n':
        print("Cancelled.")
        return
    
    print("\n[START] Starting trading engine...")
    engine.start(symbols)
    
    if mode in [TradeMode.LIVE, TradeMode.PAPER]:
        print("\n" + "="*70)
        print("[OK] System is RUNNING")
        print("="*70)
        print("[CHART] Monitoring markets in real-time...")
        print("[INPUT] Press Ctrl+C to stop gracefully")
        print("="*70)
        
        try:
            while True:
                import time
                time.sleep(1)
                
                # Show status every 30 seconds
                if hasattr(engine, '_status_counter'):
                    engine._status_counter += 1
                else:
                    engine._status_counter = 0
                
                if engine._status_counter % 30 == 0:
                    print(f"\n[TIME] {datetime.now().strftime('%H:%M:%S')} - Active Positions: {len(engine.active_positions)}")
                    if mode == TradeMode.PAPER:
                        print(f"   [INFO] Current Capital: ₹{broker.get_capital():,.2f}")
        
        except KeyboardInterrupt:
            print("\n\n[STOP] Stopping trading engine...")
            engine.stop()
            
            if mode == TradeMode.PAPER:
                print("\n" + "="*70)
                print("[CHART] PAPER TRADING SUMMARY")
                print("="*70)
                print(f"Initial Capital: ₹{broker.initial_capital:,.2f}")
                print(f"Final Capital: ₹{broker.get_capital():,.2f}")
                profit = broker.get_capital() - broker.initial_capital
                profit_pct = (profit / broker.initial_capital) * 100
                print(f"Profit/Loss: ₹{profit:,.2f} ({profit_pct:+.2f}%)")
                print(f"Total Trades: {len(broker.filled_orders)}")
                print("="*70)
    
    print("\n👋 Trading session completed. Thank you!")


if __name__ == "__main__":
    run_trading_system()