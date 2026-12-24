"""Everything Orbitary starts closes when it closes, for any reason: Quit, a crash, or End task in Task Manager.

Windows "job object": every program the app starts (Qwen4's llama-server, the Image maker, the corner popups, the screen
reader, the hidden Firefox, PowerShell helpers, its own window) is put in one job. The app holds the only handle to it,
and Windows closes every program in the job the moment that handle goes away, which happens when the app's process ends.

Only programs started through subprocess join. Links opened in your normal browser (os.startfile) never do, so your own
Chrome, Gmail tabs, etc. are never closed."""
import contextlib
import ctypes
import ctypes.wintypes as wt
import subprocess
import threading

JOB = None
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateJobObjectW.restype = wt.HANDLE
_k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wt.LPCWSTR]
_k32.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
_k32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]


class _Basic(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wt.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wt.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wt.DWORD), ("SchedulingClass", wt.DWORD)]


class _IO(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOps", "WriteOps", "OtherOps", "ReadBytes", "WriteBytes", "OtherBytes")]


class _Extended(ctypes.Structure):
    _fields_ = [("Basic", _Basic), ("Io", _IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


KILL_ON_JOB_CLOSE = 0x2000
BREAKAWAY_OK = 0x800            # a program started with CREATE_BREAKAWAY_FROM_JOB may leave (Chrome's own sandbox needs it)


def add(handle):
    """Put one started program in the job (its own children follow it in automatically)."""
    if JOB and handle:
        if not _k32.AssignProcessToJobObject(JOB, int(handle)):
            from . import config
            config.log("jobs: couldn't add a program, error", ctypes.get_last_error())


_outside = threading.local()


@contextlib.contextmanager
def outside():
    """Programs started in here (on this thread) keep running after Orbitary closes. Only the updater needs that."""
    _outside.on = True
    try:
        yield
    finally:
        _outside.on = False


def setup():
    """Call once at start. After this, every subprocess.Popen / subprocess.run joins the job."""
    global JOB
    if JOB:
        return
    job = _k32.CreateJobObjectW(None, None)
    info = _Extended()
    info.Basic.LimitFlags = KILL_ON_JOB_CLOSE | BREAKAWAY_OK
    if not job or not _k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):   # 9 = extended limits
        from . import config
        config.log("jobs: couldn't set up, error", ctypes.get_last_error())
        return
    JOB = job
    orig = subprocess.Popen._execute_child

    def execute_child(self, *a, **k):
        orig(self, *a, **k)
        if not getattr(_outside, "on", False):
            add(getattr(self, "_handle", None))
    subprocess.Popen._execute_child = execute_child
