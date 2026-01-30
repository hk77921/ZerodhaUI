"""
Broker Implementations
Provides abstract broker interface and specific implementations for different brokers
"""

from abc import ABC, abstractmethod
from typing import Optional, List, Callable, Dict
from datetime import datetime
import pandas as pd
import threading

from models import Order, Position, OrderStatus, Tick


# =============================================================================
# BROKER INTERFACE (Abstraction Layer)
# =============================================================================

class BrokerInterface(ABC):
    """Abstract broker - implement for any broker API"""

    @abstractmethod
    def connect(self) -> bool:
        """Establish connection to broker"""
        pass

    @abstractmethod
    def place_order(self, order: Order) -> str:
        """Place order, returns order_id"""
        pass

    @abstractmethod
    def cancel_order(self, order_id: str) -> bool:
        """Cancel an order"""
        pass

    @abstractmethod
    def get_order_status(self, order_id: str) -> OrderStatus:
        """Get order status"""
        pass

    @abstractmethod
    def get_positions(self) -> List[Position]:
        """Get all open positions"""
        pass

    @abstractmethod
    def get_historical_data(self, symbol: str, from_date: datetime, 
                          to_date: datetime, interval: str) -> pd.DataFrame:
        """Fetch historical OHLCV data"""
        pass

    @abstractmethod
    def subscribe_live_data(self, symbols: List[str], callback: Callable):
        """Subscribe to live market data websocket"""
        pass

    @abstractmethod
    def get_instrument_token(self, symbol: str, exchange: str) -> Optional[int]:
        """Get instrument token for symbol"""
        pass


# =============================================================================
# KITE BROKER IMPLEMENTATION (Zerodha)
# =============================================================================

class KiteBroker(BrokerInterface):
    """Zerodha Kite Connect implementation
    
    Requires environment variables:
        - KITE_API_KEY: Your Zerodha API key
        - KITE_ACCESS_TOKEN: Your Zerodha access token
    """

    def __init__(self, api_key: str, access_token: str):
        """Initialize Kite broker
        
        Args:
            api_key (str): Zerodha API key
            access_token (str): Zerodha access token
        """
        self.api_key = api_key
        self.access_token = access_token
        self.kite = None
        self.ticker = None
        self._subscriptions = {}

    def connect(self) -> bool:
        """Connect to Zerodha Kite API"""
        try:
            from kiteconnect import KiteConnect, KiteTicker
            self.kite = KiteConnect(api_key=self.api_key)
            self.kite.set_access_token(self.access_token)
            
            # Test connection
            profile = self.kite.profile()
            print(f"[OK] Connected to Kite: {profile['user_name']}")
            
            # Initialize ticker for live data
            self.ticker = KiteTicker(self.api_key, self.access_token)
            return True
        except Exception as e:
            print(f"[ERROR] Kite connection failed: {e}")
            return False

    def place_order(self, order: Order) -> str:
        """Place order on Zerodha"""
        try:
            variety = "regular"
            if order.order_type.name == "MARKET":
                order_type = "MARKET"
            elif order.order_type.name == "LIMIT":
                order_type = "LIMIT"
            elif order.order_type.name == "STOP_LOSS_MARKET":
                order_type = "SL-M"
            else:
                order_type = "SL"

            from models import OrderSide
            transaction_type = "BUY" if order.side in [OrderSide.BUY, OrderSide.LONG] else "SELL"
            
            order_id = self.kite.place_order(
                variety=variety,
                exchange="NSE",
                tradingsymbol=order.symbol,
                transaction_type=transaction_type,
                quantity=int(order.quantity),
                order_type=order_type,
                price=order.price,
                trigger_price=order.trigger_price,
                product="MIS"  # Intraday
            )
            
            order.order_id = str(order_id)
            order.status = OrderStatus.PLACED
            return str(order_id)
        except Exception as e:
            print(f"[ERROR] Order placement failed: {e}")
            order.status = OrderStatus.REJECTED
            return None

    def cancel_order(self, order_id: str) -> bool:
        """Cancel order on Zerodha"""
        try:
            self.kite.cancel_order(variety="regular", order_id=order_id)
            return True
        except Exception as e:
            print(f"[ERROR] Order cancellation failed: {e}")
            return False

    def get_order_status(self, order_id: str) -> OrderStatus:
        """Get order status from Zerodha"""
        try:
            orders = self.kite.orders()
            for o in orders:
                if str(o['order_id']) == order_id:
                    status = o['status']
                    if status == "COMPLETE":
                        return OrderStatus.FILLED
                    elif status == "CANCELLED":
                        return OrderStatus.CANCELLED
                    elif status == "REJECTED":
                        return OrderStatus.REJECTED
                    else:
                        return OrderStatus.PLACED
            return OrderStatus.PENDING
        except:
            return OrderStatus.PENDING

    def get_positions(self) -> List[Position]:
        """Get positions from Zerodha"""
        try:
            positions = self.kite.positions()['day']
            result = []
            for p in positions:
                if p['quantity'] != 0:
                    pos = Position(
                        symbol=p['tradingsymbol'],
                        side='long' if p['quantity'] > 0 else 'short',
                        quantity=abs(p['quantity']),
                        entry_price=p['average_price'],
                        current_price=p['last_price'],
                        entry_time=datetime.now(),
                        pnl=p['pnl']
                    )
                    result.append(pos)
            return result
        except Exception as e:
            print(f"[ERROR] Failed to get positions: {e}")
            return []

    def get_historical_data(self, symbol: str, from_date: datetime, 
                          to_date: datetime, interval: str) -> pd.DataFrame:
        """Get historical data from Zerodha"""
        try:
            token = self.get_instrument_token(symbol, "NSE")
            if not token:
                return None
            
            data = self.kite.historical_data(
                token, from_date, to_date, 
                interval=interval, continuous=False, oi=False
            )
            
            if not data:
                return None
                
            df = pd.DataFrame(data)
            df['date'] = pd.to_datetime(df['date'])
            df.set_index('date', inplace=True)
            return df
        except Exception as e:
            print(f"[ERROR] Historical data fetch failed: {e}")
            return None

    def subscribe_live_data(self, symbols: List[str], callback: Callable):
        """Subscribe to live websocket data from Zerodha"""
        try:
            tokens = []
            for symbol in symbols:
                token = self.get_instrument_token(symbol, "NSE")
                if token:
                    tokens.append(token)
                    self._subscriptions[token] = symbol

            def on_ticks(ws, ticks):
                for tick in ticks:
                    if tick['instrument_token'] in self._subscriptions:
                        symbol = self._subscriptions[tick['instrument_token']]
                        tick_obj = Tick(
                            symbol=symbol,
                            timestamp=tick.get('timestamp', datetime.now()),
                            last_price=tick['last_price'],
                            open=tick.get('ohlc', {}).get('open', tick['last_price']),
                            high=tick.get('ohlc', {}).get('high', tick['last_price']),
                            low=tick.get('ohlc', {}).get('low', tick['last_price']),
                            close=tick['last_price'],
                            volume=tick.get('volume', 0),
                            oi=tick.get('oi', None)
                        )
                        callback(tick_obj)

            def on_connect(ws, response):
                ws.subscribe(tokens)
                ws.set_mode(ws.MODE_FULL, tokens)
                print(f"[OK] WebSocket connected, subscribed to {len(tokens)} instruments")

            def on_error(ws, code, reason):
                print(f"[ERROR] WebSocket error: {code} - {reason}")

            self.ticker.on_ticks = on_ticks
            self.ticker.on_connect = on_connect
            self.ticker.on_error = on_error
            
            # Start in separate thread
            threading.Thread(target=self.ticker.connect, daemon=True).start()
            
        except Exception as e:
            print(f"[ERROR] WebSocket subscription failed: {e}")

    def get_instrument_token(self, symbol: str, exchange: str) -> Optional[int]:
        """Get instrument token for symbol from Zerodha"""
        try:
            instruments = self.kite.instruments(exchange=exchange)
            for ins in instruments:
                if ins['tradingsymbol'] == symbol:
                    return ins['instrument_token']
            return None
        except:
            return None


# =============================================================================
# PAPER TRADING BROKER (Simulated)
# =============================================================================

class PaperBroker(BrokerInterface):
    """Paper trading broker - simulates order execution without real money
    
    Useful for:
        - Testing strategies without risking money
        - Backtesting with real-time execution simulation
        - Paper trading to validate strategy performance
    """

    def __init__(self, real_broker: BrokerInterface, initial_capital: float = 100000):
        """Initialize paper broker
        
        Args:
            real_broker (BrokerInterface): Real broker for data fetching
            initial_capital (float): Starting capital for paper trading
        """
        self.real_broker = real_broker  # Use for data only
        self.capital = initial_capital
        self.initial_capital = initial_capital
        self.positions: Dict[str, Position] = {}
        self.orders: Dict[str, Order] = {}
        self.order_counter = 0
        self.filled_orders: List[Order] = []

    def connect(self) -> bool:
        """Connect to real broker (for data only)"""
        return self.real_broker.connect()

    def place_order(self, order: Order) -> str:
        """Simulate order placement"""
        self.order_counter += 1
        order.order_id = f"PAPER_{self.order_counter}"
        order.status = OrderStatus.PLACED
        self.orders[order.order_id] = order
        print(f"📄 Paper order placed: {order.symbol} {order.side.value} @ {order.price}")
        return order.order_id

    def cancel_order(self, order_id: str) -> bool:
        """Cancel simulated order"""
        if order_id in self.orders:
            self.orders[order_id].status = OrderStatus.CANCELLED
            return True
        return False

    def get_order_status(self, order_id: str) -> OrderStatus:
        """Get simulated order status"""
        return self.orders.get(order_id, Order(order_id="", symbol="", side=None, order_type=None, quantity=0)).status

    def get_positions(self) -> List[Position]:
        """Get all open positions"""
        return list(self.positions.values())

    def get_historical_data(self, symbol: str, from_date: datetime, 
                          to_date: datetime, interval: str) -> pd.DataFrame:
        """Get historical data from real broker"""
        return self.real_broker.get_historical_data(symbol, from_date, to_date, interval)

    def subscribe_live_data(self, symbols: List[str], callback: Callable):
        """Subscribe to live data from real broker"""
        self.real_broker.subscribe_live_data(symbols, callback)

    def get_instrument_token(self, symbol: str, exchange: str) -> Optional[int]:
        """Get instrument token from real broker"""
        return self.real_broker.get_instrument_token(symbol, exchange)

    def process_tick(self, tick: Tick):
        """Process market tick and fill pending orders
        
        Simulates order execution based on tick data:
        - Market orders fill at tick price
        - Limit orders fill if price crosses limit
        - Stop orders fill if price hits trigger
        """
        # Check pending orders
        for order_id, order in list(self.orders.items()):
            if order.status == OrderStatus.PLACED and order.symbol == tick.symbol:
                # Simulate order fill
                from models import OrderType, OrderSide
                if order.order_type == OrderType.MARKET:
                    self._fill_order(order, tick.last_price)
                elif order.order_type == OrderType.LIMIT:
                    if (order.side in [OrderSide.BUY, OrderSide.LONG] and tick.low <= order.price) or \
                       (order.side in [OrderSide.SELL, OrderSide.SHORT] and tick.high >= order.price):
                        self._fill_order(order, order.price)
                elif order.order_type in [OrderType.STOP_LOSS, OrderType.STOP_LOSS_MARKET]:
                    if order.trigger_price:
                        if (order.side in [OrderSide.SELL, OrderSide.SHORT] and tick.low <= order.trigger_price) or \
                           (order.side in [OrderSide.BUY, OrderSide.LONG] and tick.high >= order.trigger_price):
                            fill_price = order.price if order.order_type == OrderType.STOP_LOSS else tick.last_price
                            self._fill_order(order, fill_price)

        # Update positions
        if tick.symbol in self.positions:
            self.positions[tick.symbol].update_pnl(tick.last_price)

    def _fill_order(self, order: Order, fill_price: float):
        """Execute order fill and update positions"""
        order.status = OrderStatus.FILLED
        order.filled_quantity = order.quantity
        order.average_price = fill_price
        self.filled_orders.append(order)

        from models import OrderSide
        # Update position
        if order.side in [OrderSide.BUY, OrderSide.LONG]:
            if order.symbol in self.positions:
                pos = self.positions[order.symbol]
                if pos.side == 'short':
                    # Close short
                    self.capital += (pos.entry_price - fill_price) * min(order.quantity, pos.quantity)
                    pos.quantity -= order.quantity
                    if pos.quantity <= 0:
                        del self.positions[order.symbol]
                else:
                    # Add to long
                    pos.quantity += order.quantity
            else:
                # Open long
                self.positions[order.symbol] = Position(
                    symbol=order.symbol,
                    side='long',
                    quantity=order.quantity,
                    entry_price=fill_price,
                    current_price=fill_price,
                    entry_time=datetime.now()
                )
                self.capital -= fill_price * order.quantity

        else:  # SELL/SHORT
            if order.symbol in self.positions:
                pos = self.positions[order.symbol]
                if pos.side == 'long':
                    # Close long
                    self.capital += (fill_price - pos.entry_price) * min(order.quantity, pos.quantity)
                    pos.quantity -= order.quantity
                    if pos.quantity <= 0:
                        del self.positions[order.symbol]
                else:
                    # Add to short
                    pos.quantity += order.quantity
            else:
                # Open short
                self.positions[order.symbol] = Position(
                    symbol=order.symbol,
                    side='short',
                    quantity=order.quantity,
                    entry_price=fill_price,
                    current_price=fill_price,
                    entry_time=datetime.now()
                )
                self.capital += fill_price * order.quantity

        print(f"[OK] Paper order filled: {order.symbol} {order.side.value} {order.quantity} @ {fill_price:.2f}")

    def get_capital(self) -> float:
        """Get total capital (cash + position value + P&L)"""
        total = self.capital
        for pos in self.positions.values():
            total += pos.pnl
        return total
