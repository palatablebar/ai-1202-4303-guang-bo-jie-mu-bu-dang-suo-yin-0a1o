"""补召回的请求选项与结果契约。"""

from dataclasses import dataclass, field

from ..segment_postings.contracts import Hit
from ..continuity_review.contracts import Decision
from .budget import VerifyBudget  # re-exported for callers importing contracts

__all__ = ('VerifyBudget', 'RecallOptions', 'SupplementOutcome',
           'SUPPLEMENT_ROUTE', 'FILL_BASIS', 'FILL_MARKER')


# 补位路径在响应里使用的稳定路名与判定标记。
SUPPLEMENT_ROUTE = 'supplement'
FILL_BASIS = 'program+duration+copy'
FILL_MARKER = 'supplement_fill'


@dataclass(frozen=True)
class RecallOptions:
    enabled: bool = False
    budget_limit: int | None = None
    slots: int | None = None
    source: str = 'request'


@dataclass(frozen=True)
class SupplementOutcome:
    hits: tuple[Hit, ...] = ()
    allowed: tuple[Decision, ...] = ()
    withheld: tuple[Decision, ...] = ()
    pool_size: int = 0
    verified: int = 0
    stopped: bool = False
    slots: int = 0
    reasons: dict = field(default_factory=dict)

    @property
    def route_counts(self):
        return {SUPPLEMENT_ROUTE: len(self.hits)}

    def report(self, budget):
        entries = [{'key': decision.hit.row['key'], 'revision': decision.hit.row['revision'],
                    'group': decision.hit.row['group'], 'reason': decision.reason,
                    'score': round(decision.value, 6)}
                   for decision in self.allowed]
        return {
            'enabled': True,
            'mode': 'program_duration_copy_fill',
            'route': SUPPLEMENT_ROUTE,
            'budget': budget.summary(),
            'pool': self.pool_size,
            'candidates': self.pool_size,
            'verified': self.verified,
            'checked': self.verified,
            'accepted': len(self.allowed),
            'filled': len(self.allowed),
            'refused': len(self.withheld),
            'stopped': self.stopped,
            'slots': self.slots,
            'entries': entries,
            'rows': entries,
            'reasons': dict(self.reasons),
        }
