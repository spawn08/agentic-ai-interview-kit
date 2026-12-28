"""main.py -- CLI entry point for the code assistant agent."""

from __future__ import annotations

import argparse
import logging
import sys

from agent import CodeAssistant


def main() -> None:
    parser = argparse.ArgumentParser(
        description="AI Code Assistant -- indexes a repo, plans changes, edits, and tests."
    )
    parser.add_argument(
        "--repo",
        required=True,
        help="Path to the git repository to work with.",
    )
    parser.add_argument(
        "--task",
        required=True,
        help="Natural language description of the coding task.",
    )
    parser.add_argument(
        "--test-command",
        default="pytest",
        help="Command to run tests (default: pytest).",
    )
    parser.add_argument(
        "--index-path",
        default=".code_assistant_index",
        help="Path for the ChromaDB index (default: .code_assistant_index).",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose logging.",
    )
    args = parser.parse_args()

    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    assistant = CodeAssistant(
        repo_path=args.repo,
        test_command=args.test_command,
        chroma_path=args.index_path,
    )

    try:
        result = assistant.run(args.task)
    except Exception as exc:
        sys.exit(f"Run aborted: {exc}. Inspect the working directory.")

    print("\n" + "=" * 60)
    if result["success"]:
        print(f"Done! {len(result['files_modified'])} file(s) modified.")
        for f in result["files_modified"]:
            print(f"  - {f}")
        print(f"Tests passed after {result['iterations']} iteration(s).")
    else:
        print("Failed to complete the task.")
        print(f"Ran {result['iterations']} test iteration(s).")
        print(result["test_output"][-1000:])
        sys.exit(1)


if __name__ == "__main__":
    main()
