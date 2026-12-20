"""Robust multi-format tabular file parser (CSV, TSV, delimited TXT, Excel, JSON, Parquet).

Handles:
- Encoding detection (utf-8-sig, utf-8, cp1252/latin-1)
- Delimiter sniffing (comma, tab, semicolon, pipe) via csv.Sniffer
- Malformed-row capture instead of silently dropping rows or crashing
- Returns (DataFrame, parse_metadata)
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

import pandas as pd


SUPPORTED_EXTENSIONS = {".csv", ".tsv", ".txt", ".xlsx", ".xls", ".json", ".parquet"}


def detect_encoding(content: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            content[:65536].decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    return "latin-1"


def detect_delimiter(sample_text: str, ext: str) -> str:
    if ext == ".tsv":
        return "\t"
    try:
        dialect = csv.Sniffer().sniff(sample_text[:8192], delimiters=",\t;|")
        return dialect.delimiter
    except csv.Error:
        first_line = sample_text.splitlines()[0] if sample_text.splitlines() else ""
        counts = {d: first_line.count(d) for d in (",", "\t", ";", "|")}
        best = max(counts, key=counts.get)  # type: ignore[arg-type]
        return best if counts[best] > 0 else ","


def parse_file_with_metadata(filename: str, content: bytes) -> tuple[pd.DataFrame, dict[str, Any]]:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file format '{ext}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    if ext in {".csv", ".tsv", ".txt"}:
        encoding = detect_encoding(content)
        text = content.decode(encoding, errors="replace")
        delimiter = detect_delimiter(text, ext)
        malformed_rows: list[dict[str, Any]] = []

        def _on_bad_line(line: list[str]) -> None:
            malformed_rows.append({"raw_fields": line[:20]})
            return None

        buf = io.StringIO(text)
        df = pd.read_csv(
            buf,
            sep=delimiter,
            engine="python",
            on_bad_lines=_on_bad_line,
        )
        # Strip accidental BOM or surrounding whitespace from column headers
        df.columns = [str(c).lstrip("\ufeff").strip() for c in df.columns]
        return df, {
            "format": ext.lstrip("."),
            "encoding": encoding,
            "delimiter": delimiter,
            "row_count": int(len(df)),
            "column_count": int(len(df.columns)),
            "malformed_rows_count": len(malformed_rows),
            "malformed_samples": malformed_rows[:10],
        }

    buf_bytes = io.BytesIO(content)
    if ext in {".xlsx", ".xls"}:
        df = pd.read_excel(buf_bytes)
        df.columns = [str(c).strip() for c in df.columns]
        return df, {"format": "excel", "row_count": int(len(df)), "column_count": int(len(df.columns)), "malformed_rows_count": 0}

    if ext == ".json":
        try:
            df = pd.read_json(buf_bytes)
        except ValueError:
            buf_bytes.seek(0)
            data = json.loads(buf_bytes.read().decode("utf-8"))
            if isinstance(data, dict):
                for key in ("data", "records", "rows", "items"):
                    if isinstance(data.get(key), list):
                        df = pd.json_normalize(data[key])
                        break
                else:
                    df = pd.json_normalize([data])
            else:
                df = pd.json_normalize(data)
        return df, {"format": "json", "row_count": int(len(df)), "column_count": int(len(df.columns)), "malformed_rows_count": 0}

    df = pd.read_parquet(buf_bytes)
    return df, {"format": "parquet", "row_count": int(len(df)), "column_count": int(len(df.columns)), "malformed_rows_count": 0}
