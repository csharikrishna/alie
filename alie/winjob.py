"""Windows-only containment for the *llama-swap service*, not individual models.
Requires pywin32. Child starts suspended and is assigned before resuming.
No production approval; native Windows execution must be qualified.
"""
import os,time,subprocess
import psutil
from .common import ContractError


def runtime_environment(source, cwd, gpu_uuid=None):
    """Minimal inherited environment for a verified native runtime, not a sandbox."""
    import re
    allowed={'SYSTEMROOT','WINDIR','SYSTEMDRIVE','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','LANG','LC_ALL','COMSPEC'}
    env={k:v for k,v in source.items() if k.upper() in allowed}
    root=next((v for k,v in env.items() if k.upper()=='SYSTEMROOT'),r'C:\Windows')
    env['PATH']=os.pathsep.join([str(cwd),os.path.join(root,'System32'),root])
    if gpu_uuid is not None:
        if not re.fullmatch(r'GPU-[0-9a-fA-F-]{36}',gpu_uuid):raise ContractError('invalid NVIDIA GPU UUID')
        env['CUDA_VISIBLE_DEVICES']=gpu_uuid
    return env

class WindowsJob:
    def __init__(self):
        if os.name!='nt':raise ContractError('Windows job requires native Windows')
        import win32api,win32event,win32job,win32process,win32con,winerror
        self.api=win32api;self.event=win32event;self.jobapi=win32job;self.proc=win32process;self.con=win32con
        self.mutex=win32event.CreateMutex(None,False,r'Global\ALIE-RTX3060-Exclusive-Lab-v1')
        outcome=win32event.WaitForSingleObject(self.mutex,0)
        if outcome!=win32event.WAIT_OBJECT_0:
            # Abandoned mutex is acquired but previous crash requires human reconciliation.
            if outcome==win32event.WAIT_ABANDONED:win32event.ReleaseMutex(self.mutex)
            self.mutex.Close();raise ContractError('host lease unavailable or abandoned')
        self.job=None;self.process=None;self.expected={}
        try:
            self.job=win32job.CreateJobObject(None,'')
            info=win32job.QueryInformationJobObject(self.job,win32job.JobObjectExtendedLimitInformation)
            info['BasicLimitInformation']['LimitFlags']=win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(self.job,win32job.JobObjectExtendedLimitInformation,info)
        except BaseException:
            self.close();raise
    def start(self,argv,cwd,gpu_uuid=None):
        if self.process is not None:raise ContractError('service already started')
        env=runtime_environment(os.environ,cwd,gpu_uuid)
        hp,ht,pid,tid=self.proc.CreateProcess(str(argv[0]),subprocess.list2cmdline([str(x) for x in argv]),None,None,False,self.con.CREATE_SUSPENDED|self.con.CREATE_NO_WINDOW,env,str(cwd),self.proc.STARTUPINFO())
        try:
            self.jobapi.AssignProcessToJobObject(self.job,hp)
            if not self.jobapi.IsProcessInJob(hp,self.job):raise ContractError('job assignment failed')
            self.proc.ResumeThread(ht);self.process=hp
        except BaseException:
            self.proc.TerminateProcess(hp,1);hp.Close();raise
        finally:ht.Close()
    def owns_listener(self,port):
        try:
            matches=[c for c in psutil.net_connections(kind='tcp') if c.status==psutil.CONN_LISTEN and c.laddr.port==port]
            if len(matches)!=1 or matches[0].laddr.ip!='127.0.0.1' or not matches[0].pid:return False
            expected=self.expected.get(port)
            if expected is not None and os.path.normcase(os.path.realpath(psutil.Process(matches[0].pid).exe()))!=os.path.normcase(os.path.realpath(expected)):return False
            handle=self.api.OpenProcess(0x1000,False,matches[0].pid)
            try:return bool(self.jobapi.IsProcessInJob(handle,self.job))
            finally:handle.Close()
        except Exception:return False
    def _worker_pids(self):
        conhost=os.path.normcase(os.path.realpath(os.path.join(os.environ.get('SystemRoot',r'C:\Windows'),'System32','conhost.exe')))
        job_pids=list(self.jobapi.QueryInformationJobObject(self.job,self.jobapi.JobObjectBasicProcessIdList))
        job_set=set(job_pids)
        procs={}; exes={}
        for pid in job_pids:
            try:
                p=psutil.Process(pid)
                procs[pid]=p
                exes[pid]=os.path.normcase(os.path.realpath(p.exe()))
            except (psutil.Error,OSError):
                pass
        pids=[]
        for pid in job_pids:
            p=procs.get(pid)
            exe=exes.get(pid)
            if p is not None and exe==conhost:
                try:
                    ppid=p.ppid()
                    parent=procs.get(ppid)
                    if (ppid in job_set and ppid!=pid and parent is not None
                            and exes.get(ppid)!=conhost
                            and p.create_time()>=parent.create_time()):
                        continue
                except (psutil.Error,OSError):
                    pass
            pids.append(pid)
        return pids
    def only_manager(self):
        # Check the job process count, manager identity and absence of any
        # listener on the native port. No trusting a status flag alone.
        try:
            return (len(self._worker_pids())==1 and self.owns_listener(8091)
                    and not any(c.status==psutil.CONN_LISTEN and c.laddr.port==8101 for c in psutil.net_connections(kind='tcp')))
        except Exception:return False
    def manager_and_runtime(self):
        try:
            return len(self._worker_pids())==2 and self.owns_listener(8091) and self.owns_listener(8101)
        except Exception:return False
    def stop(self):
        if self.job is None:return False
        try:
            self.jobapi.TerminateJobObject(self.job,1)
            end=time.monotonic()+10
            while time.monotonic()<end:
                info=self.jobapi.QueryInformationJobObject(self.job,self.jobapi.JobObjectBasicAccountingInformation)
                if info['ActiveProcesses']==0:return True
                time.sleep(.1)
        except Exception:pass
        return False
    def close(self):
        if self.job is not None:self.job.Close();self.job=None
        if self.process is not None:self.process.Close();self.process=None
        self.event.ReleaseMutex(self.mutex);self.mutex.Close()
