from __future__ import annotations

import csv
import io
import re
import textwrap
import time
from typing import Any

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI

from .config import MAX_ROWS, SQL_TIMEOUT_SECONDS


class SQLValidator:
    """Reject common generation errors; not an authorization boundary."""

    FORBIDDEN_KEYWORDS = [
        "DROP",
        "DELETE",
        "INSERT",
        "UPDATE",
        "ALTER",
        "CREATE",
        "TRUNCATE",
        "GRANT",
        "REVOKE",
        "EXEC",
        "EXECUTE",
        "MERGE",
        "REPLACE INTO",
    ]

    @classmethod
    def validate(cls, sql: str) -> tuple[bool, str]:
        """Return (is_valid, reason). Only SELECT queries pass."""
        sql_upper = sql.strip().upper()

        # Must start with SELECT or WITH (for CTEs)
        if not sql_upper.startswith(("SELECT", "WITH")):
            return False, "Query must start with SELECT or WITH (CTE)."

        # Check for forbidden mutation keywords
        for keyword in cls.FORBIDDEN_KEYWORDS:
            # Word boundary check to avoid false positives like "UPDATED_AT"
            pattern = rf"\b{keyword}\b"
            if re.search(pattern, sql_upper):
                return False, f"Forbidden keyword detected: {keyword}"

        # Reject multiple statements (semicolon followed by more SQL)
        stripped = sql.strip().rstrip(";")
        if ";" in stripped:
            return False, "Multiple statements are not allowed."

        return True, "OK"

    @classmethod
    def enforce_limit(cls, sql: str, max_rows: int = MAX_ROWS) -> str:
        """Cap the outer result without changing an inner top-N query."""
        inner = sql.strip().rstrip(";")
        return f"SELECT * FROM (\n{inner}\n) AS answer LIMIT {max_rows}"


def build_sql_chain(llm: ChatOpenAI, schema: str, dialect: str) -> Any:
    """Build a LangChain runnable that generates SQL from a natural language question."""
    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                textwrap.dedent("""\
            You are a SQL expert. Given the database schema below and a user question,
            generate a single {dialect} SELECT query that answers the question.

            Rules:
            - Output ONLY the SQL query, no explanation, no markdown fences.
            - Use only tables and columns from the schema.
            - Always alias aggregated columns for clarity.
            - Use JOIN instead of sub-selects when practical.
            - Never generate DML (INSERT, UPDATE, DELETE) or DDL.

            {schema}
        """),
            ),
            ("human", "{question}"),
        ]
    )

    return prompt.partial(schema=schema, dialect=dialect) | llm | StrOutputParser()


def execute_sql(engine, sql: str) -> tuple[list[str], list[tuple]]:
    """Execute a validated SQL query and return (columns, rows)."""
    with engine.connect() as conn:
        if engine.dialect.name == "sqlite":
            raw = conn.connection.driver_connection
            raw.execute("PRAGMA query_only = ON")
            deadline = time.monotonic() + SQL_TIMEOUT_SECONDS
            raw.set_progress_handler(lambda: int(time.monotonic() >= deadline), 10000)
        elif engine.dialect.name == "postgresql":
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            conn.exec_driver_sql(f"SET LOCAL statement_timeout = {SQL_TIMEOUT_SECONDS * 1000}")
        else:
            raise ValueError("Use SQLite or PostgreSQL")
        try:
            result = conn.exec_driver_sql(sql, execution_options={"no_parameters": True})
            return list(result.keys()), [tuple(row) for row in result.fetchmany(MAX_ROWS)]
        finally:
            if engine.dialect.name == "sqlite":
                raw.set_progress_handler(None, 0)


def sql_results_to_csv(columns: list[str], rows: list[tuple]) -> str:
    """Convert SQL results to a CSV string for downstream analysis."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(columns)
    for row in rows:
        writer.writerow(row)
    return output.getvalue()
