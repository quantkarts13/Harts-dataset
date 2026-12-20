"""Deterministic Relational Schema, Key, Functional-Dependency & DDL Inference Engine.

Design principles:
- Never blindly normalize every CSV. Only split into related tables when repeated
  multi-column entity groups exhibit high functional-dependency consistency.
- Distinguish clearly between statistically 'inferred' relationships and 'user_confirmed' FKs.
- Only 'user_confirmed' edges emit FOREIGN KEY DDL unless explicitly requested.
- Map money/price/revenue columns to NUMERIC(18, 2), never lossy DOUBLE.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

import numpy as np
import pandas as pd


MONEY_HINTS = ("price", "amount", "revenue", "cost", "total", "balance", "salary", "discount", "fee", "ltv")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

# Common entity prefix heuristics for deterministic FD clustering
ENTITY_PREFIXES: dict[str, tuple[str, ...]] = {
    "customers": ("customer_", "cust_", "client_", "buyer_", "user_", "email"),
    "products": ("product_", "prod_", "item_", "sku", "catalog_"),
    "suppliers": ("supplier_", "vendor_"),
    "stores": ("store_", "branch_", "warehouse_", "fulfillment_"),
}


def _safe_ident(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", name.strip().lower()).strip("_")
    if not cleaned:
        return "col"
    if cleaned[0].isdigit():
        cleaned = f"c_{cleaned}"
    return cleaned


def infer_column_type(col_name: str, series: pd.Series) -> dict[str, Any]:
    """Infer SQL/PostgreSQL type + semantic type + nullability + enum/check candidates."""
    non_null = series.dropna()
    null_count = int(series.isna().sum())
    total = max(len(series), 1)
    null_ratio = round(null_count / total, 4)
    unique_count = int(non_null.nunique())
    lower = col_name.lower()

    if len(non_null) == 0:
        return {
            "name": col_name,
            "sql_name": _safe_ident(col_name),
            "pg_type": "TEXT",
            "sqlite_type": "TEXT",
            "semantic_type": "empty",
            "nullable": True,
            "null_ratio": 1.0,
            "unique_count": 0,
            "is_unique": False,
        }

    # Check boolean
    str_vals = non_null.astype(str).str.strip().str.lower()
    if pd.api.types.is_bool_dtype(series) or set(str_vals.unique()).issubset({"true", "false", "0", "1", "yes", "no"}):
        if len(str_vals.unique()) <= 2 and not any(k in lower for k in ("id", "qty", "quantity", "count")):
            return {
                "name": col_name,
                "sql_name": _safe_ident(col_name),
                "pg_type": "BOOLEAN",
                "sqlite_type": "INTEGER",
                "semantic_type": "boolean",
                "nullable": null_count > 0,
                "null_ratio": null_ratio,
                "unique_count": unique_count,
                "is_unique": unique_count == len(series) and null_count == 0,
            }

    # Check numeric
    num = pd.to_numeric(non_null, errors="coerce")
    if num.notna().mean() >= 0.98:
        num_valid = num.dropna()
        is_money = any(k in lower for k in MONEY_HINTS)
        is_int = bool((num_valid % 1 == 0).all())
        min_v = float(num_valid.min())
        max_v = float(num_valid.max())
        if is_money:
            pg_type, sqlite_type, semantic = "NUMERIC(18, 2)", "REAL", "currency"
        elif is_int:
            pg_type, sqlite_type, semantic = "BIGINT", "INTEGER", "integer"
        else:
            pg_type, sqlite_type, semantic = "DOUBLE PRECISION", "REAL", "float"

        checks: list[str] = []
        if is_money and min_v >= 0:
            checks.append(f'"{_safe_ident(col_name)}" >= 0')
        if any(k in lower for k in ("qty", "quantity", "count")) and min_v >= 0:
            checks.append(f'"{_safe_ident(col_name)}" >= 0')

        return {
            "name": col_name,
            "sql_name": _safe_ident(col_name),
            "pg_type": pg_type,
            "sqlite_type": sqlite_type,
            "semantic_type": semantic,
            "nullable": null_count > 0,
            "null_ratio": null_ratio,
            "unique_count": unique_count,
            "is_unique": unique_count == len(series) and null_count == 0,
            "min": min_v,
            "max": max_v,
            "check_constraints": checks,
        }

    # Check timestamp / date
    if any(k in lower for k in ("date", "time", "_at", "timestamp")) or (len(non_null) > 0 and str(non_null.iloc[0])[:4].isdigit()):
        parsed = pd.to_datetime(non_null, errors="coerce", format="mixed")
        if parsed.notna().mean() >= 0.9:
            has_time = any(":" in str(v) for v in non_null.head(20))
            return {
                "name": col_name,
                "sql_name": _safe_ident(col_name),
                "pg_type": "TIMESTAMPTZ" if has_time else "DATE",
                "sqlite_type": "TEXT",
                "semantic_type": "timestamp" if has_time else "date",
                "nullable": null_count > 0,
                "null_ratio": null_ratio,
                "unique_count": unique_count,
                "is_unique": unique_count == len(series) and null_count == 0,
            }

    # Check UUID / email / enum
    sample = non_null.astype(str).str.strip().head(100)
    if sample.apply(lambda v: bool(UUID_RE.match(v))).mean() >= 0.9:
        pg_type, semantic = "UUID", "uuid"
    elif sample.apply(lambda v: bool(EMAIL_RE.match(v))).mean() >= 0.8:
        pg_type, semantic = "TEXT", "email"
    elif 2 <= unique_count <= 12 and len(non_null) >= 15 and unique_count / max(len(non_null), 1) <= 0.4:
        pg_type, semantic = "TEXT", "enum"
    else:
        pg_type, semantic = "TEXT", "text"

    info: dict[str, Any] = {
        "name": col_name,
        "sql_name": _safe_ident(col_name),
        "pg_type": pg_type,
        "sqlite_type": "TEXT",
        "semantic_type": semantic,
        "nullable": null_count > 0,
        "null_ratio": null_ratio,
        "unique_count": unique_count,
        "is_unique": unique_count == len(series) and null_count == 0,
    }
    if semantic == "enum":
        vals = sorted({str(v).strip() for v in non_null.unique()})
        info["allowed_values"] = vals
        quoted = ", ".join("'" + v.replace("'", "''") + "'" for v in vals)
        info["check_constraints"] = [f'"{_safe_ident(col_name)}" IN ({quoted})']
    return info


def discover_candidate_keys(df: pd.DataFrame) -> dict[str, Any]:
    """Identify single-column PKs, composite 2-column candidate keys, or recommend a surrogate PK."""
    total = len(df)
    if total == 0:
        return {"single_pks": [], "composite_pks": [], "recommended_pk": ["id"], "is_surrogate": True}

    single_pks: list[str] = []
    for col in df.columns:
        s = df[col]
        if s.isna().sum() == 0 and s.nunique() == total:
            single_pks.append(str(col))

    # Prefer columns containing 'id', 'key', 'code', 'sku', 'email'
    def _pk_rank(c: str) -> tuple[int, int]:
        cl = c.lower()
        for idx, token in enumerate(("id", "uuid", "sku", "code", "key", "email")):
            if token in cl:
                return (0, idx)
        return (1, 0)

    single_pks.sort(key=_pk_rank)

    composite_pks: list[list[str]] = []
    if not single_pks and 2 <= len(df.columns) <= 18:
        non_null_cols = [str(c) for c in df.columns if df[c].isna().sum() == 0][:10]
        for i in range(len(non_null_cols)):
            for j in range(i + 1, len(non_null_cols)):
                c1, c2 = non_null_cols[i], non_null_cols[j]
                if not df.duplicated(subset=[c1, c2]).any():
                    composite_pks.append([c1, c2])
                    if len(composite_pks) >= 3:
                        break
            if len(composite_pks) >= 3:
                break

    if single_pks:
        return {"single_pks": single_pks, "composite_pks": composite_pks, "recommended_pk": [single_pks[0]], "is_surrogate": False}
    if composite_pks:
        return {"single_pks": [], "composite_pks": composite_pks, "recommended_pk": composite_pks[0], "is_surrogate": False}
    return {"single_pks": [], "composite_pks": [], "recommended_pk": ["row_id"], "is_surrogate": True}


def _check_fd_consistency(df: pd.DataFrame, key_col: str, attr_col: str) -> float:
    """Return fraction of distinct key_col values that map deterministically to a single attr_col value."""
    sub = df[[key_col, attr_col]].dropna()
    if len(sub) == 0:
        return 0.0
    nunique_per_key = sub.groupby(key_col)[attr_col].nunique()
    if len(nunique_per_key) == 0:
        return 0.0
    return float((nunique_per_key == 1).mean())


def propose_relational_schema(
    df: pd.DataFrame,
    dataset_name: str,
    *,
    force_single_table: bool = False,
) -> dict[str, Any]:
    """Infer a relational PostgreSQL schema proposal from a flat DataFrame.

    Never blindly splits a table: only proposes entity tables (e.g., customers, products)
    when repeated entity attributes exhibit >= 98% functional-dependency consistency and
    a repeat factor >= 1.25x.
    """
    base_tbl = _safe_ident(dataset_name)
    col_profiles = {str(c): infer_column_type(str(c), df[c]) for c in df.columns}
    pk_info = discover_candidate_keys(df)

    # Attempt entity clustering only when not forced to single table and enough rows exist
    entity_tables: list[dict[str, Any]] = []
    claimed_cols: set[str] = set()
    relationships: list[dict[str, Any]] = []

    if not force_single_table and len(df) >= 3:
        for entity_name, prefixes in ENTITY_PREFIXES.items():
            matched = [str(c) for c in df.columns if str(c).lower().startswith(prefixes) or str(c).lower() in prefixes]
            if len(matched) < 2:
                continue
            # Pick best natural key inside entity group
            key_candidates = sorted(
                matched,
                key=lambda c: (
                    0 if any(t in c.lower() for t in ("email", "sku", "_id", "id", "code")) else 1,
                    -df[c].nunique(dropna=True),
                ),
            )
            nk = key_candidates[0]
            nk_unique = df[nk].nunique(dropna=True)
            repeat_factor = len(df) / max(nk_unique, 1)
            if nk_unique == 0 or repeat_factor < 1.2:
                continue

            # Check functional dependency consistency for all other attributes in the entity group
            valid_attrs = [nk]
            fd_scores: dict[str, float] = {}
            for attr in matched:
                if attr == nk:
                    continue
                score = _check_fd_consistency(df, nk, attr)
                fd_scores[attr] = round(score, 4)
                if score >= 0.98:
                    valid_attrs.append(attr)

            if len(valid_attrs) < 2:
                continue

            surrogate_pk = f"{entity_name[:-1] if entity_name.endswith('s') else entity_name}_id"
            table_cols = [
                {
                    "name": surrogate_pk,
                    "sql_name": surrogate_pk,
                    "pg_type": "BIGSERIAL",
                    "sqlite_type": "INTEGER",
                    "semantic_type": "surrogate_pk",
                    "nullable": False,
                    "is_pk": True,
                    "is_surrogate": True,
                }
            ]
            for c in valid_attrs:
                cp = dict(col_profiles[c])
                cp["is_pk"] = False
                if c == nk:
                    cp["is_unique"] = True
                    cp["nullable"] = False
                table_cols.append(cp)

            entity_tables.append(
                {
                    "table_name": entity_name,
                    "role": "dimension",
                    "primary_key": [surrogate_pk],
                    "natural_key": nk,
                    "source_columns": valid_attrs,
                    "columns": table_cols,
                    "estimated_rows": int(nk_unique),
                    "repeat_factor": round(repeat_factor, 2),
                    "fd_scores": fd_scores,
                }
            )
            claimed_cols.update(valid_attrs)
            relationships.append(
                {
                    "id": f"rel_{entity_name}_{base_tbl}",
                    "parent_table": entity_name,
                    "parent_column": surrogate_pk,
                    "child_table": base_tbl,
                    "child_column": surrogate_pk,
                    "matched_natural_key": nk,
                    "origin": "inferred",
                    "confidence": round(min(fd_scores.values()) if fd_scores else 0.95, 3),
                    "cardinality": "1:N",
                    "rationale": (
                        f"Natural key '{nk}' repeats {round(repeat_factor, 2)}x across {len(df)} rows "
                        f"and functionally determines {len(valid_attrs) - 1} attribute(s) with >=98% consistency."
                    ),
                }
            )

    # Build main/fact table from remaining columns + FK surrogate columns
    fact_cols: list[dict[str, Any]] = []
    fact_pk_cols = [c for c in pk_info["recommended_pk"] if c in df.columns and c not in claimed_cols]
    use_fact_surrogate = pk_info["is_surrogate"] or not fact_pk_cols
    fact_pk_name = f"{base_tbl}_id" if use_fact_surrogate else _safe_ident(fact_pk_cols[0])

    if use_fact_surrogate:
        fact_cols.append(
            {
                "name": fact_pk_name,
                "sql_name": fact_pk_name,
                "pg_type": "BIGSERIAL",
                "sqlite_type": "INTEGER",
                "semantic_type": "surrogate_pk",
                "nullable": False,
                "is_pk": True,
                "is_surrogate": True,
            }
        )

    for et in entity_tables:
        fk_col = et["primary_key"][0]
        fact_cols.append(
            {
                "name": fk_col,
                "sql_name": fk_col,
                "pg_type": "BIGINT",
                "sqlite_type": "INTEGER",
                "semantic_type": "foreign_key",
                "nullable": False,
                "is_pk": False,
                "is_fk": True,
                "references": f"{et['table_name']}.{fk_col}",
            }
        )

    for c in df.columns:
        cs = str(c)
        if cs in claimed_cols:
            continue
        cp = dict(col_profiles[cs])
        cp["is_pk"] = (not use_fact_surrogate) and (cs in fact_pk_cols)
        fact_cols.append(cp)

    fact_table = {
        "table_name": base_tbl,
        "role": "fact" if entity_tables else "single_table",
        "primary_key": [fact_pk_name] if use_fact_surrogate else [_safe_ident(c) for c in fact_pk_cols],
        "source_columns": [str(c) for c in df.columns if str(c) not in claimed_cols],
        "columns": fact_cols,
        "estimated_rows": int(len(df)),
    }

    all_tables = entity_tables + [fact_table]
    normalized = len(entity_tables) > 0
    rationale = (
        f"Normalization recommended: extracted {len(entity_tables)} dimension table(s) "
        f"({', '.join(t['table_name'] for t in entity_tables)}) linked to fact table '{base_tbl}' "
        f"to eliminate repeated entity attributes. Review and confirm each inferred FK before loading."
        if normalized
        else f"Single table recommended: '{base_tbl}' has no repeated multi-column entity groups meeting "
        f"the >=98% functional-dependency and >=1.2x repetition thresholds."
    )

    ddl_sql = generate_sql_ddl(all_tables, relationships, dialect="postgresql", include_inferred_fks=False)

    return {
        "mode": "normalized" if normalized else "single_table",
        "tables": all_tables,
        "relationships": relationships,
        "candidate_keys": pk_info,
        "rationale": rationale,
        "ddl_sql": ddl_sql,
    }


def generate_sql_ddl(
    tables: list[dict[str, Any]],
    relationships: list[dict[str, Any]],
    *,
    dialect: str = "postgresql",
    schema_name: str | None = None,
    include_inferred_fks: bool = False,
) -> str:
    """Emit PostgreSQL or SQLite CREATE TABLE DDL with PK, UNIQUE, NOT NULL, CHECK, and confirmed FK clauses."""
    is_pg = dialect.lower() in {"postgresql", "postgres", "psql"}
    prefix = f'"{_safe_ident(schema_name)}".' if (is_pg and schema_name) else ""
    stmts: list[str] = []

    if is_pg and schema_name:
        stmts.append(f'CREATE SCHEMA IF NOT EXISTS "{_safe_ident(schema_name)}";')

    fk_by_child: dict[str, list[dict[str, Any]]] = {}
    for rel in relationships:
        if rel.get("origin") == "user_confirmed" or include_inferred_fks:
            fk_by_child.setdefault(rel["child_table"], []).append(rel)

    for tbl in tables:
        tname = _safe_ident(tbl["table_name"])
        lines: list[str] = []
        pks = [_safe_ident(c) for c in tbl.get("primary_key", [])]

        for col in tbl.get("columns", []):
            cname = _safe_ident(col["sql_name"])
            if is_pg:
                ctype = col.get("pg_type", "TEXT")
            else:
                ctype = col.get("sqlite_type", "TEXT")
                if col.get("is_surrogate") and col.get("is_pk"):
                    lines.append(f'  "{cname}" INTEGER PRIMARY KEY AUTOINCREMENT')
                    continue

            parts = [f'"{cname}"', ctype]
            if not col.get("nullable", True) and ctype != "BIGSERIAL":
                parts.append("NOT NULL")
            if col.get("is_unique") and cname not in pks:
                parts.append("UNIQUE")
            for chk in col.get("check_constraints", []) or []:
                parts.append(f"CHECK ({chk})")
            lines.append("  " + " ".join(parts))

        if pks and not (not is_pg and any(c.get("is_surrogate") and c.get("is_pk") for c in tbl.get("columns", []))):
            pk_cols_str = ", ".join(f'"{p}"' for p in pks)
            lines.append(f"  PRIMARY KEY ({pk_cols_str})")

        for rel in fk_by_child.get(tbl["table_name"], []):
            cc = _safe_ident(rel["child_column"])
            pt = _safe_ident(rel["parent_table"])
            pc = _safe_ident(rel["parent_column"])
            lines.append(f'  FOREIGN KEY ("{cc}") REFERENCES {prefix}"{pt}"("{pc}")')

        body = ",\n".join(lines)
        stmts.append(f'CREATE TABLE IF NOT EXISTS {prefix}"{tname}" (\n{body}\n);')

    return "\n\n".join(stmts)
