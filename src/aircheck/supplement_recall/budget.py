"""各路共用的核验预算。

一次在线签发里，文本倒排、邻近路径与补位扫描都通过同一个 ``VerifyBudget``
申请深查额度。预算到上限后 ``consume`` 永远返回 ``False``，调用方必须停止
继续深查；此前已经核准的候选不受影响，照常出签。
"""

from ..primitives import Problem, integer


class VerifyBudget:
    """单调消耗的核验计数；``limit=None`` 表示不设上限（兼容旧入口）。"""

    def __init__(self, limit=None):
        if limit is not None:
            limit = integer(limit, 'verify_budget', 0, 1_000_000)
        self.limit = limit
        self.used = 0
        self.checks = []

    @property
    def remaining(self):
        return None if self.limit is None else max(0, self.limit - self.used)

    @property
    def exhausted(self):
        return self.limit is not None and self.used >= self.limit

    def can_spend(self, amount=1):
        if not isinstance(amount, int) or isinstance(amount, bool) or amount < 1:
            raise Problem('INTEGER_OUT_OF_RANGE', 'budget_amount')
        return self.limit is None or self.used + amount <= self.limit

    def consume(self, target=None, route=None, amount=1):
        """申请一次深查额度；成功返回 True 并记账，到上限返回 False。"""
        if not self.can_spend(amount):
            return False
        self.used += amount
        self.checks.append({'seq': self.used, 'target': target, 'route': route,
                            'amount': amount, 'verdict': None})
        return True

    def note(self, verdict=None, **extra):
        """把刚完成的核验结论补记到最近一笔账上，便于对账与测试。"""
        if self.checks:
            self.checks[-1].update(verdict=verdict, **extra)
        return self

    def summary(self):
        return {'limit': self.limit, 'used': self.used, 'remaining': self.remaining,
                'exhausted': self.exhausted, 'checks': list(self.checks)}

    def __repr__(self):
        return f'VerifyBudget(limit={self.limit}, used={self.used})'


# 便于按业务词汇导入的别名。
VerificationBudget = VerifyBudget
CheckBudget = VerifyBudget
DeepCheckBudget = VerifyBudget
Budget = VerifyBudget
