"""Background podcast-summary jobs (non-blocking Whisper + summary pipeline)."""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

from pty_runner import PipeProcessRunner


@dataclass
class _PodcastBgJob:
    job_id: str
    feed_id: str
    script: Path
    args: list[str]
    runner: PipeProcessRunner
    started_at: float = field(default_factory=time.time)
    buffer: str = field(default_factory=str)


class BackgroundPodcastManager(QObject):
    """Run process_episode.py in the background without blocking the chat UI."""

    job_started = pyqtSignal(str, str)  # job_id, feed_id
    job_output = pyqtSignal(str, str)  # job_id, chunk
    job_finished = pyqtSignal(str, str, int, str, float)
    # job_id, feed_id, exit_code, output, duration_sec

    def __init__(self, project_root: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._project_root = project_root
        self._jobs: dict[str, _PodcastBgJob] = {}

    def active_count(self) -> int:
        return len(self._jobs)

    def start_job(
        self, job_id: str, feed_id: str, script: Path, args: list[str]
    ) -> bool:
        if job_id in self._jobs or not script.exists():
            return False

        runner = PipeProcessRunner(self)
        job = _PodcastBgJob(
            job_id=job_id,
            feed_id=feed_id,
            script=script,
            args=args,
            runner=runner,
        )
        self._jobs[job_id] = job

        runner.output.connect(lambda chunk, j=job: self._append_output(j, chunk))
        runner.finished.connect(lambda code, j=job: self._on_finished(j, code))

        try:
            runner.start(
                sys.executable,
                [str(script), *args],
                self._project_root,
            )
        except OSError:
            self._jobs.pop(job_id, None)
            runner.deleteLater()
            return False

        self.job_started.emit(job_id, feed_id)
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

    def _append_output(self, job: _PodcastBgJob, chunk: str) -> None:
        if chunk:
            job.buffer += chunk
            self.job_output.emit(job.job_id, chunk)

    def _on_finished(self, job: _PodcastBgJob, exit_code: int) -> None:
        if self._jobs.pop(job.job_id, None) is None:
            return

        duration = time.time() - job.started_at
        self.job_finished.emit(
            job.job_id,
            job.feed_id,
            exit_code,
            job.buffer.strip(),
            duration,
        )
        job.runner.deleteLater()

    @staticmethod
    def make_job_id(feed_id: str) -> str:
        return f"podcast-{feed_id}-{int(time.time())}"
