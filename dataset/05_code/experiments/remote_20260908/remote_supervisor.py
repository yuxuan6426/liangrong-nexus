"""Registered remote scientific jobs with process-tree CPU and memory limits."""
from __future__ import annotations
import argparse
import fcntl
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import time
from research_common import write_json, digest, utc

ROOT = Path('/home/admin/.local/share/qf-remote-experiments/campaigns/e01_e07_remote_20260907T160709Z')


def process_identity(pid):
    try:
        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        if fields[0]=='Z':
            return None
        return fields[19]
    except (FileNotFoundError, ProcessLookupError):
        return None


def tree_usage(pid):
    seen, todo, cpu, rss = set(), [pid], 0.0, 0
    ticks = os.sysconf('SC_CLK_TCK')
    while todo:
        current = todo.pop()
        if current in seen:
            continue
        seen.add(current)
        try:
            parts = Path(f'/proc/{current}/stat').read_text().rsplit(')', 1)[1].split()
            # Each process self CPU already includes its threads; children are counted separately.
            cpu += (int(parts[11])+int(parts[12])) / ticks
            rss += int(parts[21]) * os.sysconf('SC_PAGE_SIZE')
            todo += list(map(int, Path(f'/proc/{current}/task/{current}/children').read_text().split()))
        except (FileNotFoundError, ProcessLookupError):
            continue
    return cpu, rss


def execute(job_path):
    if os.getuid() == 0 or not ROOT.is_dir():
        raise ValueError('REMOTE_ORDINARY_USER_CAMPAIGN')
    job = json.loads(job_path.read_text())
    job_id = job['job_id']
    if not job_id.replace('_','').replace('-','').isalnum():
        raise ValueError('JOB_ID')
    directory = ROOT/'jobs'/job_id
    directory.mkdir(parents=True, exist_ok=True)
    leases = ROOT/'jobs'
    with (leases/'.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (directory/'state.json').exists():
            print((directory/'state.json').read_text()); return
        active=[]
        for state_path in leases.glob('*/state.json'):
            state=json.loads(state_path.read_text())
            if state['state']=='RUNNING' and process_identity(state['supervisor_pid'])==state['supervisor_start_ticks']:
                active.append(state)
        collector=ROOT/'acquisition/launch.json'
        reserved_cpu,reserved_memory=set(),0
        if collector.exists():
            info=json.loads(collector.read_text())
            if process_identity(info['pid']) is not None:
                reserved_cpu.update(info['cpu_affinity']);reserved_memory+=info['memory_mib']
        for state in active:
            reserved_cpu.update(state['cpu_affinity']);reserved_memory+=state['memory_mib']
        cpus=set(job['cpu_affinity'])
        if not cpus or not cpus.issubset(os.sched_getaffinity(0)) or cpus & reserved_cpu:
            raise ValueError('CPU_SLOT_RESERVATION')
        if reserved_memory+job['memory_mib']>24576 or len(reserved_cpu|cpus)>16:
            raise ValueError('AGGREGATE_RESOURCE_RESERVATION')
        command=job['command']
        if not Path(command[0]).is_absolute() or Path(command[2]).resolve().is_relative_to(ROOT/'implementation') is False:
            raise ValueError('FROZEN_IMPLEMENTATION_COMMAND')
        if digest(command[2])!=job['script_sha256']:
            raise ValueError('SCRIPT_HASH')
        state=dict(job, state='RUNNING', supervisor_pid=os.getpid(), supervisor_start_ticks=process_identity(os.getpid()),
                   started_at=utc(),job_manifest_sha256=digest(job_path))
        write_json(directory/'state.json',state)
    def limits():
        os.sched_setaffinity(0,cpus)
        # Virtual-address allocation is intentionally bounded as declared in the job.
        resource.setrlimit(resource.RLIMIT_AS,(job['memory_mib']*1048576,)*2)
        resource.setrlimit(resource.RLIMIT_CPU,(int(job['cpu_seconds_cap']),)*2)
    cpu_start=resource.getrusage(resource.RUSAGE_CHILDREN)
    peak=0; last_cpu=0; started=time.monotonic(); stop=None
    with (directory/'stdout.log').open('xb') as stdout, (directory/'stderr.log').open('xb') as stderr:
        process=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,start_new_session=True,
            preexec_fn=limits,env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1',PYTHONDONTWRITEBYTECODE='1'))
        state['pid']=process.pid;state['process_start_ticks']=process_identity(process.pid)
        write_json(directory/'state.json',state,replace=True)
        while process.poll() is None:
            cpu,memory=tree_usage(process.pid);last_cpu=max(last_cpu,cpu);peak=max(peak,memory)
            if cpu>job['cpu_seconds_cap']:stop='CPU_BUDGET_REACHED'
            if memory>job['memory_mib']*1048576:stop='MEMORY_BUDGET_REACHED'
            if time.monotonic()-started>job['wall_seconds_cap']:stop='WALL_BUDGET_REACHED'
            if stop:
                os.killpg(process.pid,signal.SIGTERM)
                try:process.wait(timeout=3)
                except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL)
                break
            time.sleep(.5)
        code=process.wait()
    final_usage=resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu=final_usage.ru_utime+final_usage.ru_stime-cpu_start.ru_utime-cpu_start.ru_stime
    state.update(state=stop or ('COMPLETED' if code==0 else 'PROCESS_FAILED'),exit_code=code,finished_at=utc(),
        cpu_seconds=max(cpu,last_cpu),peak_observed_rss_bytes=peak,wall_seconds=time.monotonic()-started,
        stdout_sha256=digest(directory/'stdout.log'),stderr_sha256=digest(directory/'stderr.log'))
    write_json(directory/'state.json',state,replace=True)
    print(json.dumps(state),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--job',type=Path,required=True);execute(p.parse_args().job)
