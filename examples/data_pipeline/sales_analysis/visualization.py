from __future__ import annotations

import csv
import re
import textwrap
from typing import Optional

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI

from .sandbox import PythonSandbox


class VizGenerator:
    """Generate Plotly visualizations from data summaries."""

    def __init__(self, llm: ChatOpenAI, sandbox: PythonSandbox) -> None:
        self._llm = llm
        self._sandbox = sandbox

    def generate(
        self,
        data_csv: str,
        user_question: str,
        analysis_summary: str,
    ) -> tuple[Optional[bytes], str]:
        """Generate a chart. Returns (chart_html_bytes, description).

        Falls back to a text table if chart generation fails.
        """
        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    textwrap.dedent("""\
                You are a data visualization expert. Generate Python code using Plotly
                that creates a chart answering the user's question.

                Rules:
                - Read the data from 'data.csv' using pandas.
                - Save the chart to 'output/chart.html' using fig.write_html().
                - Also print a one-line description of the chart to stdout.
                - Use appropriate chart type (bar, line, scatter, pie) for the data.
                - Add clear title, axis labels, and a clean layout.
                - Output ONLY Python code, no markdown fences, no explanation.
            """),
                ),
                (
                    "human",
                    (
                        "User question: {question}\n"
                        "Analysis summary: {analysis}\n"
                        "Data preview (CSV, first 10 rows):\n{data_preview}"
                    ),
                ),
            ]
        )

        # Take only the first 10 rows for the prompt preview
        lines = data_csv.strip().split("\n")
        preview = "\n".join(lines[:11])

        chain = prompt | self._llm | StrOutputParser()
        viz_code = chain.invoke(
            {
                "question": user_question,
                "analysis": analysis_summary,
                "data_preview": preview,
            }
        )

        # Strip markdown fences if the LLM includes them despite instructions
        viz_code = re.sub(r"^```(?:python)?\n?", "", viz_code.strip())
        viz_code = re.sub(r"\n?```$", "", viz_code.strip())

        result = self._sandbox.execute(viz_code, data_csv=data_csv)

        if result.exit_code == 0 and "chart.html" in result.files:
            description = result.stdout.strip() or "Chart generated successfully."
            return result.files["chart.html"], description

        # Fallback: return a text table
        fallback_table = self._text_table(data_csv)
        return None, f"Chart generation failed. Text summary:\n{fallback_table}"

    @staticmethod
    def _text_table(data_csv: str, max_rows: int = 15) -> str:
        """Format CSV data as a plain-text aligned table."""
        lines = data_csv.strip().split("\n")
        reader = csv.reader(lines)
        rows = list(reader)
        if not rows:
            return "(empty result set)"

        # Calculate column widths
        col_widths = [
            max(len(str(row[i])) for row in rows if i < len(row)) for i in range(len(rows[0]))
        ]
        header = rows[0]
        divider = "-+-".join("-" * w for w in col_widths)
        header_line = " | ".join(str(h).ljust(w) for h, w in zip(header, col_widths))
        data_lines = [
            " | ".join(str(c).ljust(w) for c, w in zip(row, col_widths))
            for row in rows[1 : max_rows + 1]
        ]

        parts = [header_line, divider] + data_lines
        if len(rows) - 1 > max_rows:
            parts.append(f"... and {len(rows) - 1 - max_rows} more rows")
        return "\n".join(parts)
