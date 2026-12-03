"""M8 补召回：共享核验预算、词面外节目/时长/复制权补位、更新撤回后改判。"""

import json
import os
from pathlib import Path
import subprocess
import sys

from aircheck.airplay_cuts.service import head
from aircheck.http_api import dispatch
from aircheck.primitives import Problem
from aircheck.replay_receipt.service import stored
from aircheck.supplement_recall import VerifyBudget, parse_options
from aircheck.supplement_recall.budget import VerifyBudget as BudgetAlias
from tests import Workspace


AT = 1796176800
FACTS = {'program': 'noon', 'duration': 140, 'max_gap': 2, 'max_loss': 3, 'copy': True}


def hot_row(key, *, copy=False, label='热门词专题录音', tags=('热门词',), group='hot',
            segments=(0, 70, 70, 140), audience=('reader', 'reviewer'),
            opens=AT - 3600, closes=AT + 28800, revision=1):
    return {
        'key': key, 'revision': revision, 'label': label,
        'body': '热门词播报与热点串联，热门词反复出现的一条音轨。',
        'market': 'archive', 'group': group, 'opens': opens, 'closes': closes,
        'audience': list(audience), 'tags': list(tags),
        'fields': {'program': 'noon', 'duration': 140, 'copy_allowed': copy,
                   'ingest_db': -11, 'segments': list(segments)},
    }


def domain_row(key, *, program='noon', duration=140, copy=True, label='归档移交登记底稿',
               body='文号互查与回执底稿，不含热点词面。', tags=('register-bridge',),
               group='records', segments=(0, 140), audience=('reader', 'reviewer'),
               opens=AT - 3600, closes=AT + 28800, revision=1, ingest_db=-11):
    return {
        'key': key, 'revision': revision, 'label': label, 'body': body,
        'market': 'archive', 'group': group, 'opens': opens, 'closes': closes,
        'audience': list(audience), 'tags': list(tags),
        'fields': {'program': program, 'duration': duration, 'copy_allowed': copy,
                   'ingest_db': ingest_db, 'segments': list(segments)},
    }


class TestVerifyBudget(Workspace):
    def test_budget_is_one_shared_counter_with_cap(self):
        budget = VerifyBudget(2)
        self.assertTrue(budget.consume(target='a', route='lexical'))
        self.assertTrue(budget.consume(target='b', route='proximity'))
        self.assertFalse(budget.consume(target='c', route='supplement'))
        self.assertEqual(budget.used, 2)
        self.assertEqual(budget.remaining, 0)
        self.assertTrue(budget.exhausted)
        self.assertEqual([check['target'] for check in budget.checks], ['a', 'b'])
        # 别名指向同一实现，旧词汇也能导入。
        self.assertIs(BudgetAlias, VerifyBudget)

    def test_unlimited_budget_never_stops(self):
        budget = VerifyBudget()
        for _ in range(50):
            self.assertTrue(budget.consume())
        self.assertIsNone(budget.remaining)
        self.assertFalse(budget.exhausted)

    def test_budget_rejects_negative_and_bool(self):
        with self.assertRaisesRegex(Problem, 'INTEGER_OUT_OF_RANGE'):
            VerifyBudget(-1)
        with self.assertRaisesRegex(Problem, 'INTEGER_OUT_OF_RANGE'):
            VerifyBudget(True)


class TestSupplementOptions(Workspace):
    def test_enable_key_aliases_and_nested_object(self):
        self.assertTrue(parse_options({'supplement': True}).enabled)
        self.assertTrue(parse_options({'backfill': True}).enabled)
        self.assertTrue(parse_options({'fill_recall': True}).enabled)
        nested = parse_options({'supplement': {'enabled': True, 'budget': 4, 'slots': 2}})
        self.assertTrue(nested.enabled)
        self.assertEqual(nested.budget_limit, 4)
        self.assertEqual(nested.slots, 2)

    def test_controls_may_live_in_facts(self):
        options = parse_options({}, {'supplement': True, 'verify_budget': 3, 'fill_limit': 1})
        self.assertTrue(options.enabled)
        self.assertEqual(options.budget_limit, 3)
        self.assertEqual(options.slots, 1)

    def test_conflicting_budget_rejected(self):
        with self.assertRaisesRegex(Problem, 'CONFLICTING_VERIFY_BUDGET'):
            parse_options({'verify_budget': 2}, {'verify_budget': 5})
        with self.assertRaisesRegex(Problem, 'CONFLICTING_SUPPLEMENT_OPTION'):
            parse_options({'supplement': True}, {'supplement': False})


class TestSupplementRecallFlow(Workspace):
    def install_scenario(self, rows, batch='supplement-feed'):
        self.desk.stage({'batch': batch, 'rows': rows})
        with self.desk.store.transaction() as tx:
            expected = head(tx).number
        return self.desk.release({'batch': batch, 'expected': expected, 'aliases': [], 'at': AT})

    def query(self, **overrides):
        payload = {'at': AT, 'request': 'sup-query', 'query': '热门词',
                   'facts': dict(FACTS), 'limit': 6}
        payload.update(overrides)
        return self.desk.lookup(payload, self.reader)

    def test_word_miss_is_filled_by_program_duration_copy_match(self):
        # 热门词把四批无复制权音轨顶在前面；词面核准为零时，补位件不靠查询词入选。
        self.install_scenario([hot_row(f'hot-{i}') for i in range(4)] + [domain_row('quiet-fill')])
        plain = self.query(request='plain')
        self.assertEqual(plain['rows'], [])
        self.assertNotIn('supplement', plain)
        self.assertEqual(plain['filters'].get('COPY_NOT_LICENSED'), 4)

        answer = self.query(request='filled', supplement=True)
        self.assertEqual(answer['status'], 'matched')
        self.assertEqual([row['key'] for row in answer['rows']], ['quiet-fill'])
        card = answer['rows'][0]
        self.assertEqual(card['reason'], 'CONTINUOUS_COPY')
        self.assertEqual(card['sources'], ['supplement'])
        self.assertTrue(card['supplement'])
        self.assertTrue(card['details']['supplement_fill'])
        self.assertEqual(card['details']['fill_basis'], 'program+duration+copy')
        report = answer['supplement']
        self.assertEqual(report['accepted'], 1)
        self.assertEqual(report['pool'], 1)
        self.assertFalse(report['stopped'])
        # 主路径 4 次深查 + 补位 1 次，共用同一本预算账。
        self.assertEqual(answer['verification']['budget']['used'], 5)
        self.assertEqual(answer['verification']['routes'], {'primary': 4, 'supplement': 1})
        self.assertEqual(answer['retrieval_paths']['supplement'], 1)
        self.assertEqual(answer['metrics']['considered'], 5)

    def test_budget_one_keeps_approved_primary_and_stops_fill(self):
        # 一条词面命中且已核准的完整音轨，加上一条词面外补位件；预算只够一次深查。
        self.install_scenario([
            hot_row('word-good', copy=True, label='热门词完整段', tags=('热门词',),
                    segments=(0, 140), group='north'),
            domain_row('quiet-fill'),
        ])
        capped = self.query(request='cap-1', supplement=True, verify_budget=1)
        self.assertEqual([row['key'] for row in capped['rows']], ['word-good'])
        self.assertEqual(capped['rows'][0]['reason'], 'CONTINUOUS_COPY')
        self.assertTrue(capped['supplement']['stopped'])
        self.assertEqual(capped['supplement']['verified'], 0)
        self.assertEqual(capped['verification']['budget']['used'], 1)
        self.assertTrue(capped['verification']['budget']['exhausted'])

    def test_shared_budget_cap_covers_hot_batch_before_fill(self):
        # 4 条无复制权热门候选各耗一次深查：预算 4 时补位件无额度，预算 5 时照常发签。
        self.install_scenario([hot_row(f'hot-{i}') for i in range(4)] + [domain_row('quiet-fill')],
                              batch='budget-feed')
        exhausted = self.query(request='cap-4', supplement=True, verify_budget=4)
        self.assertEqual(exhausted['rows'], [])
        self.assertTrue(exhausted['supplement']['stopped'])
        self.assertEqual(exhausted['supplement']['budget']['used'], 4)

        funded = self.query(request='cap-5', supplement=True, verify_budget=5)
        self.assertEqual([row['key'] for row in funded['rows']], ['quiet-fill'])
        self.assertEqual(funded['supplement']['accepted'], 1)
        self.assertEqual(funded['supplement']['budget']['used'], 5)

    def test_budget_exhausted_candidates_get_named_disposition(self):
        self.install_scenario([hot_row(f'hot-{i}') for i in range(4)] + [domain_row('quiet-fill')],
                               batch='budget-stop-feed')
        answer = self.query(request='stop-3', supplement=True, verify_budget=3)
        self.assertEqual(answer['filters']['COPY_NOT_LICENSED'], 3)
        self.assertEqual(answer['filters']['VERIFY_BUDGET_EXHAUSTED'], 1)
        # 只有进入主检索的 4 条候选参与对账；预算外的补位件只在 supplement 段计数。
        self.assertEqual(answer['metrics']['considered'], 4)
        self.assertEqual(answer['supplement']['pool'], 1)
        self.assertEqual(answer['supplement']['verified'], 0)
        self.assertTrue(answer['supplement']['stopped'])

    def test_fill_pool_respects_program_duration_copy_and_visibility(self):
        rows = [
            domain_row('good-fill'),
            domain_row('wrong-program', program='morning'),
            domain_row('wrong-duration', duration=120),
            domain_row('no-copy', copy=False),
            domain_row('future-opens', opens=AT + 7200),
            domain_row('reviewer-only', audience=('reviewer',)),
            domain_row('expired', closes=AT - 10),
        ]
        self.install_scenario(rows, batch='pool-feed')
        answer = self.query(request='pool', supplement=True)
        self.assertEqual([row['key'] for row in answer['rows']], ['good-fill'])
        report = answer['supplement']
        # 池内只统计通过可见性与节目/时长/复制权初筛的音轨。
        self.assertEqual(report['pool'], 1)
        self.assertEqual(report['entries'][0]['key'], 'good-fill')

    def test_controls_inside_facts_enable_fill(self):
        self.install_scenario([hot_row('hot-0')] + [domain_row('quiet-fill')], batch='facts-feed')
        payload = {'at': AT, 'request': 'facts-controls', 'query': '热门词',
                   'facts': {**FACTS, 'supplement': True}, 'limit': 6}
        answer = self.desk.lookup(payload, self.reader)
        self.assertEqual([row['key'] for row in answer['rows']], ['quiet-fill'])

    def test_desk_supplement_entry_forces_mode(self):
        self.install_scenario([hot_row('hot-0')] + [domain_row('quiet-fill')], batch='desk-entry')
        payload = {'at': AT, 'request': 'desk-supp', 'query': '热门词', 'facts': dict(FACTS), 'limit': 6}
        answer = self.desk.supplement_recall(payload, self.reader)
        self.assertEqual([row['key'] for row in answer['rows']], ['quiet-fill'])
        # 即使报文显式带了关闭开关，补召回入口仍按补位模式签发。
        forced = self.desk.supplement_recall({**payload, 'request': 'desk-supp-forced',
                                             'supplement': False}, self.reader)
        self.assertEqual([row['key'] for row in forced['rows']], ['quiet-fill'])

    def test_withdrawal_re_adjudicates_and_updates_persisted_receipt(self):
        self.install_scenario([hot_row('hot-0')] + [domain_row('quiet-fill')], batch='withdraw-feed')
        payload = {'at': AT, 'request': 'sup-retry', 'query': '热门词', 'facts': dict(FACTS),
                   'limit': 6, 'supplement': True}
        first = self.desk.lookup(payload, self.reader)
        self.assertEqual([row['key'] for row in first['rows']], ['quiet-fill'])

        # 目录更新：补位音轨被增量撤回并发布新版。
        self.desk.stage({'batch': 'withdraw-quiet', 'rows': [
            {'key': 'quiet-fill', 'revision': 2, 'withdraw': True}]})
        self.desk.release({'batch': 'withdraw-quiet', 'expected': 1, 'aliases': [], 'at': AT + 10})

        # 同一请求键、同一报文重试：补召回必须按当前版改判，签不再含撤回件。
        retry = self.desk.lookup(payload, self.reader)
        self.assertEqual(retry['rows'], [])
        self.assertEqual(retry['versions']['index'], 2)
        self.assertEqual(retry['supplement']['pool'], 0)
        owner = ':'.join((self.reader.market, self.reader.role, self.reader.name))
        with self.desk.store.transaction() as conn:
            saved = stored(conn, owner, 'sup-retry')
        self.assertEqual([row['key'] for row in saved['result']['rows']], [])
        self.assertEqual(saved['edition'], 2)

        # 新请求同样拿不到已撤回音轨。
        fresh = self.query(request='sup-after-withdraw', supplement=True)
        self.assertEqual(fresh['rows'], [])

    def test_block_signal_re_adjudicates_supplement(self):
        self.install_scenario([hot_row('hot-0')] + [domain_row('quiet-fill')], batch='block-feed')
        self.desk.update({'event': 'block-quiet', 'target': 'quiet-fill', 'revision': 1,
                          'kind': 'block', 'at': AT + 5, 'data': {}})
        answer = self.query(request='sup-blocked', supplement=True, at=AT)
        self.assertEqual(answer['rows'], [])
        self.assertEqual(answer['supplement']['pool'], 0)

    def test_batch_applies_supplement_independently_per_request(self):
        self.install_scenario([hot_row('hot-0')] + [domain_row('quiet-fill')], batch='batch-feed')
        word_only = {'at': AT, 'request': 'batch-word', 'query': '热门词', 'facts': dict(FACTS), 'limit': 6}
        filled = {**word_only, 'request': 'batch-fill', 'supplement': True}
        batch = self.desk.lookup_many({'queries': [word_only, filled]}, self.reader)
        self.assertEqual(batch['edition'], 1)
        self.assertEqual(batch['decisions'][0]['rows'], [])
        self.assertEqual([row['key'] for row in batch['decisions'][1]['rows']], ['quiet-fill'])

    def test_http_supplement_route_alias(self):
        self.install_scenario([hot_row('hot-0')] + [domain_row('quiet-fill')], batch='http-feed')
        payload = {'at': AT, 'request': 'http-sup', 'query': '热门词', 'facts': dict(FACTS),
                   'limit': 6, 'supplement': True}
        for path in ('/api/find-recording/supplement', '/api/supplement-recall'):
            status, answer = dispatch(self.desk, 'POST', path, payload)
            self.assertEqual(status, 200, path)
            self.assertEqual([row['key'] for row in answer['rows']], ['quiet-fill'], path)

    def test_cli_supplement_subcommand_forces_fill(self):
        self.install_scenario([hot_row('hot-0')] + [domain_row('quiet-fill')], batch='cli-feed')
        payload = {'at': AT, 'request': 'cli-sup', 'query': '热门词', 'facts': dict(FACTS), 'limit': 6}
        input_file = Path(self.path).parent / 'supplement-query.json'
        input_file.write_text(json.dumps(payload), encoding='utf-8')
        repo_root = Path(__file__).resolve().parents[1]
        completed = subprocess.run(
            [sys.executable, '-m', 'aircheck', '--db', str(self.path),
             'supplement', '--input', str(input_file)],
            cwd=repo_root, capture_output=True, text=True,
            env={**os.environ, 'PYTHONPATH': str(repo_root / 'src'), 'PYTHONDONTWRITEBYTECODE': '1'})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        answer = json.loads(completed.stdout)
        self.assertEqual([row['key'] for row in answer['rows']], ['quiet-fill'])
        self.assertTrue(answer['rows'][0]['supplement'])
