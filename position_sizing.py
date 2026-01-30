"""
Enhanced Position Sizing and Capital Management
Integrates smart strike selection and dynamic position sizing from j3.py
"""

from typing import Optional, Tuple,Union
from dataclasses import dataclass



# =============================================================================
# LOT SIZES AND STRIKE INTERVALS
# =============================================================================

LOT_SIZES = {
    "NIFTY 50": 75,
    "NIFTY BANK": 35,
    "NIFTY FIN SERVICE": 65,
    "NIFTY IT": 50,
    "NIFTY MIDCAP 50": 140,
    "SENSEX": 10,
}

STRIKE_INTERVALS = {
    "NIFTY 50": 50,
    "NIFTY BANK": 100,
    "NIFTY FIN SERVICE": 50,
    "NIFTY IT": 50,
    "NIFTY MIDCAP 50": 25,
    "SENSEX": 100,
}


# =============================================================================
# STRIKE SELECTOR
# =============================================================================

@dataclass
class StrikeInfo:
    """Information about selected strike price"""
    strike_price: float
    estimated_premium: float
    moneyness: str  # "ATM", "OTM", "ITM", "SPOT"
    option_type: str  # "CE", "PE", "SPOT"


class SmartStrikeSelector:
    """
    Intelligent strike selection for options trading
    
    Features:
    - Capital-based strike selection
    - ATM/OTM optimization for affordability
    - Premium estimation
    - Lot size consideration
    """
    
    def __init__(self, capital: float = 15000, max_premium_pct: float = 0.5):
        """
        Initialize strike selector
        
        Args:
            capital: Available capital for trading
            max_premium_pct: Maximum % of capital to use per trade
        """
        self.capital = capital
        self.max_premium_pct = max_premium_pct
        self.max_premium = capital * max_premium_pct
    
    def select_strike(
        self, 
        spot_price: float, 
        index_name: str, 
        option_type: str = "CE",
        is_index: bool = True
    ) -> StrikeInfo:
        """
        Select optimal strike price based on capital and market conditions
        
        Args:
            spot_price: Current spot price
            index_name: Name of index/instrument
            option_type: "CE" for calls, "PE" for puts
            is_index: Whether trading index options
            
        Returns:
            StrikeInfo: Selected strike details
        """
        if not is_index:
            # For stocks, trade spot directly
            return StrikeInfo(
                strike_price=spot_price,
                estimated_premium=spot_price,
                moneyness="SPOT",
                option_type="SPOT"
            )
        
        lot_size = LOT_SIZES.get(index_name, 75)
        strike_interval = STRIKE_INTERVALS.get(index_name, 50)
        
        # Round to nearest strike
        atm_strike = round(spot_price / strike_interval) * strike_interval
        
        # Estimate ATM premium (typically 0.5-1% of spot for near-term options)
        estimated_atm_premium = spot_price * 0.007  # 0.7% baseline
        
        # Check if we can afford ATM
        atm_cost = estimated_atm_premium * lot_size
        can_afford_atm = atm_cost <= self.max_premium
        
        if option_type == "CE":
            # Call options - go higher for OTM
            if can_afford_atm:
                return StrikeInfo(
                    strike_price=atm_strike,
                    estimated_premium=estimated_atm_premium,
                    moneyness="ATM",
                    option_type="CE"
                )
            else:
                # Move OTM (cheaper)
                otm_offset = strike_interval * (2 if spot_price < 20000 else 1)
                otm_strike = atm_strike + otm_offset
                otm_premium = estimated_atm_premium * 0.5  # OTM ~50% cheaper
                
                return StrikeInfo(
                    strike_price=otm_strike,
                    estimated_premium=otm_premium,
                    moneyness="OTM",
                    option_type="CE"
                )
        
        else:  # PE
            # Put options - go lower for OTM
            if can_afford_atm:
                return StrikeInfo(
                    strike_price=atm_strike,
                    estimated_premium=estimated_atm_premium,
                    moneyness="ATM",
                    option_type="PE"
                )
            else:
                otm_offset = strike_interval * (2 if spot_price < 20000 else 1)
                otm_strike = atm_strike - otm_offset
                otm_premium = estimated_atm_premium * 0.5
                
                return StrikeInfo(
                    strike_price=otm_strike,
                    estimated_premium=otm_premium,
                    moneyness="OTM",
                    option_type="PE"
                )
    
    def calculate_lots(self, premium_per_qty: float, lot_size: int) -> int:
        """
        Calculate number of lots affordable with current capital
        
        Args:
            premium_per_qty: Premium per quantity
            lot_size: Lot size for instrument
            
        Returns:
            Number of lots (minimum 1)
        """
        if premium_per_qty <= 0:
            return 1
        
        cost_per_lot = premium_per_qty * lot_size
        if cost_per_lot <= 0:
            return 1
        
        num_lots = int(self.max_premium / cost_per_lot)
        return max(1, num_lots)
    
    def update_capital(self, new_capital: float):
        """Update available capital"""
        self.capital = new_capital
        self.max_premium = new_capital * self.max_premium_pct


# =============================================================================
# DYNAMIC POSITION SIZER
# =============================================================================

class DynamicPositionSizer:
    """
    Dynamic position sizing with real-time capital tracking
    
    Features:
    - Risk-based position sizing
    - Capital compounding
    - P&L tracking
    - Performance metrics
    """
    
    def __init__(self, initial_capital: float = 100000, risk_per_trade: float = 0.02):
        """
        Initialize position sizer
        
        Args:
            initial_capital: Starting capital
            risk_per_trade: Risk per trade as decimal (0.02 = 2%)
        """
        self.initial_capital = initial_capital
        self.current_capital = initial_capital
        self.risk_per_trade = risk_per_trade
        self.total_pnl = 0
        self.trades_count = 0
        self.wins = 0
        self.losses = 0
    
    def calculate_position_size(
        self,
        entry_price: float,
        stop_loss: float,
        instrument_name: str,
        is_index: bool = False
    ) -> int:
        """
        Calculate position size based on risk management
        
        Args:
            entry_price: Entry price for trade
            stop_loss: Stop loss price
            instrument_name: Name of instrument
            is_index: Whether trading index
            
        Returns:
            Number of lots/quantity
        """
        risk_amount = self.current_capital * self.risk_per_trade
        price_risk = abs(entry_price - stop_loss)
        
        if price_risk <= 0:
            return 1
        
        if is_index:
            # For indices, calculate based on lot size
            lot_size = LOT_SIZES.get(instrument_name, 50)
            risk_per_lot = price_risk * lot_size
            
            if risk_per_lot <= 0:
                return 1
            
            num_lots = int(risk_amount / risk_per_lot)
            return max(1, num_lots)
        else:
            # For stocks, calculate quantity directly
            quantity = int(risk_amount / price_risk)
            return max(1, quantity)
    
    def update_from_trade(self, pnl: float, is_win: Union[bool, None] = None):
        """
        Update capital and metrics from trade result
        
        Args:
            pnl: Profit/Loss from trade
            is_win: Whether trade was profitable (auto-detected if None)
        """
        self.total_pnl += pnl
        self.current_capital = self.initial_capital + self.total_pnl
        self.trades_count += 1
        
        if is_win is None:
            is_win = pnl > 0
        
        if is_win:
            self.wins += 1
        else:
            self.losses += 1
    
    def get_statistics(self) -> dict:
        """Get current performance statistics"""
        win_rate = (self.wins / self.trades_count * 100) if self.trades_count > 0 else 0
        returns_pct = (self.total_pnl / self.initial_capital * 100) if self.initial_capital > 0 else 0
        
        return {
            "initial_capital": self.initial_capital,
            "current_capital": self.current_capital,
            "total_pnl": self.total_pnl,
            "returns_pct": returns_pct,
            "trades_count": self.trades_count,
            "wins": self.wins,
            "losses": self.losses,
            "win_rate": win_rate
        }
    
    def reset(self):
        """Reset to initial state"""
        self.current_capital = self.initial_capital
        self.total_pnl = 0
        self.trades_count = 0
        self.wins = 0
        self.losses = 0


# =============================================================================
# INTEGRATED POSITION MANAGER
# =============================================================================

class IntegratedPositionManager:
    """
    Unified position management combining strike selection and position sizing
    
    This is the main class to use in the trading engine
    """
    
    def __init__(
        self,
        initial_capital: float = 100000,
        risk_per_trade: float = 0.02,
        max_premium_pct: float = 0.5
    ):
        """
        Initialize integrated position manager
        
        Args:
            initial_capital: Starting capital
            risk_per_trade: Risk percentage per trade
            max_premium_pct: Max premium % for options
        """
        self.position_sizer = DynamicPositionSizer(initial_capital, risk_per_trade)
        self.strike_selector = SmartStrikeSelector(initial_capital, max_premium_pct)
    
    def calculate_position(
        self,
        spot_price: float,
        stop_loss: float,
        instrument_name: str,
        is_index: bool,
        signal_side: str  # "long" or "short"
    ) -> Tuple[int, Optional[StrikeInfo]]:
        """
        Calculate complete position including strike selection and sizing
        
        Args:
            spot_price: Current spot price
            stop_loss: Stop loss price
            instrument_name: Instrument name
            is_index: Whether trading index
            signal_side: "long" or "short"
            
        Returns:
            Tuple of (lots/quantity, strike_info)
        """
        if is_index:
            # Determine option type based on signal
            option_type = "CE" if signal_side == "long" else "PE"
            
            # Select strike
            strike_info = self.strike_selector.select_strike(
                spot_price, instrument_name, option_type, is_index
            )
            
            # Calculate lots based on premium
            lot_size = LOT_SIZES.get(instrument_name, 75)
            num_lots = self.strike_selector.calculate_lots(
                strike_info.estimated_premium, lot_size
            )
            
            return num_lots, strike_info
        else:
            # For stocks, use risk-based sizing
            quantity = self.position_sizer.calculate_position_size(
                spot_price, stop_loss, instrument_name, is_index
            )
            
            # No strike selection for stocks
            strike_info = StrikeInfo(
                strike_price=spot_price,
                estimated_premium=spot_price,
                moneyness="SPOT",
                option_type="SPOT"
            )
            
            return quantity, strike_info
    
    def update_from_trade(self, pnl: float):
        """Update both capital and strike selector"""
        self.position_sizer.update_from_trade(pnl)
        self.strike_selector.update_capital(self.position_sizer.current_capital)
    
    def get_statistics(self) -> dict:
        """Get comprehensive statistics"""
        stats = self.position_sizer.get_statistics()
        stats["max_premium"] = self.strike_selector.max_premium
        return stats
    
    def reset(self):
        """Reset all managers"""
        self.position_sizer.reset()
        self.strike_selector.update_capital(self.position_sizer.initial_capital)
