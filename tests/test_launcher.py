"""Launcher/config/export regressions. No game or model provider is contacted."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from enterprise.config import ROOT,load
from scripts.run_report import overview
from run_assignment import require_credentials, workers,port_open


class LauncherTests(unittest.TestCase):
    def test_supplied_names_supported_and_pdf_mismatch_disclosed(self):
        config=load(ROOT/'config.group.json',require_fresh=False)
        self.assertEqual([p['username'] for p in config['pilots']],['MunaGroup_Fahid','MunaGroup_Abdullah'])
        self.assertFalse(config['assignment_names_match'])

    def test_missing_freshness_confirmation_blocks_assessed_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            config=json.loads((ROOT/'config.group.json').read_text(encoding='utf-8'))
            config['fresh_nebula_pilots_confirmed']=False
            path=Path(directory)/'config.json'
            path.write_text(json.dumps(config),encoding='utf-8')
            with self.assertRaises(ValueError):
                load(path)
            self.assertEqual(load(path,require_fresh=False)['mode'],'assessed')

    def test_missing_credentials_fail_before_workers_or_gameplay(self):
        config=load(ROOT/'config.group.json',require_fresh=False)
        with patch('keyring.get_password',return_value=None),patch.dict('os.environ',{},clear=True):
            with self.assertRaisesRegex(ValueError,'Missing saved password'):
                require_credentials(config)

    def test_overview_does_not_invent_zero_for_missing_profile_counters(self):
        config=load(ROOT/'config.group.json',require_fresh=False)
        text=overview(config,[],{'requests':0})
        self.assertIn('Unknown',text)
        self.assertIn('No baseline run was supplied',text)
        self.assertIn('https://spacemolt.com/player/MunaGroup_Fahid',text)

    def test_overview_combines_only_actual_known_counters(self):
        config=load(ROOT/'config.group.json',require_fresh=False)
        events=[]
        for name,ore in [('MunaGroup_Fahid',8),('MunaGroup_Abdullah',12)]:
            events.append({'event':'mcp.response','data':{'action':'get_status','response':{'player':{'username':name,'stats':{'ore_mined':ore}}}}})
        text=overview(config,events,{'requests':0})
        self.assertIn('| ore_mined | 8 | 12 | 20 |',text)
        self.assertIn('| credits_earned | Unknown | Unknown | Unknown |',text)

    def test_launcher_starts_four_real_services_and_cleans_them_up(self):
        from tests.test_a2a_processes import free_port
        with tempfile.TemporaryDirectory() as directory:
            config=json.loads((ROOT/'config.example.json').read_text(encoding='utf-8'))
            config['data_dir']=str(Path(directory)/'state')
            ports=[]
            for pilot in config['pilots']:
                for role in pilot['workers']:
                    port=free_port()
                    while port in ports:
                        port=free_port()
                    ports.append(port)
                    pilot['workers'][role]='http://127.0.0.1:'+str(port)
            path=Path(directory)/'config.json'
            path.write_text(json.dumps(config),encoding='utf-8')
            with workers(load(path),path) as processes:
                self.assertEqual(len(processes),4)
                self.assertTrue(all(port_open(port) for port in ports))
            self.assertTrue(all(process.poll() is not None for process in processes))
            deadline=time.monotonic()+5
            while any(port_open(port) for port in ports) and time.monotonic()<deadline:
                time.sleep(0.1)
            self.assertFalse(any(port_open(port) for port in ports))


if __name__=='__main__':
    unittest.main()
