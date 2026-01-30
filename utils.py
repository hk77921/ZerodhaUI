"""
Utility Functions and Configuration
Configuration management and predefined stock lists
"""

from typing import Dict, List, Any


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


# =============================================================================
# CONFIGURATION MANAGER
# =============================================================================

class ConfigManager:
    """Manage strategy and system configurations"""
    
    @staticmethod
    def get_default_strategy_config() -> Dict[str, Any]:
        """Get default strategy configuration
        
        Original strategy config - tuned for 60%+ win rate
        DO NOT MODIFY WITHOUT TESTING
        
        Returns:
            Dict[str, Any]: Default strategy parameters
        """
        return {
            'atr_sl_multiplier': 1.5,      # Wider SL (tested)
            'atr_trail_multiplier': 0.4,   # Conservative trailing
            'rr_ratio': 1.5,                # Risk:Reward ratio
            'min_adx': 15,                  # Minimum ADX for entry
            'min_zone_strength': 0.4,       # Order block quality
            'partial_exit_rr': 0.8,         # Partial exit at 0.8R
            'debug': False,                  # Debug logging (set to True to see analysis details)
            # NEW: Position sizing
            'initial_capital': 100000,
            'risk_per_trade': 0.02,
            'max_premium_pct': 0.5
        }
    
    @staticmethod
    def get_default_engine_config() -> Dict[str, Any]:
        """Get default engine configuration
        
        Returns:
            Dict[str, Any]: Default engine parameters
        """
        return {
            'history_days': 90,
            'interval': '15minute',
            'max_positions': 3,
            'position_size': 1,
            'risk_per_trade': 0.02,        # 2% risk per trade
            'slippage_pct': 0.0005          # 0.05% slippage
        }
    
    @staticmethod
    def get_stock_lists() -> Dict[str, List[str]]:
        """Get predefined stock lists for quick selection
        
        Returns:
            Dict[str, List[str]]: Named stock lists
        """
        return {
            'NIFTY50': NIFTY50,
            'TOP6': TOP6,
            'INDICES': INDICES
        }


# =============================================================================
# STRATEGY CONFIG PRESETS
# =============================================================================

class StrategyPresets:
    """Predefined strategy configurations for different market conditions"""
    
    @staticmethod
    def aggressive() -> Dict[str, Any]:
        """Aggressive trading configuration - more signals, faster profit taking
        
        Returns:
            Dict[str, Any]: Aggressive strategy config
        """
        return {
            'atr_sl_multiplier': 1.2,      # Tighter stops
            'atr_trail_multiplier': 0.3,   # Faster trailing
            'rr_ratio': 1.0,                # Lower RR ratio
            'min_adx': 15,                  # Lower ADX threshold
            'min_zone_strength': 0.4,       # More lenient zones
            'partial_exit_rr': 0.5          # Earlier partial exits
        }
    
    @staticmethod
    def conservative() -> Dict[str, Any]:
        """Conservative trading configuration - fewer signals, better entries
        
        Returns:
            Dict[str, Any]: Conservative strategy config
        """
        return {
            'atr_sl_multiplier': 2.0,      # Wider stops
            'atr_trail_multiplier': 0.5,   # Slower trailing
            'rr_ratio': 2.0,                # Higher RR ratio
            'min_adx': 25,                  # Higher ADX threshold
            'min_zone_strength': 0.7,       # Stricter zones
            'partial_exit_rr': 1.0          # Later partial exits
        }
    
    @staticmethod
    def balanced() -> Dict[str, Any]:
        """Balanced trading configuration - default settings
        
        Returns:
            Dict[str, Any]: Balanced strategy config
        """
        return ConfigManager.get_default_strategy_config()


# =============================================================================
# ENGINE CONFIG PRESETS
# =============================================================================

class EnginePresets:
    """Predefined engine configurations for different timeframes and risk levels"""
    
    @staticmethod
    def scalping() -> Dict[str, Any]:
        """Scalping configuration - fast trading on 5-minute candles
        
        Returns:
            Dict[str, Any]: Scalping engine config
        """
        return {
            'history_days': 7,
            'interval': '5minute',
            'max_positions': 5,
            'position_size': 0.5,
            'risk_per_trade': 0.01,        # 1% per trade
            'slippage_pct': 0.001           # 0.1% slippage
        }
    
    @staticmethod
    def intraday() -> Dict[str, Any]:
        """Intraday configuration - 15-minute candles
        
        Returns:
            Dict[str, Any]: Intraday engine config
        """
        return {
            'history_days': 30,
            'interval': '15minute',
            'max_positions': 3,
            'position_size': 1.0,
            'risk_per_trade': 0.02,        # 2% per trade
            'slippage_pct': 0.0005          # 0.05% slippage
        }
    
    @staticmethod
    def swing() -> Dict[str, Any]:
        """Swing trading configuration - 1-hour candles
        
        Returns:
            Dict[str, Any]: Swing trading engine config
        """
        return {
            'history_days': 90,
            'interval': '60minute',
            'max_positions': 2,
            'position_size': 1.5,
            'risk_per_trade': 0.03,        # 3% per trade
            'slippage_pct': 0.0005          # 0.05% slippage
        }


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def merge_configs(base: Dict[str, Any], overrides: Dict[str, Any]) -> Dict[str, Any]:
    """Merge configuration with overrides
    
    Args:
        base (Dict[str, Any]): Base configuration
        overrides (Dict[str, Any]): Override values
        
    Returns:
        Dict[str, Any]: Merged configuration
    """
    result = base.copy()
    result.update(overrides)
    return result


def validate_config(config: Dict[str, Any]) -> bool:
    """Validate configuration values
    
    Args:
        config (Dict[str, Any]): Configuration to validate
        
    Returns:
        bool: True if valid, False otherwise
    """
    # Validate strategy config
    if 'atr_sl_multiplier' in config and config['atr_sl_multiplier'] <= 0:
        return False
    if 'rr_ratio' in config and config['rr_ratio'] <= 0:
        return False
    if 'min_adx' in config and config['min_adx'] < 0:
        return False
    if 'min_zone_strength' in config and (config['min_zone_strength'] < 0 or config['min_zone_strength'] > 1):
        return False
    
    # Validate engine config
    if 'history_days' in config and config['history_days'] <= 0:
        return False
    if 'max_positions' in config and config['max_positions'] <= 0:
        return False
    if 'risk_per_trade' in config and (config['risk_per_trade'] <= 0 or config['risk_per_trade'] > 0.1):
        return False
    
    return True
