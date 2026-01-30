"""
Example Usage - Modular Trading System
Demonstrates various ways to use the refactored system
"""

import os
from dotenv import load_dotenv

from brokers import KiteBroker, PaperBroker
from strategies import OrderBlockStrategy
from engine import TradingEngine
from models import TradeMode
from utils import ConfigManager, StrategyPresets, EnginePresets


# ============================================================================
# EXAMPLE 1: Quick Backtest
# ============================================================================

def example_quick_backtest():
    """Run a quick backtest on NIFTY for 60 days"""
    
    load_dotenv()
    
    # Setup
    api_key = os.getenv("KITE_API_KEY")
    access_token = os.getenv("KITE_ACCESS_TOKEN")
    
    broker = KiteBroker(api_key, access_token)
    strategy = OrderBlockStrategy(ConfigManager.get_default_strategy_config())
    engine_config = ConfigManager.get_default_engine_config()
    engine_config['history_days'] = 60
    
    # Run backtest
    engine = TradingEngine(broker, strategy, TradeMode.BACKTEST, engine_config)
    engine.start(['NIFTY'])


# ============================================================================
# EXAMPLE 2: Aggressive Scalping Strategy
# ============================================================================

def example_aggressive_scalping():
    """Aggressive strategy on 5-minute candles"""
    
    load_dotenv()
    
    api_key = os.getenv("KITE_API_KEY")
    access_token = os.getenv("KITE_ACCESS_TOKEN")
    
    # Use aggressive preset
    strategy_config = StrategyPresets.aggressive()
    engine_config = EnginePresets.scalping()
    
    broker = KiteBroker(api_key, access_token)
    strategy = OrderBlockStrategy(strategy_config)
    
    engine = TradingEngine(broker, strategy, TradeMode.BACKTEST, engine_config)
    engine.start(['INFY', 'TCS'])  # Backtest on 2 stocks


# ============================================================================
# EXAMPLE 3: Conservative Swing Trading
# ============================================================================

def example_conservative_swing():
    """Conservative strategy on 1-hour candles"""
    
    load_dotenv()
    
    api_key = os.getenv("KITE_API_KEY")
    access_token = os.getenv("KITE_ACCESS_TOKEN")
    
    # Use conservative preset
    strategy_config = StrategyPresets.conservative()
    engine_config = EnginePresets.swing()
    
    broker = KiteBroker(api_key, access_token)
    strategy = OrderBlockStrategy(strategy_config)
    
    engine = TradingEngine(broker, strategy, TradeMode.BACKTEST, engine_config)
    engine.start(['NIFTY', 'BANKNIFTY'])


# ============================================================================
# EXAMPLE 4: Paper Trading (Test with Real-time Data)
# ============================================================================

def example_paper_trading():
    """Test strategy with real-time data using paper money"""
    
    load_dotenv()
    
    api_key = os.getenv("KITE_API_KEY")
    access_token = os.getenv("KITE_ACCESS_TOKEN")
    
    # Setup paper broker
    real_broker = KiteBroker(api_key, access_token)
    paper_broker = PaperBroker(real_broker, initial_capital=500000)
    
    strategy = OrderBlockStrategy(ConfigManager.get_default_strategy_config())
    engine_config = ConfigManager.get_default_engine_config()
    
    # Run in paper trading mode
    engine = TradingEngine(paper_broker, strategy, TradeMode.PAPER, engine_config)
    engine.start(['TCS', 'RELIANCE', 'HDFCBANK'])
    
    # After trading:
    # print(f"Final Capital: {paper_broker.get_capital()}")
    # print(f"Total Trades: {len(paper_broker.filled_orders)}")


# ============================================================================
# EXAMPLE 5: Custom Strategy Configuration
# ============================================================================

def example_custom_config():
    """Backtest with custom configuration"""
    
    load_dotenv()
    
    api_key = os.getenv("KITE_API_KEY")
    access_token = os.getenv("KITE_ACCESS_TOKEN")
    
    # Custom strategy config
    strategy_config = {
        'atr_sl_multiplier': 1.2,       # Tighter stops for scalping
        'atr_trail_multiplier': 0.3,    # Aggressive trailing
        'rr_ratio': 1.0,                # Lower reward requirement
        'min_adx': 15,                  # Less strict trend requirement
        'min_zone_strength': 0.4,       # Accept more order blocks
        'partial_exit_rr': 0.6          # Earlier partial exits
    }
    
    # Custom engine config
    engine_config = {
        'history_days': 30,
        'interval': '5minute',          # Fast timeframe
        'max_positions': 5,
        'position_size': 0.5,
        'risk_per_trade': 0.01,
        'slippage_pct': 0.001
    }
    
    broker = KiteBroker(api_key, access_token)
    strategy = OrderBlockStrategy(strategy_config)
    
    engine = TradingEngine(broker, strategy, TradeMode.BACKTEST, engine_config)
    engine.start(['NIFTY'])


# ============================================================================
# EXAMPLE 6: Backtest Multiple Symbols
# ============================================================================

def example_backtest_portfolio():
    """Backtest complete portfolio"""
    
    load_dotenv()
    
    api_key = os.getenv("KITE_API_KEY")
    access_token = os.getenv("KITE_ACCESS_TOKEN")
    
    broker = KiteBroker(api_key, access_token)
    strategy = OrderBlockStrategy(ConfigManager.get_default_strategy_config())
    engine_config = ConfigManager.get_default_engine_config()
    engine_config['history_days'] = 90
    
    # Backtest on multiple indices and stocks
    symbols = ['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'NIFTYIT']
    
    engine = TradingEngine(broker, strategy, TradeMode.BACKTEST, engine_config)
    engine.start(symbols)


# ============================================================================
# EXAMPLE 7: Custom Strategy Implementation
# ============================================================================

from strategies import StrategyInterface
from models import Signal, OrderSide
import pandas as pd
import numpy as np


class SimpleMovingAverageStrategy(StrategyInterface):
    """Custom strategy based on SMA crossovers"""
    
    def __init__(self, config):
        super().__init__(config)
    
    def analyze(self, df: pd.DataFrame, current_price: float) -> Signal:
        """SMA crossover strategy"""
        
        if len(df) < 20:
            return None
        
        # Add SMAs if not present
        if 'sma_10' not in df.columns:
            df = self._add_indicators(df)
        
        latest = df.iloc[-1]
        
        # Golden cross (SMA10 > SMA20) = BUY
        if latest['sma_10'] > latest['sma_20'] and df.iloc[-2]['sma_10'] <= df.iloc[-2]['sma_20']:
            return Signal(
                symbol=df.attrs.get('symbol', 'UNKNOWN'),
                side=OrderSide.LONG,
                timestamp=latest.name,
                entry_price=current_price,
                stop_loss=current_price - 50,  # Simple fixed stop
                take_profit=current_price + 100,
                metadata={'type': 'golden_cross'}
            )
        
        # Death cross (SMA10 < SMA20) = SELL
        if latest['sma_10'] < latest['sma_20'] and df.iloc[-2]['sma_10'] >= df.iloc[-2]['sma_20']:
            return Signal(
                symbol=df.attrs.get('symbol', 'UNKNOWN'),
                side=OrderSide.SHORT,
                timestamp=latest.name,
                entry_price=current_price,
                stop_loss=current_price + 50,
                take_profit=current_price - 100,
                metadata={'type': 'death_cross'}
            )
        
        return None
    
    def update_stops(self, position, current_price, atr):
        """Simple trailing stop"""
        if position.side == 'long' and current_price > position.entry_price + 20:
            position.stop_loss = max(position.stop_loss, current_price - 15)
        elif position.side == 'short' and current_price < position.entry_price - 20:
            position.stop_loss = min(position.stop_loss, current_price + 15)
        return position
    
    def _add_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add SMA indicators"""
        df = df.copy()
        df['sma_10'] = df['close'].rolling(10).mean()
        df['sma_20'] = df['close'].rolling(20).mean()
        return df


def example_custom_strategy():
    """Backtest using custom SMA strategy"""
    
    load_dotenv()
    
    api_key = os.getenv("KITE_API_KEY")
    access_token = os.getenv("KITE_ACCESS_TOKEN")
    
    broker = KiteBroker(api_key, access_token)
    strategy = SimpleMovingAverageStrategy({})  # No special config needed
    engine_config = ConfigManager.get_default_engine_config()
    
    engine = TradingEngine(broker, strategy, TradeMode.BACKTEST, engine_config)
    engine.start(['INFY', 'TCS'])


# ============================================================================
# EXAMPLE 8: Paper Trading with Monitoring
# ============================================================================

def example_paper_trading_with_monitoring():
    """Paper trading with periodic status checks"""
    
    load_dotenv()
    import time
    from datetime import datetime
    
    api_key = os.getenv("KITE_API_KEY")
    access_token = os.getenv("KITE_ACCESS_TOKEN")
    
    real_broker = KiteBroker(api_key, access_token)
    paper_broker = PaperBroker(real_broker, initial_capital=1000000)
    
    strategy = OrderBlockStrategy(ConfigManager.get_default_strategy_config())
    engine_config = ConfigManager.get_default_engine_config()
    
    engine = TradingEngine(paper_broker, strategy, TradeMode.PAPER, engine_config)
    engine.start(['NIFTY', 'BANKNIFTY'])
    
    # Monitor for 1 hour
    start = time.time()
    while time.time() - start < 3600:  # Run for 1 hour
        time.sleep(60)
        
        # Print status every minute
        print(f"\n[{datetime.now().strftime('%H:%M:%S')}]")
        print(f"Active Positions: {len(engine.active_positions)}")
        print(f"Capital: ₹{paper_broker.get_capital():,.2f}")
        print(f"Trades Closed: {len(paper_broker.filled_orders)}")
    
    engine.stop()


# ============================================================================
# EXAMPLE 9: Configuration Validation
# ============================================================================

def example_config_validation():
    """Validate configurations before using"""
    
    from utils import validate_config
    
    good_config = {
        'atr_sl_multiplier': 1.5,
        'rr_ratio': 1.5,
        'min_adx': 20,
        'history_days': 90
    }
    
    bad_config = {
        'atr_sl_multiplier': -1,  # Invalid: negative
        'rr_ratio': 0,             # Invalid: zero
        'min_adx': 30,
        'history_days': -90        # Invalid: negative
    }
    
    print(f"Good config valid: {validate_config(good_config)}")  # True
    print(f"Bad config valid: {validate_config(bad_config)}")    # False


# ============================================================================
# EXAMPLE 10: Live Trading (ADVANCED - USE WITH CAUTION)
# ============================================================================

def example_live_trading():
    """
    Live trading setup.
    WARNING: This uses REAL MONEY!
    Always test with paper trading first.
    """
    
    load_dotenv()
    
    api_key = os.getenv("KITE_API_KEY")
    access_token = os.getenv("KITE_ACCESS_TOKEN")
    
    if not api_key or not access_token:
        print("Missing credentials!")
        return
    
    broker = KiteBroker(api_key, access_token)
    strategy = OrderBlockStrategy(ConfigManager.get_default_strategy_config())
    engine_config = ConfigManager.get_default_engine_config()
    
    # Safer defaults for live trading
    engine_config['risk_per_trade'] = 0.01  # Lower risk
    engine_config['slippage_pct'] = 0.002   # Account for higher slippage
    
    engine = TradingEngine(broker, strategy, TradeMode.LIVE, engine_config)
    engine.start(['NIFTY'])  # Trade only one symbol
    
    # Keep running
    try:
        while True:
            import time
            time.sleep(1)
    except KeyboardInterrupt:
        engine.stop()


# ============================================================================
# Run Examples
# ============================================================================

if __name__ == "__main__":
    print("Modular Trading System - Examples")
    print("="*50)
    print("\nAvailable examples:")
    print("1. Quick backtest")
    print("2. Aggressive scalping")
    print("3. Conservative swing trading")
    print("4. Paper trading")
    print("5. Custom configuration")
    print("6. Portfolio backtest")
    print("7. Custom strategy (SMA)")
    print("8. Paper trading with monitoring")
    print("9. Config validation")
    print("10. Live trading")
    
    choice = input("\nSelect example (1-10): ").strip()
    
    examples = {
        '1': example_quick_backtest,
        '2': example_aggressive_scalping,
        '3': example_conservative_swing,
        '4': example_paper_trading,
        '5': example_custom_config,
        '6': example_backtest_portfolio,
        '7': example_custom_strategy,
        '8': example_paper_trading_with_monitoring,
        '9': example_config_validation,
        '10': example_live_trading
    }
    
    if choice in examples:
        print(f"\nRunning example {choice}...\n")
        examples[choice]()
    else:
        print("Invalid choice!")
