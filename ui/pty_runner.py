"""Run subprocesses with a pseudo-terminal so CLI tools behave like in a real shell."""

from __future__ import annotations

import os
import pty
import signal
import struct
import subprocess
import termios
import fcntl
from pathlib import Path

from PyQt6.QtCore import QObject, QSocketNotifier, QTimer, pyqtSignal

from utf8_stream import Utf8StreamDecoder


def _set_winsize(fd: int, rows: int = 24, cols: int = 80) -> None:
    winsize = struct.pack("HHHH", rows, cols, 0, 0)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)


class PtyProcessRunner(QObject):
    """Launch a program on a PTY and stream decoded stdout via Qt signals."""

    output = pyqtSignal(str)
    finished = pyqtSignal(int)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._proc: subprocess.Popen[bytes] | None = None
        self._master_fd: int | None = None
        self._read_notifier: QSocketNotifier | None = None
        self._poll_timer: QTimer | None = None
        self._finished_emitted = False
        self._utf8_decoder = Utf8StreamDecoder()

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(
        self,
        program: str,
        arguments: list[str],
        cwd: Path,
        *,
        env: dict[str, str] | None = None,
    ) -> None:
        if self.is_running():
            return

        self._finished_emitted = False
        self._utf8_decoder.reset()
        master_fd, slave_fd = pty.openpty()
        _set_winsize(slave_fd)

        run_env = dict(env if env is not None else os.environ)
        run_env.setdefault("TERM", "xterm-256color")
        run_env.setdefault("COLORTERM", "truecolor")
        run_env.setdefault("LANG", "en_US.UTF-8")
        run_env.setdefault("LC_ALL", "en_US.UTF-8")

        try:
            self._proc = subprocess.Popen(
                [program, *arguments],
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                cwd=str(cwd),
                env=run_env,
                close_fds=True,
                start_new_session=True,
            )
        except Exception:
            os.close(master_fd)
            os.close(slave_fd)
            raise

        os.close(slave_fd)
        self._master_fd = master_fd

        self._read_notifier = QSocketNotifier(
            master_fd, QSocketNotifier.Type.Read, self
        )
        self._read_notifier.activated.connect(self._read_available)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(100)
        self._poll_timer.timeout.connect(self._check_exit)
        self._poll_timer.start()

    def _read_available(self) -> None:
        if self._master_fd is None:
            return
        try:
            data = os.read(self._master_fd, 8192)
        except OSError:
            self._check_exit()
            return

        if data:
            self._emit_decoded(data)
        else:
            self._check_exit()

    def _emit_decoded(self, data: bytes, *, final: bool = False) -> None:
        text = self._utf8_decoder.decode(data, final=final)
        if text:
            self.output.emit(text)

    def _drain_master(self) -> None:
        if self._master_fd is None:
            return
        while True:
            try:
                data = os.read(self._master_fd, 8192)
            except OSError:
                break
            if not data:
                break
            self._emit_decoded(data)
        self._emit_decoded(b"", final=True)

    def _check_exit(self) -> None:
        if self._proc is None or self._finished_emitted:
            return
        if self._proc.poll() is None:
            return

        self._drain_master()
        exit_code = self._proc.returncode if self._proc.returncode is not None else 1
        self._cleanup()
        self._finished_emitted = True
        self.finished.emit(exit_code)

    def _cleanup(self) -> None:
        if self._read_notifier is not None:
            self._read_notifier.setEnabled(False)
            self._read_notifier = None
        if self._poll_timer is not None:
            self._poll_timer.stop()
            self._poll_timer = None
        if self._master_fd is not None:
            try:
                os.close(self._master_fd)
            except OSError:
                pass
            self._master_fd = None
        self._proc = None

    def kill(self) -> None:
        if not self.is_running() or self._proc is None:
            return
        pid = self._proc.pid
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            self._proc.terminate()
        QTimer.singleShot(2000, self._force_kill)

    def _force_kill(self) -> None:
        if not self.is_running() or self._proc is None:
            return
        pid = self._proc.pid
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            self._proc.kill()


class PipeProcessRunner(QObject):
    """Run a non-interactive program with piped stdout (for simple scripts)."""

    output = pyqtSignal(str)
    finished = pyqtSignal(int)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._proc: subprocess.Popen[bytes] | None = None
        self._read_notifier: QSocketNotifier | None = None
        self._poll_timer: QTimer | None = None
        self._finished_emitted = False
        self._utf8_decoder = Utf8StreamDecoder()

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(
        self,
        program: str,
        arguments: list[str],
        cwd: Path,
        *,
        env: dict[str, str] | None = None,
    ) -> None:
        if self.is_running():
            return

        self._finished_emitted = False
        self._utf8_decoder.reset()
        run_env = dict(env if env is not None else os.environ)
        run_env.setdefault("LANG", "en_US.UTF-8")
        run_env.setdefault("LC_ALL", "en_US.UTF-8")
        self._proc = subprocess.Popen(
            [program, *arguments],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=str(cwd),
            env=run_env,
            bufsize=0,
        )
        if self._proc.stdout is None:
            raise RuntimeError("failed to open stdout pipe")

        self._read_notifier = QSocketNotifier(
            self._proc.stdout.fileno(), QSocketNotifier.Type.Read, self
        )
        self._read_notifier.activated.connect(self._read_available)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(100)
        self._poll_timer.timeout.connect(self._check_exit)
        self._poll_timer.start()

    def _read_pipe_chunk(self) -> bytes:
        if self._proc is None or self._proc.stdout is None:
            return b""
        try:
            return os.read(self._proc.stdout.fileno(), 8192)
        except OSError:
            return b""

    def _emit_decoded_pipe(self, data: bytes, *, final: bool = False) -> None:
        text = self._utf8_decoder.decode(data, final=final)
        if text:
            self.output.emit(text)

    def _read_available(self) -> None:
        if self._proc is None or self._proc.stdout is None:
            return
        data = self._read_pipe_chunk()
        if data:
            self._emit_decoded_pipe(data)
        else:
            self._check_exit()

    def _drain_stdout(self) -> None:
        if self._proc is None or self._proc.stdout is None:
            return
        while True:
            data = self._read_pipe_chunk()
            if not data:
                break
            self._emit_decoded_pipe(data)
        self._emit_decoded_pipe(b"", final=True)

    def _check_exit(self) -> None:
        if self._proc is None or self._finished_emitted:
            return
        if self._proc.poll() is None:
            return

        self._drain_stdout()
        exit_code = self._proc.returncode if self._proc.returncode is not None else 1
        self._cleanup()
        self._finished_emitted = True
        self.finished.emit(exit_code)

    def _cleanup(self) -> None:
        if self._read_notifier is not None:
            self._read_notifier.setEnabled(False)
            self._read_notifier = None
        if self._poll_timer is not None:
            self._poll_timer.stop()
            self._poll_timer = None
        if self._proc is not None and self._proc.stdout is not None:
            try:
                self._proc.stdout.close()
            except OSError:
                pass
        self._proc = None

    def kill(self) -> None:
        if not self.is_running() or self._proc is None:
            return
        self._proc.terminate()
        QTimer.singleShot(2000, self._force_kill)

    def _force_kill(self) -> None:
        if self.is_running() and self._proc is not None:
            self._proc.kill()
