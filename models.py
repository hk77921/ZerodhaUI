"""
Data Models and Enums for Trading System
Contains all data structures used across the trading platform
"""

from dataclasses import dataclass, field
from typing import Optional, Dict, Any
from datetime import datetime
from enum import Enum
import pandas as pd


# =============================================================================
# ENUMS
# =============================================================================

class OrderSide(Enum):
    """Order side enumeration"""
    BUY = "buy"
    SELL = "sell"
    LONG = "long"
    SHORT = "short"


class OrderType(Enum):
    """Order type enumeration"""
    MARKET = "market"
    LIMIT = "limit"
    STOP_LOSS = "stop_loss"
    STOP_LOSS_MARKET = "stop_loss_market"


class OrderStatus(Enum):
    """Order status enumeration"""
    PENDING = "pending"
    PLACED = "placed"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class TradeMode(Enum):
    """Trading mode enumeration"""
    BACKTEST = "backtest"
    PAPER = "paper"
    LIVE = "live"


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class Tick:
    """Real-time market data tick"""
    symbol: str
    timestamp: datetime
    last_price: float
    open: float
    high: float
    low: float
    close: float
    volume: int
    oi: Optional[int] = None


@dataclass
class Order:
    """Order object"""
    order_id: str
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: float
    price: Optional[float] = None
    trigger_price: Optional[float] = None
    status: OrderStatus = OrderStatus.PENDING
    filled_quantity: float = 0
    average_price: float = 0
    timestamp: datetime = field(default_factory=datetime.now)
    parent_order_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Position:
    """Position tracking"""
    symbol: str
    side: str  # 'long' or 'short'
    quantity: float
    entry_price: float
    current_price: float
    entry_time: datetime
    pnl: float = 0
    pnl_pct: float = 0
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    trailing_stop: Optional[float] = None
    partial_done: bool = False
    partial_tp: Optional[float] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def update_pnl(self, current_price: float):
        """Update P&L based on current price"""
        self.current_price = current_price
        if self.side == 'long':
            self.pnl = (current_price - self.entry_price) * self.quantity
        else:
            self.pnl = (self.entry_price - current_price) * self.quantity
        self.pnl_pct = (self.pnl / (self.entry_price * self.quantity)) * 100 if self.entry_price * self.quantity != 0 else 0


@dataclass
class Signal:
    """Trading signal from strategy"""
    symbol: str
    side: OrderSide
    timestamp: datetime
    entry_price: float
    stop_loss: float
    take_profit: float
    quantity: float = 1.0
    confidence: float = 1.0
    metadata: Dict[str, Any] = field(default_factory=dict)
