"""
Trading Engine
Core trading logic that coordinates between broker, strategy, and data provider
"""

from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta
import pandas as pd
import numpy as np
import threading
import queue
import logging

from models import TradeMode, Order, OrderSide, OrderType, Position, Tick
from brokers import BrokerInterface
from strategies import StrategyInterface

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# =============================================================================
# INDEX MAPPING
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


LOT_SIZES = {
    "NIFTY 50": 75,
    "NIFTY BANK": 35,
    "NIFTY FIN SERVICE": 65,
    "NIFTY IT": 50,
    "NIFTY MIDCAP 50": 140,
    "SENSEX": 10,
}

# Strike intervals for different indices
STRIKE_INTERVALS = {
    "NIFTY 50": 50,
    "NIFTY BANK": 100,
    "NIFTY FIN SERVICE": 50,
    "NIFTY IT": 50,
    "NIFTY MIDCAP 50": 25,
    "SENSEX": 100,
}

# =============================================================================
# TRADING ENGINE (Core Logic)
# =============================================================================

class TradingEngine:
    """Core trading engine - coordinates broker, strategy, and risk management
    
    Features:
        - Multi-symbol trading
        - Live, paper, and backtest modes
        - Real-time tick processing
        - Automatic order management
        - Position tracking and P&L calculation
    """

    def __init__(self, broker: BrokerInterface, strategy: StrategyInterface, 
                 mode: TradeMode, config: Dict[str, Any]):
        """Initialize trading engine
        
        Args:
            broker (BrokerInterface): Broker implementation
            strategy (StrategyInterface): Trading strategy implementation
            mode (TradeMode): Trading mode (BACKTEST, PAPER, LIVE)
            config (Dict[str, Any]): Engine configuration
        """
        self.broker = broker
        self.strategy = strategy
        self.mode = mode
        self.config = config
        
        self.active_positions: Dict[str, Position] = {}
        self.pending_orders: Dict[str, Order] = {}
        self.market_data: Dict[str, pd.DataFrame] = {}
        self.tick_queue = queue.Queue()
        self.tick_counter: Dict[str, int] = {}  # Track ticks per symbol for logging
        
        self.is_running = False
        self._threads = []

    def start(self, symbols: List[str]):
        """Start trading engine
        
        Args:
            symbols (List[str]): List of symbols to trade
            
        Returns:
            bool: True if started successfully
        """
        print(f"\n{'='*60}")
        print(f"[START] Starting Trading Engine - {self.mode.value.upper()} MODE")
        print(f"{'='*60}")
        
        if not self.broker.connect():
            print("[ERROR] Failed to connect to broker")
            return False
        
        self.is_running = True
        
        # Map short index names to full Kite symbol names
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
        """Stop trading engine gracefully"""
        self.is_running = False
        print("\n[STOP] Stopping trading engine...")
        for t in self._threads:
            t.join(timeout=2)
        print("[OK] Engine stopped")

    def _load_historical_data(self, symbol: str, original_symbol: Optional[str] = None):
        """Load initial historical data for symbol
        
        Args:
            symbol (str): Trading symbol
            original_symbol (Optional[str]): Original symbol name (before mapping)
        """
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
        """Handle incoming tick from websocket (queue it for processing)
        
        Args:
            tick (Tick): Market data tick
        """
        self.tick_queue.put(tick)

    def _process_ticks(self):
        """Process tick queue in separate thread"""
        while self.is_running:
            try:
                tick = self.tick_queue.get(timeout=1)
                self._handle_tick(tick)
            except queue.Empty:
                continue

    def _handle_tick(self, tick: Tick):
        """Process single market tick
        
        Updates market data, checks for entries/exits, and manages orders
        
        Args:
            tick (Tick): Market data tick
        """
        symbol = tick.symbol
        
        # Update market data
        if symbol in self.market_data:
            df = self.market_data[symbol]
            last_idx = df.index[-1]
            
            # If same period, update; else create new row
            current_period = tick.timestamp.replace(second=0, microsecond=0)
            if current_period == last_idx.replace(second=0, microsecond=0):
                # Update existing candle using direct column access
                df.loc[last_idx, 'high'] = max(float(df.loc[last_idx, 'high']), float(tick.high))  # type: ignore
                df.loc[last_idx, 'low'] = min(float(df.loc[last_idx, 'low']), float(tick.low))  # type: ignore
                df.loc[last_idx, 'close'] = float(tick.close)  # type: ignore
                df.loc[last_idx, 'volume'] = int(df.loc[last_idx, 'volume']) + int(tick.volume)  # type: ignore
            else:
                # New candle: append and recompute indicators
                new_row = pd.DataFrame([{'open': tick.open, 'high': tick.high, 'low': tick.low, 'close': tick.close, 'volume': tick.volume}], index=[current_period])
                df = pd.concat([df, new_row])
                df = self.strategy._add_indicators(df)
                df.attrs['symbol'] = symbol
                self.market_data[symbol] = df
        
        # For paper trading, process tick through paper broker
        if self.mode == TradeMode.PAPER:
            try:
                if hasattr(self.broker, 'process_tick'):
                    self.broker.process_tick(tick)
                # Paper broker doesn't need explicit tick processing in current implementation
                #pass
            except Exception as e:
                print(f"Error processing tick for {symbol}: {e}")
                #pass
        
        # Check for exit signals
        if symbol in self.active_positions:
            self._check_exits(symbol, tick.last_price)
        
        # Check for entry signals
        if symbol not in self.active_positions:
            self._check_entries(symbol, tick.last_price)

    def _apply_slippage(self, entry_price: float, side: OrderSide) -> float:
        """Apply slippage to entry price
        
        Args:
            entry_price (float): Original entry price
            side (OrderSide): Order side (BUY/SELL)
            
        Returns:
            float: Price with slippage applied
        """
        slippage_pct = self.config.get('slippage_pct', 0.0005)
        if side == OrderSide.LONG:
            return entry_price * (1 + slippage_pct)
        else:
            return entry_price * (1 - slippage_pct)
                                 
    def _check_entries(self, symbol: str, current_price: float):
        """Check for entry signals
        
        Args:
            symbol (str): Trading symbol
            current_price (float): Current market price
        """
        if symbol not in self.market_data:
            return
        
        df = self.market_data[symbol]
        timestamp = datetime.now()
        
        # Increment tick counter for this symbol
        if symbol not in self.tick_counter:
            self.tick_counter[symbol] = 0
        self.tick_counter[symbol] += 1
        
        signal = self.strategy.analyze(df, current_price)
        
        if signal:
            # Log successful signal
            print(f"\n[{timestamp.strftime('%H:%M:%S')}] 📊 {symbol} | Analyzing entry conditions at {current_price:.2f}")
            
            # Apply slippage
            slipped_entry = self._apply_slippage(signal.entry_price, signal.side)
            signal.entry_price = slipped_entry
            self._execute_entry(signal)
            
            # Reset tick counter after successful trade
            self.tick_counter[symbol] = 0
        elif self.tick_counter[symbol] % 50 == 0:
            # Log every 50 ticks when no trade - include entry/exit criteria
            entry_criteria = self._format_entry_criteria()
            exit_criteria = self._format_exit_criteria()
            
            # Get entry/exit prices based on current market data
            entry_prices = self._calculate_entry_prices(symbol, current_price)
            exit_prices = self._calculate_exit_prices(symbol, current_price)
            
            # Get diagnostic info
            diagnostics = self._get_signal_diagnostics(symbol, df, current_price)
            
            print(f"[{timestamp.strftime('%H:%M:%S')}] {symbol} | Tick {self.tick_counter[symbol]}: No entry signal at {current_price:.2f}")
            print(f"  Entry: {entry_criteria} | Entry price: {entry_prices}")
            print(f"  Exit: {exit_criteria} | Exit price: {exit_prices}")
            if diagnostics:
                print(f"  Why no signal: {diagnostics}")

    def _format_entry_criteria(self) -> str:
        """Format entry criteria for display
        
        Returns:
            str: Formatted entry criteria string
        """
        config = self.strategy.config
        criteria = []
        
        if 'min_adx' in config:
            criteria.append(f"ADX≥{config['min_adx']}")
        if 'min_zone_strength' in config:
            criteria.append(f"Zone≥{config['min_zone_strength']}")
        if 'rr_ratio' in config:
            criteria.append(f"RR={config['rr_ratio']}")
        if 'atr_sl_multiplier' in config:
            criteria.append(f"SL={config['atr_sl_multiplier']}ATR")
            
        return " | ".join(criteria) if criteria else "Default"

    def _format_exit_criteria(self) -> str:
        """Format exit criteria for display
        
        Returns:
            str: Formatted exit criteria string
        """
        config = self.strategy.config
        criteria = []
        
        if 'atr_trail_multiplier' in config:
            criteria.append(f"Trail={config['atr_trail_multiplier']}ATR")
        if 'partial_exit_rr' in config:
            criteria.append(f"Partial={config['partial_exit_rr']}R")
            
        return " | ".join(criteria) if criteria else "Default"

    def _calculate_entry_prices(self, symbol: str, current_price: float) -> str:
        """Calculate potential entry prices based on strategy criteria
        
        Args:
            symbol (str): Trading symbol
            current_price (float): Current market price
            
        Returns:
            str: Formatted entry price information
        """
        if symbol not in self.market_data:
            return "N/A"
        
        df = self.market_data[symbol]
        if len(df) == 0:
            return "N/A"
        
        latest = df.iloc[-1]
        atr = latest.get('atr', 0) if 'atr' in df.columns else 0
        
        if pd.isna(atr) or atr == 0:
            return f"Current: {current_price:.2f}"
        
        config = self.strategy.config
        sl_mult = config.get('atr_sl_multiplier', 1.5)
        
        # LONG entry SL would be current_price - (atr * sl_mult)
        # SHORT entry SL would be current_price + (atr * sl_mult)
        long_sl = current_price - (atr * sl_mult)
        short_sl = current_price + (atr * sl_mult)
        
        return f"Current: {current_price:.2f} | LONG SL: {long_sl:.2f} | SHORT SL: {short_sl:.2f}"

    def _calculate_exit_prices(self, symbol: str, current_price: float) -> str:
        """Calculate potential exit prices based on strategy criteria
        
        Args:
            symbol (str): Trading symbol
            current_price (float): Current market price
            
        Returns:
            str: Formatted exit price information
        """
        if symbol not in self.market_data:
            return "N/A"
        
        df = self.market_data[symbol]
        if len(df) == 0:
            return "N/A"
        
        latest = df.iloc[-1]
        atr = latest.get('atr', 0) if 'atr' in df.columns else 0
        
        if pd.isna(atr) or atr == 0:
            return "N/A"
        
        config = self.strategy.config
        sl_mult = config.get('atr_sl_multiplier', 1.5)
        rr_ratio = config.get('rr_ratio', 1.5)
        partial_rr = config.get('partial_exit_rr', 0.8)
        
        # LONG exit TP would be current_price + (atr * sl_mult * rr_ratio)
        # SHORT exit TP would be current_price - (atr * sl_mult * rr_ratio)
        long_tp = current_price + (atr * sl_mult * rr_ratio)
        short_tp = current_price - (atr * sl_mult * rr_ratio)
        long_partial = current_price + (atr * sl_mult * partial_rr)
        short_partial = current_price - (atr * sl_mult * partial_rr)
        
        return f"LONG TP: {long_tp:.2f} (Partial: {long_partial:.2f}) | SHORT TP: {short_tp:.2f} (Partial: {short_partial:.2f})"

    def _get_signal_diagnostics(self, symbol: str, df: pd.DataFrame, current_price: float) -> str:
        """Get diagnostic information on why signal wasn't generated
        
        Args:
            symbol (str): Trading symbol
            df (pd.DataFrame): Market data
            current_price (float): Current market price
            
        Returns:
            str: Diagnostic message explaining why no signal
        """
        if len(df) < 55:
            return "Not enough data (need 55+ candles)"
        
        latest = df.iloc[-1]
        
        # Check ADX
        adx = latest.get('adx', 0)
        min_adx = self.strategy.config.get('min_adx', 20)
        if pd.isna(adx) or adx < min_adx:
            return f"ADX {adx:.1f} < {min_adx} (too weak)"
        
        # Check trading time\n        timestamp_candle = latest.name\n        # Skip trading time check if method doesn't exist\n        # (This is a diagnostic helper, not critical for analysis)
        
        # Get indicators
        macd = latest.get('macd', 0)
        macd_signal = latest.get('macd_signal', 0)
        ema_8 = latest.get('ema_8', 0)
        ema_21 = latest.get('ema_21', 0)
        plus_di = latest.get('plus_di', 0)
        minus_di = latest.get('minus_di', 0)
        rsi = latest.get('rsi', 50)
        htf_trend = latest.get('htf_trend', 0)
        
        # Check LONG conditions
        macd_bull = macd > macd_signal
        ema_bull = ema_8 > ema_21
        di_bull = plus_di > minus_di
        trend_up = htf_trend > 0
        rsi_ok = rsi < 65
        
        long_conditions = [macd_bull, ema_bull, trend_up, rsi_ok, di_bull]
        long_names = ["MACD_Bull", "EMA_Bull", "Trend_Up", "RSI<65", "DI_Bull"]
        
        # Check SHORT conditions
        macd_bear = macd < macd_signal
        ema_bear = ema_8 < ema_21
        di_bear = minus_di > plus_di
        trend_down = htf_trend < 0
        rsi_ok_short = rsi > 35
        
        short_conditions = [macd_bear, ema_bear, trend_down, rsi_ok_short, di_bear]
        short_names = ["MACD_Bear", "EMA_Bear", "Trend_Down", "RSI>35", "DI_Bear"]
        
        # Check zones
        bullish_zones = getattr(self.strategy, 'bullish_zones', [])
        bearish_zones = getattr(self.strategy, 'bearish_zones', [])
        bullish_zones_available = len(bullish_zones) > 0
        bearish_zones_available = len(bearish_zones) > 0
        
        if all(long_conditions):
            if not bullish_zones_available:
                return "LONG conditions met but no bullish zones found"
            else:
                min_strength = self.strategy.config.get('min_zone_strength', 0.5)
                bullish_zones = getattr(self.strategy, 'bullish_zones', [])
                strong_zones = sum(1 for z in bullish_zones if z['strength'] >= min_strength)
                if strong_zones == 0:
                    return f"LONG conditions met but zones too weak (min strength: {min_strength})"
                return f"LONG conditions met but price not in strong zones"
        
        if all(short_conditions):
            if not bearish_zones_available:
                return "SHORT conditions met but no bearish zones found"
            else:
                min_strength = self.strategy.config.get('min_zone_strength', 0.5)
                bearish_zones = getattr(self.strategy, 'bearish_zones', [])
                strong_zones = sum(1 for z in bearish_zones if z['strength'] >= min_strength)
                if strong_zones == 0:
                    return f"SHORT conditions met but zones too weak (min strength: {min_strength})"
                return f"SHORT conditions met but price not in strong zones"
        
        # Find which conditions are failing
        long_fails = [long_names[i] for i, cond in enumerate(long_conditions) if not cond]
        short_fails = [short_names[i] for i, cond in enumerate(short_conditions) if not cond]
        
        failing = []
        if long_fails and short_fails:
            failing.append(f"LONG missing: {','.join(long_fails[:2])}")
            failing.append(f"SHORT missing: {','.join(short_fails[:2])}")
        elif long_fails:
            failing.append(f"LONG missing: {','.join(long_fails[:2])}")
        elif short_fails:
            failing.append(f"SHORT missing: {','.join(short_fails[:2])}")
        
        return " | ".join(failing) if failing else "Unknown reason"

    def _execute_entry(self, signal):
        """Execute entry order from signal
        
        Args:
            signal (Signal): Trading signal with entry details
        """
        timestamp = datetime.now()

            # Extract strike info from signal
        strike_info = signal.metadata.get('strike_info')
        is_index = signal.metadata.get('is_index', False)

        # Calculate risk/reward safely
        if signal.take_profit is not None and signal.stop_loss is not None:
            risk_reward = (signal.take_profit - signal.entry_price) / (signal.entry_price - signal.stop_loss) if signal.side == signal.side else (signal.entry_price - signal.take_profit) / (signal.stop_loss - signal.entry_price)
        else:
            risk_reward = 1.0
        
        print(f"\n{'='*80}")
        print(f"🎯 ENTRY SIGNAL EXECUTED")
        print(f"{'='*80}")
        print(f"[{timestamp.strftime('%H:%M:%S')}]")
        print(f"  Symbol          : {signal.symbol}")
        print(f"  Direction       : {signal.side.value.upper()}")
        print(f"  Entry Price     : {signal.entry_price:.2f}")
        print(f"  Stop Loss       : {signal.stop_loss:.2f}")
        print(f"  Take Profit     : {signal.take_profit:.2f}")
        print(f"  Risk:Reward     : 1:{risk_reward:.2f}")
        if signal.metadata.get('partial_tp'):
            print(f"  Partial TP      : {signal.metadata['partial_tp']:.2f}")
        print(f"  ATR             : {signal.metadata.get('atr', 0):.2f}")

        if is_index and strike_info:
            print(f"  Option Type     : {strike_info.option_type}")
            print(f"  Strike Price    : {strike_info.strike_price}")
            print(f"  Moneyness       : {strike_info.moneyness}")
            print(f"  Est. Premium    : ₹{strike_info.estimated_premium:.2f}")
            print(f"{'='*80}\n")
        
        # Create entry order
        entry_order = Order(
            order_id="",
            symbol=signal.symbol,
            side=signal.side,
            order_type=OrderType.MARKET,
            quantity=signal.quantity,
            price=signal.entry_price, 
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
        """Check exit conditions for position
        
        Args:
            symbol (str): Trading symbol
            current_price (float): Current market price
        """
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
        exit_price = current_price
        
        # PARTIAL TAKE
        if not position.partial_done and position.partial_tp is not None:
            if position.side == 'long' and current_price >= position.partial_tp:
                # Close 50% at partial_tp
                qty = position.quantity * 0.5
                pnl = (position.partial_tp - position.entry_price) * qty
                print(f"   [PARTIAL] PARTIAL EXIT: {symbol} 50% @ {position.partial_tp:.2f} | P&L: {pnl:.2f}")
                position.quantity -= qty
                position.partial_done = True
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
                exit_price = position.stop_loss
        
        # Check take profit
        if position.take_profit and not exit_triggered:
            if (position.side == 'long' and current_price >= position.take_profit) or \
               (position.side == 'short' and current_price <= position.take_profit):
                exit_triggered = True
                exit_reason = "Take Profit"
                exit_price = position.take_profit
        
        if exit_triggered:
            position.update_pnl(exit_price)
            print(f"\n[EXIT] EXIT: {symbol} {position.side} @ {exit_price:.2f}")
            print(f"   Reason: {exit_reason}")
            print(f"   P&L: {position.pnl:.2f} ({position.pnl_pct:.2f}%)")
            del self.active_positions[symbol]
            self._execute_exit(symbol, exit_price, exit_reason)

    def _execute_exit(self, symbol: str, exit_price: float, reason: str):
        """Execute exit order for position
        
        Args:
            symbol (str): Trading symbol
            exit_price (float): Exit price
            reason (str): Reason for exit
        """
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
        """Run backtest mode with detailed logging
        
        Args:
            symbols (List[str]): List of symbols to backtest
        """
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
                                'qty_pct': 50,
                                # NEW: Add strike info
                                'strike': getattr(position.metadata.get('strike_info'), 'strike_price', 'N/A'),
                                'option_type': getattr(position.metadata.get('strike_info'), 'option_type', ''),
                                'moneyness': getattr(position.metadata.get('strike_info'), 'moneyness', ''),
                                'lots': signal.quantity if signal is not None else 0  # or any default value you want to use if signal is None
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
                        if exit_price is not None and position.entry_price is not None:
                            pnl = (exit_price - position.entry_price) * qty_mult if position.side == 'long' else (position.entry_price - exit_price) * qty_mult
                        else:
                            pnl = 0.0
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
                        # Use the dataframe index as entry time (already a datetime)
                        entry_time = pd.Timestamp(index[i]).to_pydatetime() if hasattr(index[i], 'to_pydatetime') else index[i]
                        position = Position(
                            symbol=symbol,
                            side=signal.side.value.lower(),
                            quantity=signal.quantity,
                            entry_price=signal.entry_price,
                            current_price=signal.entry_price,
                            entry_time=entry_time,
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
                # Count unique trades by entry_time
                unique_by_entry = trades_df.groupby('entry_time').agg({'pnl': 'sum'}).reset_index()
                wins = len(unique_by_entry[unique_by_entry['pnl'] > 0])
                total = len(unique_by_entry)
                win_rate = (wins / total * 100) if total > 0 else 0
                total_pnl = unique_by_entry['pnl'].sum()
                
                print(f"   [RESULT] Trades: {total} | Win Rate: {win_rate:.1f}% | P&L: {total_pnl:.2f}")
                all_trades.extend(trades)
            else:
                print(f"   [WARN] No trades executed")
        
        # Overall summary
        self._print_backtest_summary(all_trades)

    def _print_backtest_summary(self, all_trades: List[Dict]):
        """Print backtest summary results
        
        Args:
            all_trades (List[Dict]): All executed trades
        """
        if all_trades:
            print(f"\n{'='*70}")
            print("[SUMMARY] BACKTEST RESULTS")
            print(f"{'='*70}")
            
            df_all = pd.DataFrame(all_trades)
            
            # Count unique trades by entry_time
            unique_entries = df_all.groupby('entry_time').agg({
                'pnl': 'sum',
                'symbol': 'first',
                'side': 'first',
                'entry': 'first'
            }).reset_index()
            
            # Calculate metrics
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
            
            # Save results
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


    
    NIFTY50 = ["TCS", "INFY", "WIPRO", "HCLTECH", "RELIANCE", "TATASTEEL",
           "HDFCBANK", "ICICIBANK", "AXISBANK", "KOTAKBANK", "SBIN",
           "BAJFINANCE", "MARUTI", "TATAMOTORS", "HINDUNILVR", "ITC"]

