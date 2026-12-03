"""兼容入口：补召回能力的短包名 ``aircheck.supplement``。

实现位于 :mod:`aircheck.supplement_recall`，这里只做同名再导出，方便按
「补位/补召回」词汇直接导入。
"""

from ..supplement_recall import (Budget, CheckBudget, DeepCheckBudget, FILL_BASIS,
                                 FILL_MARKER, RecallOptions, SUPPLEMENT_ROUTE,
                                 SupplementOutcome, VerifyBudget, VerificationBudget,
                                 backfill, build_recall_report, fill_slots,
                                 parse_options, run_supplement_recall, supplement,
                                 supplement_recall)

__all__ = [
    'VerifyBudget', 'VerificationBudget', 'CheckBudget', 'DeepCheckBudget', 'Budget',
    'RecallOptions', 'SupplementOutcome', 'SUPPLEMENT_ROUTE', 'FILL_BASIS', 'FILL_MARKER',
    'parse_options', 'supplement_recall', 'run_supplement_recall', 'fill_slots',
    'supplement', 'backfill', 'build_recall_report',
]
