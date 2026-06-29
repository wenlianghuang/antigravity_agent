"""Background agy jobs for stock summary (non-blocking)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

from pty_runner import PtyProcessRunner


@dataclass
class _BgJob:
    job_id: str
    csv_path: Path
    csv_text: str
    runner: PtyProcessRunner
    started_at: float = field(default_factory=time.time)
    buffer: str = field(default_factory=str)


class BackgroundSummaryManager(QObject):
    """Run agy summarization in the background without blocking the chat UI."""

    job_started = pyqtSignal(str, str)  # job_id, csv_name
    job_finished = pyqtSignal(str, int, str, object, str, float)
    # job_id, exit_code, text, csv_path, csv_text, duration_sec

    def __init__(self, agy_bin_resolver, project_root: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._resolve_agy_bin = agy_bin_resolver
        self._project_root = project_root
        self._jobs: dict[str, _BgJob] = {}

    def active_count(self) -> int:
        return len(self._jobs)

    def start_job(
        self,
        job_id: str,
        prompt: str,
        csv_path: Path,
        csv_text: str,
    ) -> bool:
        if job_id in self._jobs:
            return False

        try:
            agy_bin = self._resolve_agy_bin()
        except FileNotFoundError:
            return False

        runner = PtyProcessRunner(self)
        job = _BgJob(
            job_id=job_id,
            csv_path=csv_path,
            csv_text=csv_text,
            runner=runner,
        )
        self._jobs[job_id] = job

        args = [
            "-p",
            prompt,
            "--dangerously-skip-permissions",
            "--print-timeout",
            "15m",
        ]

        runner.output.connect(lambda chunk, j=job: self._append_output(j, chunk))
        runner.finished.connect(lambda code, j=job: self._on_finished(j, code))

        try:
            runner.start(agy_bin, args, self._project_root)
        except OSError:
            self._jobs.pop(job_id, None)
            runner.deleteLater()
            return False

        self.job_started.emit(job_id, csv_path.name)
        return True

    def cancel_job(self, job_id: str) -> bool:
        job = self._jobs.get(job_id)
        if job is None:
            return False
        job.runner.kill()
        return True

    def cancel_all(self) -> int:
        job_ids = list(self._jobs)
        for job_id in job_ids:
            self.cancel_job(job_id)
        return len(job_ids)

    def _append_output(self, job: _BgJob, chunk: str) -> None:
        if chunk:
            job.buffer += chunk

    def _on_finished(self, job: _BgJob, exit_code: int) -> None:
        if self._jobs.pop(job.job_id, None) is None:
            return

        duration = time.time() - job.started_at
        self.job_finished.emit(
            job.job_id,
            exit_code,
            job.buffer.strip(),
            job.csv_path,
            job.csv_text,
            duration,
        )
        job.runner.deleteLater()

    @staticmethod
    def make_job_id(csv_path: Path) -> str:
        return f"{csv_path.stem}-{int(time.time())}"
