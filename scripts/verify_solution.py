"""Capture reproducible local checks. No game account or provider calls occur."""
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def main():
    checks=[['-m','pip','check'], ['-B','-m','scripts.verify_local'],
            ['-B','-m','unittest','discover','-s','tests','-v']]
    transcript=['LOCAL VERIFICATION ONLY — synthetic game fixtures; no authenticated gameplay evidence.',
                'UTC: '+datetime.now(timezone.utc).isoformat(), 'Python: '+sys.version]
    summary=[]
    for arguments in checks:
        result=subprocess.run([sys.executable,*arguments],cwd=ROOT,text=True,
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace')
        transcript.extend(['\nCOMMAND: python '+' '.join(arguments), result.stdout,
                           'EXIT CODE: '+str(result.returncode)])
        summary.append({'command':['python',*arguments],'exit_code':result.returncode})
        print('PASS' if result.returncode==0 else 'FAIL',' '.join(arguments))
    directory=ROOT/'evidence'
    directory.mkdir(exist_ok=True)
    (directory/'local_verification.txt').write_text('\n'.join(transcript),encoding='utf-8')
    (directory/'local_verification.json').write_text(json.dumps({
        'scope':'offline checks and real loopback A2A with synthetic game responses',
        'authenticated_gameplay_verified':False,
        'checks':summary},indent=2),encoding='utf-8')
    if any(item['exit_code'] for item in summary):
        raise SystemExit(1)


if __name__=='__main__':
    main()
