"""从查询报文解析补召回开关与核验预算。

控制字段放在请求顶层（与 ``limit``、``follows`` 同级），也允许放进
``facts``；同一字段在两处出现时必须一致，避免会话上下文里夹带分歧配置。
"""

from ..primitives import Problem, integer
from .contracts import RecallOptions


ENABLE_KEYS = ('supplement', 'supplement_recall', 'supplementary_recall',
               'supplemental', 'backfill', 'fill_recall', 'gap_fill', 'recall_fill', 'fill')
BUDGET_KEYS = ('verify_budget', 'verification_budget', 'check_budget',
               'deep_check_budget', 'audit_budget', 'verify_limit', 'max_verifications', 'budget')
SLOTS_KEYS = ('slots', 'supplement_limit', 'fill_limit', 'supplement_slots',
              'fill_slots', 'supplement_size', 'fill_size')
NESTED_KEY = 'supplement'


def _as_bool(value, field):
    if type(value) is not bool:
        raise Problem('QUERY_BOOLEAN_REQUIRED', field)
    return value


def _read_control(mapping, keys, label):
    """Return (value, key) for the first present recognized control key."""
    if not isinstance(mapping, dict):
        return None, None
    for key in keys:
        if key in mapping:
            return mapping[key], key
    return None, None


def _coerce_budget(value, key):
    if value is None:
        return None
    if isinstance(value, dict):
        for sub in ('verify_budget', 'verification_budget', 'budget', 'limit', 'max_checks', 'max'):
            if sub in value and value[sub] is not None:
                value = value[sub]
                break
        else:
            return None
    return integer(value, key or 'verify_budget', 0, 1_000_000)


def _coerce_slots(value, key):
    if value is None:
        return None
    if isinstance(value, dict):
        value = value.get('slots', value.get('limit'))
        if value is None:
            return None
    return integer(value, key or 'supplement_limit', 1, 100)


def parse_options(raw, facts=None):
    raw = raw if isinstance(raw, dict) else {}
    facts = facts if isinstance(facts, dict) else {}

    enabled = False
    enabled_seen = None
    # 顶层的嵌套对象形如 {"supplement": {"enabled": true, "budget": 3}}。
    nested = raw.get(NESTED_KEY)
    nested_options = {}
    if isinstance(nested, dict):
        nested_options = nested
        if 'enabled' in nested:
            flag = _as_bool(nested['enabled'], 'supplement.enabled')
            enabled = enabled or flag
            enabled_seen = 'supplement.enabled'
    elif nested is not None and NESTED_KEY in raw:
        flag = _as_bool(nested, NESTED_KEY)
        enabled = flag
        enabled_seen = NESTED_KEY

    for mapping, origin in ((raw, 'request'), (facts, 'facts')):
        value, key = _read_control(mapping, ENABLE_KEYS, 'supplement')
        if value is None:
            continue
        if isinstance(value, dict):
            if 'enabled' in value:
                flag = _as_bool(value['enabled'], f'{key}.enabled')
                enabled = enabled or flag
                enabled_seen = enabled_seen or f'{origin}.{key}.enabled'
            nested_options.update(value)
        else:
            flag = _as_bool(value, key)
            if enabled_seen is not None and enabled_seen != f'{origin}.{key}':
                if flag != enabled:
                    raise Problem('CONFLICTING_SUPPLEMENT_OPTION', key)
            enabled = enabled or flag
            enabled_seen = f'{origin}.{key}'

    budget_limit = None
    budget_seen = None
    for mapping, origin in ((nested_options, 'supplement'), (raw, 'request'), (facts, 'facts')):
        value, key = _read_control(mapping, BUDGET_KEYS, 'verify_budget')
        if value is None and mapping is nested_options:
            continue
        if value is None:
            continue
        limit = _coerce_budget(value, key)
        if budget_seen is not None and limit != budget_limit:
            raise Problem('CONFLICTING_VERIFY_BUDGET', key)
        budget_limit = limit
        budget_seen = f'{origin}.{key}'

    slots = None
    slots_seen = None
    for mapping, origin in ((nested_options, 'supplement'), (raw, 'request'), (facts, 'facts')):
        value, key = _read_control(mapping, SLOTS_KEYS, 'supplement_limit')
        if value is None:
            continue
        amount = _coerce_slots(value, key)
        if slots_seen is not None and amount != slots:
            raise Problem('CONFLICTING_SUPPLEMENT_SLOTS', key)
        slots = amount
        slots_seen = f'{origin}.{key}'

    return RecallOptions(enabled=enabled, budget_limit=budget_limit, slots=slots,
                         source=enabled_seen or 'default')


def control_fact_keys():
    return frozenset(ENABLE_KEYS + BUDGET_KEYS + SLOTS_KEYS)
