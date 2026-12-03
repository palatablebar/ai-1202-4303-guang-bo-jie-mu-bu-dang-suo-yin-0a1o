from dataclasses import replace

from .recording_manifest import service as intake
from .airplay_cuts import service as versions
from .dubbing_query import service as language
from .segment_postings import service as finder
from .continuity_review import service as review
from .rights_notices import service as signals
from .replay_receipt import service as results
from .supplement_recall.budget import VerifyBudget
from .supplement_recall.options import control_fact_keys, parse_options
from .supplement_recall.service import build_recall_report, supplement_recall
from .domain import MARKET, FIELD_RULES
from .primitives import Principal, Problem, RequestFrame, integer, key, moment, record, vector
from .store import Store


class QuerySession:
    def __init__(self, connection, identity):
        self.reader = identity
        self.conn = connection
        self.release = versions.head(connection)
        self.owner = f'{identity.market}:{identity.role}:{identity.name}'

    def answer(self, raw):
        request = RequestFrame.read(record(raw,'query'),self.reader)
        origin = request.follows
        if origin and self.reader.name == 'anonymous':
            raise Problem('CONVERSATION_REQUIRES_IDENTITY',status=401)
        transcript = results.previous(self.conn,self.owner,origin)
        earlier, token = results.guard(self.conn,self.owner,request.request,raw)
        snapshot = signals.snapshot(self.conn,self.release,request.at)
        parsed = language.prepare(request,self.release,transcript)
        # 补召回控制项是路由参数，不属于询单业务事实；裁决前从 facts 中剥离，
        # 保持 DubbingQuery 对未知事实的严格校验。
        options = parse_options(raw, request.facts)
        control_keys = control_fact_keys()
        if any(key in parsed.facts for key in control_keys):
            parsed = replace(parsed, facts={k: v for k, v in parsed.facts.items()
                                            if k not in control_keys})
        # 各路（词面融合 + 补位扫描）共用同一份核验预算，到上限即停。
        budget = VerifyBudget(options.budget_limit)
        candidates = finder.retrieve(parsed,self.release,request,snapshot)
        output = review.decide(candidates,snapshot,request,parsed,budget=budget)
        merged_retrieval = candidates
        merged_policy = output
        recall = None
        if options.enabled:
            remaining = options.slots
            if remaining is None:
                remaining = max(0, request.size - len(output.allowed))
            outcome = supplement_recall(self.release, request, parsed, snapshot,
                                        candidates, output, budget=budget, slots=remaining)
            if outcome.hits:
                merged_retrieval = replace(
                    candidates,
                    hits=candidates.hits + outcome.hits,
                    route_counts={**candidates.route_counts, **outcome.route_counts})
                merged_policy = replace(
                    output,
                    allowed=output.allowed + outcome.allowed,
                    withheld=output.withheld + outcome.withheld)
            recall = build_recall_report(options, budget, outcome)
        return results.issue(self.conn,earlier,self.owner,token,request,parsed,
                             merged_retrieval,merged_policy,recall=recall)


class Desk:
    def __init__(self, db):
        self.store = Store(db)

    def stage(self, payload):
        with self.store.transaction(write=True) as sql:
            accepted = intake.register(sql,payload,FIELD_RULES,MARKET)
        return accepted

    def release(self, payload):
        change = payload.get('aliases')
        origin = payload.get('batch')
        if origin is None and 'aliases' not in payload:
            raise Problem('RELEASE_HAS_NO_SOURCE')
        recorded = moment(payload.get('at'))
        with self.store.transaction(write=True) as sql:
            name = 'dictionary' if origin is None else key(origin,'batch')
            edits = () if origin is None else intake.get(sql,name)['rows']
            return versions.release(sql,payload.get('expected'),edits,change,name,recorded)

    def restore(self, payload):
        with self.store.transaction(write=True) as sql:
            expected, last = payload.get('expected'),payload.get('target')
            return versions.restore(sql,expected,last,moment(payload.get('at')))

    def update(self, payload):
        with self.store.transaction(write=True) as sql:
            return signals.write(sql,payload,versions.head(sql))

    def lookup(self, payload, actor):
        with self.store.transaction(write=True) as sql:
            return QuerySession(sql,actor).answer(payload)

    def supplement_recall(self, payload, actor):
        """补档入口的补召回视图：强制开启词面外补位，其余契约与 find-recording 相同。"""
        forced = dict(payload)
        forced['supplement'] = True
        return self.lookup(forced, actor)

    supplement = supplement_recall
    supplemental_recall = supplement_recall
    fill_recall = supplement_recall
    backfill = supplement_recall

    def lookup_many(self, arguments, actor):
        with self.store.transaction(write=True) as sql:
            session = QuerySession(sql,actor)
            queries = vector(arguments.get('queries'),'queries',24)
            return {'edition':session.release.number,'decisions':list(map(session.answer, queries))}

    def bootstrap(self, plan):
        with self.store.transaction(write=True) as con:
            latest = versions.head(con)
            if latest.number:
                raise Problem('BOOTSTRAP_REQUIRES_EMPTY_DESK',status=409)
            accepted = intake.register(con,plan['feed'],FIELD_RULES,MARKET)
            edition = versions.release(con,0,intake.get(con,accepted['batch'])['rows'],plan['aliases'],accepted['batch'],plan['at'])
            current = versions.head(con)
            applied = [signals.write(con,event,current) for event in plan['before']]
            return {'import':accepted,'release':edition,'signals':applied}

    def inspect(self):
        with self.store.transaction() as sql:
            catalog = versions.head(sql)
            return dict(edition=catalog.number,stamp=catalog.stamp,history=versions.history(sql,40),
                        current_records=len(catalog.rows),remembered_withdrawals=len(catalog.tombstones),
                        dictionary_entries=len(catalog.aliases),traffic=results.reconcile(sql))

    def health(self):
        return self.store.healthy()


def principal(role, identity=None):
    return Principal(identity or 'local-console',role,MARKET)
