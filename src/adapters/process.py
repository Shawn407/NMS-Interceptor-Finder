"""Windows worker trees, including the child of a venv redirector."""
import os
import subprocess


if os.name=='nt':
    import ctypes as c
    from ctypes.wintypes import BOOL, DWORD, HANDLE

    class _Limits(c.Structure):
        _fields_=[('processTime',c.c_int64),('jobTime',c.c_int64),('flags',DWORD),
                  ('min',c.c_size_t),('max',c.c_size_t),('count',DWORD),
                  ('affinity',c.c_size_t),('priority',DWORD),('schedule',DWORD)]

    class _Extended(c.Structure):
        _fields_=[('basic',_Limits),('io',c.c_uint64*6),('memory',c.c_size_t*4)]

    class _ThreadEntry(c.Structure):
        _fields_=[(name,DWORD) for name in ('size','usage','tid','owner','base','delta','flags')]

    _kernel=c.WinDLL('kernel32',use_last_error=True)

    def _api(name,result,*args):
        fn=getattr(_kernel,name)
        fn.restype=result
        fn.argtypes=list(args)
        return fn

    _new=_api('CreateJobObjectW',HANDLE,c.c_void_p,c.c_wchar_p)
    _set=_api('SetInformationJobObject',BOOL,HANDLE,DWORD,c.c_void_p,DWORD)
    _assign=_api('AssignProcessToJobObject',BOOL,HANDLE,HANDLE)
    _close=_api('CloseHandle',BOOL,HANDLE)
    _snapshot=_api('CreateToolhelp32Snapshot',HANDLE,DWORD,DWORD)
    _first=_api('Thread32First',BOOL,HANDLE,c.POINTER(_ThreadEntry))
    _next=_api('Thread32Next',BOOL,HANDLE,c.POINTER(_ThreadEntry))
    _open=_api('OpenThread',HANDLE,DWORD,BOOL,DWORD)
    _resume=_api('ResumeThread',DWORD,HANDLE)

    def _start_thread(pid):
        # Popen closes the thread handle. Recover only the single suspended
        # entry thread of this newly created child. No child code has run yet.
        snap=_snapshot(4,0)  # TH32CS_SNAPTHREAD
        if snap==c.c_void_p(-1).value:
            raise c.WinError(c.get_last_error())
        try:
            entry=_ThreadEntry(size=c.sizeof(_ThreadEntry))
            ok=_first(snap,c.byref(entry))
            while ok:
                if entry.owner==pid:
                    thread=_open(2,False,entry.tid)  # THREAD_SUSPEND_RESUME
                    if not thread:
                        raise c.WinError(c.get_last_error())
                    try:
                        if _resume(thread)!=1:
                            raise OSError('工作进程初始化失败')
                        return
                    finally:
                        _close(thread)
                ok=_next(snap,c.byref(entry))
            raise OSError('找不到工作进程入口')
        finally:
            _close(snap)


def start(args,root):
    options=dict(cwd=root,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    if os.name!='nt':
        return subprocess.Popen(args,**options)
    # Assign before execution so a fast venv launcher cannot escape the job.
    job=_new(None,None)
    if not job:
        raise c.WinError(c.get_last_error())
    child=None
    try:
        limits=_Extended()
        limits.basic.flags=0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not _set(job,9,c.byref(limits),c.sizeof(limits)):
            raise c.WinError(c.get_last_error())
        child=subprocess.Popen(args,creationflags=subprocess.CREATE_NO_WINDOW|4,**options)
        if not _assign(job,int(child._handle)):
            raise c.WinError(c.get_last_error())
        _start_thread(child.pid)
        child.finder_job=job
        return child
    except BaseException:
        _close(job)
        if child:
            child.kill()
            child.wait()
            child.stdin.close()
            child.stdout.close()
        raise


def stop(child):
    job=getattr(child,'finder_job',None)
    if job:
        _close(job)
        child.finder_job=None
    elif child.poll() is None:
        child.kill()
    child.wait(timeout=5)
    child.stdin.close()
    child.stdout.close()
