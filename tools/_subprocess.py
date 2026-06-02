"""Shared subprocess helper."""

from __future__ import annotations

import locale
import subprocess
from typing import Sequence

SHELL_ENCODING = locale.getpreferredencoding(False)


def run(cmd: Sequence[str] | str, *, timeout: int = 60, shell: bool = False, cwd: str | None = None) -> str:
    try:
        proc = subprocess.run(cmd, shell=shell, cwd=cwd, capture_output=True, text=True, timeout=timeout, encoding=SHELL_ENCODING, errors="replace")
    except FileNotFoundError as e:
        return f"[Error] Command not found: {e}"
    except subprocess.TimeoutExpired:
        return f"[Error] Command timed out after {timeout}s"
    except Exception as e:
        return f"[Error] {type(e).__name__}: {e}"

    parts: list[str] = []
    if proc.stdout:
        parts.append(f"[stdout]\n{proc.stdout.rstrip()}")
    if proc.stderr:
        parts.append(f"[stderr]\n{proc.stderr.rstrip()}")
    parts.append(f"[exit_code] {proc.returncode}")
    return "\n".join(parts)
