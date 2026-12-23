"""Analytics from recorded price history: statistics, trend estimates and cross-store comparison.

Pure functions over PriceRecord / TrackedProduct, Decimal only, no UI imports (D-057).
"""

from price_pulse.analytics.compare import Comparison, Offer, compare, group_key, make_offer
from price_pulse.analytics.stats import Figure, FigureKind, ProductStats, Trend, figure_text, product_stats

__all__ = [
    "Comparison",
    "Figure",
    "FigureKind",
    "Offer",
    "ProductStats",
    "Trend",
    "compare",
    "figure_text",
    "group_key",
    "make_offer",
    "product_stats",
]
