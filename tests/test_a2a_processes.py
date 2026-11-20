"""Real A2A over loopback between separate OS processes, synthetic game ONLY."""
import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from enterprise.agents import send_task
from run_assignment import stop_process

ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class A2AProcessTests(unittest.TestCase):
    def start(self, directory, role, port):
        process = subprocess.Popen([sys.executable, '-B', '-m', 'tests.support', directory, role, str(port)],
                                   cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        self.processes.append(process)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if process.poll() is not None:
                self.fail('Fixture A2A worker exited before startup')
            try:
                with socket.create_connection(('127.0.0.1', port), timeout=0.1):
                    return process
            except OSError:
                time.sleep(0.1)
        self.fail('Fixture A2A worker startup timed out')

    def test_two_services_handoff_and_duplicate_after_process_restart(self):
        self.processes = []
        try:
            with tempfile.TemporaryDirectory() as directory:
                mining_port, trading_port = free_port(), free_port()
                self.start(directory, 'mining', mining_port)
                trading = self.start(directory, 'trading', trading_port)
                for role, port in [('mining', mining_port), ('trading', trading_port)]:
                    result = asyncio.run(send_task(f'http://127.0.0.1:{port}', {
                        'task_id': 'assessment-' + role, 'pilot': 'TEST', 'kind': 'assess'}))
                    self.assertEqual(result['status'], 'assessed')
                    self.assertEqual(result['role'], role)
                sale = next(i for i, p in enumerate(result['proposals']) if p['action'] == 'sell')
                payload = {'task_id': 'persistent-sale', 'pilot': 'TEST', 'kind': 'execute',
                           'assessment_id': 'assessment-trading', 'proposal_index': sale}
                first = asyncio.run(send_task(f'http://127.0.0.1:{trading_port}', payload))
                self.assertEqual(first['status'], 'server_confirmed')
                self.assertTrue(first['server_response']['fixture_only'])
                stop_process(trading)
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    try:
                        with socket.create_connection(('127.0.0.1',trading_port),timeout=0.1):
                            time.sleep(0.1)
                    except OSError:
                        break
                self.start(directory, 'trading', trading_port)
                recovered = asyncio.run(send_task(f'http://127.0.0.1:{trading_port}', payload))
                self.assertEqual(first, recovered)
                # Stop before TemporaryDirectory cleanup releases SQLite files.
                for process in self.processes:
                    if process.poll() is None:
                        stop_process(process)
        finally:
            for process in self.processes:
                if process.poll() is None:
                    stop_process(process)


if __name__ == '__main__':
    unittest.main()
