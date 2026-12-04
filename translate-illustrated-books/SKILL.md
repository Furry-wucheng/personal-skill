---
name: translate-illustrated-books
description: Translate illustrated novels, manga and scanned books from a local PDF, ZIP/CBZ, image or image folder. Read pages visually or use a text layer, preserve narrative order and optionally replace lettering in the original layout. Use for editable page plans, translated images, CBZ, raster PDF, Markdown or plain text.
---

# 图文书翻译

接收原书路径和目标语言。用户可选逐页 PNG、CBZ、栅格 PDF、Markdown、TXT 或可编辑 JSON 计划，也可指定成品路径。未指定格式时，保留原版式并输出逐页 PNG。用户说“汉化”时，目标语言可默认简体中文。未指定位置时，在原文件所在目录创建 `书名-目标语言` 成品目录存放 PNG。输入为图片目录时，在它的父目录创建同级成品目录，方便下次拆页时区分原图和译图。单文件格式用 `书名-目标语言.扩展名`，试译成品名加实际页码，例如 `示例漫画-简体中文-试译第3-5页`。原书同级位置不可写时，使用宿主或当前工作区的可写交付位置。已有同名成品时选新名称，明确更新同一成品文件时可以复用路径。

**默认由当前主代理直接处理**，自己看图、翻译、嵌字、导出并复核。调用脚本、OCR 或修复模型都属于主代理的正常工作。仅在用户指定子代理，或任务确需独立委派且当前会话允许时使用子代理。并行仅在用户明确要求时启用，见[协作规则](references/parallel.md)。

1. **确定任务范围。** 先判断输入是单本书还是多书资料库。原页与已有译图混放时，由 agent 查看文件和版面，自行选定源目录、档案或归集原页后再拆页。只有无法可靠区分时才请用户确认。试译选少量连续的有正文页，记录实际页码。如果同一作品有源文件、成品和编辑器 JSON，用源页独立翻译，完成后才与可用的对应成品对照。原件只读。每本书由 agent 在源目录外选一个独立的内部工作目录 `JOB`，供拆页、排版和续做使用。成品通过独立路径交付。
2. **先探测并复用运行环境。** 优先检查 `uv`，用它离线查找已有的 Python 3.12。仅在 `uv` 不可用时检查 `python` 或 Windows 的 `py`。用 `tools/environment.py` 核对本次所需模块和 PDF 工具，优先复用已有环境和已校验的模型缓存。任务需要 CTD 或 LaMa 时，由 agent 根据系统、显卡、驱动和已有 provider 选择并试跑合适的推理后端。确需新建时，在 `~/.cache/illustrated-books/runtimes/` 下使用对应配置的固定路径。缺少依赖或模型时按[环境与安装](references/runtime.md)先探测下载源再下载。工作目录可任意，把下文的脚本名替换成 skill 内脚本的绝对路径。所有命令均由 agent 执行。
3. **拆页。** `python book.py prepare INPUT JOB`。试译加 `--pages 3-5,8`；PDF 可选 `--pdf-backend poppler` 或 `pymupdf`，`--dpi 144` 控制栅格化精度。每个 PDF 页对应一张完整 PNG。ZIP 按成员路径自然排序。读取 `JOB/manifest.json` 核对源路径、原始页数和选页。已有任务按[续做规则](references/parallel.md#断点续做)从清单继续。需要不同分辨率时另建任务，坐标随分辨率改变。
4. **理解版面与翻译。** 有视觉能力时先看整页，确认阅读顺序、角色、正文、栏间续句、图注和独立气泡。可用 PDF 文字层保存在 `hints/页号.txt`，有原图可看时先核对两者是否一致。视觉模型可以直接读图，低清小字用 `preview` 裁图，需要候选坐标时用 `detect`，难读处可用支持源语言的 OCR 辅助。纯文本模型优先使用可信文字层，遇到纯图像页时先用 OCR 取得文字。处理 OCR 结果时读取 [OCR 翻译提示词](references/translate.md)。无可靠文字来源的页记录为待核，禁止根据上下文补造原文。
5. **逐框跟随原文方向。** 看字形基线和实际读序，在 [逐页计划](references/page-plans.md) 的每个出图区域写 `source_direction`。横排对白、竖排正文、横排图注可同时出现在一页；日式竖排通常从上往下、列从右至左。小说相邻栏可合段重排，保留列序、段落和图注位置。只有用户明确要求改向时才另填 `direction`。页码、拟声词等按全书约定处理，保留项记录原因。
6. **导出成品。** 逐页 PNG、CBZ 和 PDF 先运行 `python book.py render JOB --font FONT`，复杂背景按需用 LaMa ONNX 权重。纯文字和可编辑计划可直接导出。对每个交付格式运行 `python book.py export JOB FORMAT --output DEST`。例如默认出图用 `export JOB png --output "示例漫画-简体中文"`，其中 `DEST` 应指向实际交付位置。`png` 和 `plans` 导出到新目录，目录里只有清单对应的页图或 JSON。`cbz`、`pdf`、`md` 和 `txt` 各写一个文件。脚本命令 `export JOB` 也可直接出图，在原书旁创建 `书名-translated` 目录。修改译文后用 `render JOB --pages N --font FONT` 重排对应页，再重新导出。
7. **验收。** 打开成品并对照源图，检查对白归属、跨页连接、字是否缺笔或溢出、原字残留、底色与边框。小说特别看图注附近和多栏开头，每种新布局都抽看，疑难区域逐个核对。清点成品页数、顺序和文件。在交付消息中链接用户要求的成品，注明试译范围和仍待复核的区域。只在读不清或取舍会改变成品时，集中向用户提问。
