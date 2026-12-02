"""Manual GitHub Windows runner; secrets stay in the runner's credential vault.

Restore the preceding run's application state before doing any gameplay. Never
silently start a new group budget when an earlier cloud run lost its state.
"""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import sqlite3
import zipfile
from pathlib import Path

from enterprise.config import ROOT,load
from enterprise.diagnostics import explain_error
from enterprise.limits import Limits
from enterprise.memory import Memory
from scripts.evidence import remember_secret,scrub

ARTIFACT='spacemolt-state'
FILES={'enterprise.sqlite3','limits.sqlite3','events.jsonl','connection_error.json','connection_check.json'}


def identity(config):
    return sorted(p['username'] for p in config['pilots'])


def state_bytes(config):
    directory=Path(config['data_dir'])
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('cloud-state.json',json.dumps({'pilots':identity(config),'version':1}))
        for name in sorted(FILES):
            path=directory/name
            if not path.exists():
                continue
            if name.endswith('.sqlite3'):
                source=sqlite3.connect(path)
                snapshot=sqlite3.connect(':memory:')
                try:
                    source.backup(snapshot)
                    data=snapshot.serialize()
                finally:
                    snapshot.close()
                    source.close()
                archive.writestr(name,data)
            elif name.endswith('.jsonl'):
                rows=[scrub(json.loads(line)) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
                archive.writestr(name,'\n'.join(json.dumps(row) for row in rows)+ ('\n' if rows else ''))
            else:
                archive.writestr(name,json.dumps(scrub(json.loads(path.read_text(encoding='utf-8')))))
    return buffer.getvalue()


def restore_bytes(config,data):
    directory=Path(config['data_dir'])
    directory.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        expected=FILES|{'cloud-state.json'}
        if not set(archive.namelist())<=expected:
            raise ValueError('Cloud state contains an unexpected path')
        if sum(item.file_size for item in archive.infolist())>200*1024*1024:
            raise ValueError('Cloud state exceeds the size bound')
        metadata=json.loads(archive.read('cloud-state.json'))
        if metadata.get('pilots')!=identity(config):
            raise ValueError('Cloud state belongs to different pilots; refusing a budget reset')
        for name in archive.namelist():
            if name!='cloud-state.json':
                (directory/name).write_bytes(archive.read(name))


def restore_previous(config):
    import requests
    repository=os.environ['GITHUB_REPOSITORY']
    current=int(os.environ['GITHUB_RUN_ID'])
    attempt=int(os.getenv('GITHUB_RUN_ATTEMPT','1'))
    token=os.environ['GITHUB_TOKEN']
    base='https://api.github.com/repos/'+repository
    with requests.Session() as client:
        client.headers.update({'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json',
                               'X-GitHub-Api-Version':'2022-11-28'})
        def get_json(url):
            response=client.get(url,timeout=30)
            if response.status_code!=200:
                raise RuntimeError('Cannot restore cloud ledger: GitHub API HTTP '+str(response.status_code))
            return response.json()
        runs=get_json(base+'/actions/workflows/cloud-run.yml/runs?branch=main&event=workflow_dispatch&per_page=100').get('workflow_runs',[])
        previous=next((r['id'] for r in runs if r['id']<current),None)
        artifacts=get_json(base+'/actions/artifacts?per_page=100').get('artifacts',[])
        candidates=[a for a in artifacts if a.get('name')==ARTIFACT or a.get('name','').startswith(ARTIFACT+'-attempt-')]
        candidates.sort(key=lambda a:a.get('created_at',''),reverse=True)
        selected=candidates[0] if candidates else None
        if selected:
            source_run=selected.get('workflow_run',{}).get('id')
            expected_run=current if attempt>1 else previous
            if selected.get('expired') or source_run!=expected_run:
                raise RuntimeError('Latest cloud run has no usable state artifact. Restore/reconcile it before another run; budgets will not be reset.')
            response=client.get(base+'/actions/artifacts/'+str(selected['id'])+'/zip',timeout=60)
            if response.status_code!=200:
                raise RuntimeError('Cloud state download failed: HTTP '+str(response.status_code))
            with zipfile.ZipFile(io.BytesIO(response.content)) as outer:
                if outer.namelist()!=['spacemolt-state.zip']:
                    raise ValueError('Unexpected cloud artifact format')
                restore_bytes(config,outer.read('spacemolt-state.zip'))
            print('Restored the preceding cloud task and budget ledgers.')
        elif previous is not None or attempt>1:
            raise RuntimeError('A previous cloud execution exists without saved state. Inspect that execution before continuing; no budget reset is allowed.')
        else:
            print('First cloud execution. Keep subsequent assessed runs on this same ledger; do not mix with independent local assessed runs.')
    Path(config['data_dir']).mkdir(parents=True,exist_ok=True)
    (Path(config['data_dir'])/'cloud-restored.ok').write_text('restoration checked',encoding='utf-8')


def seed_credentials(config,need_model):
    import keyring
    variables={'Muna_Fahid':'SPACEMOLT_PASSWORD_FAHID','Muna_Abdullah':'SPACEMOLT_PASSWORD_ABDULLAH'}
    for pilot in config['pilots']:
        variable=variables.get(pilot['username'])
        if not variable:
            raise ValueError('Cloud secret mapping must be updated for these pilot names')
        value=os.environ.get(variable,'').strip()
        if not value:
            raise ValueError('Missing GitHub repository secret: '+variable)
        remember_secret(value)
        keyring.set_password('spacemolt-course-test',pilot['username'],value)
        os.environ.pop(variable,None)
    if need_model:
        value=os.environ.get('GROQ_API_KEY','').strip()
        if not value:
            raise ValueError('Missing GitHub repository secret: GROQ_API_KEY')
        remember_secret(value)
        keyring.set_password('spacemolt-mas','groq-api-key',value)


def run_cloud(config_path,action):
    from run_assignment import check_connections,run_group,stop_process
    import subprocess,sys
    config=load(config_path,require_fresh=False)
    if not (Path(config['data_dir'])/'cloud-restored.ok').exists():
        raise RuntimeError('Cloud state restoration must succeed before checks or gameplay')
    if action=='one-decision' and not config.get('fresh_nebula_pilots_confirmed'):
        if os.getenv('SPACEMOLT_FRESH_NEBULA_CONFIRMED','').lower()!='true':
            raise ValueError('Confirm fresh Nebula pilots in the manual workflow input before gameplay')
        settings=json.loads(Path(config_path).read_text(encoding='utf-8-sig'))
        settings['fresh_nebula_pilots_confirmed']=True
        Path(config_path).write_text(json.dumps(settings,indent=2)+'\n',encoding='utf-8')
    seed_credentials(config,need_model=action=='one-decision')
    # Hard bound the read-only check in case an SDK cleanup stalls after timeout.
    child=subprocess.Popen([sys.executable,'-B',str(ROOT/'run_assignment.py'),'check','--direct-check','--config',str(config_path)],cwd=ROOT)
    try:
        result=child.wait(timeout=120)
    except subprocess.TimeoutExpired:
        stop_process(child)
        raise RuntimeError('Cloud MCP connection check exceeded 120 seconds; no gameplay was started') from None
    if result:
        raise RuntimeError('Cloud pilot check failed; inspect the sanitized connection error artifact')
    if action=='one-decision':
        run_group(config_path,1)
    else:
        print('Both cloud login checks passed. No gameplay or LLM request was made.')


def export_state(config):
    directory=Path(config['data_dir'])
    if not (directory/'cloud-restored.ok').exists():
        print('No state uploaded because restoration did not complete.')
        return
    Limits(directory)
    Memory(directory)
    output=ROOT/'cloud_output'
    output.mkdir(exist_ok=True)
    (output/'spacemolt-state.zip').write_bytes(state_bytes(config))
    print('Saved durable cloud task and budget state; no credential vault or environment is included.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=('restore','check','one-decision','export'))
    parser.add_argument('--config',type=Path,default=ROOT/'config.group.json')
    args=parser.parse_args()
    os.chdir(ROOT)
    config=load(args.config,require_fresh=False)
    try:
        if args.command=='restore':
            restore_previous(config)
        elif args.command=='export':
            export_state(config)
        else:
            run_cloud(args.config.resolve(),args.command)
    except Exception as exc:
        print('Cloud execution failed: '+explain_error(exc))
        raise SystemExit(1) from None


if __name__=='__main__':
    main()
