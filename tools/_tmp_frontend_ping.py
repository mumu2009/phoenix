#!/usr/bin/env python3
import time
import urllib.request
import urllib.error


def timed(url: str, timeout: float) -> None:
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read()
            print(f"{url} status={resp.status} dt={time.perf_counter()-t0:.3f}s bytes={len(body)}")
    except Exception as e:
        print(f"{url} FAIL {type(e).__name__} {e} dt={time.perf_counter()-t0:.3f}s")


if __name__ == "__main__":
    timed("http://127.0.0.1:5080/api/health", 3)
    timed("http://127.0.0.1:5081/api/system/status", 8)
    timed("http://127.0.0.1:5081/api/mission/status", 8)
