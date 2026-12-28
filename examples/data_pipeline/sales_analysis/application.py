from __future__ import annotations

import os
import re
import textwrap
from dataclasses import dataclass, field
from typing import Optional

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI

from .config import DATABASE_URL
from .queries import SQLValidator, build_sql_chain, execute_sql, sql_results_to_csv
from .sandbox import PythonSandbox
from .schema import SchemaDiscovery
from .visualization import VizGenerator


@dataclass
class PipelineAnswer:
    """Structured result from the data pipeline agent."""

    question: str
    sql: str
    row_count: int
    analysis: str
    chart_html: Optional[bytes]
    chart_description: str
    final_answer: str
    steps: list[str] = field(default_factory=list)


class DataPipelineAgent:
    """Orchestrate the full data analysis pipeline."""

    # Question patterns that suggest deeper analysis or visualization
    ANALYSIS_KEYWORDS = [
        "trend",
        "compare",
        "correlation",
        "distribution",
        "outlier",
        "average",
        "growth",
        "percentage",
        "change over",
        "top",
        "bottom",
        "rank",
        "forecast",
        "seasonal",
        "breakdown",
    ]

    def __init__(self) -> None:
        self._llm = ChatOpenAI(model=os.environ["AGENT_MODEL_FAST"], temperature=0.0)
        self._schema_discovery = SchemaDiscovery(DATABASE_URL)
        self._sandbox = PythonSandbox()
        self._viz = VizGenerator(self._llm, self._sandbox)

    def ask(self, question: str) -> PipelineAnswer:
        """Run the full pipeline for a user question."""
        steps: list[str] = []

        # 1. Schema discovery
        schema = self._schema_discovery.discover()
        table_count = schema.count(" rows):")
        steps.append(f"Schema: {table_count} tables discovered")

        # 2. SQL generation
        dialect = self._schema_discovery.engine.dialect.name
        sql_chain = build_sql_chain(self._llm, schema, dialect)
        raw_sql = sql_chain.invoke({"question": question})

        # Strip markdown fences if present
        raw_sql = re.sub(r"^```(?:sql)?\n?", "", raw_sql.strip())
        raw_sql = re.sub(r"\n?```$", "", raw_sql.strip())

        # 3. SQL validation
        is_valid, reason = SQLValidator.validate(raw_sql)
        if not is_valid:
            return PipelineAnswer(
                question=question,
                sql=raw_sql,
                row_count=0,
                analysis="",
                chart_html=None,
                chart_description="",
                final_answer=f"SQL validation failed: {reason}",
                steps=steps + [f"Validation FAILED: {reason}"],
            )

        safe_sql = SQLValidator.enforce_limit(raw_sql)
        steps.append(f"SQL: {safe_sql[:120]}{'...' if len(safe_sql) > 120 else ''}")

        # 4. SQL execution
        try:
            columns, rows = execute_sql(self._schema_discovery.engine, safe_sql)
        except Exception as exc:
            return PipelineAnswer(
                question=question,
                sql=safe_sql,
                row_count=0,
                analysis="",
                chart_html=None,
                chart_description="",
                final_answer=f"SQL execution error: {exc}",
                steps=steps + [f"Execution FAILED: {exc}"],
            )

        steps.append(f"Results: {len(rows)} rows returned")
        data_csv = sql_results_to_csv(columns, [tuple(r) for r in rows])

        # 5. Decide if deeper analysis or visualization is warranted
        needs_analysis = self._needs_analysis(question, len(rows))

        analysis_text = ""
        chart_html: Optional[bytes] = None
        chart_desc = ""

        if needs_analysis and len(rows) > 0:
            # Generate and run analysis code in the sandbox
            analysis_text = self._run_analysis(question, data_csv)
            if analysis_text.startswith("Analysis execution failed:"):
                steps.append("Analysis: failed; inspect the error below")
            else:
                steps.append("Analysis: completed in sandbox")

            # Generate visualization
            chart_html, chart_desc = self._viz.generate(
                data_csv,
                question,
                analysis_text,
            )
            if chart_html:
                steps.append("Visualization: chart generated")
            else:
                steps.append("Visualization: fell back to text table")

        # 6. Synthesize final answer
        final_answer = self._synthesize(question, data_csv, analysis_text, chart_desc)
        steps.append("Answer: synthesized")

        return PipelineAnswer(
            question=question,
            sql=safe_sql,
            row_count=len(rows),
            analysis=analysis_text,
            chart_html=chart_html,
            chart_description=chart_desc,
            final_answer=final_answer,
            steps=steps,
        )

    def _needs_analysis(self, question: str, row_count: int) -> bool:
        """Decide whether the question warrants Python analysis and visualization."""
        if row_count == 0:
            return False
        question_lower = question.lower()
        return any(kw in question_lower for kw in self.ANALYSIS_KEYWORDS)

    def _run_analysis(self, question: str, data_csv: str) -> str:
        """Generate and execute Python analysis code in the sandbox."""
        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    textwrap.dedent("""\
                You are a data analyst. Generate Python code that reads 'data.csv'
                with pandas and performs a brief statistical analysis relevant to
                the user's question.

                Rules:
                - Read from 'data.csv' using pandas.
                - Print a concise summary (5-10 lines) to stdout.
                - Include key statistics: counts, averages, percentages, trends.
                - Do NOT generate charts -- that happens in a separate step.
                - Output ONLY Python code, no markdown fences, no explanation.
            """),
                ),
                ("human", "User question: {question}\nData columns: {columns}"),
            ]
        )

        columns_line = data_csv.split("\n")[0] if data_csv else ""
        chain = prompt | self._llm | StrOutputParser()
        analysis_code = chain.invoke(
            {
                "question": question,
                "columns": columns_line,
            }
        )

        analysis_code = re.sub(r"^```(?:python)?\n?", "", analysis_code.strip())
        analysis_code = re.sub(r"\n?```$", "", analysis_code.strip())

        result = self._sandbox.execute(analysis_code, data_csv=data_csv)
        if result.exit_code == 0:
            return result.stdout.strip()
        return f"Analysis execution failed: {result.stderr[:300]}"

    def _synthesize(
        self,
        question: str,
        data_csv: str,
        analysis: str,
        chart_description: str,
    ) -> str:
        """Combine all outputs into a natural language answer."""
        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    textwrap.dedent("""\
                You are a data analyst presenting findings to a non-technical user.
                Combine the SQL results, analysis, and chart description into a clear,
                concise answer. Use specific numbers from the data. Keep it under
                200 words.
            """),
                ),
                (
                    "human",
                    (
                        "Question: {question}\n\n"
                        "Data (CSV):\n{data_preview}\n\n"
                        "Analysis:\n{analysis}\n\n"
                        "Chart: {chart_description}"
                    ),
                ),
            ]
        )

        lines = data_csv.strip().split("\n")
        preview = "\n".join(lines[:16])

        chain = prompt | self._llm | StrOutputParser()
        return chain.invoke(
            {
                "question": question,
                "data_preview": preview,
                "analysis": analysis or "(no additional analysis performed)",
                "chart_description": chart_description or "(no chart generated)",
            }
        )
