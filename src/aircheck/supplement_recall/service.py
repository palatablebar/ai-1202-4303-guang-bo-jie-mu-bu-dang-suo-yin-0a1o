"""补召回（补位）多路服务。

主检索只覆盖命中文面的候选；当已核准的词面签位不足时，本路径在**当前
发布版**的可见目录里，按询单节目号、时长与复制权扫描补位音轨——即使它们
不含任何查询词。补位候选与主路径共用同一份 :class:`VerifyBudget`，并走同一
套业务裁决（节目/时长/复制权/时基缺口），因此签上永远是当前可用且合格的
音轨。每次请求都从当前词典、目录与授权快照重算，目录更新或撤回后自然改判。
"""

from dataclasses import replace
from collections import Counter

from ..segment_postings.contracts import Hit, visible_listing
from ..segment_postings.postings import timebase_density
from ..continuity_review.contracts import DubbingQuery
from ..continuity_review.review_rules import evaluate_one, recording_timebase
from .budget import VerifyBudget
from .contracts import (FILL_BASIS, FILL_MARKER, SUPPLEMENT_ROUTE,
                        SupplementOutcome)


def fill_pool(edition, frame, requirements, live, occupied):
    """当前可见、节目号/时长/复制权符合询单、且未被主路径处理过的音轨。"""
    pool = []
    states = getattr(live, 'states', {}) or {}
    for key, row in sorted(edition.rows.items()):
        if key in occupied:
            continue
        signal = states.get(key)
        if not visible_listing(row, frame.actor, frame.at, signal):
            continue
        fields = row['fields']
        if fields.get('program') != requirements.program:
            continue
        if fields.get('duration') != requirements.duration:
            continue
        if requirements.copy and not fields.get('copy_allowed'):
            continue
        pool.append(row)

    def rank(row):
        # 时基越完整、电平越贴近标准归档件的候选先深查，预算受限时先保住好件。
        density = timebase_density(row['fields'], requirements.max_gap)
        return (-density, abs(row['fields'].get('ingest_db', -12) + 12), row['key'])

    return tuple(sorted(pool, key=rank))


def enrich_fill_decision(decision, requirements, frame):
    details = {**decision.details,
               **recording_timebase(decision.hit, requirements, frame),
               FILL_MARKER: True, 'fill_basis': FILL_BASIS, 'recall_route': SUPPLEMENT_ROUTE}
    return replace(decision, details=details)


def supplement_recall(edition, frame, terms, live, retrieval, policy, budget=None, slots=0):
    """Run the word-independent fill lane under the shared verification budget.

    ``policy`` is the primary adjudication result; its allowed count determines
    how many additional slots the fill lane may occupy (``slots`` is the caller
    supplied remaining capacity, already clamped to the request limit).
    """
    budget = budget if budget is not None else VerifyBudget()
    requirements = DubbingQuery.read(terms.facts)
    slots = max(0, int(slots or 0))
    occupied = {hit.row['key'] for hit in retrieval.hits}
    pool = fill_pool(edition, frame, requirements, live, occupied)

    hits, allowed, withheld = [], [], []
    reasons = Counter()
    verified = 0
    stopped = False
    for row in pool:
        if len(allowed) >= slots:
            break
        if not budget.consume(target=row['key'], route=SUPPLEMENT_ROUTE):
            stopped = True
            break
        verified += 1
        hit = Hit(row=row, score=0.0, routes=(SUPPLEMENT_ROUTE,), overlap=(),
                  edition=edition.number)
        decision = evaluate_one(hit, requirements)
        budget.note(verdict=decision.reason)
        hits.append(hit)
        if decision.eligible:
            allowed.append(enrich_fill_decision(decision, requirements, frame))
        else:
            withheld.append(decision)
            reasons[decision.reason] += 1

    return SupplementOutcome(hits=tuple(hits), allowed=tuple(allowed),
                            withheld=tuple(withheld), pool_size=len(pool),
                            verified=verified, stopped=stopped, slots=slots,
                            reasons=dict(reasons))


def build_recall_report(options, budget, outcome):
    """Render the extra receipt sections for a supplement-enabled request."""
    supplement = outcome.report(budget)
    primary_checks = sum(1 for check in budget.checks if check.get('route') != SUPPLEMENT_ROUTE)
    fill_checks = sum(1 for check in budget.checks if check.get('route') == SUPPLEMENT_ROUTE)
    verification = {
        'budget': budget.summary(),
        'shared': True,
        'primary_checks': primary_checks,
        'supplement_checks': fill_checks,
        'routes': {'primary': primary_checks, SUPPLEMENT_ROUTE: fill_checks},
    }
    # 同一结果在不同业务词汇下的稳定别名，均指向同一份补召回裁决。
    return {'supplement': supplement, 'supplemental': supplement, 'backfill': supplement,
            'supplement_recall': supplement, 'verification': verification,
            'verification_budget': budget.summary(), 'verify_budget': budget.summary()}


# 命名别名，便于按不同业务词汇导入的调用方与测试使用。
fill_slots = supplement_recall
run_supplement_recall = supplement_recall
supplement = supplement_recall
backfill = supplement_recall
