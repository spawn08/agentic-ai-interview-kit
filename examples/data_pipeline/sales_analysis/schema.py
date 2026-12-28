from __future__ import annotations

import hashlib
from typing import Any, Optional

from sqlalchemy import create_engine, inspect, text


class SchemaDiscovery:
    """Introspect a database and produce a concise schema description for LLM prompts."""

    def __init__(self, database_url: str) -> None:
        self._engine = create_engine(database_url)
        self._cache: Optional[str] = None
        self._cache_hash: Optional[str] = None

    def discover(self, force: bool = False) -> str:
        """Return a formatted schema string. Uses a cache unless force=True."""
        db_hash = hashlib.md5(str(self._engine.url).encode()).hexdigest()
        if not force and self._cache and self._cache_hash == db_hash:
            return self._cache

        inspector = inspect(self._engine)
        table_names = inspector.get_table_names()
        sections: list[str] = []

        for table in table_names:
            columns = inspector.get_columns(table)
            pk_cols = inspector.get_pk_constraint(table).get("constrained_columns") or []

            col_lines: list[str] = []
            for col in columns:
                pk_marker = " [PK]" if col["name"] in pk_cols else ""
                nullable = "" if col.get("nullable", True) else " NOT NULL"
                samples = self._get_sample_values(table, col["name"])
                sample_str = f"  -- e.g. {', '.join(str(s) for s in samples)}" if samples else ""
                col_lines.append(
                    f"    {col['name']} {col['type']}{nullable}{pk_marker}{sample_str}"
                )

            row_count = self._get_row_count(table)
            sections.append(f"  {table} ({row_count} rows):\n" + "\n".join(col_lines))

        schema_text = "DATABASE SCHEMA:\n" + "\n\n".join(sections)
        self._cache = schema_text
        self._cache_hash = db_hash
        return schema_text

    def _get_sample_values(self, table: str, column: str, n: int = 3) -> list[Any]:
        """Fetch up to n distinct non-null sample values for a column."""
        try:
            with self._engine.connect() as conn:
                result = conn.execute(
                    text(
                        f'SELECT DISTINCT "{column}" FROM "{table}" '
                        f'WHERE "{column}" IS NOT NULL LIMIT :n'
                    ),
                    {"n": n},
                )
                return [row[0] for row in result]
        except Exception:
            return []

    def _get_row_count(self, table: str) -> int:
        """Return the approximate row count for a table."""
        try:
            with self._engine.connect() as conn:
                result = conn.execute(text(f'SELECT COUNT(*) FROM "{table}"'))
                return result.scalar() or 0
        except Exception:
            return 0

    @property
    def engine(self):
        return self._engine
