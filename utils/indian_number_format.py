"""Indian numbering system currency and Lakh/Crore formatting helpers.

Formats numbers using Indian digit grouping (e.g. ₹12,50,000) and compact
suffixes (e.g. ₹12.5 L, ₹1.2 Cr) for CTC tools, stipends, and cost calculators.
"""

from __future__ import annotations


def format_indian_number(value: float | int, decimals: int = 0) -> str:
    """Format a number using Indian digit grouping (last 3 digits, then pairs)."""
    num = float(value)
    sign = "-" if num < 0 else ""
    abs_num = abs(num)
    formatted = f"{abs_num:.{max(0, int(decimals))}f}"
    if "." in formatted:
        int_part, frac_part = formatted.split(".", 1)
    else:
        int_part, frac_part = formatted, ""

    if len(int_part) <= 3:
        grouped = int_part
    else:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        chunks = []
        while len(rest) > 2:
            chunks.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            chunks.append(rest)
        chunks.reverse()
        grouped = ",".join(chunks) + "," + last3

    return f"{sign}{grouped}.{frac_part}" if frac_part else f"{sign}{grouped}"


def format_inr(value: float | int, decimals: int = 0) -> str:
    """Format a rupee amount with the ₹ symbol and Indian digit grouping."""
    num = float(value)
    sign = "-" if num < 0 else ""
    return f"{sign}₹{format_indian_number(abs(num), decimals=decimals)}"


def format_lakh_crore(value: float | int, decimals: int = 2, include_symbol: bool = True) -> str:
    """Format a rupee amount using compact Indian suffixes (K / L / Cr)."""
    num = float(value)
    sign = "-" if num < 0 else ""
    abs_num = abs(num)
    symbol = "₹" if include_symbol else ""
    dec = max(0, int(decimals))

    if abs_num >= 10000000.0:
        scaled = abs_num / 10000000.0
        suffix = " Cr"
    elif abs_num >= 100000.0:
        scaled = abs_num / 100000.0
        suffix = " L"
    elif abs_num >= 1000.0:
        scaled = abs_num / 1000.0
        suffix = " K"
    else:
        return f"{sign}{symbol}{abs_num:.{dec}f}".rstrip("0").rstrip(".")

    formatted = f"{scaled:.{dec}f}".rstrip("0").rstrip(".")
    return f"{sign}{symbol}{formatted}{suffix}"
