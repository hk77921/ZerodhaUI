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
from models import TradeMode
from brokers import KiteBroker, PaperBroker
from strategies import  EnhancedOrderBlockStrategy
from engine import TradingEngine
from utils import ConfigManager, StrategyPresets, EnginePresets, NIFTY50, TOP6, INDICES
from position_sizing import IntegratedPositionManager


# =============================================================================
# MAIN RUNNER
# =============================================================================

def run_trading_system():
    """Main entry point with full menu system"""
    
    load_dotenv()
    
    print("\n" + "="*70)
    print("[START] MODULAR TRADING SYSTEM v7.0 - PROFITABLE BACKTEST")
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
    position_manager = IntegratedPositionManager(
        initial_capital=strategy_config.get('initial_capital', 100000),
        risk_per_trade=strategy_config.get('risk_per_trade', 0.02),
         max_premium_pct=0.5  # Use 50% of capital max per trade
        )
    
    print("\nCurrent Strategy Settings:")
    print(f"  • ATR SL Multiplier: {strategy_config['atr_sl_multiplier']}")
    print(f"  • ATR Trail Multiplier: {strategy_config['atr_trail_multiplier']}")
    print(f"  • Risk:Reward Ratio: {strategy_config['rr_ratio']}")
    print(f"  • Minimum ADX: {strategy_config['min_adx']}")
    print(f"  • Min Zone Strength: {strategy_config['min_zone_strength']}")
    print(f"  • Debug Logging: {strategy_config['debug']}")
    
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
            
            val = input(f"  Debug Logging [y/n] [{strategy_config['debug']}]: ").strip().lower()
            if val in ['y', 'true', '1']: strategy_config['debug'] = True
            elif val in ['n', 'false', '0']: strategy_config['debug'] = False
            
            print("  [OK] Strategy configured!")
        except Exception as e:
            print(f"  [ERROR] Invalid input, using defaults: {e}")
    
    strategy = EnhancedOrderBlockStrategy(strategy_config, position_manager)
    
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
    print("\n" + "="*70)
    print(f"Trading Engine Initializing... with broker: {broker.__class__.__name__} ")
    print(f"strategy: {strategy.__class__.__name__}")
    print(f"mode: {mode.value.upper()} and config: {engine_config}  ")
    print("="*70)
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
