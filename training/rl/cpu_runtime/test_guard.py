"""Exercise deployed functions without importing GPU training dependencies."""
import ast
import asyncio
from copy import deepcopy
import json
import logging
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from sandbox_memory_guard import ResourceLimitExceeded, SandboxMemoryGuard, resource_response, cleanup_worker_containers


def functions(path, names, context):
    tree = ast.parse(path.read_text())
    body = [ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0)]
    body += [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
             and node.name in names]
    assert len(body) == len(names) + 1
    module = ast.fix_missing_locations(ast.Module(body=body, type_ignores=[]))
    exec(compile(module, str(path), 'exec'), context)
    return context


class GuardTest(unittest.IsolatedAsyncioTestCase):
    def test_cleanup_only_stops_exited_worker_containers(self):
        rows = [{'id': 'tmax-12-own', 'bundle': '/test/episodes/tmax-12-own'},
                {'id': 'tmax-123-other', 'bundle': '/test/episodes/tmax-123-other'}]
        with patch.dict('os.environ', {'TMAX_OCI_LOCAL_ROOT': '/test'}), \
                patch('subprocess.check_output', return_value=json.dumps(rows)), \
                patch('subprocess.run') as run:
            self.assertEqual(cleanup_worker_containers(12), ['tmax-12-own'])
        self.assertEqual(run.call_args.args[0][-3:], ['delete', '--force', 'tmax-12-own'])
        run.assert_called_once()

    def test_namespace_proc_includes_exec_outside_init_tree(self):
        guard = object.__new__(SandboxMemoryGuard)
        guard.pid = 10
        guard.proc_root = Path('/proc/10/root/proc')
        guard.limit_bytes = 100
        entries = [NS(name=str(pid), path=str(guard.proc_root / str(pid))) for pid in [1, 11]]

        def read(path):
            pid = int(path.parent.name)
            if path.name == 'smaps_rollup':
                return 'Pss: 1 kB\n'
            fields = ['0'] * 22
            fields[0], fields[1], fields[21] = 'S', '0', '2'
            return f'{pid} (test) ' + ' '.join(fields)

        with patch('os.scandir') as scan, patch('os.readlink', side_effect=PermissionError), \
                patch.object(Path, 'read_text', read), patch('os.sysconf', return_value=4096):
            scan.return_value.__enter__.return_value = iter(entries)
            rss, pss, pids = guard.snapshot()
        scan.assert_called_once_with(guard.proc_root)
        self.assertEqual(set(pids), {1, 11})
        self.assertEqual(rss, 16384)
        self.assertEqual(pss, 2048)

    async def test_record_before_kill_and_precise_response(self):
        with tempfile.TemporaryDirectory() as root:
            guard = object.__new__(SandboxMemoryGuard)
            guard.pid = 123
            guard.kill_command = ['crun', 'kill', 'test-container', 'KILL']
            guard.container_id = 'test-container'
            guard.namespace = 'pid:[42]'
            guard.marker = Path(root) / 'resource-limit.json'
            guard.limit_bytes = 100
            guard.peak_pss = 0
            guard.triggered = False
            guard.exited = lambda: False
            guard.snapshot = lambda: (200, 150, ['123', '124'])

            def kill(command, **kwargs):
                self.assertEqual(command, guard.kill_command)
                self.assertTrue(guard.marker.exists())
                self.assertEqual(json.loads(guard.marker.read_text())['limit_bytes'], 100)

            with patch('subprocess.run', side_effect=kill) as sent:
                with self.assertRaises(ResourceLimitExceeded):
                    await guard.monitor()
            sent.assert_called_once()
            response = resource_response(root)
            self.assertEqual(response['exit_status'], 'ResourceLimitExceeded')
            self.assertIsNone(response['eval_report']['reward'])

    async def test_resource_abort_skips_tito_export_and_filters_whole_group(self):
        reply = {'exit_status': 'ResourceLimitExceeded', 'reward': 0.0,
                 'eval_report': {'reward': None, 'resource_abort': {'reason': 'sandbox_memory_limit'}}}
        sample, tracer = await self.generate(reply)
        self.assertEqual(sample.status, 'aborted')
        self.assertIsNone(sample.reward)
        self.assertIsNone(sample.metadata['reward'])
        self.assertEqual(sample.metadata['abort_reason'], 'sandbox_memory_limit')
        tracer.close.assert_awaited_once()
        tracer.collect_samples.assert_not_awaited()
        group = [NS(status='completed', reward=1.0) for _ in range(7)] + [sample]
        ctx = functions(MILES / 'miles/rollout/filter_hub/common_filters.py',
                        ['apply_aborted_filter'], dict(Sample=self.Sample, FilterOutput=NS, iter_samples=iter))
        result = ctx['apply_aborted_filter'](NS(), group)
        self.assertFalse(result.keep)
        self.assertEqual(result.reason, 'group_has_aborted')

    async def test_regular_zero_reward_still_exports(self):
        sample, tracer = await self.generate({'exit_status': 'Submitted', 'reward': 0.0,
                                              'eval_report': {'reward': 0.0}})
        self.assertEqual(sample.status, 'completed')
        self.assertEqual(sample.reward, 0.0)
        tracer.collect_samples.assert_awaited_once()
        tracer.close.assert_not_awaited()  # Actual collect_samples owns cleanup.

    async def test_exit_137_without_protection_marker_not_resource_aborted(self):
        sample, tracer = await self.generate({'exit_status': 'AgentError', 'exit_code': 137})
        self.assertEqual(sample.status, 'completed')
        tracer.collect_samples.assert_awaited_once()
        with tempfile.TemporaryDirectory() as root:
            self.assertIsNone(resource_response(root))

    async def generate(self, metadata):
        self.Sample = NS(Status=NS(ABORTED='aborted'))
        tracer = NS(session_id='unit-session', session_server_id='local',
                    session_server_instance_id='instance', base_url='http://local/session',
                    close=AsyncMock(), collect_samples=AsyncMock(return_value=NS(
                        samples=[NS(status='completed', reward=0.0, metadata={})])))
        ctx = dict(Sample=self.Sample, GenerateFnOutput=NS, deepcopy=deepcopy,
                   logger=logging.getLogger('guard_test'), time=__import__('time'),
                   OpenAIEndpointTracer=NS(create=AsyncMock(return_value=tracer)),
                   load_function=lambda path: AsyncMock(return_value=metadata),
                   build_chat_request_kwargs=lambda params: params,
                   SESSION_ROLLOUT_METRICS_KEY='metrics', httpx=NS(TransportError=ConnectionError))
        functions(MILES/'miles/rollout/generate_hub/agentic_tool_call.py', ['generate'], ctx)
        result = await ctx['generate'](NS(args=NS(partial_rollout=False, session_server_addrs=['local'],
            use_session_server='v2', sglang_speculative_algorithm=None, custom_agent_function_path='unit'),
            sample=NS(prompt='task', metadata={}, reward=None), sampling_params={}))
        return result.samples[0], tracer


if __name__ == '__main__':
    MILES = Path(sys.argv.pop(1))
    unittest.main()
