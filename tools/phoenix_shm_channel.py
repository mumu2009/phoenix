#!/usr/bin/env python3
"""Named SHM for gateway helper heartbeat; fallback to a file. Never required."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class ShmChannel:
    def __init__(self) -> None:
        self.backend = ""
        self._shm = None
        self._path: Path | None = None
        self._size = 0

    def open(
        self,
        name: str,
        nbytes: int,
        fallback_dir: Path,
        force_fallback: bool = False,
        fallback: str = "file",
    ) -> bool:
        self.close()
        self._size = max(64, int(nbytes))
        if not force_fallback:
            try:
                from multiprocessing import shared_memory

                self._shm = shared_memory.SharedMemory(name=name, create=True, size=self._size)
                self.backend = "shm"
                return True
            except FileExistsError:
                try:
                    from multiprocessing import shared_memory

                    self._shm = shared_memory.SharedMemory(name=name, create=False)
                    self.backend = "shm"
                    self._size = int(self._shm.size)
                    return True
                except Exception:
                    self._shm = None
            except Exception:
                self._shm = None
        if fallback == "none":
            return False
        fallback_dir.mkdir(parents=True, exist_ok=True)
        self._path = fallback_dir / f"{name}.bin"
        if not self._path.exists():
            self._path.write_bytes(b"\x00" * self._size)
        self.backend = "file"
        return True

    def write(self, payload: str | bytes) -> bool:
        data = payload.encode("utf-8") if isinstance(payload, str) else payload
        header = b"PHXOPT1" + len(data).to_bytes(4, "little")
        blob = header + data
        if len(blob) > self._size:
            blob = blob[: self._size]
        try:
            if self.backend == "shm" and self._shm is not None:
                self._shm.buf[: len(blob)] = blob
                return True
            if self.backend == "file" and self._path is not None:
                self._path.write_bytes(blob)
                return True
        except Exception:
            return False
        return False

    def read(self) -> str:
        raw = b""
        if self.backend == "shm" and self._shm is not None:
            raw = bytes(self._shm.buf[: self._size])
        elif self.backend == "file" and self._path is not None:
            raw = self._path.read_bytes()
        if len(raw) < 11 or raw[:7] != b"PHXOPT1":
            return ""
        n = int.from_bytes(raw[7:11], "little")
        return raw[11 : 11 + n].decode("utf-8", errors="replace")

    def close(self, unlink: bool = False) -> None:
        if self._shm is not None:
            try:
                self._shm.close()
                if unlink:
                    self._shm.unlink()
            except Exception:
                pass
            self._shm = None
        self.backend = ""


def heartbeat_payload(observed: list[dict[str, Any]]) -> str:
    return json.dumps({"probe": "pid_or_listen", "llamaHealth": "do_not_curl_/health", "services": observed})
