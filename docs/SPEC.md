# 广播节目补档索引接口与数据说明

档案台编目员查询地方广播补录音轨时，使用 `POST /api/find-recording`。可以在调用之前查看 `GET /healthz` 和 `GET /routes`。

## 查询契约

```json
{
  "at": 1796176800,
  "request": "replay-normal",
  "query": "找 午间补档",
  "facts": {
    "program": "noon",
    "duration": 140,
    "max_gap": 2,
    "max_loss": 3,
    "copy": true
  },
  "limit": 6
}
```

`request` 是同一身份下的幂等键。`at` 使用 UTC Unix 秒，省略时取当前时间。`limit` 范围为 1 至 20。已验证身份可通过 `follows` 指向自己的上一条请求，查询词「还有呢」会沿用原问题，并读取当前词典、目录与授权。相同请求键不能用于不同的输入。批量查询发送到 `POST /api/find-recording/batch`，请求体为 `{"queries":[...]}`，最多 24 条，整批使用同一个发布版号。

| 请求字段 | JSON 类型 | 示例 |
|---|---|---|
| `program` | 字符串 | `"noon"` |
| `duration` | 整数 | `140` |
| `max_gap` | 整数 | `2` |
| `max_loss` | 整数 | `3` |
| `copy` | 布尔 | `true` |

查询也接受 ` 节目=值`，可直接提供 `program`。同一字段在两处给值时必须一致。

## 补召回与核验预算

默认查询只签发有正向检索证据的词面候选（`test_empty_query_evidence...` 锁定该约束）。编目员需要「词面凑不够时补位」时，在同一 `POST /api/find-recording` 报文里开启补召回；也可以使用别名路由 `POST /api/find-recording/supplement`、`/api/find-recording/supplement-recall`、`POST /api/supplement-recall`（等价于带 `supplement: true`），或 CLI `python3 -m aircheck supplement --input 文件`（该子命令强制开启补位）。

| 字段（请求顶层，亦可放入 `facts`） | 类型 | 含义 |
|---|---|---|
| `supplement` | 布尔 | 开启词面外补位；别名 `supplement_recall`、`supplementary_recall`、`backfill`、`fill_recall`、`fill` |
| `verify_budget` | 整数 `0..1000000` | 本次请求各路共用的深查预算；省略表示不设上限。别名 `verification_budget`、`check_budget`、`deep_check_budget`、`audit_budget`、`verify_limit`、`budget` |
| `supplement_limit` | 整数 `1..100` | 补位最多新增签位数；省略时取 `limit - 已核准词面签数`。别名 `fill_limit`、`supplement_slots`、`slots` 等 |

也接受嵌套写法 `"supplement": {"enabled": true, "budget": 4, "slots": 2}`。同一控制项在顶层与 `facts`（或嵌套对象）给出不一致值时返回 `CONFLICTING_SUPPLEMENT_OPTION` / `CONFLICTING_VERIFY_BUDGET`。

处理顺序：主路径（BM25F 词面、proximity、domain 秩融合）与业务裁决照旧；随后补位路径在**当前发布版**的可见目录中，按询单 `program` 与 `duration` 精确相等、`copy=true` 时要求 `fields.copy_allowed=true`、通过市场/时间窗/受众/停用信号可见性校验，且未被主路径处理过的音轨里，按时基完整度排序补位——不要求命中任何查询词。补位候选与主路径候选共用同一份 `VerifyBudget`：每深查一条候选消耗一个额度，预算到上限即停止后续深查；主路径中未及深查的候选记 `VERIFY_BUDGET_EXHAUSTED`，补位扫描置 `stopped=true`。已核准候选（无论来自哪条路）照常进入 `rows` 出签，补位行的 `sources` 含 `"supplement"`、`supplement=true`，`details` 带 `supplement_fill` 与 `fill_basis="program+duration+copy"`，并仍经过同一套节目/时长/复制权/时基缺口裁决。

响应在既有字段之外新增：

- `supplement`：`{enabled, mode, route, budget, pool, verified, accepted, refused, stopped, slots, entries, reasons}`；`budget` 为共享预算的 `{limit, used, remaining, exhausted, checks}` 审计账。
- `verification`：`{budget, shared, primary_checks, supplement_checks, routes}`；顶层另有 `verify_budget` / `verification_budget` 预算摘要与 `backfill` / `supplemental` 等同义报告别名。

每次请求都从当前词典、发布版目录与事件快照重算，补召回不缓存裁决；目录发布更新或音轨撤回/停用后，同一 `request` 键的重试也会改判并覆写回执，签中只可能出现当前版仍可用的音轨（撤回件保留在跨回滚墓碑中，不会被补位重新选入）。

## 写入和发布

| 路由 | 关键字段 | 处理 |
|---|---|---|
| `POST /api/import` | `batch`, `rows` | 暂存待发布记录，返回通过数与隔离行。 |
| `POST /api/publish` | `expected`, `batch` 或 `aliases` | 对发布头做版本比较，生成新快照。 |
| `POST /api/rollback` | `expected`, `target` | 保留持续撤回标记与缩小后的授权范围。 |
| `POST /api/signals` | `event`, `target`, `kind`, `revision`, `at`, `data` | 按目标修订号写入实时事件，重试使用原事件键。 |
| `GET /api/state` | 操作员身份 | 查看版本历史和近期响应汇总。 |

发布响应的 `impact` 下用 `program_coverage` 展示本版业务目录。运行状态的 `traffic.recording_copy` 汇总近期查询中实际出具的结果和拒绝原因。

来源行具有 `key`、`revision`、`label`、`body`、`market`、`group`、`opens`、`closes`、`audience`、`tags` 和领域专用的 `fields`。词典条目包括 `term`、`target`、`locale`、`from`、`until` 与 `priority`。增量撤单只提交 `key`、`revision` 和 `withdraw: true`。时间窗口采用左闭右开。

## 检索与响应

本服务使用 `按字段加权的 BM25F` 文本检索和 `proximity` 辅助路径。每路先确定名次，再加总 `1 / (28 + rank)`。无权限和已停用记录不进入倒排集合。授权变动以当前时间和请求时间中较晚的时间核验，特征观测仍读取请求时点。每个返回结果附业务判定理由、来源和对象修订号。`metrics.considered` 等于 `eligible + withheld`，`rendered` 受结果数量上限约束。

`status=insufficient_evidence` 表示没有可返回的业务结果。常见请求错误包括 `OBJECT_REQUIRED`、`REQUEST_ID_CONFLICT`、`EDITION_ADVANCED`。写请求和读取发布状态要求配置的操作员令牌，匿名查询只能使用读者权限，不能承接其他查询的会话上下文。
