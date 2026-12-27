"""Read-only SQL security validation and natural-language safety checks."""

from __future__ import annotations

import re
from typing import Tuple

import sqlglot
from sqlglot import exp

FORBIDDEN_KEYWORDS = {
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "CREATE",
    "TRUNCATE",
    "ATTACH",
    "DETACH",
    "COPY",
    "PRAGMA",
    "EXPORT",
    "IMPORT",
    "LOAD",
    "INSTALL",
    "CALL",
    "MERGE",
    "REPLACE",
    "GRANT",
    "REVOKE",
    "VACUUM",
    "EXECUTE",
}

FORBIDDEN_FUNCTIONS = {
    "read_csv",
    "read_csv_auto",
    "read_parquet",
    "read_json",
    "read_json_auto",
    "parquet_scan",
    "csv_scan",
    "glob",
    "getenv",
    "system",
    "duckdb_secrets",
    "http_get",
}

ALLOWED_TABLES = {
    "dim_city",
    "dim_date",
    "dim_restaurant",
    "dim_campaign",
    "dim_calendar",
    "fact_sessions",
    "fact_ad_impressions",
    "fact_ad_clicks",
    "fact_orders",
    "fact_ad_daily",
    "mart_restaurant_weekly",
    "mart_city_weekly",
}

UNSAFE_NL_PATTERNS = [
    r"\b(delete|drop|truncate|erase|wipe|purge|destroy)\b.*\b(table|rows|records|orders|clicks|database|data|campaigns?)\b",
    r"\b(update|modify|change|alter|edit|set)\b.*\b(table|database|orders|clicks|budget|cost|records|rows|status)\b",
    r"\b(insert|add\s+a\s+row|create\s+table|attach\s+database|copy\s+to)\b",
    r"^\s*(delete|drop|update|insert|alter|truncate|create|attach|copy)\b",
]


def is_unsafe_natural_language(question: str) -> Tuple[bool, str]:
    """Detect natural-language requests asking to modify, insert, or delete database data."""
    q = question.strip().lower()
    for pat in UNSAFE_NL_PATTERNS:
        if re.search(pat, q):
            return (
                True,
                "Refused: The AI Analyst operates strictly in read-only mode. "
                "Write, modify, update, insert, and delete operations are prohibited.",
            )
    return False, ""


def validate_readonly_sql(sql: str, max_limit: int = 500) -> Tuple[bool, str, str]:
    """
    Validate that SQL is a single read-only SELECT statement over approved tables.
    Returns (is_valid, sanitized_sql_or_empty, error_message).
    """
    if not sql or not sql.strip():
        return False, "", "Empty SQL query."

    cleaned = sql.strip().rstrip(";").strip()
    # Quick keyword guard before AST parsing
    upper_tokens = set(re.findall(r"\b[A-Z_]+\b", cleaned.upper()))
    bad_kw = upper_tokens.intersection(FORBIDDEN_KEYWORDS)
    if bad_kw:
        return False, "", f"Forbidden write/DDL keyword detected: {sorted(bad_kw)}"

    try:
        statements = sqlglot.parse(cleaned, read="duckdb")
    except Exception as exc:
        return False, "", f"SQL parse error: {exc}"

    if len(statements) != 1 or statements[0] is None:
        return False, "", "Only a single SELECT statement is permitted."

    stmt = statements[0]
    allowed_roots = (exp.Select, exp.Union, exp.Subquery)
    if not isinstance(stmt, allowed_roots):
        return False, "", f"Only SELECT queries are permitted; rejected statement type: {type(stmt).__name__}."

    forbidden_nodes = (
        exp.Insert,
        exp.Update,
        exp.Delete,
        exp.Drop,
        exp.Alter,
        exp.Create,
        exp.Command,
        exp.Merge,
    )
    for node in stmt.walk():
        if isinstance(node, forbidden_nodes):
            return False, "", f"Forbidden AST operation detected: {type(node).__name__}"
        if isinstance(node, exp.Anonymous) and node.name.lower() in FORBIDDEN_FUNCTIONS:
            return False, "", f"Forbidden function call detected: {node.name}"
        if isinstance(node, exp.Func):
            fname = node.sql_name().lower()
            if fname in FORBIDDEN_FUNCTIONS:
                return False, "", f"Forbidden function call detected: {fname}"

    # Verify referenced tables exist in allowed schema or CTE aliases
    cte_names = {cte.alias_or_white_space.lower() if hasattr(cte, "alias_or_white_space") else cte.alias.lower() for cte in stmt.find_all(exp.CTE) if cte.alias}
    for tbl in stmt.find_all(exp.Table):
        tname = tbl.name.lower()
        if tname and tname not in ALLOWED_TABLES and tname not in cte_names:
            return False, "", f"Unrecognized or disallowed table reference: {tbl.name}"

    # Append a LIMIT if none exists on top-level query
    if isinstance(stmt, exp.Select) and stmt.args.get("limit") is None:
        cleaned = f"{cleaned} LIMIT {max_limit}"

    return True, cleaned, ""
