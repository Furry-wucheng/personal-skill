# 翻译记忆库

适合批量处理和维护多个游戏版本。按游戏和目标语言保存 JSONL 记忆库。键是 `(kind, src)`，文件、行号和翻译 ID 可用来定位当前版条目。已有可用译文且没有记忆库时，先从旧版确认过的 `tl/` 用 `tm` 导出。

下例从任务工作目录执行，先[设置当前游戏的 `RENPY_WORK_DIR`](first-time.md)。默认译文目录是该工作区内的 `project/game/tl/chinese/`，其他工程位置用 `--tl` 指定。中间清单和报告默认写入该工作区的 `update_pending.jsonl`、`update_review.jsonl` 和 `update_report.json`，可用 `--pending`、`--review`、`--report` 改路径。临时翻译记忆库默认用该工作区内的 `translations.jsonl`。持久记忆库用 `--tm` 和 `--out` 明确指向该游戏的文件。命令中的 `translations/Tavern-of-Spear.jsonl` 是持久位置示例。

```text
node "<技能目录>/scripts/renpy.mjs" sync --tl "$RENPY_WORK_DIR/project/game/tl/chinese" --tm translations/Tavern-of-Spear.jsonl
```

- `pending` 是待翻项，对话附带可用上下文。条目较多时可用 `split` 切批，默认从当前游戏工作区的 `update_pending.jsonl` 读取并写到 `batches/`。
- `review` 中的模糊候选已写进工程。对照 `old_src`、新版 `src` 和场景逐项确认，有误的写入修正文件。初次同步后留存复核清单，后续同步会重写报告。`--no-fuzzy` 可把未精确匹配的条目留给译者。
- 结果用 UTF-8 JSONL，每行 `{"kind":"dialogue","src":"Exact source text.","zh":"保留原文对应的译文。"}`。用 `check-batch` 校对成对的待翻清单和译文，默认读取当前游戏工作区内的 `update_translated.jsonl`。另行核对复核修正。

```text
node "<技能目录>/scripts/renpy.mjs" sync --tl "$RENPY_WORK_DIR/project/game/tl/chinese" --tm translations/Tavern-of-Spear.jsonl --fill "$RENPY_WORK_DIR/update_translated.jsonl"
node "<技能目录>/scripts/renpy.mjs" check --tl "$RENPY_WORK_DIR/project/game/tl/chinese"
node "<技能目录>/scripts/renpy.mjs" tm --tl "$RENPY_WORK_DIR/project/game/tl/chinese" --out translations/Tavern-of-Spear.jsonl --merge
```

`--fill` 优先于旧记忆库，先回填新增及修正，再检查空译和警告。复核完成后用 `--merge` 写回，其中会保留新版已删除的条目。

同一原文需要不同译法时，在当前对话块按上下文调整，并明确记录下次更新要重查的位置。单键记忆库只能保存一个译法，校验脚本也会报告冲突。内置工具面向标准生成的、平铺存放的英文源 `.rpy` 模板。遇到多层目录、非英文原文或含复杂语句的翻译块时，核对工具解析覆盖率并按项目调整流程。
