"""One-window launcher for the group's four real A2A services and coordinator."""
from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

ROOT=Path(__file__).resolve().parent
DEFAULT_CONFIG=ROOT/'config.group.json'


def read_config(path):
    from enterprise.config import load
    return load(path,require_fresh=False)


def naming_notice(config):
    if config['mode']=='assessed' and not config['assignment_names_match']:
        print('PDF naming rule: AI26-Gxx-A / AI26-Gxx-B. Your supplied usernames differ.')
        print('The program supports your names; grading acceptance must be checked with your instructor.')


def setup(path, *, need_model=True, replace=False):
    import keyring
    config=read_config(path)
    naming_notice(config)
    print('\nEnter each PILOT password, not your website registration code.')
    print('Inputs are hidden and saved only in the OS credential vault.')
    for pilot in config['pilots']:
        username=pilot['username']
        if not replace and keyring.get_password('spacemolt-course-test',username):
            print(username+': password already saved')
            continue
        password=getpass.getpass(username+' password: ').strip()
        if not password:
            raise ValueError('Password was empty; setup stopped without gameplay')
        keyring.set_password('spacemolt-course-test',username,password)
    if need_model and (replace or not (os.getenv('GROQ_API_KEY') or keyring.get_password('spacemolt-mas','groq-api-key'))):
        key=getpass.getpass('Groq API key (hidden): ').strip()
        if not key:
            raise ValueError('Groq API key was empty')
        keyring.set_password('spacemolt-mas','groq-api-key',key)
    elif need_model:
        print('Groq API key already configured')
    if config['mode']=='assessed' and not config.get('fresh_nebula_pilots_confirmed'):
        answer=input('Were BOTH pilots newly created for this assignment in the Nebula empire? [y/N]: ').strip().lower()
        if answer not in ('y','yes'):
            print('Credentials saved. Assessed gameplay remains disabled until account eligibility is confirmed.')
            return
        original=json.loads(Path(path).read_text(encoding='utf-8-sig'))
        original['fresh_nebula_pilots_confirmed']=True
        Path(path).write_text(json.dumps(original,indent=2)+'\n',encoding='utf-8')
    print('Setup saved. Next choose 2 to check both pilot connections.')


def require_credentials(config, need_model=True):
    import keyring
    missing=[p['username'] for p in config['pilots'] if not keyring.get_password('spacemolt-course-test',p['username'])]
    if missing:
        raise ValueError('Choose setup first. Missing saved password for: '+', '.join(missing))
    if need_model and not (os.getenv('GROQ_API_KEY') or keyring.get_password('spacemolt-mas','groq-api-key')):
        raise ValueError('Choose setup first to save the Groq API key')


async def check_connections(path, *, repair_passwords=False):
    from enterprise.game import Game, field
    from scripts.evidence import scrub
    config=read_config(path)
    require_credentials(config,need_model=False)
    checks=[]
    for pilot in config['pilots']:
        username=pilot['username']
        print('Checking authenticated MCP for '+username+' ...',flush=True)
        for attempt in range(2 if repair_passwords else 1):
            stage='MCP connection / initialization / discovery'
            try:
                async with asyncio.timeout(45):
                    async with Game(username) as game:
                        stage='pilot login'
                        await game.login()
                        stage='authenticated status query'
                        status=await game.call('spacemolt','get_status')
                        from enterprise.text_state import status_identity
                        player=status_identity(status)
                        if player.get('username') != username:
                            raise ValueError('Live pilot identity did not match '+username)
                        if config['mode']=='assessed' and player.get('empire') != 'nebula':
                            raise ValueError(username+' is not confirmed as Nebula in live state')
                        checks.append({'username':username,'status':scrub(status),'mcp_tools':list(game.schemas)})
                        print('PASS: '+username+' authenticated; empire='+str(player.get('empire')))
                break
            except Exception as exc:
                from enterprise.diagnostics import error_details,explain_error,credentials_rejected
                directory=Path(config['data_dir'])
                directory.mkdir(parents=True,exist_ok=True)
                (directory/'connection_error.json').write_text(json.dumps({
                    'pilot':username,'stage':stage,'errors':error_details(exc)},indent=2),encoding='utf-8')
                if repair_passwords and attempt==0 and stage=='pilot login' and credentials_rejected(exc):
                    import keyring
                    print('SpaceMolt rejected the saved pilot credentials: '+explain_error(exc))
                    print('Use the generated password for this game pilot. Recover/reset it in your SpaceMolt dashboard if needed.')
                    password=getpass.getpass(username+' correct pilot password (hidden; Enter cancels): ').strip()
                    if password:
                        keyring.set_password('spacemolt-course-test',username,password)
                        continue
                raise RuntimeError(stage+' failed: '+explain_error(exc)) from None
    directory=Path(config['data_dir'])
    directory.mkdir(parents=True,exist_ok=True)
    (directory/'connection_check.json').write_text(json.dumps(checks,indent=2),encoding='utf-8')
    print('Both accounts passed. This check did not perform gameplay or call the LLM.')


def port_open(port):
    with socket.socket() as connection:
        connection.settimeout(0.2)
        return connection.connect_ex(('127.0.0.1',port))==0


def bounded_check(path):
    command=[sys.executable,'-B',str(ROOT/'run_assignment.py'),'check','--direct-check','--config',str(Path(path).resolve())]
    options={'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=='nt' else {'start_new_session':True}
    process=subprocess.Popen(command,cwd=ROOT,**options)
    try:
        code=process.wait(timeout=90)
    except subprocess.TimeoutExpired:
        stop_process(process)
        raise RuntimeError('Read-only connection check stopped after 90 seconds because SDK cleanup stalled. No gameplay was started.') from None
    except BaseException:
        stop_process(process)
        raise
    if code:
        raise RuntimeError('Pilot checks did not pass. Read the specific connection/login error above.')


def stop_process(process):
    if process.poll() is not None:
        return
    if os.name=='nt':
        # Windows venv launchers can have a second Python process. Stop only the
        # tree owned by this Popen PID, not unrelated Python processes.
        subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                       creationflags=subprocess.CREATE_NO_WINDOW,timeout=10)
    else:
        process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


@contextmanager
def workers(config,path):
    """Own and clean up only worker processes launched by this invocation."""
    processes=[]
    streams=[]
    directory=Path(config['data_dir'])/'worker_console'
    directory.mkdir(parents=True,exist_ok=True)
    try:
        for pilot in config['pilots']:
            for role,url in pilot['workers'].items():
                port=int(url.rsplit(':',1)[1])
                if port_open(port):
                    raise RuntimeError('Port '+str(port)+' is already in use. Stop the older workers before starting the launcher.')
                stream=(directory/(pilot['username']+'_'+role+'.txt')).open('a',encoding='utf-8')
                streams.append(stream)
                child_env=os.environ.copy()
                child_env.pop('GROQ_API_KEY',None)
                command=[sys.executable,'-B',str(ROOT/'mas_solution.py'),'worker','--config',str(Path(path).resolve()),
                         '--pilot',pilot['username'],'--role',role]
                options={'creationflags':subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=='nt' else {'start_new_session':True}
                process=subprocess.Popen(command,cwd=ROOT,env=child_env,stdout=stream,stderr=subprocess.STDOUT,**options)
                processes.append(process)
                deadline=time.monotonic()+25
                while not port_open(port):
                    if process.poll() is not None or time.monotonic()>=deadline:
                        raise RuntimeError('Worker failed to start. Inspect '+str(directory))
                    time.sleep(0.1)
                print('Started '+pilot['username']+' '+role+' service on '+str(port),flush=True)
        yield processes
    finally:
        for process in processes:
            stop_process(process)
        for stream in streams:
            stream.close()


def run_group(path,cycles):
    from enterprise.config import load
    from enterprise.coordinator import run
    config=load(path)
    require_credentials(config)
    naming_notice(config)
    stop=threading.Event()
    def request_stop(signum,frame):
        print('\nStop requested. Waiting for current work to finish safely; do not close this window.',flush=True)
        stop.set()
    previous=signal.signal(signal.SIGINT,request_stop)
    try:
        with workers(config,path):
            print('\nRunning '+str(cycles)+' autonomous decisions. Ctrl+C requests a safe stop.\n',flush=True)
            summary=asyncio.run(run(config,cycles,stop_requested=stop))
            print('\nRun summary: '+json.dumps(summary))
            print('Confirmed mutations are server acknowledgements; verify actual fills and profile counters.')
    finally:
        signal.signal(signal.SIGINT,previous)
    print('Workers stopped; task memory and shared budget retained.')


def baseline_setup(path):
    from enterprise.config import load
    target=ROOT/'config.baseline.json'
    if not target.exists():
        assessed={p['username'] for p in read_config(path)['pilots']}
        print('The baseline needs TWO separate practice pilots; do not use your assessed pilots.')
        names=[input('Practice pilot A username: ').strip(),input('Practice pilot B username: ').strip()]
        if len(set(names))!=2 or not all(names) or set(names)&assessed:
            raise ValueError('Use two distinct practice pilots, separate from the group pilots')
        example=json.loads((ROOT/'config.example.json').read_text(encoding='utf-8'))
        example['data_dir']='runs/baseline'
        for pilot,name in zip(example['pilots'],names):
            pilot['username']=name
        target.write_text(json.dumps(example,indent=2)+'\n',encoding='utf-8')
    setup(target,need_model=False)
    config=load(target)
    if {p['username'] for p in config['pilots']} & {p['username'] for p in read_config(path)['pilots']}:
        raise ValueError('Baseline practice pilots must be separate from assessed pilots')
    require_credentials(config,need_model=False)
    from baseline import run
    from enterprise.limits import coordinator_lock
    with coordinator_lock(config['data_dir']):
        from scripts.evidence import record
        started=time.time()
        log_path=Path(config['data_dir'])/'events.jsonl'
        record('baseline.run_started',agent='baseline',path=log_path)
        try:
            asyncio.run(run(config,10))
        finally:
            record('baseline.run_stopped',agent='baseline',path=log_path,data={'elapsed_seconds':time.time()-started})
    print('Baseline finished. Record elapsed time and profile-counter deltas in docs/REPORT.md.')
    print('For a fair MAS comparison, use comparable separate practice conditions, not assessed totals.')


def package(path):
    config=read_config(path)
    command=[sys.executable,'-B','-m','scripts.build_submission','--config',str(Path(path).resolve())]
    if (ROOT/'config.baseline.json').exists():
        command.extend(['--baseline-config',str(ROOT/'config.baseline.json')])
    # Export metadata even before setup, without falsely confirming eligibility.
    result=subprocess.run(command,cwd=ROOT)
    if result.returncode:
        raise RuntimeError('Packaging failed; inspect the message above')
    print('ZIP: '+str(ROOT.parent/'SpaceMolt_Assignment_Submission.zip'))
    print('Partial submission prepared. Read docs/REPORT.md for completed work and unverified live requirements.')


def status(path):
    from enterprise.limits import Limits
    from enterprise.memory import Memory
    config=read_config(path)
    print(json.dumps({'budget':Limits(config['data_dir']).summary(),
                      'recent_tasks':Memory(config['data_dir']).history(6)},indent=2))


def perform(action,path,cycles):
    if action=='setup':
        setup(path)
    elif action=='update-keys':
        setup(path,replace=True)
    elif action=='check':
        bounded_check(path)
    elif action=='run':
        run_group(path,cycles)
    elif action=='baseline':
        baseline_setup(path)
    elif action=='package':
        package(path)
    elif action=='status':
        status(path)
    elif action=='verify':
        subprocess.run([sys.executable,'-B','-m','scripts.verify_solution'],cwd=ROOT,check=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',nargs='?',choices=('setup','update-keys','check','run','baseline','package','status','verify'))
    parser.add_argument('--config',type=Path,default=DEFAULT_CONFIG)
    parser.add_argument('--cycles',type=int,default=20)
    parser.add_argument('--direct-check',action='store_true',help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.cycles<1:
        parser.error('cycles must be positive')
    os.chdir(ROOT)
    if args.direct_check:
        if args.action!='check':
            parser.error('--direct-check is only for the read-only check')
        try:
            asyncio.run(check_connections(args.config,repair_passwords=sys.stdin.isatty()))
        except Exception as exc:
            from enterprise.diagnostics import explain_error
            print('Connection check failed: '+explain_error(exc),flush=True)
            raise SystemExit(1) from None
        return
    if args.action:
        perform(args.action,args.config,args.cycles)
        return
    actions={'1':'setup','2':'check','3':'run','4':'package','5':'baseline','6':'status','7':'verify','8':'update-keys','9':'run'}
    while True:
        print('\nMunaGroup SpaceMolt Assignment\n1. One-time private credential setup\n2. Check both pilot connections (read-only)\n3. Run the MAS (20 decisions; starts/stops all workers)\n4. Build submission ZIP\n5. Run deterministic baseline (separate practice pilots)\n6. Show budget and recent tasks\n7. Run offline tests\n8. Replace saved passwords/API key\n9. Quick live trial (1 decision; starts/stops all workers)\n0. Exit')
        choice=input('Choose an option: ').strip()
        if choice=='0':
            break
        if choice not in actions:
            continue
        try:
            perform(actions[choice],args.config,1 if choice=='9' else args.cycles)
        except KeyboardInterrupt:
            print('\nCancelled.')
        except Exception as exc:
            # Nested transport exception strings can include request data. Only
            # show our deliberate, sanitized messages; all other types are terse.
            from enterprise.diagnostics import explain_error
            print('\nCould not finish: '+explain_error(exc))
            from enterprise.diagnostics import connection_failure
            if connection_failure(exc):
                print('HTTPS connection to game.spacemolt.com failed before login. Try another network/mobile hotspot, then choose 2. Passwords were not checked.')
            else:
                print('Details are saved in runs/muna_group/connection_error.json. Use the specific server error above to identify the next step.')
        input('\nPress Enter to return to the menu...')


if __name__=='__main__':
    main()
