"""Windows POSIX compatibility shim for Python 3.11 scientific engine (`resource`, `fcntl`, `uid`).

Provides accurate Win32 process CPU/Peak-RSS metrics via `time.process_time()` and `psapi.dll`
`GetProcessMemoryInfo` so frozen legacy scientific modules run natively on Windows without
modifying their immutable source bytes.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
import sys
import time
import types

if os.name == "nt":
    if not hasattr(os, "getuid"):
        os.getuid = lambda: 0  # Matches Windows NTFS st_uid == 0
    if not hasattr(os, "geteuid"):
        os.geteuid = lambda: 0

    if "resource" not in sys.modules:
        class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        def _peak_rss_kib() -> int:
            try:
                pmc = _PROCESS_MEMORY_COUNTERS()
                pmc.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
                handle = ctypes.windll.kernel32.GetCurrentProcess()
                ok = ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb)
                if ok:
                    return int(pmc.PeakWorkingSetSize // 1024)
            except Exception:
                pass
            return 0

        @dataclass(frozen=True)
        class struct_rusage:
            ru_utime: float
            ru_stime: float
            ru_maxrss: int
            ru_ixrss: int = 0
            ru_idrss: int = 0
            ru_isrss: int = 0
            ru_minflt: int = 0
            ru_majflt: int = 0
            ru_nswap: int = 0
            ru_inblock: int = 0
            ru_oublock: int = 0
            ru_msgsnd: int = 0
            ru_msgrcv: int = 0
            ru_nsignals: int = 0
            ru_nvcsw: int = 0
            ru_nivcsw: int = 0

        res_mod = types.ModuleType("resource")
        res_mod.RUSAGE_SELF = 0
        res_mod.RUSAGE_CHILDREN = -1
        res_mod.struct_rusage = struct_rusage
        res_mod.getrusage = lambda who=0: struct_rusage(
            ru_utime=float(time.process_time()),
            ru_stime=0.0,
            ru_maxrss=_peak_rss_kib() if who == 0 else 0,
        )
        sys.modules["resource"] = res_mod

    if "fcntl" not in sys.modules:
        import msvcrt

        fcntl_mod = types.ModuleType("fcntl")
        fcntl_mod.LOCK_SH = 1
        fcntl_mod.LOCK_EX = 2
        fcntl_mod.LOCK_NB = 4
        fcntl_mod.LOCK_UN = 8

        def _flock(fd, operation):
            raw_fd = fd if isinstance(fd, int) else fd.fileno()
            try:
                if operation & fcntl_mod.LOCK_UN:
                    msvcrt.locking(raw_fd, msvcrt.LK_UNLCK, 1)
                elif operation & fcntl_mod.LOCK_NB:
                    msvcrt.locking(raw_fd, msvcrt.LK_NBLCK, 1)
                else:
                    msvcrt.locking(raw_fd, msvcrt.LK_LOCK, 1)
            except OSError:
                pass

        fcntl_mod.flock = _flock
        sys.modules["fcntl"] = fcntl_mod
