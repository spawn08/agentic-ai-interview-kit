from __future__ import annotations

import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .config import SANDBOX_MEMORY_LIMIT, SANDBOX_TIMEOUT_SECONDS


@dataclass
class SandboxResult:
    """Result from a sandboxed Python execution."""

    stdout: str = ""
    stderr: str = ""
    files: dict[str, bytes] = field(default_factory=dict)
    timed_out: bool = False
    exit_code: int = 0


class PythonSandbox:
    """Execute untrusted Python code in an isolated environment."""

    DOCKER_IMAGE = "analysis-demo:local"

    def __init__(
        self,
        timeout: int = SANDBOX_TIMEOUT_SECONDS,
        memory_limit: str = SANDBOX_MEMORY_LIMIT,
    ) -> None:
        self._timeout = timeout
        self._memory_limit = memory_limit
        self._docker_available = self._check_docker()

    @staticmethod
    def _check_docker() -> bool:
        """Return True if the Docker daemon is reachable."""
        try:
            result = subprocess.run(
                ["docker", "info"],
                capture_output=True,
                timeout=5,
            )
            return result.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False

    def execute(self, code: str, data_csv: Optional[str] = None) -> SandboxResult:
        """Run Python code and return stdout, stderr, and generated files."""
        if self._docker_available:
            return self._execute_docker(code, data_csv)
        return SandboxResult(stderr="Docker unavailable; execution skipped.", exit_code=125)

    def _execute_docker(self, code: str, data_csv: Optional[str]) -> SandboxResult:
        """Run code in an ephemeral Docker container."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)

            # Write the script
            (tmppath / "script.py").write_text(code, encoding="utf-8")

            # Write data if provided
            if data_csv:
                (tmppath / "data.csv").write_text(data_csv, encoding="utf-8", newline="")

            # Create output directory inside the mount
            (tmppath / "output").mkdir()

            name = f"analysis-{uuid.uuid4().hex}"

            cmd = [
                "docker",
                "run",
                "--rm",
                "--name",
                name,
                "--pull=never",
                "--network",
                "none",
                "--memory",
                self._memory_limit,
                "--cpus",
                "1.0",
                "--pids-limit",
                "64",
                "--read-only",
                "--tmpfs",
                "/tmp:size=64m",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "-v",
                f"{tmppath}:/workspace:ro",
                "-v",
                f"{tmppath / 'output'}:/workspace/output:rw",
                "-w",
                "/workspace",
                self.DOCKER_IMAGE,
                "python",
                "script.py",
            ]

            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=self._timeout,
                )
                # Collect generated files from the output directory
                generated_files: dict[str, bytes] = {}
                chart = tmppath / "output" / "chart.html"
                if (
                    not chart.is_symlink()
                    and chart.is_file()
                    and 0 < chart.stat().st_size <= 10_000_000
                ):
                    generated_files[chart.name] = chart.read_bytes()

                return SandboxResult(
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                    files=generated_files,
                    exit_code=proc.returncode,
                )
            except subprocess.TimeoutExpired:
                subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=10)
                return SandboxResult(
                    stderr="Execution timed out.",
                    timed_out=True,
                    exit_code=124,
                )
