# 学术汇报及时间组织

## 好任务

从听众要带走的结论倒推开场问题和关键证据。设定听众、目标、时长、答疑预留及页数。为每页写一句承接、一个有证据的判断、指图提示和下一页的问题。用最后一页回答开场问题并说明边界。

## 好作品

用 template、audience、goal、duration_seconds、expected_slides、slides。每页给 title、role、claim、refs、notes、min_seconds、max_seconds。notes.explain 写可直接朗读的讲稿，transition 写转场，emphasis 写不朗读的指图提示，pause_seconds 为停顿。必要时补上保持相同证据和限制的 short 短稿。设置 rehearsal.reserve_seconds、rehearsal.pace.words_per_minute 和 han_per_minute。使用明确标注的语速假设，程序按 priority 选择能讲完的完整版本。questions 中每项给出 slide、question、answer、refs，让备答留在对应页备注。

给定母版时使用原生布局。若要求局部改已有稿，明确选择 `--mode edit` 并按 REFERENCE.md 用 start_deck 和指定编辑操作。迁移母版才选 adapt。保留未授权改动的页面、正文、媒体和备注。

## 好效果

三分钟自编汇报的开场长稿超过 25 秒上限，选用保留限制条件的短稿。三页分配 19、45、84 秒，预留 32 秒。删除备用短稿会拒绝超时方案。最后一页原生备注包含注明出处的备答。

重新读取 PPTX 的原生对象和备注，核对了 PDF 页数与三个页面预览。不同版本的渲染器可能替换字体，交付前仍需检查。

上述对照仅用自编输入比较前后两版。正式案例的完成度和相对基础 Agent 的增益由实际运行决定。
