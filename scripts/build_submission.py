"""Build a source ZIP with explicit evidence status; exclude vaults and raw DBs."""
import argparse
import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from enterprise.config import ROOT, load
from enterprise.limits import Limits
from scripts.evidence import scrub
from scripts.run_report import overview


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', help='Optional assessed run configuration for exporting actual sanitized events and usage')
    parser.add_argument('--baseline-config',help='Optional separate practice baseline logs for the comparison worksheet')
    parser.add_argument('--output', default=str(ROOT.parent / 'SpaceMolt_Assignment_Submission.zip'))
    args = parser.parse_args()
    files = []
    files.extend((ROOT/'.github'/'workflows').glob('*.yml'))
    for directory in ('enterprise', 'scripts', 'examples', 'templates', 'tests', 'evidence'):
        files.extend(p for p in (ROOT/directory).rglob('*') if p.is_file() and p.suffix in ('.py', '.json', '.md', '.txt', '.mmd'))
    files.extend(ROOT/p for p in ('mas_solution.py', 'baseline.py', 'requirements.txt',
                                  'requirements.lock.txt', 'README.md', 'README_SOLUTION.md',
                                  'README_START_HERE.md', 'config.example.json', '.gitignore',
                                  'run_assignment.py','RUN_ASSIGNMENT.cmd','QUICK_START.md','config.group.json'))
    files.extend(ROOT/'docs'/p for p in ('ARCHITECTURE.md', 'REPORT.md', 'DEMO.md', 'AUDIT.md', 'PROFILES.example.json','PROFILES.json'))
    generated = {}
    events = []
    if args.config:
        config = load(args.config,require_fresh=False)
        source = Path(config['data_dir'])/'events.jsonl'
        events = [scrub(json.loads(line)) for line in source.read_text(encoding='utf-8').splitlines() if line.strip()] if source.exists() else []
        generated['evidence/run_events.jsonl'] = '\n'.join(json.dumps(x) for x in events) + ('\n' if events else '')
        usage=Limits(config['data_dir']).summary()
        generated['evidence/usage.json'] = json.dumps(usage, indent=2)
        generated['evidence/profiles.json'] = json.dumps([
            {'username': p['username'], 'public_url': 'https://spacemolt.com/player/'+p['username']}
            for p in config['pilots']], indent=2)
        baseline=None
        if args.baseline_config:
            base=load(args.baseline_config)
            if base['mode']!='practice' or {p['username'] for p in base['pilots']} & {p['username'] for p in config['pilots']}:
                raise ValueError('Baseline export requires separate practice pilots')
            base_source=Path(base['data_dir'])/'events.jsonl'
            base_events=[scrub(json.loads(line)) for line in base_source.read_text(encoding='utf-8').splitlines() if line.strip()] if base_source.exists() else []
            base_usage=Limits(base['data_dir']).summary()
            baseline=(base,base_events,base_usage)
            generated['evidence/baseline_events.jsonl']='\n'.join(json.dumps(x) for x in base_events)+ ('\n' if base_events else '')
            generated['evidence/baseline_usage.json']=json.dumps(base_usage,indent=2)
        generated['evidence/RUN_SUMMARY.md']=overview(config,events,usage,baseline)
        check=Path(config['data_dir'])/'connection_check.json'
        if check.exists():
            generated['evidence/connection_check.json']=json.dumps(scrub(json.loads(check.read_text(encoding='utf-8'))),indent=2)
        failure=Path(config['data_dir'])/'connection_error.json'
        if failure.exists():
            generated['evidence/connection_error.json']=json.dumps(scrub(json.loads(failure.read_text(encoding='utf-8'))),indent=2)
    profiles_file=ROOT/'docs'/'PROFILES.json'
    profiles=json.loads(profiles_file.read_text(encoding='utf-8')) if profiles_file.exists() else {}
    manifest = {'generated_utc': datetime.now(timezone.utc).isoformat(),
                'submission_scope':'Partial academic submission of completed source, documentation and offline verification',
                'prepared_for_partial_submission':True,
                'students':profiles.get('students',[]),
                'run_logs_included': bool(events),
                'live_results_verified': False,
                'submission_ready': False,
                'assignment_names_match':config['assignment_names_match'] if args.config else None,
                'remaining': 'Assigned course group number and contribution split not supplied. Live profiles/account eligibility, economic outcomes, measured baseline comparison and individual live defense remain unverified.',
                'sha256': {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files if p.exists()}}
    generated['SUBMISSION_STATUS.json'] = json.dumps(manifest, indent=2)
    output = Path(args.output).resolve()
    if output.suffix != '.zip':
        raise ValueError('Output must end in .zip')
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            if path.exists() and '__pycache__' not in path.parts:
                archive.write(path, path.relative_to(ROOT).as_posix())
        for name, text in generated.items():
            archive.writestr(name, text)
    print('Created:', output)
    print('Prepared as a PARTIAL submission. Run logs included:', bool(events), '; live results remain unverified.')


if __name__ == '__main__':
    main()
