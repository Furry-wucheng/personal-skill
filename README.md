# 图文书翻译技能

用 Codex 或其他支持 Agent Skills 的宿主翻译漫画、插画小说和扫描书。技能可以读取页面图像或 PDF 文字层，按原文顺序翻译，并将译文排回原版面。输入支持 PDF、ZIP/CBZ、单张图片和图片目录。

## 安装与使用

将整个 `translate-illustrated-books/` 文件夹复制到支持 Agent Skills 的宿主。在 Codex 中，可以放到个人 skills 目录，也可以放到项目的 `.agents/skills/`。使用时指定书籍路径和目标语言，例如：

> 用 `$translate-illustrated-books` 把 `./示例漫画.cbz` 的第 3–5 页译成简体中文，保留原版式。

未指定格式时，技能会输出逐页 PNG。原书为文件时，译图会放在文件旁的 `书名-目标语言/` 文件夹。原书为图片目录时，成品文件夹与原图目录同级。试译成品名会标明页码。需要其他交付物时，可以直接指定 CBZ、栅格 PDF、Markdown、TXT 或可编辑的逐页 JSON 计划，也可以指定保存位置。

## 运行环境

在技能目录中运行 `python tools/environment.py` 检查本机环境。推荐 Python 3.12。需要创建轻量环境时，执行 `python tools/environment.py --install ENV`，其中 `ENV` 是你选择的环境目录。需要导出 PDF 或使用 PyMuPDF 读入 PDF 时，加上 `--pdf`。命令会输出供后续脚本使用的 Python 路径。

下载依赖前，脚本会探测 PyPI 和清华 TUNA 镜像的包索引，选中可用源后再安装。已有 pip 源或离线配置时沿用该配置。使用可选的 CTD 检测或 LaMa 修复模型时，脚本优先使用已校验的本地权重。需要下载时，会先探测 GitHub Releases 和 ModelScope 的模型文件地址，再从可用源下载并核验 SHA-256。

## 脚本入口

`tools/book.py` 负责拆页、预览、排版和导出。宿主负责读图、翻译和填写逐页计划。准备好计划后，可按以下流程使用脚本。`INPUT` 是原书路径，`JOB` 是源目录外的新工作目录，`FONT` 是覆盖目标语言的字体文件。

1. 用 `python tools/book.py prepare INPUT JOB --pages 3-5` 拆出试译页。处理整本时省略 `--pages`。
2. 在 `JOB/plans/` 填写译文，并将计划标记为 `ready`。保留版式时，在计划中记录擦字、排版范围和原文方向。
3. 用 `python tools/book.py render JOB --font FONT` 生成译图，再用 `python tools/book.py export JOB` 把 PNG 导出到原书旁的 `书名-translated/`。需要指定格式和路径时，例如 `python tools/book.py export JOB cbz --output translated.cbz`。导出 Markdown、TXT 或 JSON 计划可以直接跳到 `export`。

[技能说明](SKILL.md) · [运行环境与模型](references/runtime.md) · [逐页计划](references/page-plans.md) · [GPL-3.0 许可证](LICENSE.txt)
