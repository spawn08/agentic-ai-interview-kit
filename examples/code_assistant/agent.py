"""agent.py -- The core agent loop: plan, edit, test, fix."""

from __future__ import annotations

import json
import logging
import os
import shlex
import subprocess
from dataclasses import dataclass

from config import MAX_FIX_ITERATIONS, OPENAI_API_KEY, OPENAI_MODEL
from context_builder import ContextBuilder
from file_editor import EditOperation, FileEditor
from indexer import RepoIndexer
from openai import OpenAI

logger = logging.getLogger(__name__)
client = OpenAI(api_key=OPENAI_API_KEY)


@dataclass
class PlannedChange:
    """A single planned file change produced by the Planner."""

    file_path: str
    action: str  # "modify" or "create"
    description: str
    search: str = ""  # For modify: text to find
    replace: str = ""  # For modify: replacement text
    content: str = ""  # For create: full file content


def _call_llm(system: str, user: str) -> str:
    """Make a chat completion call and return the assistant's response text."""
    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        temperature=0.0,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    return response.choices[0].message.content or ""


def _call_llm_json(system: str, user: str) -> dict | list:
    """Make a chat completion call expecting a JSON response."""
    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        temperature=0.0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    text = response.choices[0].message.content or "{}"
    return json.loads(text)


class CodeAssistant:
    """The main agent: indexes a repo, plans changes, edits files, runs tests.

    The core loop is: plan -> edit -> test -> if fail: analyze + fix -> retest.
    This repeats up to MAX_FIX_ITERATIONS times before giving up.
    """

    def __init__(
        self,
        repo_path: str,
        test_command: str = "pytest",
        chroma_path: str = ".code_assistant_index",
    ):
        self.repo_path = repo_path
        self.test_command = test_command
        self.chroma_path = chroma_path
        self.editor = FileEditor(repo_path=repo_path)
        self.import_graph: dict[str, list[str]] = {}

    def run(self, task: str) -> dict:
        """Main entry point. Accepts a natural language task and executes it.

        Returns a dict with keys: success, files_modified, test_output, iterations.
        """
        # Phase 1: Index the repository.
        try:
            return self._run(task)
        finally:
            # Success clears the snapshots; failures and exceptions restore them.
            self.editor.rollback()

    def _run(self, task: str) -> dict:
        print(f"[Indexing repository: {self.repo_path}]")
        indexer = RepoIndexer(self.repo_path, chroma_path=self.chroma_path)
        stats = indexer.index()
        if not stats["chunks"]:
            raise ValueError("No indexable files; check --repo")
        self.import_graph = indexer.import_graph
        print(f"[Indexed: {stats['files']} files, {stats['symbols']} symbols]")

        # Phase 2: Build context.
        print("[Building context...]")
        ctx_builder = ContextBuilder(
            self.repo_path, self.import_graph, chroma_path=self.chroma_path
        )
        context, selected_files = ctx_builder.build_context(task)
        print(f"[Context: {len(selected_files)} relevant files selected]")

        # Phase 3: Plan changes.
        print("[Planning changes...]")
        plan = self._plan(task, context)
        if not plan:
            print("[Empty plan; no edits or tests performed.]")
            return {
                "success": False,
                "files_modified": [],
                "test_output": "",
                "iterations": 0,
            }
        print(f"[Plan: {len(plan)} file(s) to change]")

        # Phase 4: Edit -> Test -> Fix loop.

        iteration = 0

        self._apply_edits(plan)
        files_modified = [c.file_path for c in plan]
        print(f"[Editing: {', '.join(files_modified)}]")

        while iteration < MAX_FIX_ITERATIONS:
            iteration += 1
            print(f"[Testing (iteration {iteration})...]")
            passed, test_output = self._test()

            if passed:
                print(f"[Tests passed on iteration {iteration}]")
                self.editor.cleanup_backups()
                return {
                    "success": True,
                    "files_modified": files_modified,
                    "test_output": test_output,
                    "iterations": iteration,
                }

            print("[Tests failed. Analyzing errors...]")
            if iteration >= MAX_FIX_ITERATIONS:
                break

            # Analyze the failure and generate a fix.
            fixes = self._analyze_error(test_output, plan, context)
            if not fixes:
                print("[Error analyzer could not produce a fix. Stopping.]")
                break

            print(f"[Applying {len(fixes)} fix(es)...]")
            self._apply_edits(fixes)
            plan.extend(fixes)
            for fix in fixes:
                if fix.file_path not in files_modified:
                    files_modified.append(fix.file_path)

        # All iterations exhausted -- roll back.
        print("[No passing run. Rolling back edits.]")
        return {
            "success": False,
            "files_modified": [],
            "test_output": test_output,
            "iterations": iteration,
        }

    # -- Private methods -------------------------------------------------------

    def _plan(self, task: str, context: str) -> list[PlannedChange]:
        """Ask the LLM to produce a plan: which files to change and how."""
        system = (
            "You are a senior software engineer. Given a task and repository context, "
            "produce a JSON object with a single key 'changes' containing an array. "
            "Each element has: file_path (string), action ('modify' or 'create'), "
            "description (string), and for 'modify': search (exact text to find) and "
            "replace (replacement text). For 'create': content (full file content). "
            "Be precise with search text -- it must match the file exactly. "
            "Make minimal, targeted changes."
        )
        user = f"Task: {task}\n\nRepository context:\n{context}"

        result = _call_llm_json(system, user)
        changes_raw = result.get("changes", []) if isinstance(result, dict) else []

        plan: list[PlannedChange] = []
        for c in changes_raw:
            plan.append(
                PlannedChange(
                    file_path=c.get("file_path", ""),
                    action=c.get("action", "modify"),
                    description=c.get("description", ""),
                    search=c.get("search", ""),
                    replace=c.get("replace", ""),
                    content=c.get("content", ""),
                )
            )
        return plan

    def _apply_edits(self, changes: list[PlannedChange]) -> None:
        """Apply a list of planned changes to the filesystem."""
        print(json.dumps([vars(c) for c in changes], indent=2))
        if input("Approve these changes and run tests? [y/N] ").strip().lower() != "y":
            raise RuntimeError("Changes declined")
        for change in changes:
            if change.action == "create":
                applied = self.editor.create_file(change.file_path, change.content)
            elif change.action == "modify":
                edit = EditOperation(
                    file_path=change.file_path,
                    search=change.search,
                    replace=change.replace,
                )
                applied = self.editor.apply_edit(edit)
            else:
                raise ValueError(f"Unknown action: {change.action}")
            if not applied:
                raise ValueError(f"Edit rejected: {change.file_path}")

    def _test(self) -> tuple[bool, str]:
        """Run the test command and return (passed, output)."""
        try:
            result = subprocess.run(
                shlex.split(self.test_command),
                env={k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"},
                cwd=self.repo_path,
                capture_output=True,
                text=True,
                timeout=120,
            )
            output = result.stdout + "\n" + result.stderr
            passed = result.returncode == 0
            return passed, output.strip()
        except subprocess.TimeoutExpired:
            return False, "Test command timed out after 120 seconds."
        except FileNotFoundError:
            return False, f"Test command not found: {self.test_command}"

    def _analyze_error(
        self,
        test_output: str,
        previous_changes: list[PlannedChange],
        context: str,
    ) -> list[PlannedChange]:
        """Analyze test failures and produce fix changes."""
        changes_summary = "\n".join(f"- {c.file_path}: {c.description}" for c in previous_changes)

        # Read the current content of modified files so the LLM sees the actual state.
        file_contents = ""
        for change in previous_changes:
            try:
                content = self.editor.read_file(change.file_path)
                file_contents += f"\n### {change.file_path}\n```\n{content}\n```\n"
            except OSError:
                pass

        system = (
            "You are a senior software engineer debugging test failures. "
            "Given the test output, the changes that were made, and the current "
            "file contents, produce a JSON object with a 'changes' array containing "
            "fixes. Each fix has: file_path, action ('modify'), description, "
            "search (exact text to find in the current file), replace (fix text). "
            "Only fix what is broken. Be precise with search text."
        )
        user = (
            f"Test output:\n{test_output[-3000:]}\n\n"
            f"Previous changes:\n{changes_summary}\n\n"
            f"Current file contents:\n{file_contents}\n\n"
            f"Repository context:\n{context[:4000]}"
        )

        result = _call_llm_json(system, user)
        fixes_raw = result.get("changes", []) if isinstance(result, dict) else []

        fixes: list[PlannedChange] = []
        for f in fixes_raw:
            fixes.append(
                PlannedChange(
                    file_path=f.get("file_path", ""),
                    action=f.get("action", "modify"),
                    description=f.get("description", ""),
                    search=f.get("search", ""),
                    replace=f.get("replace", ""),
                    content=f.get("content", ""),
                )
            )
        return fixes
