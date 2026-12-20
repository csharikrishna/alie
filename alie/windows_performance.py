"""System-wide commit accounting for diagnostics; admission remains unchanged."""
import platform
import ctypes
from .profiles import integer
from .common import ContractError


def commit_bytes(total_pages,limit_pages,peak_pages,page_size):
    page=integer(page_size,1,2**20)
    limit=integer(limit_pages,1,(2**63-1)//page)
    total=integer(total_pages,0,limit)
    peak=integer(peak_pages,total,(2**63-1)//page) # peak can exceed current limit after pagefile shrink
    return {'committed_bytes':total*page,'commit_limit_bytes':limit*page,'commit_peak_since_boot_bytes':peak*page,
            'commit_available_bytes':(limit-total)*page,'page_size_bytes':page,'source':'GetPerformanceInfo','state':'measured'}


def system_commit():
    empty={'committed_bytes':None,'commit_limit_bytes':None,'commit_peak_since_boot_bytes':None,'commit_available_bytes':None,'page_size_bytes':None,'source':'GetPerformanceInfo','state':'unsupported' if platform.system()!='Windows' else 'unavailable'}
    if platform.system()!='Windows':return empty
    from ctypes import wintypes
    class PerformanceInformation(ctypes.Structure):
        _fields_=[('cb',wintypes.DWORD)]+[(name,ctypes.c_size_t) for name in ('CommitTotal','CommitLimit','CommitPeak','PhysicalTotal','PhysicalAvailable','SystemCache','KernelTotal','KernelPaged','KernelNonpaged','PageSize')]+[(name,wintypes.DWORD) for name in ('HandleCount','ProcessCount','ThreadCount')]
    try:
        fn=ctypes.WinDLL('psapi.dll',use_last_error=True).GetPerformanceInfo
        fn.argtypes=[ctypes.POINTER(PerformanceInformation),wintypes.DWORD];fn.restype=wintypes.BOOL
        data=PerformanceInformation();data.cb=ctypes.sizeof(data)
        if not fn(ctypes.byref(data),data.cb):return empty
        return commit_bytes(data.CommitTotal,data.CommitLimit,data.CommitPeak,data.PageSize)
    except (OSError,AttributeError,ValueError,OverflowError):return empty
