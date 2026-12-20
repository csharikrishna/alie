"""SQLite contract ledger. Prototype control-plane only; no runtime lifecycle mutation.
A DB is a shared arbitration domain, not a Windows host-wide mutex. Production is gated.
"""
from __future__ import annotations
import sqlite3, uuid, time, re, os
from contextlib import contextmanager
from pathlib import Path
from .common import ContractError, require_sha
from .profiles import integer, number
from .db_scope import LEDGER, StorageDomainError, check_domain, check_path

class Ledger:
    def __init__(self,path:Path):
        self.path=Path(path).absolute()
        check_path(self.path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        try:
            fd=os.open(self.path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
            new=True
        except FileExistsError:new=False
        with self.tx(initializing=new) as db:
            if not new:
                self._control(db)
                return
            schema='''
            CREATE TABLE IF NOT EXISTS control (id INTEGER PRIMARY KEY CHECK(id=1), state TEXT NOT NULL, epoch INTEGER NOT NULL, profile TEXT, owner TEXT, pending TEXT);
            INSERT OR IGNORE INTO control VALUES(1,'RECOVERING',0,NULL,NULL,NULL);
            CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, epoch INTEGER NOT NULL, profile TEXT NOT NULL, bytes INTEGER NOT NULL, expires REAL NOT NULL, state TEXT NOT NULL, outcome TEXT);
            CREATE INDEX IF NOT EXISTS queued_order ON requests(state) WHERE state='QUEUED';
            CREATE INDEX IF NOT EXISTS active_lease ON requests(state,id) WHERE state IN ('ADMITTED','PREPARING','GENERATING','CLEANING');
            CREATE TABLE IF NOT EXISTS request_bindings (id TEXT PRIMARY KEY, execution_profile TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS request_affinity (id TEXT PRIMARY KEY, enqueued REAL NOT NULL, bypasses INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS request_operations (operation TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE);
            CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, kind TEXT NOT NULL, request TEXT, epoch INTEGER NOT NULL);
            '''
            for statement in schema.split(';'):
                if statement.strip():db.execute(statement)
    @contextmanager
    def tx(self,initializing=False):
        check_path(self.path)
        db=sqlite3.connect(self.path.as_uri()+'?mode=rw',uri=True,timeout=.25,isolation_level=None)
        db.row_factory=sqlite3.Row
        try:
            db.execute('PRAGMA busy_timeout=250')
            if initializing:
                # Reject foreign databases before changing their journal mode.
                check_domain(db,LEDGER,LEDGER,allow_empty=True)
                db.execute('PRAGMA journal_mode=WAL')
            db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE')
            check_domain(db,LEDGER,LEDGER,allow_empty=initializing)
            yield db
            if db.in_transaction:db.commit()
        except BaseException:
            db.rollback();raise
        finally:db.close()
    @classmethod
    def open_existing(cls,path):
        """Read an existing ledger without creating or initializing it."""
        obj=cls.__new__(cls);obj.path=Path(path).absolute()
        check_path(obj.path)
        if not obj.path.is_file():raise StorageDomainError('existing ledger required')
        return obj
    @contextmanager
    def read(self):
        check_path(self.path)
        db=sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=.25,isolation_level=None)
        db.row_factory=sqlite3.Row
        try:
            db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
            check_domain(db,LEDGER,LEDGER)
            yield db
        finally:db.close()
    def _control(self,db):
        row=db.execute('SELECT * FROM control WHERE id=1').fetchone()
        if row is None or row['state'] not in ('READY','RECOVERING','ACTIVATING','QUARANTINED') or type(row['epoch']) is not int or row['epoch']<0:
            raise StorageDomainError('invalid ledger control state')
        for field in ('profile','pending'):
            if row[field] is not None:
                try:require_sha(row[field])
                except ContractError as e:raise StorageDomainError('invalid ledger profile identity') from e
        if row['owner'] is not None and (not isinstance(row['owner'],str) or not re.fullmatch(r'[0-9a-f]{32}',row['owner'])):raise StorageDomainError('invalid ledger lease identity')
        # Check both sides of the lease invariant, not only the owner UUID.
        # Index contains active states only, so historical requests do not slow health checks.
        active=db.execute("SELECT id,epoch,profile FROM requests WHERE state IN ('ADMITTED','PREPARING','GENERATING','CLEANING') LIMIT 2").fetchall()
        if row['state']=='READY':
            if row['owner'] is None:
                if active:raise StorageDomainError('active request without lease owner')
            elif len(active)!=1 or (active[0]['id'],active[0]['epoch'],active[0]['profile'])!=(row['owner'],row['epoch'],row['profile']):
                raise StorageDomainError('inconsistent active lease')
        return row
    def _event(self,db,kind,request=None,*,epoch=None):
        if epoch is None:epoch=self._control(db)['epoch']
        db.execute('INSERT INTO events(at,kind,request,epoch) VALUES(?,?,?,?)',(time.time(),kind,request,epoch))
    def status(self):
        with self.read() as db:return dict(self._control(db))
    def recover(self,*,quiescent:bool):
        """Trusted adapter boundary; simulated only until actual containment proof exists."""
        with self.tx() as db:
            c=self._control(db)
            if c['state'] not in ('RECOVERING','QUARANTINED'):raise ContractError('not recovering')
            if quiescent is not True:
                db.execute("UPDATE control SET state='QUARANTINED' WHERE id=1");self._event(db,'recovery_failed',epoch=c['epoch']);return False
            db.execute("UPDATE requests SET state='UNKNOWN',outcome='interrupted' WHERE state IN ('QUEUED','ADMITTED','PREPARING','GENERATING','CLEANING')")
            db.execute("UPDATE control SET owner=NULL,pending=NULL,state='READY' WHERE id=1");self._event(db,'reconciled',epoch=c['epoch']);return True
    def quarantine_idle(self):
        with self.tx() as db:
            c=self._control(db)
            if c['state']!='READY' or c['owner'] is not None:return False
            db.execute("UPDATE control SET state='QUARANTINED' WHERE id=1");self._event(db,'idle_quarantine',epoch=c['epoch']);return True
    def restart(self):
        with self.tx() as db:
            db.execute("UPDATE control SET state='RECOVERING' WHERE id=1");self._event(db,'restart')
    def stage(self,profile_id):
        require_sha(profile_id)
        with self.tx() as db:
            c=self._control(db)
            if c['state']!='READY' or c['owner']:raise ContractError('not drained')
            db.execute("UPDATE control SET state='ACTIVATING',pending=? WHERE id=1",(profile_id,));self._event(db,'activation_intent',epoch=c['epoch'])
    def finish_activation(self,*,smoke_pass,quiescent):
        with self.tx() as db:
            c=self._control(db)
            if c['state']!='ACTIVATING':raise ContractError('no staged activation')
            if smoke_pass is True and quiescent is True:
                db.execute("UPDATE control SET state='READY',profile=pending,pending=NULL,epoch=epoch+1 WHERE id=1")
                db.execute("UPDATE requests SET state='FAILED',outcome='stale_epoch' WHERE state='QUEUED'");self._event(db,'activation_commit',epoch=c['epoch']+1);return True
            # Even if the candidate failed before any generation, previous runtime must be re-proven.
            db.execute("UPDATE control SET state='QUARANTINED' WHERE id=1");self._event(db,'activation_failed',epoch=c['epoch']);return False
    def enqueue(self,profile_id,epoch,body_bytes,now=None,ttl=180,execution_profile=None,operation=None):
        if operation is not None and (not isinstance(operation,str) or not re.fullmatch(r"[0-9a-f]{32}",operation)):raise ContractError("invalid operation identity")
        require_sha(profile_id);execution_profile=profile_id if execution_profile is None else execution_profile;require_sha(execution_profile);integer(epoch);integer(body_bytes,1,4*1024**2);integer(ttl,1,180)
        now=number(time.monotonic() if now is None else now)
        with self.tx() as db:
            c=self._control(db)
            if c['state']!='READY' or c['epoch']!=epoch or c['profile']!=profile_id:raise ContractError('not ready or stale epoch')
            db.execute("UPDATE requests SET state='FAILED',outcome='queue_timeout' WHERE state='QUEUED' AND expires<=?",(now,))
            count,total=db.execute("SELECT count(*),coalesce(sum(bytes),0) FROM requests WHERE state='QUEUED'").fetchone()
            if count>=8 or total+body_bytes>16*1024**2:raise ContractError('queue capacity')
            if operation is not None and db.execute('SELECT 1 FROM request_operations WHERE operation=?',(operation,)).fetchone():raise ContractError('operation already submitted; inspect checkpoint')
            rid=uuid.uuid4().hex
            if operation is not None:db.execute('INSERT INTO request_operations VALUES(?,?)',(operation,rid))
            db.execute("INSERT INTO requests VALUES(?,?,?,?,?,'QUEUED',NULL)",(rid,epoch,profile_id,body_bytes,now+ttl));db.execute('INSERT INTO request_bindings VALUES(?,?)',(rid,execution_profile));db.execute('INSERT INTO request_affinity(id,enqueued) VALUES(?,?)',(rid,now));self._event(db,'queued',rid,epoch=c['epoch']);return rid
    def grant(self,rid,now=None,*,preferred_profile=None):
        if preferred_profile is not None:require_sha(preferred_profile)
        now=number(time.monotonic() if now is None else now)
        with self.tx() as db:
            c=self._control(db)
            # Expire queued work even while another request owns the GPU.
            db.execute("UPDATE requests SET state='FAILED',outcome='queue_timeout' WHERE state='QUEUED' AND expires<=?",(now,))
            if c['state']!='READY' or c['owner']:return False
            rows=db.execute("SELECT requests.*, request_bindings.execution_profile, request_affinity.enqueued, request_affinity.bypasses FROM requests LEFT JOIN request_bindings USING(id) LEFT JOIN request_affinity USING(id) WHERE state='QUEUED' ORDER BY requests.rowid").fetchall()
            if not rows:return False
            r=rows[0]; index=0
            # Bounded bypass: never skip an aged or twice-bypassed request.
            # The chosen candidate is independent of which waiter calls grant().
            if preferred_profile is not None:
                for i,row in enumerate(rows):
                    if row['execution_profile']==preferred_profile:
                        r=row;index=i;break
                    if row['enqueued'] is None or now-row['enqueued']>=5 or now<row['enqueued'] or row['bypasses']>=2:break
            if r['id']!=rid or r['epoch']!=c['epoch'] or r['profile']!=c['profile']:return False
            for skipped in rows[:index]:
                db.execute('UPDATE request_affinity SET bypasses=bypasses+1 WHERE id=?',(skipped['id'],))
            if index:self._event(db,'affinity_grant',rid,epoch=c['epoch'])
            db.execute('UPDATE control SET owner=? WHERE id=1',(rid,));db.execute("UPDATE requests SET state='ADMITTED' WHERE id=?",(rid,));self._event(db,'granted',rid,epoch=c['epoch']);return True
    def _owned(self,db,rid,states):
        c=self._control(db);r=db.execute('SELECT * FROM requests WHERE id=?',(rid,)).fetchone()
        if c['state']!='READY' or c['owner']!=rid or not r or r['state'] not in states:raise ContractError('invalid lease transition')
        return r
    def begin_preparation(self,rid):
        # Atomic claim: a second runner cannot prepare the same granted request.
        with self.tx() as db:
            r=self._owned(db,rid,('ADMITTED',));db.execute("UPDATE requests SET state='PREPARING' WHERE id=?",(rid,));self._event(db,'preparing',rid,epoch=r['epoch'])
    def dispatch(self,rid):
        with self.tx() as db:
            r=self._owned(db,rid,('PREPARING',));db.execute("UPDATE requests SET state='GENERATING' WHERE id=?",(rid,));self._event(db,'dispatch',rid,epoch=r['epoch'])
    def cancel(self,rid):
        with self.tx() as db:
            r=db.execute('SELECT state,epoch FROM requests WHERE id=?',(rid,)).fetchone()
            if not r:return False
            if r['state']=='QUEUED':db.execute("UPDATE requests SET state='CANCELLED',outcome='cancelled' WHERE id=?",(rid,));self._event(db,'cancel_queued',rid,epoch=r['epoch']);return True
            if r['state'] in ('ADMITTED','PREPARING','GENERATING'):
                self._owned(db,rid,('ADMITTED','PREPARING','GENERATING'));db.execute("UPDATE requests SET state='CLEANING' WHERE id=?",(rid,));self._event(db,'cancel_active',rid,epoch=r['epoch']);return True
            return False
    def finish(self,rid,*,protocol_complete,quiescent):
        with self.tx() as db:
            r=self._owned(db,rid,('ADMITTED','PREPARING','GENERATING','CLEANING'))
            if quiescent is not True:
                db.execute("UPDATE requests SET state='UNKNOWN',outcome='cleanup_unproven' WHERE id=?",(rid,));db.execute("UPDATE control SET state='QUARANTINED' WHERE id=1");self._event(db,'quarantined',rid,epoch=r['epoch']);return False
            state='SUCCEEDED' if protocol_complete is True and r['state']=='GENERATING' else ('CANCELLED' if r['state']=='CLEANING' else 'FAILED')
            db.execute('UPDATE requests SET state=?,outcome=? WHERE id=?',(state,state.lower(),rid));db.execute('UPDATE control SET owner=NULL WHERE id=1');self._event(db,'finished',rid,epoch=r['epoch']);return state=='SUCCEEDED'
    def request(self,rid):
        with self.read() as db:
            r=db.execute('SELECT requests.*, request_bindings.execution_profile FROM requests LEFT JOIN request_bindings USING(id) WHERE requests.id=?',(rid,)).fetchone();return dict(r) if r else None

    def operation_status(self,operation):
        if not isinstance(operation,str) or not re.fullmatch(r'[0-9a-f]{32}',operation):raise ContractError('invalid operation identity')
        with self.read() as db:
            row=db.execute('SELECT request_id FROM request_operations WHERE operation=?',(operation,)).fetchone()
        return self.request(row[0]) if row else None
