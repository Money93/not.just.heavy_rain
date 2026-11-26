"""Windows Explorer PNG/WebP drop support, including Unicode paths and Tk 9."""
import sys

def enable(window,callback):
    if sys.platform!='win32':
        return None  # The file-selection button remains available on other platforms.
    import ctypes as c
    from ctypes import wintypes as w
    user=c.WinDLL('user32',use_last_error=True); shell=c.WinDLL('shell32',use_last_error=True)
    user.GetAncestor.argtypes=[w.HWND,w.UINT]; user.GetAncestor.restype=w.HWND
    window.update_idletasks(); hwnd=user.GetAncestor(window.winfo_id(),2)
    LRESULT=c.c_ssize_t; WPARAM=c.c_size_t; LPARAM=c.c_ssize_t
    procedure=c.WINFUNCTYPE(LRESULT,w.HWND,w.UINT,WPARAM,LPARAM)
    user.SetWindowLongPtrW.argtypes=[w.HWND,c.c_int,c.c_void_p]; user.SetWindowLongPtrW.restype=c.c_void_p
    user.CallWindowProcW.argtypes=[c.c_void_p,w.HWND,w.UINT,WPARAM,LPARAM]; user.CallWindowProcW.restype=LRESULT
    shell.DragAcceptFiles.argtypes=[w.HWND,w.BOOL]
    shell.DragQueryFileW.argtypes=[w.HANDLE,w.UINT,w.LPWSTR,w.UINT]; shell.DragQueryFileW.restype=w.UINT
    shell.DragFinish.argtypes=[w.HANDLE]
    previous=[None]
    @procedure
    def handler(handle,message,wp,lp):
        if message==0x233:
            paths=[]
            try:
                for i in range(shell.DragQueryFileW(wp,0xffffffff,None,0)):
                    length=shell.DragQueryFileW(wp,i,None,0); buf=c.create_unicode_buffer(length+1)
                    shell.DragQueryFileW(wp,i,buf,length+1); paths.append(buf.value)
            finally: shell.DragFinish(wp)
            window.after_idle(lambda:callback(paths))
            return 0
        return user.CallWindowProcW(previous[0],handle,message,wp,lp)
    previous[0]=user.SetWindowLongPtrW(hwnd,-4,c.cast(handler,c.c_void_p))
    if not previous[0]: raise c.WinError(c.get_last_error())
    shell.DragAcceptFiles(hwnd,True)
    def cleanup():
        shell.DragAcceptFiles(hwnd,False); user.SetWindowLongPtrW(hwnd,-4,previous[0])
    # Keep callback and old WndProc alive for the entire window lifetime.
    return dict(cleanup=cleanup,handler=handler,hwnd=hwnd)
