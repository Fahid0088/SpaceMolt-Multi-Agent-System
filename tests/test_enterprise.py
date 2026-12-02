"""Meaningful offline regression tests; never call SpaceMolt or a model provider."""
import asyncio
import json
import tempfile
import time
import unittest
from unittest.mock import patch
from unittest.mock import AsyncMock
from types import SimpleNamespace

from enterprise.agents import Engine
from enterprise.game import allowed, safety_check, state_view, validate, local_travel_bound, Game, Rejected
from enterprise.limits import Limits, LimitReached
from enterprise.memory import Memory
from scripts.evidence import scrub, remember_secret
from tests.support import FixtureGame, SCHEMA, config


class MemoryTests(unittest.TestCase):
    def test_completed_duplicate_is_bound_to_exact_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = Memory(directory)
            job = {'task_id': 'one', 'pilot': 'A', 'kind': 'assess'}
            self.assertIsNone(memory.claim(job, 'mining'))
            memory.finish('one', {'receipt': 1})
            self.assertEqual(Memory(directory).claim(job, 'mining'), {'receipt': 1})
            with self.assertRaises(ValueError):
                memory.claim({**job, 'pilot': 'B'}, 'mining')

    def test_crash_blocks_same_pilot_until_audited_reconciliation(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = Memory(directory)
            memory.claim({'task_id': 'one', 'pilot': 'A'}, 'trading')
            memory = Memory(directory)  # fresh process equivalent, durable DB
            with self.assertRaises(RuntimeError):
                memory.claim({'task_id': 'two', 'pilot': 'A'}, 'mining')
            memory.reconcile('one', 'applied', 'Verified live exchange receipt 123')
            self.assertIsNone(memory.claim({'task_id': 'two', 'pilot': 'A'}, 'mining'))

    def test_outbox_survives_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            Memory(directory).queue('http://127.0.0.1:1', {'task_id': 'one'})
            self.assertEqual(Memory(directory).pending()[0]['id'], 'one')


class SafetyTests(unittest.TestCase):
    def test_resource_agent_leaves_depleted_deposit_and_trader_reserves_missions(self):
        from enterprise.policy import assess
        game=FixtureGame('TEST')
        observation={'view':{'cargo_used':10,'cargo_capacity':50,'cargo':{'iron_ore':10},'docked':False,'poi_id':'belt'},
                     'get_poi':{'type':'asteroid_belt','resources':[{'resource_id':'iron_ore','remaining':0}]}}
        result=assess('mining',observation,game,config('unused')['safety'])
        self.assertTrue(result['facts']['deposit_depleted'])
        self.assertFalse(any(p['action']=='mine' for p in result['proposals']))
        observation['view']['docked']=True
        observation['get_active_missions']={'missions':[{'id':'mission','required_ore':30}]}
        result=assess('trading',observation,game,config('unused')['safety'])
        self.assertTrue(result['facts']['mission_cargo_reserved'])
        self.assertFalse(any(p['action']=='sell' for p in result['proposals']))

    def test_arguments_cannot_override_auth_action_or_unknown_fields(self):
        for args in ({'action': 'attack'}, {'session_id': 'secret'}, {'unknown': 1}, {'quantity': True}, {'quantity': -1}):
            with self.assertRaises(ValueError):
                validate(SCHEMA, 'sell', args)
        with self.assertRaises(ValueError):
            allowed('mining', 'spacemolt', 'sell')
        with self.assertRaises(ValueError):
            allowed('trading', 'spacemolt_storage', 'deposit')

    def test_sale_hull_cargo_and_travel_checks(self):
        limits = config('unused')['safety']
        view = {'hull': 100, 'max_hull': 100, 'fuel': 12, 'docked': True,
                'cargo': {'iron_ore': 10}, 'cargo_used': 10, 'cargo_capacity': 20}
        safety_check('sell', {'id': 'iron_ore', 'quantity': 10}, view, limits)
        for action, args, state, route in [
            ('sell', {'id': 'iron_ore', 'quantity': 11}, view, None),
            ('sell', {'id': 'iron_ore', 'quantity': 1}, {**view, 'hull': 20}, None),
            ('travel', {'id': 'belt'}, {**view, 'docked': False}, {}),
            ('travel', {'id': 'belt'}, {**view, 'docked': False, 'fuel': 11}, {'local_roundtrip_fuel': 10}),
            ('mine', {}, {**view, 'docked': False, 'cargo_used': 20}, None),
        ]:
            with self.assertRaises(ValueError):
                safety_check(action, args, state, limits, route)
        safety_check('travel', {'id': 'belt'}, {**view, 'docked': False}, limits, {'local_roundtrip_fuel': 10})

    def test_zero_jump_estimate_does_not_authorize_local_travel(self):
        view={'hull':100,'max_hull':100,'fuel':1,'docked':False}
        with self.assertRaises(ValueError):
            safety_check('travel',{'id':'belt'},view,config('unused')['safety'],{'estimated_fuel':0})
        chart={'pois':[{'id':'a','position':{'x':0,'y':0}}, {'id':'b','position':{'x':16,'y':0}}]}
        cost=local_travel_bound({'speed':3,'scale':2},chart,'a','b',60)
        self.assertGreater(cost['local_roundtrip_fuel'],0)
        self.assertEqual(cost['distance_au'],16)

    def test_official_player_location_and_docking_fields(self):
        state={'player':{'current_poi':'station','current_system':'haven','docked_at_base':'base'},
               'ship':{'hull':10,'max_hull':10,'cargo':[]}}
        view=state_view(state)
        self.assertTrue(view['docked'])
        self.assertEqual(view['poi_id'],'station')

    def test_secret_redaction_handles_nested_and_embedded_values(self):
        remember_secret('arbitrary-private-value')
        result = json.dumps(scrub({'password': 'hidden', 'nested': ['session_id=abcde', 'arbitrary-private-value']}))
        self.assertNotIn('hidden', result)
        self.assertNotIn('abcde', result)
        self.assertNotIn('arbitrary-private-value', result)


class LimitTests(unittest.TestCase):
    def test_atomic_token_reservation_and_rolling_minute(self):
        with tempfile.TemporaryDirectory() as directory:
            limits = Limits(directory)
            one = limits.reserve('fixture', 200000)
            with self.assertRaises(LimitReached):
                limits.reserve('fixture', 50001)
            limits.complete(one, 5, 5)
            limits.reserve('fixture', 100)
            with self.assertRaises(LimitReached):
                limits.reserve('fixture', 100)
            self.assertEqual(limits.summary()['charged_tokens'], 110)

    def test_request_and_runtime_caps_include_open_sessions(self):
        with tempfile.TemporaryDirectory() as directory:
            limits = Limits(directory)
            session = limits.start()
            with limits.connect() as db:
                db.execute('UPDATE sessions SET started=?', (time.time()-28801,))
            with self.assertRaises(LimitReached):
                limits.check_runtime(True)
            limits.stop(session)

    def test_concurrent_reservations_share_one_rate_limit(self):
        from concurrent.futures import ThreadPoolExecutor
        with tempfile.TemporaryDirectory() as directory:
            Limits(directory)
            def reserve(_):
                try:
                    Limits(directory).reserve('fixture',100)
                    return True
                except LimitReached:
                    return False
            with ThreadPoolExecutor(max_workers=3) as pool:
                self.assertEqual(sum(pool.map(reserve,range(3))),2)

    def test_request_cap_survives_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            limits=Limits(directory)
            with limits.connect() as db:
                db.executemany('INSERT INTO calls VALUES(NULL,?,?,?,?,?,?)',
                               [(time.time()-120,'fixture',1,1,0,'ok')]*300)
            with self.assertRaises(LimitReached):
                Limits(directory).reserve('fixture',1)


class GatewayTests(unittest.IsolatedAsyncioTestCase):
    async def test_expired_session_reauthenticates_read_query_once(self):
        game=Game('TEST')
        game.schemas={'spacemolt':SimpleNamespace(input_schema=SCHEMA)}
        response=SimpleNamespace(structured_content={'success':True},content=[],is_error=False)
        game.session=SimpleNamespace(call_tool=AsyncMock(side_effect=[Rejected('session_invalid'),response]))
        game.login=AsyncMock()
        self.assertEqual(await game.call('spacemolt','get_status'),{'success':True})
        game.login.assert_awaited_once()
        self.assertEqual(game.session.call_tool.await_count,2)

    async def test_mutation_timeout_is_never_retried(self):
        game=Game('TEST')
        game.schemas={'spacemolt':SimpleNamespace(input_schema=SCHEMA)}
        game.session=SimpleNamespace(call_tool=AsyncMock(side_effect=TimeoutError()))
        with self.assertRaises(TimeoutError):
            await game.call('spacemolt','sell',{'id':'iron_ore','quantity':1})
        self.assertEqual(game.session.call_tool.await_count,1)

    async def test_missing_worker_preserves_pending_payload(self):
        import httpx
        from enterprise.coordinator import deliver
        with tempfile.TemporaryDirectory() as directory:
            memory=Memory(directory)
            payload={'task_id':'one','pilot':'TEST','kind':'assess'}
            memory.queue('http://127.0.0.1:1',payload)
            with patch('enterprise.coordinator.send_task',new=AsyncMock(side_effect=httpx.ConnectError('offline'))), patch('enterprise.coordinator.asyncio.sleep',new=AsyncMock()):
                with self.assertRaises(RuntimeError):
                    await deliver(config(directory),memory,'http://127.0.0.1:1',payload)
            self.assertEqual(Memory(directory).pending()[0]['id'],'one')


class PlannerTests(unittest.TestCase):
    def test_four_live_roles_fit_provider_prompt_budget(self):
        from enterprise.coordinator import pick
        from enterprise.memory import canonical
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as directory:
            cfg=config(directory)
            cfg['objective']='Coordinate local mining and genuine exchange sales.'
            client=Mock()
            client.chat.completions.create.return_value=SimpleNamespace(
                usage=SimpleNamespace(prompt_tokens=100,completion_tokens=20),
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"candidate_id":0,"rationale":"Acquire resources"}'))])
            assessments=[]
            for pilot in ('Muna_Fahid','Muna_Abdullah'):
                for role in ('mining','trading'):
                    assessments.append({'task_id':pilot+role,'pilot':pilot,'role':role,'status':'assessed',
                        'facts':{},'observed_at':time.time(),
                        'observation':{'view':{'hull':95,'max_hull':95},
                            'get_missions':'board '*10000,'market':{'iron_ore_bid':12},
                            'get_system':{'rendered_text':'nearby '*10000,'pois':[{'id':'commerce_fields'}]}},
                        'proposals':[{'tool':'spacemolt','action':'undock','arguments':{},'reason':'Acquire resources','priority':1},
                                     {'tool':'spacemolt','action':'get_status','arguments':{},'reason':'Observe','priority':-10}]})
            pick(cfg,assessments,Memory(directory),Limits(directory),client)
            messages=client.chat.completions.create.call_args.kwargs['messages']
            self.assertLessEqual(len(canonical(messages).encode('utf-8')),7000)
            self.assertIn('Muna_Fahid',messages[1]['content'])
            self.assertIn('Muna_Abdullah',messages[1]['content'])
            self.assertIn('iron_ore_bid',messages[1]['content'])

    def test_large_status_cannot_hide_market_from_planner(self):
        from enterprise.coordinator import pick
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as directory:
            cfg=config(directory)
            cfg['objective']='fixture'
            client=Mock()
            client.chat.completions.create.return_value=SimpleNamespace(
                usage=SimpleNamespace(prompt_tokens=30,completion_tokens=10),
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"candidate_id":0,"rationale":"Read actual demand"}'))])
            assessment={'task_id':'assessment','pilot':'TEST','role':'trading','status':'assessed',
                        'facts':{},'analysis':'fixture','observed_at':time.time(),
                        'observation':{'status':{'huge':'x'*20000},'market':{'iron_ore_bid':12}},
                        'proposals':[{'tool':'spacemolt','action':'get_status','arguments':{},'reason':'fixture','priority':0}]}
            pick(cfg,[assessment],Memory(directory),Limits(directory),client)
            messages=client.chat.completions.create.call_args.kwargs['messages']
            self.assertIn('iron_ore_bid',messages[1]['content'])
            self.assertNotIn('x'*1000,messages[1]['content'])

    def test_bad_model_choice_still_records_real_usage(self):
        from enterprise.coordinator import pick
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as directory:
            cfg=config(directory)
            cfg['objective']='fixture-only objective'
            limits=Limits(directory)
            client=Mock()
            client.chat.completions.create.return_value=SimpleNamespace(
                usage=SimpleNamespace(prompt_tokens=20,completion_tokens=10),
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"candidate_id":999,"rationale":"invalid fixture"}'))])
            assessment={'task_id':'assessment','pilot':'TEST','role':'mining','status':'assessed',
                        'facts':{},'analysis':'fixture','observed_at':time.time(),'observation':{},
                        'proposals':[{'tool':'spacemolt','action':'get_status','arguments':{},'reason':'fixture','priority':0}]}
            with self.assertRaises(ValueError):
                pick(cfg,[assessment],Memory(directory),limits,client)
            self.assertEqual(limits.summary()['requests'],1)
            self.assertEqual(limits.summary()['charged_tokens'],30)

    def test_provider_timeout_retains_budget_reservation(self):
        from enterprise.coordinator import pick
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as directory:
            cfg=config(directory)
            cfg['objective']='fixture'
            client=Mock()
            client.chat.completions.create.side_effect=TimeoutError('fixture timeout')
            assessment={'task_id':'assessment','pilot':'TEST','role':'mining','status':'assessed',
                        'facts':{},'analysis':'fixture','observed_at':time.time(),'observation':{},
                        'proposals':[{'tool':'spacemolt','action':'get_status','arguments':{},'reason':'fixture','priority':0}]}
            limits=Limits(directory)
            with self.assertRaises(TimeoutError):
                pick(cfg,[assessment],Memory(directory),limits,client)
            self.assertEqual(limits.summary()['calls_with_unknown_usage'],1)
            self.assertGreater(limits.summary()['charged_tokens'],0)


class EngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.cfg = config(self.temp.name)
        FixtureGame.mutations = 0
        FixtureGame.fail_mutation = FixtureGame.reject_mutation = FixtureGame.fail_after = False
        self.engine = Engine(self.cfg, 'TEST', 'trading', FixtureGame)

    async def asyncTearDown(self):
        self.temp.cleanup()

    async def job(self):
        result = await self.engine.handle({'task_id': 'assessment', 'pilot': 'TEST', 'kind': 'assess'})
        sale = next(i for i, p in enumerate(result['proposals']) if p['action'] == 'sell')
        return {'task_id': 'sale', 'pilot': 'TEST', 'kind': 'execute',
                'assessment_id': 'assessment', 'proposal_index': sale}

    async def test_duplicate_sale_after_restart_executes_once(self):
        job = await self.job()
        result = await self.engine.handle(job)
        self.assertEqual(result['status'], 'server_confirmed')
        restored = Engine(self.cfg, 'TEST', 'trading', FixtureGame)
        self.assertEqual(await restored.handle(job), result)
        self.assertEqual(FixtureGame.mutations, 1)

    async def test_timeout_keeps_pilot_locked(self):
        job = await self.job()
        FixtureGame.fail_mutation = True
        self.assertEqual((await self.engine.handle(job))['status'], 'uncertain')
        self.assertEqual((await self.engine.handle({**job, 'task_id': 'unsafe-retry'}))['status'], 'uncertain')
        self.assertEqual(FixtureGame.mutations, 1)

    async def test_explicit_game_rejection_releases_pilot(self):
        job = await self.job()
        FixtureGame.reject_mutation = True
        self.assertEqual((await self.engine.handle(job))['status'], 'rejected')
        assessment = await self.engine.handle({'task_id': 'new-assessment', 'pilot': 'TEST', 'kind': 'assess'})
        self.assertEqual(assessment['status'], 'assessed')

    async def test_stale_assessment_is_rejected_without_mutation(self):
        job = await self.job()
        with patch('enterprise.agents.time.time', return_value=time.time()+100):
            self.assertEqual((await self.engine.handle(job))['status'], 'rejected')
        self.assertEqual(FixtureGame.mutations, 0)

    async def test_failed_followup_does_not_lose_confirmed_receipt(self):
        job = await self.job()
        FixtureGame.fail_after = True
        result = await self.engine.handle(job)
        self.assertEqual(result['status'], 'server_confirmed')
        self.assertTrue(result['after_unavailable'])
        self.assertEqual((await self.engine.handle(job))['status'], 'server_confirmed')


if __name__ == '__main__':
    unittest.main()
