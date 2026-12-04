"""Persistent, per-account fair admission for cooperative NPU tasks.

Different accounts may run together while actual resources permit it.
Container memory reservations remain the responsibility of Scheduler.
"""
import collections,json,pathlib,secrets,threading,time
from durability import atomic_json,load_json

class NPUJobs:
    def __init__(self,path,clock=time.time,quantum=20,can_run=lambda:True,resource_reason=lambda:'',max_running=None):
        self.path=pathlib.Path(path);self.clock=clock;self.quantum=quantum
        self.lock=threading.RLock();self.can_run=can_run;self.resource_reason=resource_reason;self.max_running=max_running
        self.data=load_json(self.path,dict(jobs=[],turns=[],last_owner=None),lambda x:isinstance(x,dict) and isinstance(x.get('jobs'),list))
        self.data.setdefault('turns',[]);self.data.setdefault('last_owner',None)
    def save(self):atomic_json(self.path,self.data)
    def find(self,ident):
        return next((r for r in self.data['jobs'] if r['id']==ident),None)
    def active(self):return next((r for r in self.data['jobs'] if r['status']=='running'),None)
    def grant(self):
        while True:
            running=[r for r in self.data['jobs'] if r['status']=='running']
            if self.max_running is not None and len(running)>=self.max_running:return
            occupied={r['owner'] for r in running}
            waiting=[r for r in self.data['jobs'] if r['status']=='queued' and r['owner'] not in occupied]
            if not waiting or not self.can_run():return
            owners=list(dict.fromkeys(r['owner'] for r in waiting))
            turns=[o for o in self.data['turns'] if o in owners]
            turns.extend(o for o in owners if o not in turns)
            if len(turns)>1 and turns[0]==self.data['last_owner']:turns.append(turns.pop(0))
            owner=turns.pop(0);self.data['turns']=turns
            job=next(r for r in waiting if r['owner']==owner)
            job.update(status='running',started=self.clock(),heartbeat=self.clock())
            self.data['last_owner']=owner
    def submit(self,owner,project,kernel,key,label='NPU 运算',worker_pid=None):
        with self.lock:
            rows=[r for r in self.data['jobs'] if r['status'] in ['queued','running']]
            same=next((r for r in rows if (r['project'],r['kernel'],r['key'])==(project,kernel,key)),None)
            if same:return self.view(same)
            if sum(r['owner']==owner for r in rows)>=32:raise ValueError('该账号等待中的 NPU 任务过多，请先取消部分任务')
            now=self.clock();row=dict(id=secrets.token_hex(16),owner=owner,project=project,kernel=kernel,worker_pid=worker_pid,key=key,label=str(label)[:100],status='queued',submitted=now,heartbeat=now)
            self.data['jobs']=[r for r in self.data['jobs'] if r['status'] in ['running','queued']]+[r for r in self.data['jobs'] if r['status'] not in ['running','queued']][-256:]
            self.data['jobs'].append(row);self.grant();self.save();return self.view(row)
    def view(self,row):
        waiting=[r for r in self.data['jobs'] if r['status']=='queued']
        occupied={r['owner'] for r in self.data['jobs'] if r['status']=='running'}
        reason=''
        if row['status']=='queued':
            reason='该账号已有 NPU 任务运行，等待本账号名额' if row['owner'] in occupied else (self.resource_reason() or '等待可用资源，按账号公平调度')
        needs_turn=any(r['owner']==row['owner'] or r['owner'] not in occupied for r in waiting)
        return dict(row,reason=reason,queue_position=next((i+1 for i,r in enumerate(waiting) if r['id']==row['id']),0),yield_requested=row['status']=='running' and self.clock()-row.get('started',self.clock())>=self.quantum and needs_turn)
    def update(self,ident,project,action):
        with self.lock:
            row=self.find(ident)
            if not row or row['project']!=project:raise ValueError('无权操作此 NPU 任务')
            if action=='heartbeat':row['heartbeat']=self.clock()
            elif action=='request_cancel':
                row['cancel_requested']=True
                if row['status']=='queued':row.update(status='cancelled',ended=self.clock());self.grant()
            elif action in ['release','cancel']:
                if row['status'] in ['running','queued']:
                    row.update(status='finished' if action=='release' and not row.get('cancel_requested') else 'cancelled',ended=self.clock())
                    self.grant()
            else:raise ValueError('未知任务操作')
            self.save();return self.view(row)
    def reap(self,kernel_alive):
        """Never expire a running lease just because a heartbeat was delayed.

        Only confirmed kernel/container death frees an orphaned slot. Otherwise
        two live kernels could both believe they own the accelerator.
        """
        with self.lock:
            candidates=[dict(r) for r in self.data['jobs'] if r['status'] in ['queued','running'] and self.clock()-r['heartbeat']>=15]
        dead=[r for r in candidates if kernel_alive(r['project'],r['kernel'],r.get('worker_pid')) is False]
        with self.lock:
            changed=False
            for previous in dead:
                row=self.find(previous['id'])
                if row and row['status'] in ['queued','running'] and row['heartbeat']==previous['heartbeat']:
                    row.update(status='cancelled',ended=self.clock(),reason='内核或实验已结束');changed=True
            if changed:self.grant();self.save()
    def snapshot(self,owner=None,project=None):
        with self.lock:
            rows=[self.view(r) for r in self.data['jobs'] if (owner is None or r['owner']==owner) and (project is None or r['project']==project)]
            kernels=[k for k in self.data.get('kernels',[]) if (owner is None or k['owner']==owner) and (project is None or k['project']==project)]
            active=[r for r in rows if r['status'] in ['queued','running']]
            history=[r for r in rows if r['status'] not in ['queued','running']][-80:]
            return dict(max_running=self.max_running,admission_policy='actual_resources',running_accounts=len({r['owner'] for r in self.data['jobs'] if r['status']=='running'}),per_account_running=1,quantum_seconds=self.quantum,jobs=history+active,managed_kernels=kernels[-256:])
    def register(self,owner,project,kernel,pid):
        with self.lock:
            rows=self.data.setdefault('kernels',[])
            rows[:]=[r for r in rows if (r['project'],r['kernel'],r['pid'])!=(project,kernel,pid)][-255:]
            rows.append(dict(owner=owner,project=project,kernel=kernel,pid=pid,registered=self.clock()))
            self.save();return dict(registered=True)
    def dispatch(self):
        with self.lock:
            before={r['id'] for r in self.data['jobs'] if r['status']=='running'};self.grant()
            if {r['id'] for r in self.data['jobs'] if r['status']=='running'}!=before:self.save()
