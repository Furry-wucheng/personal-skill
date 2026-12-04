# Personal Skill

一组用于 Codex 和其他兼容宿主的 Agent Skills，覆盖 Ren’Py 汉化、游戏攻略制作和图文书翻译。每个技能都有独立的 `SKILL.md`，并随附所需的脚本、参考资料和资源。

## 技能列表

| 技能 | 用途 |
| --- | --- |
| [renpy-chinese-localization](renpy-chinese-localization/SKILL.md) | 为 Ren’Py 源工程、桌面发行包或 Android APK 制作、修订或增量更新简体中文汉化。支持复用既有译文、修复中文显示，以及打包交付。 |
| [renpy-story-guide](renpy-story-guide/SKILL.md) | 从 Ren’Py 脚本或发行包制作游戏内攻略，包括剧情分支、CG 解锁、存档路线和按天探索的 RPG 主线提示。 |
| [translate-illustrated-books](translate-illustrated-books/SKILL.md) | 翻译漫画、插画小说和扫描书。支持 PDF、ZIP/CBZ、单张图片和图片目录，默认在原书旁输出保留版式的逐页 PNG，也可交付 CBZ、栅格 PDF、Markdown、TXT 或可编辑 JSON。 |

## 安装

只安装一个技能时，在 Codex 中指定该技能在 GitHub 上的目录。

```text
$skill-installer 请安装 https://github.com/Furry-wucheng/personal-skill/tree/main/translate-illustrated-books
```

如果要手动安装或把技能放进某个项目，可以先克隆仓库。

```sh
git clone https://github.com/Furry-wucheng/personal-skill.git
```

将需要的技能文件夹完整复制到宿主的技能目录。在 Codex 中，可放到项目的 `.agents/skills/`，例如 `.agents/skills/translate-illustrated-books/`。打开项目后，在请求中指定技能和要处理的文件。

> 用 `$translate-illustrated-books` 将 `./示例漫画.cbz` 的第 3–5 页译成简体中文，保留原版式。

## 图文书翻译运行环境

运行任务前先探测本机工具，复用用户或项目已有的环境、已缓存的解释器和通过校验的模型。优先用 `uv` 离线查找 Python 3.12，只有 `uv` 不可用时才检查 `python`。确需新建环境时统一放在 `~/.cache/illustrated-books/runtimes/`，默认 CPU 环境为 `py312-cpu/`。需要联网获取依赖或模型时，先探测下载源再下载。[环境探测与安装步骤](translate-illustrated-books/references/runtime.md)

需要本地推理时，由代理根据系统、显卡、驱动和现有库选择合适的后端。可选路线包括 NVIDIA CUDA、Windows DirectML、macOS CoreML、已有 AMD ROCm/MIGraphX 或 OpenVINO 环境，以及 CPU。先复用，再按需安装对应运行时，并用一页实际验证。

其他技能的运行环境和使用说明见各自的 `SKILL.md`。
