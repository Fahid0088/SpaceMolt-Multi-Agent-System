"""Offline cloud state and credential tests; never call GitHub or SpaceMolt."""
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock,patch

from enterprise.limits import Limits
from enterprise.memory import Memory
from scripts.cloud_runner import state_bytes,restore_bytes,restore_previous,seed_credentials,run_cloud


def config(directory):
    return {'data_dir':str(directory),'pilots':[{'username':'Muna_Fahid'},{'username':'Muna_Abdullah'}]}


def response(data):
    obj=MagicMock(status_code=200)
    obj.json.return_value=data
    return obj


class CloudTests(unittest.TestCase):
    def test_task_lock_and_budget_survive_export_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            original=config(Path(directory)/'one')
            restored=config(Path(directory)/'two')
            job={'task_id':'one','pilot':'Muna_Fahid','kind':'assess'}
            Memory(original['data_dir']).claim(job,'mining')
            Limits(original['data_dir']).reserve('fixture',123)
            restore_bytes(restored,state_bytes(original))
            self.assertEqual(Limits(restored['data_dir']).summary()['requests'],1)
            self.assertEqual(Limits(restored['data_dir']).summary()['charged_tokens'],123)
            with self.assertRaises(RuntimeError):
                Memory(restored['data_dir']).claim(job,'mining')

    def test_state_never_contains_unlisted_credential_files(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg=config(directory)
            (Path(directory)/'credentials.txt').write_text('FAKE_PRIVATE_SECRET',encoding='utf-8')
            archive=zipfile.ZipFile(io.BytesIO(state_bytes(cfg)))
            self.assertNotIn('credentials.txt',archive.namelist())
            self.assertNotIn(b'FAKE_PRIVATE_SECRET',b''.join(archive.read(n) for n in archive.namelist()))

    def test_unexpected_path_is_rejected(self):
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,'w') as archive:
            archive.writestr('../outside.txt','bad')
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                restore_bytes(config(directory),buffer.getvalue())

    def test_wrong_pilot_state_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            first=config(Path(directory)/'one')
            second=config(Path(directory)/'two')
            second['pilots']=[{'username':'OTHER-A'},{'username':'OTHER-B'}]
            with self.assertRaises(ValueError):
                restore_bytes(second,state_bytes(first))

    def test_missing_cloud_secret_is_named_without_disclosing_values(self):
        with patch.dict('os.environ',{},clear=True),patch('keyring.set_password') as save:
            with self.assertRaisesRegex(ValueError,'SPACEMOLT_PASSWORD_FAHID'):
                seed_credentials(config('unused'),False)
            save.assert_not_called()

    def test_secrets_are_stored_in_vault_and_removed_from_worker_environment(self):
        secrets={'SPACEMOLT_PASSWORD_FAHID':'FAKE-A-PRIVATE','SPACEMOLT_PASSWORD_ABDULLAH':'FAKE-B-PRIVATE','GROQ_API_KEY':'FAKE-GROQ-PRIVATE'}
        with patch.dict('os.environ',secrets,clear=True),patch('keyring.set_password') as save:
            seed_credentials(config('unused'),True)
            import os
            self.assertNotIn('SPACEMOLT_PASSWORD_FAHID',os.environ)
            self.assertNotIn('SPACEMOLT_PASSWORD_ABDULLAH',os.environ)
            self.assertEqual(save.call_count,3)

    def test_prior_run_without_state_cannot_reset_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            client=MagicMock()
            client.get.side_effect=[response({'workflow_runs':[{'id':20},{'id':10}]}),response({'artifacts':[]})]
            with patch.dict('os.environ',{'GITHUB_REPOSITORY':'test/repo','GITHUB_RUN_ID':'20','GITHUB_RUN_ATTEMPT':'1','GITHUB_TOKEN':'FAKE-PRIVATE-TOKEN'}),patch('requests.Session') as factory:
                factory.return_value.__enter__.return_value=client
                with self.assertRaisesRegex(RuntimeError,'previous cloud execution'):
                    restore_previous(config(directory))
            self.assertFalse((Path(directory)/'cloud-restored.ok').exists())

    def test_previous_artifact_restores_the_existing_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            old=config(Path(directory)/'old')
            new=config(Path(directory)/'new')
            Limits(old['data_dir']).reserve('fixture',123)
            outer=io.BytesIO()
            with zipfile.ZipFile(outer,'w') as archive:
                archive.writestr('spacemolt-state.zip',state_bytes(old))
            download=response({})
            download.content=outer.getvalue()
            client=MagicMock()
            client.get.side_effect=[response({'workflow_runs':[{'id':20},{'id':10}]}),response({'artifacts':[{
                'id':99,'name':'spacemolt-state-attempt-1','created_at':'2026-12-02T00:00:00Z','expired':False,'workflow_run':{'id':10}}]}),download]
            with patch.dict('os.environ',{'GITHUB_REPOSITORY':'test/repo','GITHUB_RUN_ID':'20','GITHUB_RUN_ATTEMPT':'1','GITHUB_TOKEN':'FAKE-PRIVATE-TOKEN'}),patch('requests.Session') as factory:
                factory.return_value.__enter__.return_value=client
                restore_previous(new)
            self.assertTrue((Path(new['data_dir'])/'cloud-restored.ok').exists())
            self.assertEqual(Limits(new['data_dir']).summary()['requests'],1)

    def test_restore_failure_blocks_gameplay_before_credentials_are_read(self):
        from enterprise.config import ROOT
        with tempfile.TemporaryDirectory() as directory:
            cfg=json.loads((ROOT/'config.group.json').read_text(encoding='utf-8'))
            cfg['data_dir']=directory
            cfg['fresh_nebula_pilots_confirmed']=True
            path=Path(directory)/'config.json'
            path.write_text(json.dumps(cfg),encoding='utf-8')
            with patch('scripts.cloud_runner.seed_credentials') as seed:
                with self.assertRaisesRegex(RuntimeError,'restoration must succeed'):
                    run_cloud(path,'one-decision')
                seed.assert_not_called()

    def test_local_check_stall_terminates_only_owned_read_only_child(self):
        import subprocess
        from run_assignment import bounded_check
        child=MagicMock()
        child.wait.side_effect=subprocess.TimeoutExpired('fixture-check',90)
        with patch('run_assignment.subprocess.Popen',return_value=child),patch('run_assignment.stop_process') as stop:
            with self.assertRaisesRegex(RuntimeError,'90 seconds'):
                bounded_check('config.group.json')
            stop.assert_called_once_with(child)


if __name__=='__main__':
    unittest.main()
