"""
Trading Strategies
Provides abstract strategy interface and specific implementations
"""

from abc import ABC, abstractmethod
from typing import Optional, Dict, List, Any,Tuple
from datetime import datetime, time
import pandas as pd
import numpy as np

from models import Signal, OrderSide, Position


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
# STRATEGY INTERFACE
# =============================================================================

class StrategyInterface(ABC):
    """Abstract strategy - implement your own logic
    
    To create a new strategy:
        1. Inherit from StrategyInterface
        2. Implement analyze() method to generate signals
        3. Implement update_stops() method to manage trailing stops
        4. Optionally override _add_indicators() for custom indicators
    """

    def __init__(self, config: Dict[str, Any]):
        """Initialize strategy with config
        
        Args:
            config (Dict[str, Any]): Strategy configuration parameters
        """
        self.config = config

    @abstractmethod
    def analyze(self, df: pd.DataFrame, current_price: float) -> Optional[Signal]:
        """Analyze data and generate signal
        
        Args:
            df (pd.DataFrame): OHLCV data with indicators
            current_price (float): Current market price
            
        Returns:
            Optional[Signal]: Trading signal or None if no signal
        """
        pass

    @abstractmethod
    def update_stops(self, position: Position, current_price: float, atr: float) -> Position:
        """Update stop loss / take profit for position
        
        Args:
            position (Position): Current position
            current_price (float): Current market price
            atr (float): Average True Range value
            
        Returns:
            Position: Updated position
        """
        pass

    def _add_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add technical indicators to dataframe
        
        Override this method to customize indicators for your strategy
        
        Args:
            df (pd.DataFrame): OHLCV data
            
        Returns:
            pd.DataFrame: Data with added indicators
        """
        return df

    def reset(self):
        """Reset strategy state (called before new backtest)"""
        pass


# =============================================================================
# ORDER BLOCK STRATEGY (Your Original Strategy)
# =============================================================================

class EnhancedOrderBlockStrategy(StrategyInterface):
    """
    Enhanced Order Block Strategy with options trading support
    
    NEW FEATURES:
    - Automatic strike selection for indices
    - Dynamic position sizing with capital tracking
    - Separate logic for index options vs stock trading
    - Real-time capital management
    """

    def __init__(self, config: Dict[str, Any], position_manager=None):
        """
        Initialize enhanced strategy
        
        Args:
            config: Strategy configuration
            position_manager: IntegratedPositionManager instance
        """
        self.config = config
        self.position_manager = position_manager
        self.bullish_zones: List[Dict] = []
        self.bearish_zones: List[Dict] = []
        self.last_analysis_time = None
        self.debug = config.get('debug', False)
        
        # Index identification
        self.index_names = {
            "NIFTY 50", "NIFTY BANK", "NIFTY FIN SERVICE",
            "NIFTY IT", "NIFTY MIDCAP 50", "SENSEX"
        }

    def reset(self):
        """Reset strategy state"""
        self.bullish_zones = []
        self.bearish_zones = []
        self.last_analysis_time = None

    def analyze(
        self, 
        df: pd.DataFrame, 
        current_price: float,
        instrument_name: Optional[str] = None
    ) -> Optional[Signal]:
        """
        Generate trading signal with enhanced options support
        
        Args:
            df: OHLCV dataframe with indicators
            current_price: Current market price
            instrument_name: Name of instrument (for index detection)
            
        Returns:
            Enhanced Signal with strike and position sizing info
        """
        symbol = df.attrs.get('symbol', instrument_name or 'UNKNOWN')
        is_index = self._is_index(symbol)
        
        if len(df) < 55:
            return None

        # Add indicators if needed
        if 'atr' not in df.columns:
            df = self._add_indicators(df)

        # Update order blocks periodically
        self._update_order_blocks(df)

        # Get latest values
        latest = df.iloc[-1]
        atr = latest['atr']
        adx = latest['adx']
        
        if pd.isna(atr) or pd.isna(adx):
            return None

        # Check ADX threshold
        if adx < self.config.get('min_adx', 20):
            return None

        # Check trading time
        timestamp_candle = self._get_timestamp(latest.name)
        if not self._is_good_trading_time(timestamp_candle):
            return None

        # Get signal direction
        signal = self._check_entry_conditions(df, current_price, latest)
        
        if signal:
            # Calculate position size and strike (if index)
            if self.position_manager:
                num_lots, strike_info = self.position_manager.calculate_position(
                    spot_price=current_price,
                    stop_loss=signal.stop_loss,
                    instrument_name=symbol,
                    is_index=is_index,
                    signal_side=signal.side.value
                )
                
                # Update signal with position details
                signal.quantity = num_lots
                signal.metadata['strike_info'] = strike_info
                signal.metadata['is_index'] = is_index
                
                if self.debug and is_index:
                    print(f"\n[STRIKE] {symbol} - {strike_info.option_type} {strike_info.strike_price}")
                    print(f"  Moneyness: {strike_info.moneyness} | Est. Premium: ₹{strike_info.estimated_premium:.2f}")
                    print(f"  Lots: {num_lots}")
            
            return signal
        
        return None

    def _check_entry_conditions(
        self, 
        df: pd.DataFrame, 
        current_price: float,
        latest: pd.Series
    ) -> Optional[Signal]:
        """Check entry conditions and generate signal"""
        
        symbol = df.attrs.get('symbol', 'UNKNOWN')
        timestamp_candle = self._get_timestamp(latest.name)
        
        # Get indicators
        atr = latest['atr']
        rsi = latest['rsi']
        macd = latest['macd']
        macd_signal = latest['macd_signal']
        plus_di = latest['plus_di']
        minus_di = latest['minus_di']
        ema_8 = latest['ema_8']
        ema_21 = latest['ema_21']
        htf_trend = latest['htf_trend']
        
        # Entry logic parameters
        atr_sl_mult = self.config.get('atr_sl_multiplier', 1.5)
        rr_ratio = self.config.get('rr_ratio', 1.5)
        partial_exit_rr = self.config.get('partial_exit_rr', 0.8)
        min_zone_strength = self.config.get('min_zone_strength', 0.4)
        
        # LONG conditions (relaxed - only MACD, RSI, DI required)
        macd_bull = macd > macd_signal
        di_bull = plus_di > minus_di
        rsi_ok_long = rsi < 65
        
        if macd_bull and di_bull and rsi_ok_long:
            # Check bullish zones
            for zone in self.bullish_zones:
                if self._price_in_zone(current_price, zone):
                    if self._zone_valid(zone, timestamp_candle, min_zone_strength):
                        # Calculate stops
                        sl = current_price - (atr * atr_sl_mult)
                        tp = current_price + (atr * atr_sl_mult * rr_ratio)
                        partial_tp = current_price + (atr * atr_sl_mult * partial_exit_rr)
                        
                        return Signal(
                            symbol=symbol,
                            side=OrderSide.LONG,
                            timestamp=timestamp_candle,
                            entry_price=current_price,
                            stop_loss=sl,
                            take_profit=tp,
                            metadata={
                                'zone': zone, 
                                'atr': atr, 
                                'partial_tp': partial_tp,
                                'adx': latest['adx'],
                                'rsi': rsi
                            }
                        )
        
        # SHORT conditions (for stocks) or PE conditions (for indices)
        macd_bear = macd < macd_signal
        di_bear = minus_di > plus_di
        rsi_ok_short = rsi > 35
        
        if macd_bear and di_bear and rsi_ok_short:
            # Check bearish zones
            for zone in self.bearish_zones:
                if self._price_in_zone(current_price, zone):
                    if self._zone_valid(zone, timestamp_candle, min_zone_strength):
                        sl = current_price + (atr * atr_sl_mult)
                        tp = current_price - (atr * atr_sl_mult * rr_ratio)
                        partial_tp = current_price - (atr * atr_sl_mult * partial_exit_rr)
                        
                        return Signal(
                            symbol=symbol,
                            side=OrderSide.SHORT,
                            timestamp=timestamp_candle,
                            entry_price=current_price,
                            stop_loss=sl,
                            take_profit=tp,
                            metadata={
                                'zone': zone,
                                'atr': atr,
                                'partial_tp': partial_tp,
                                'adx': latest['adx'],
                                'rsi': rsi
                            }
                        )
        
        return None

    def update_stops(self, position: Position, current_price: float, atr: float) -> Position:
        """Update trailing stops (NO breakeven - trail only after 1.5R profit)"""
        if atr <= 0 or pd.isna(atr):
            return position

        atr_sl_mult = self.config.get('atr_sl_multiplier', 1.5)
        atr_trail_mult = self.config.get('atr_trail_multiplier', 0.4)
        
        # Profit threshold before trailing
        rr_move_needed = atr * atr_sl_mult * 1.5
        trail_dist = atr * atr_trail_mult

        if position.side == 'long' and current_price > position.entry_price + rr_move_needed:
            new_sl = current_price - trail_dist
            if position.stop_loss is None or new_sl > position.stop_loss:
                position.stop_loss = new_sl
                
        elif position.side == 'short' and current_price < position.entry_price - rr_move_needed:
            new_sl = current_price + trail_dist
            if position.stop_loss is None or new_sl < position.stop_loss:
                position.stop_loss = new_sl

        return position

    def _update_order_blocks(self, df: pd.DataFrame):
        """Update order blocks periodically"""
        current_timestamp = self._get_timestamp(df.iloc[-1].name)
        
        # Update every 5 minutes
        should_update = (
            self.last_analysis_time is None or
            (current_timestamp - self.last_analysis_time).total_seconds() > 300
        )
        
        if should_update:
            self.bullish_zones, self.bearish_zones = self._find_order_blocks(df)
            self.last_analysis_time = current_timestamp

    def _find_order_blocks(self, df: pd.DataFrame, lookback: int = 3) -> Tuple[List[Dict], List[Dict]]:
        """Find order blocks in price action"""
        opens, closes = df['open'].values, df['close'].values
        highs, lows = df['high'].values, df['low'].values
        has_volume = df['has_volume'].iloc[0] if 'has_volume' in df.columns else False
        
        if has_volume:
            volumes = df['volume'].values
            volume_ma = df['volume_ma'].values
        
        bullish_ob, bearish_ob = [], []
        
        for i in range(lookback + 2, len(df) - 1):
            atr = df['atr'].iloc[i]
            if pd.isna(atr) or atr == 0:
                continue
            
            # Volume strength
            vol_strength = 1.0
            if has_volume and not pd.isna(volume_ma[i]) and volume_ma[i] > 0:
                vol_strength = volumes[i-1] / volume_ma[i-1]
            
            # Bullish order block: Down candle followed by strong up move
            if closes[i-1] < opens[i-1]:
                next_move = closes[i] - closes[i-1]
                if next_move > atr * 0.6:
                    bullish_ob.append({
                        'upper': max(opens[i-1], closes[i-1]),
                        'lower': lows[i-1],
                        'high': max(opens[i-1], closes[i-1]),
                        'low': lows[i-1],
                        'created_at': df.index[i-1],
                        'strength': max(vol_strength, 0.5),
                        'atr': atr
                    })
            
            # Bearish order block: Up candle followed by strong down move
            if closes[i-1] > opens[i-1]:
                next_move = closes[i-1] - closes[i]
                if next_move > atr * 0.6:
                    bearish_ob.append({
                        'upper': highs[i-1],
                        'lower': min(opens[i-1], closes[i-1]),
                        'high': highs[i-1],
                        'low': min(opens[i-1], closes[i-1]),
                        'created_at': df.index[i-1],
                        'strength': max(vol_strength, 0.5),
                        'atr': atr
                    })
        
        return bullish_ob, bearish_ob

    def _add_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add all technical indicators"""
        df = df.copy()
        
        # ATR
        high, low, close = df['high'], df['low'], df['close']
        tr = pd.concat([
            high - low,
            abs(high - close.shift(1)),
            abs(low - close.shift(1))
        ], axis=1).max(axis=1)
        df['atr'] = tr.rolling(window=14).mean()
        
        # RSI
        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).ewm(alpha=1/14, adjust=False).mean()
        loss = (-delta.where(delta < 0, 0)).ewm(alpha=1/14, adjust=False).mean()
        df['rsi'] = 100 - (100 / (1 + gain / (loss + 0.0001)))
        
        # ADX
        plus_dm = high.diff().clip(lower=0)
        minus_dm = (-low.diff()).clip(lower=0)
        atr_series = df['atr']
        df['plus_di'] = 100 * plus_dm.rolling(window=14).mean() / (atr_series + 0.0001)
        df['minus_di'] = 100 * minus_dm.rolling(window=14).mean() / (atr_series + 0.0001)
        dx = 100 * abs(df['plus_di'] - df['minus_di']) / (df['plus_di'] + df['minus_di'] + 0.0001)
        df['adx'] = dx.rolling(window=14).mean()
        
        # MACD
        ema_fast = close.ewm(span=12, adjust=False).mean()
        ema_slow = close.ewm(span=26, adjust=False).mean()
        df['macd'] = ema_fast - ema_slow
        df['macd_signal'] = df['macd'].ewm(span=9, adjust=False).mean()
        df['macd_hist'] = df['macd'] - df['macd_signal']
        
        # EMAs
        df['ema_8'] = close.ewm(span=8, adjust=False).mean()
        df['ema_21'] = close.ewm(span=21, adjust=False).mean()
        df['ema_55'] = close.ewm(span=55, adjust=False).mean()
        df['htf_trend'] = np.where(df['ema_55'] > df['ema_55'].shift(5), 1, -1)
        
        # Volume
        if 'volume' in df.columns and df['volume'].sum() > 0:
            df['volume_ma'] = df['volume'].rolling(20).mean()
            df['has_volume'] = True
        else:
            df['volume_ma'] = 1
            df['has_volume'] = False
        
        return df

    # Helper methods
    def _is_index(self, symbol: str) -> bool:
        """Check if symbol is an index"""
        return symbol in self.index_names

    def _price_in_zone(self, price: float, zone: Dict) -> bool:
        """Check if price is in zone"""
        return zone['lower'] <= price <= zone['upper']

    def _zone_valid(self, zone: Dict, timestamp: datetime, min_strength: float) -> bool:
        """Check if zone is valid for entry"""
        zone_created = pd.Timestamp(zone['created_at']).tz_localize(None) if hasattr(zone['created_at'], 'tz') else pd.Timestamp(zone['created_at'])
        ts = pd.Timestamp(timestamp).tz_localize(None) if hasattr(timestamp, 'tz') else pd.Timestamp(timestamp)
        return ts > zone_created and zone['strength'] >= min_strength

    def _is_good_trading_time(self, timestamp: datetime) -> bool:
        """Check if time is good for trading"""
        t = timestamp.time()
        return not (time(9, 15) <= t < time(9, 45) or time(15, 0) <= t <= time(15, 30))

    def _get_timestamp(self, index_value) -> datetime:
        """Convert index value to datetime"""
        if isinstance(index_value, datetime):
            return index_value
        return pd.Timestamp(index_value).to_pydatetime()



class AdvanedNiftyStrategy(StrategyInterface):
    """Placeholder for another strategy implementation"""

    def __init__(self, config: Dict[str, Any]):
        """Initialize Order Block Strategy
        
        Config parameters:
            - atr_sl_multiplier: ATR multiplier for stop loss (default: 1.5)
            - atr_trail_multiplier: ATR multiplier for trailing stop (default: 0.4)
            - rr_ratio: Risk:Reward ratio (default: 1.5)
            - min_adx: Minimum ADX for entry (default: 20)
            - min_zone_strength: Minimum order block strength (default: 0.5)
            - partial_exit_rr: Partial exit reward:risk ratio (default: 0.8)
            - debug: Enable debug logging (default: False)
        """
        super().__init__(config)
        self.bullish_zones: List[Dict] = []
        self.bearish_zones: List[Dict] = []
        self.last_zone_index: Optional[pd.Timestamp] = None
        self.last_analysis_time = None
        self.debug = config.get('debug', False)  # Only log when explicitly enabled
        
    def analyze(self, df: pd.DataFrame, current_price: float) -> Optional[Signal]:
        pass

    def update_stops(self, position: Position, current_price: float, atr: float) -> Position:
        """Update stops - placeholder that returns position unchanged"""
        return position


# =============================================================================
# STRIKE PRICE SELECTOR
# =============================================================================
class StrikeSelector:
    """
    Smart strike selection based on capital and market conditions
    For ₹15,000 capital, selects affordable strikes with good probability
    """
    def __init__(self, capital=15000, max_premium_pct=0.5):
        """
        capital: Available capital (default ₹15,000)
        max_premium_pct: Max % of capital to use per trade (default 50%)
        """
        self.capital = capital
        self.max_premium_pct = max_premium_pct
        self.max_premium = capital * max_premium_pct
    
    def get_strike_price(self, spot_price, index_name, option_type="CE", lot_size=75):
        """
        Calculate optimal strike price based on:
        - Spot price
        - Available capital
        - Option type (CE/PE)
        - Lot size
        
        Returns: strike_price, expected_premium, moneyness
        """
        strike_interval = STRIKE_INTERVALS.get(index_name, 50)
        
        # Round spot to nearest strike
        atm_strike = round(spot_price / strike_interval) * strike_interval
        
        # Calculate max affordable premium per lot
        max_premium_per_qty = self.max_premium / lot_size
        
        # Estimate premium based on moneyness
        # ATM premium is typically 0.5-1% of spot for short-term
        # OTM premium is typically 0.2-0.5% of spot
        estimated_atm_premium = spot_price * 0.007  # ~0.7% of spot
        
        if option_type == "CE":
            # For Call (bullish)
            if estimated_atm_premium * lot_size <= self.max_premium:
                # Can afford ATM
                selected_strike = atm_strike
                moneyness = "ATM"
                estimated_premium = estimated_atm_premium
            else:
                # Go OTM (cheaper)
                otm_offset = strike_interval
                if spot_price < 20000:  # NIFTY range
                    otm_offset = strike_interval * 2  # 2 strikes OTM
                selected_strike = atm_strike + otm_offset
                moneyness = "OTM"
                estimated_premium = estimated_atm_premium * 0.5  # OTM is ~50% cheaper
        
        else:  # PE
            # For Put (bearish)
            if estimated_atm_premium * lot_size <= self.max_premium:
                # Can afford ATM
                selected_strike = atm_strike
                moneyness = "ATM"
                estimated_premium = estimated_atm_premium
            else:
                # Go OTM (cheaper)
                otm_offset = strike_interval
                if spot_price < 20000:
                    otm_offset = strike_interval * 2
                selected_strike = atm_strike - otm_offset
                moneyness = "OTM"
                estimated_premium = estimated_atm_premium * 0.5
        
        return selected_strike, estimated_premium, moneyness
    
    def calculate_lots(self, premium_per_qty, lot_size):
        """
        Calculate how many lots can be bought with available capital
        """
        cost_per_lot = premium_per_qty * lot_size
        if cost_per_lot == 0:
            return 1
        
        num_lots = int(self.capital / cost_per_lot)
        return max(1, num_lots)  # At least 1 lot

# =============================================================================
# POSITION SIZING CLASS
# =============================================================================
class PositionSizer:
    def __init__(self, initial_capital=15000, risk_per_trade=0.02):
        self.initial_capital = initial_capital
        self.current_capital = initial_capital
        self.risk_per_trade = risk_per_trade
        self.total_pnl = 0
    
    def calculate_lots(self, index_name, entry_price, sl_price, is_index=False):
        if not is_index:
            risk_amount = self.current_capital * self.risk_per_trade
            price_risk = abs(entry_price - sl_price)
            if price_risk == 0:
                return 1
            quantity = int(risk_amount / price_risk)
            return max(1, quantity)
        
        lot_size = LOT_SIZES.get(index_name, 50)
        risk_amount = self.current_capital * self.risk_per_trade
        price_risk = abs(entry_price - sl_price)
        
        if price_risk == 0:
            return 1
        
        points_risk = price_risk
        risk_per_lot = points_risk * lot_size
        
        if risk_per_lot == 0:
            return 1
        
        num_lots = int(risk_amount / risk_per_lot)
        return max(1, num_lots)
    
    def update_capital(self, pnl):
        self.total_pnl += pnl
        self.current_capital = self.initial_capital + self.total_pnl
    
    def get_stats(self):
        return {
            "initial_capital": self.initial_capital,
            "current_capital": self.current_capital,
            "total_pnl": self.total_pnl,
            "returns_pct": (self.total_pnl / self.initial_capital) * 100
        }

# =============================================================================
# IMPROVED TRAILING STOP (Same as before)
# =============================================================================
class ImprovedTrailingStop:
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


