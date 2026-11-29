"""Agrupa el proceso de un trabajo y todos sus descendientes.

En Windows se usa un Job Object con JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: si el servicio
muere (Electron lo termina, se cuelga, etc.) Windows cierra el handle y mata el árbol
completo, incluidos los subprocesos que lancen los motores. Sin esto, un entrenamiento
quedaría huérfano consumiendo CPU/GPU. En otros sistemas se termina solo el proceso hijo.
"""

from __future__ import annotations

import logging
import sys

logger = logging.getLogger("voicelab.jobs")

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )]

    class _BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimits),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
    _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
    _PROCESS_SET_QUOTA = 0x0100
    _PROCESS_TERMINATE = 0x0001

    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    _kernel32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    _kernel32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


class ProcessGroup:
    def __init__(self) -> None:
        self._job = None
        self._process = None
        if sys.platform != "win32":
            return
        job = _kernel32.CreateJobObjectW(None, None)
        if not job:
            logger.error("No se pudo crear el Job Object (error %s)", ctypes.get_last_error())
            return
        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not _kernel32.SetInformationJobObject(
            job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits), ctypes.sizeof(limits)
        ):
            logger.error("No se pudo configurar el Job Object (error %s)", ctypes.get_last_error())
            _kernel32.CloseHandle(job)
            return
        self._job = job

    @property
    def protects_tree(self) -> bool:
        return self._job is not None

    def add(self, process) -> None:
        """Añade el proceso recién lanzado; sus futuros descendientes heredan el grupo."""
        self._process = process
        if self._job is None:
            return
        handle = _kernel32.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, process.pid)
        if not handle:
            logger.error("No se pudo abrir el proceso %s (error %s)", process.pid, ctypes.get_last_error())
            return
        try:
            if not _kernel32.AssignProcessToJobObject(self._job, handle):
                logger.error("No se pudo agrupar el proceso %s (error %s)", process.pid, ctypes.get_last_error())
        finally:
            _kernel32.CloseHandle(handle)

    def terminate(self) -> None:
        """Termina el proceso del trabajo y todos sus descendientes."""
        if self._job is not None:
            _kernel32.TerminateJobObject(self._job, 1)
        elif self._process is not None:
            self._process.terminate()

    def close(self) -> None:
        """Libera el grupo. Con KILL_ON_JOB_CLOSE, cualquier descendiente rezagado muere."""
        if self._job is not None:
            _kernel32.CloseHandle(self._job)
            self._job = None
