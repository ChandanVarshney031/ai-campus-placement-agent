"""SQL query-cost analyzer with heuristic index recommendations."""
from __future__ import annotations

import re
from typing import Dict, List


WHERE_COL_RE = re.compile(r"\bWHERE\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*(?:=|>|<|IN|LIKE)", re.I)
ORDER_COL_RE = re.compile(r"\bORDER\s+BY\s+([a-zA-Z_][a-zA-Z0-9_]*)", re.I)


def analyze_sql_query(sql: str, table_name: str = "records") -> Dict[str, object]:
    recommendations: List[str] = []
    warnings: List[str] = []
    if "select *" in sql.lower():
        warnings.append("avoid_select_star")
    for match in WHERE_COL_RE.finditer(sql):
        col = match.group(1)
        recommendations.append(f"CREATE INDEX IF NOT EXISTS idx_{table_name}_{col} ON {table_name} ({col});")
    for match in ORDER_COL_RE.finditer(sql):
        col = match.group(1)
        recommendations.append(f"CREATE INDEX IF NOT EXISTS idx_{table_name}_{col}_sort ON {table_name} ({col});")
    return {
        "warnings": warnings,
        "index_recommendations": list(dict.fromkeys(recommendations)),
    }
