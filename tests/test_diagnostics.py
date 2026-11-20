"""Nested SDK errors stay useful while credential-bearing instances stay private."""
import unittest
from jsonschema import Draft202012Validator

from enterprise.diagnostics import error_details,explain_error
from scripts.evidence import remember_secret


class DiagnosticTests(unittest.TestCase):
    def test_nested_group_reports_underlying_exception(self):
        error=ExceptionGroup('outer',[ExceptionGroup('inner',[ConnectionError('connection refused')])])
        self.assertEqual(error_details(error),[{'type':'ConnectionError','message':'connection refused'}])

    def test_schema_error_does_not_render_password_instance(self):
        schema={'type':'object','required':['missing_field']}
        error=next(Draft202012Validator(schema).iter_errors({'password':'NEVER-RENDER-THIS-INSTANCE'}))
        text=explain_error(ExceptionGroup('SDK group',[error]))
        self.assertIn('ValidationError',text)
        self.assertNotIn('NEVER-RENDER',text)

    def test_registered_secrets_are_redacted_in_nested_messages(self):
        remember_secret('PRIVATE-TEST-PASSWORD-123')
        text=explain_error(ExceptionGroup('outer',[ValueError('password=PRIVATE-TEST-PASSWORD-123')]))
        self.assertNotIn('PRIVATE-TEST-PASSWORD',text)

    def test_sdk_argument_errors_remain_actionable(self):
        text=explain_error(ExceptionGroup('outer',[TypeError("list_tools() got an unexpected keyword argument 'cursor'")]))
        self.assertIn('unexpected keyword',text)

    def test_connection_stage_message_is_preserved(self):
        self.assertIn('pilot login failed',explain_error(RuntimeError('pilot login failed: timeout')))

    def test_plain_mcp_login_error_keeps_server_reason(self):
        from enterprise.game import unpack,Rejected
        from types import SimpleNamespace
        result=SimpleNamespace(is_error=True,structured_content=None,
                               content=[SimpleNamespace(type='text',text='invalid_credentials: pilot password is incorrect')])
        with self.assertRaises(Rejected) as caught:
            unpack(result)
        self.assertEqual(caught.exception.code,'invalid_credentials')
        self.assertIn('pilot password is incorrect',str(caught.exception))

    def test_structured_error_reason_is_redacted(self):
        from enterprise.game import unpack,Rejected
        from types import SimpleNamespace
        remember_secret('PRIVATE-LOGIN-123456')
        result=SimpleNamespace(is_error=True,structured_content={},content=[SimpleNamespace(type='text',text='{"error":{"code":"invalid_login","message":"Rejected PRIVATE-LOGIN-123456"}}')])
        with self.assertRaises(Rejected) as caught:
            unpack(result)
        self.assertEqual(caught.exception.code,'invalid_login')
        self.assertNotIn('PRIVATE-LOGIN-123456',str(caught.exception))

    def test_password_retry_is_limited_to_credential_rejections(self):
        from enterprise.diagnostics import credentials_rejected
        from enterprise.game import Rejected
        self.assertTrue(credentials_rejected(Rejected('invalid_credentials')))
        self.assertTrue(credentials_rejected(Rejected('mcp_error','Invalid username or password')))
        self.assertFalse(credentials_rejected(Rejected('mcp_error','Unknown parameter password')))
        self.assertFalse(credentials_rejected(TimeoutError()))

    def test_mcp_initialization_retries_transient_connection_once(self):
        import asyncio
        from unittest.mock import AsyncMock,patch
        from enterprise.game import Game
        game=Game('TEST')
        game._connect_once=AsyncMock(side_effect=[ConnectionError('temporary connection failure'),game])
        with patch('enterprise.game.asyncio.sleep',new=AsyncMock()):
            self.assertIs(asyncio.run(game.__aenter__()),game)
        self.assertEqual(game._connect_once.await_count,2)

    def test_schema_failures_are_not_retried_as_network_failures(self):
        import asyncio
        from unittest.mock import AsyncMock
        from enterprise.game import Game
        game=Game('TEST')
        game._connect_once=AsyncMock(side_effect=ValueError('Invalid schema'))
        with self.assertRaises(ValueError):
            asyncio.run(game.__aenter__())
        self.assertEqual(game._connect_once.await_count,1)

    def test_connection_check_retries_only_rejected_pilot_and_checks_both(self):
        import asyncio,json,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from enterprise.config import ROOT
        from enterprise.game import Rejected
        from run_assignment import check_connections
        attempts={}
        class FakeGame:
            def __init__(self,username):
                self.username=username
                self.schemas={}
            async def __aenter__(self):
                return self
            async def __aexit__(self,*exc):
                return False
            async def login(self):
                attempts[self.username]=attempts.get(self.username,0)+1
                if self.username=='PRACTICE-A' and attempts[self.username]==1:
                    raise Rejected('invalid_credentials')
            async def call(self,*args):
                return {'player':{'username':self.username,'empire':'nebula'}}
        with tempfile.TemporaryDirectory() as directory:
            config=json.loads((ROOT/'config.example.json').read_text(encoding='utf-8'))
            config['data_dir']=str(Path(directory)/'run')
            path=Path(directory)/'config.json'
            path.write_text(json.dumps(config),encoding='utf-8')
            with patch('enterprise.game.Game',FakeGame),patch('run_assignment.require_credentials'),patch('getpass.getpass',return_value='FAKE-PRIVATE-PILOT-PASSWORD'),patch('keyring.set_password') as save:
                asyncio.run(check_connections(path,repair_passwords=True))
            self.assertEqual(attempts,{'PRACTICE-A':2,'PRACTICE-B':1})
            save.assert_called_once_with('spacemolt-course-test','PRACTICE-A','FAKE-PRIVATE-PILOT-PASSWORD')


if __name__=='__main__':
    unittest.main()
