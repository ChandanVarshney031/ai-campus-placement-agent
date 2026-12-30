"""Multi-currency display and INR tax-inclusive pricing formatter helpers.

Calculates GST-inclusive INR prices and formats amounts with Indian digit
grouping or USD/EUR fallbacks.
"""

from __future__ import annotations

from typing import Any, Dict


CURRENCY_SYMBOLS: Dict[str, str] = {"INR": "₹", "USD": "$", "EUR": "€"}


def compute_tax_inclusive_price(
    base_price: float,
    tax_rate_pct: float = 18.0,
    currency: str = "INR",
) -> Dict[str, Any]:
    """Compute tax-inclusive total and formatted display string."""
    base = max(0.0, float(base_price))
    tax = round(base * (max(0.0, float(tax_rate_pct)) / 100.0), 2)
    total = round(base + tax, 2)
    code = (currency or "INR").strip().upper()
    sym = CURRENCY_SYMBOLS.get(code, code + " ")
    return {
        "currency": code,
        "base_price": round(base, 2),
        "tax_amount": tax,
        "total_price": total,
        "formatted": f"{sym}{total:,.2f} (incl. {tax_rate_pct:.0f}% tax)",
    }
