# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
Kill a process and everything it started, on Windows, without ``taskkill``.

``taskkill /T /F`` does it too, but it is a program of its own that asks the
system about every process there is: 1.45 s measured with 759 processes open
and 2.1 to 2.8 s with about 1400, against 0.05 s for one snapshot of the
process table and a ``TerminateProcess``. A job shorter than that ended by
itself while it was being cancelled (v0.2.40, asked by OGR FEM2D).

What makes it safe to do by hand:

* **A number is not a process.** Windows gives the number of a dead process
  to a new one, and a process keeps naming as its parent a number that may
  be somebody else's by now. So each process is held by a handle before
  anything is decided (a number is not reused while a handle to it is open),
  and it counts as a child only if it was created after its parent and
  before the snapshot that listed it.
* **The table is read before anything is killed**: with the job's process
  gone, whatever its dead children had started could no longer be reached.
* **It is read again until nothing new appears**: a process may start
  another one between the reading and its end.
* **It waits for them to be gone**: ``TerminateProcess`` returns before the
  process has let go of its files, and what follows a cancel deletes them.

Standard library only. The types are set on a ``WinDLL`` of its own, so
they do not reach ``ctypes.windll``'s, which other code shares.

Author: Samuel Sáez López
"""
from __future__ import annotations

import time
from typing import Optional

#: How long to wait, in all, for the killed processes to be gone.
WAIT_S = 5.0

#: How many times the process table is read at most.
MAX_ROUNDS = 10

_SNAP_PROCESS = 0x00000002
_ACCESS = 0x00000001 | 0x00001000 | 0x00100000  # terminate, query, wait
_WAIT_OBJECT_0 = 0


def _kernel32():
    """The calls used here, typed, and the structure of a table entry."""
    import ctypes
    from ctypes import wintypes as w

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", w.DWORD),
                    ("cntUsage", w.DWORD),
                    ("th32ProcessID", w.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", w.DWORD),
                    ("cntThreads", w.DWORD),
                    ("th32ParentProcessID", w.DWORD),
                    ("pcPriClassBase", w.LONG),
                    ("dwFlags", w.DWORD),
                    ("szExeFile", w.WCHAR * 260)]

    k = ctypes.WinDLL("kernel32")
    ft = ctypes.POINTER(w.FILETIME)
    entry = ctypes.POINTER(PROCESSENTRY32W)
    for name, restype, argtypes in (
            ("CreateToolhelp32Snapshot", w.HANDLE, [w.DWORD, w.DWORD]),
            ("Process32FirstW", w.BOOL, [w.HANDLE, entry]),
            ("Process32NextW", w.BOOL, [w.HANDLE, entry]),
            ("OpenProcess", w.HANDLE, [w.DWORD, w.BOOL, w.DWORD]),
            ("GetProcessTimes", w.BOOL, [w.HANDLE, ft, ft, ft, ft]),
            ("GetSystemTimePreciseAsFileTime", None, [ft]),
            ("TerminateProcess", w.BOOL, [w.HANDLE, w.UINT]),
            ("WaitForSingleObject", w.DWORD, [w.HANDLE, w.DWORD]),
            ("CloseHandle", w.BOOL, [w.HANDLE])):
        call = getattr(k, name)
        call.restype, call.argtypes = restype, argtypes
    return k, PROCESSENTRY32W


def _ticks(filetime) -> int:
    return (filetime.dwHighDateTime << 32) | filetime.dwLowDateTime


def _now(k) -> int:
    """The system's time, in the units of a process's creation time."""
    from ctypes import byref, wintypes
    t = wintypes.FILETIME()
    k.GetSystemTimePreciseAsFileTime(byref(t))
    return _ticks(t)


def _created(k, handle) -> Optional[int]:
    from ctypes import byref, wintypes
    t = [wintypes.FILETIME() for _ in range(4)]
    if not k.GetProcessTimes(handle, *(byref(x) for x in t)):
        return None
    return _ticks(t[0])


def _children(k, entry_type) -> Optional[dict]:
    """``{parent number: [numbers]}`` of every process there is now; None
    when the table cannot be read."""
    from ctypes import byref, c_void_p, sizeof
    snap = k.CreateToolhelp32Snapshot(_SNAP_PROCESS, 0)
    if snap is None or snap == c_void_p(-1).value:
        return None
    try:
        e = entry_type()
        e.dwSize = sizeof(entry_type)
        out: dict = {}
        more = k.Process32FirstW(snap, byref(e))
        if not more:
            return None
        while more:
            out.setdefault(e.th32ParentProcessID, []).append(e.th32ProcessID)
            more = k.Process32NextW(snap, byref(e))
        return out
    finally:
        k.CloseHandle(snap)


def is_child(created: int, parent_created: int, listed: int) -> bool:
    """Whether a process whose entry names a parent is really its child:
    created after it (else the parent it names was an earlier process with
    that number) and not after the table was asked for (else it is a later
    process with the number of the one listed)."""
    return parent_created <= created <= listed


def kill_tree(pid: int, wait_s: float = WAIT_S) -> bool:
    """Kill ``pid`` and everything it started, and wait until they are gone.

    False when ``pid`` could not be killed this way (it cannot be opened,
    the table cannot be read, it is still there after ``wait_s``): the
    caller has another way."""
    k, entry_type = _kernel32()
    held: dict = {}                     # number -> (handle, creation time)
    try:
        root = k.OpenProcess(_ACCESS, False, pid)
        if not root:
            return False
        held[pid] = (root, None)
        born = _created(k, root)
        if born is None:
            return False
        held[pid] = (root, born)
        killed: list = []
        for _ in range(MAX_ROUNDS):
            listed = _now(k)
            children = _children(k, entry_type)
            if children is None:
                if not killed:
                    return False
                break
            # from the job's process down, so that it is the first to stop
            queue = list(held)
            for parent in queue:
                for number in children.get(parent, ()):
                    if number in held or number == 0:
                        continue
                    handle = k.OpenProcess(_ACCESS, False, number)
                    if not handle:
                        continue
                    created = _created(k, handle)
                    if created is None or not is_child(
                            created, held[parent][1], listed):
                        k.CloseHandle(handle)
                        continue
                    held[number] = (handle, created)
                    queue.append(number)
            new = [n for n in held if n not in killed]
            if not new:
                break
            for number in new:
                k.TerminateProcess(held[number][0], 1)
                killed.append(number)
        deadline = time.monotonic() + max(0.0, wait_s)
        for handle, _created_at in held.values():
            left = max(0.0, deadline - time.monotonic())
            k.WaitForSingleObject(handle, int(left * 1000))
        return k.WaitForSingleObject(root, 0) == _WAIT_OBJECT_0
    finally:
        for handle, _created_at in held.values():
            k.CloseHandle(handle)
