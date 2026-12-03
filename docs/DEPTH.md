# 广播节目补档索引业务模块与运行约束

领域 AI/ML · 搜索与推荐

## 功能模块

| 序号 | 模块 | 职责 | 实现 | 测试 |
|---|---|---|---|---|
| M1 | 来源登记 | 按来源编号和修订号记录提交，隔离格式异常及同版冲突。 | `src/aircheck/recording_manifest/service.py`、`src/aircheck/recording_manifest/manifest.py` | `tests/test_intake.py` |
| M2 | 在线发布 | 事务提交当前索引、词典与授权指纹。撤回与收紧授权跨回滚保留。 | `src/aircheck/airplay_cuts/service.py`、`src/aircheck/airplay_cuts/reconcile.py` | `tests/test_edition.py` |
| M3 | 查询理解 | 按生效窗口解读词典，以原文字符区间提供改写证据。 | `src/aircheck/dubbing_query/service.py`、`src/aircheck/dubbing_query/rewrite.py` | `tests/test_query.py` |
| M4 | 多路检索 | 先检验可见范围，再融合文本倒排与第二条检索路径。 | `src/aircheck/segment_postings/service.py`、`src/aircheck/segment_postings/postings.py` | `tests/test_recall.py` |
| M5 | 业务裁决 | 把候选裁决为可接受或排除，记录业务依据和必要的数值。 | `src/aircheck/continuity_review/service.py`、`src/aircheck/continuity_review/review_rules.py` | `tests/test_policy.py` |
| M6 | 线上事件 | 把停用、授权、观测和预约事件绑定在对象修订与生效时刻上。 | `src/aircheck/rights_notices/service.py`、`src/aircheck/rights_notices/fold.py` | `tests/test_events.py` |
| M7 | 响应记录 | 记载查询序号与裁决，产生可对账的结果及操作证据。 | `src/aircheck/replay_receipt/service.py`、`src/aircheck/replay_receipt/present.py` | `tests/test_receipt.py` |
| M8 | 补召回补位 | 共享核验预算下多路深查封顶；词面不足时按节目号/时长/复制权补位，更新撤回后逐请求改判。 | `src/aircheck/supplement_recall/`（`budget.py`、`options.py`、`contracts.py`、`service.py`），接入 `desk.py`、`continuity_review/`、`replay_receipt/`、`http_api.py`、`__main__.py` | `tests/test_supplement_recall.py` |

## 运行约束与回归验证

| 编号 | 边界情形 | 处理 | 实现 | 测试 |
|---|---|---|---|---|
| TRAP-14 | 来源键和修订号一致但内容冲突 | 这组记录隔离并保留行号 | `src/aircheck/recording_manifest/manifest.py` | `tests/test_intake.py::TestIntake::test_conflicting_source_revision` |
| TRAP-23 | 服务到期时刻重复计算 | 按半开区间剔除已过期记录 | `src/aircheck/segment_postings/contracts.py` | `tests/test_recall.py::TestRecall::test_expiry_is_half_open` |
| TRAP-26 | 两次发布争用在线版号 | 比较当前版号后拒绝过期提交 | `src/aircheck/airplay_cuts/service.py` | `tests/test_edition.py::TestEdition::test_stale_release_rejected` |
| TRAP-35 | 当前用户整批候选均被屏蔽 | 安全返回空结果和有效计数 | `src/aircheck/segment_postings/service.py` | `tests/test_recall.py::TestRecall::test_all_masked_returns_empty` |
| TRAP-42 | 较新的观测值提前进入历史请求 | 仍以请求时间过滤特征事件 | `src/aircheck/rights_notices/fold.py` | `tests/test_events.py::TestLiveSignals::test_future_reading_cannot_reach_earlier_lookup` |
| TRAP-43 | 没有正向检索证据 | 返回证据不足，覆盖率为零 | `src/aircheck/replay_receipt/present.py` | `tests/test_receipt.py::TestReceipt::test_empty_result_has_zero_coverage_and_a_named_outcome` |
| TRAP-45 | 兼容字符改变归一化长度 | 改写位置可回到原文字符区间 | `src/aircheck/dubbing_query/contracts.py` | `tests/test_query.py::TestQuery::test_original_offsets_survive_unicode_expansion` |
| TRAP-50 | 两条召回路径分数级差过大 | 采用秩融合，缩放后排序一致 | `src/aircheck/segment_postings/postings.py` | `tests/test_recall.py::TestRecall::test_rank_fusion_is_invariant_under_channel_scaling` |
| TRAP-53 | 同批次其余请求有不同长度 | 按请求独立构造和裁决候选 | `src/aircheck/replay_receipt/service.py` | `tests/test_receipt.py::TestReceipt::test_mixed_batch_matches_single_request` |
| TRAP-54 | 词典更新时旧检索条目被复用 | 联动更新各阶段版本与输入指纹 | `src/aircheck/airplay_cuts/service.py` | `tests/test_receipt.py::TestReceipt::test_revision_invalidates_every_stage_and_returns_from_new_process` |
| TRAP-55 | 热门词把无复制权音轨顶到前面，逐路深查拖慢签发 | 各路共用一份 `VerifyBudget`，到上限即停，已核准候选照常发签 | `src/aircheck/supplement_recall/budget.py`、`src/aircheck/continuity_review/service.py` | `tests/test_supplement_recall.py::TestSupplementRecallFlow::test_shared_budget_cap_covers_hot_batch_before_fill` |
| TRAP-56 | 词面凑不够时需要节目号/时长/复制权吻合但无词面命中的音轨补位 | 补位路径扫描当前可见目录并复用同一套业务裁决，补位行带 `supplement` 路名与标记 | `src/aircheck/supplement_recall/service.py` | `tests/test_supplement_recall.py::TestSupplementRecallFlow::test_word_miss_is_filled_by_program_duration_copy_match` |
| TRAP-57 | 目录更新或音轨撤回后旧补召回签仍被复用 | 补召回逐请求按当前版与事件快照重算，同键重试覆写回执，撤回件不回池 | `src/aircheck/desk.py`、`src/aircheck/supplement_recall/service.py` | `tests/test_supplement_recall.py::TestSupplementRecallFlow::test_withdrawal_re_adjudicates_and_updates_persisted_receipt` |
| TRAP-58 | 补位候选绕过可见范围或连续性裁决 | 补位池先过 `visible_listing`，再走 `evaluate_one` 的节目/时长/复制权/时基规则 | `src/aircheck/supplement_recall/service.py` | `tests/test_supplement_recall.py::TestSupplementRecallFlow::test_fill_pool_respects_program_duration_copy_and_visibility` |

变动的完整示例在 `sample_data/recording-manifest.json`。依次执行登记、发布、正常查询、线上事件、退化查询、增量发布及回滚，由 `demo` 在独立台账重放。
