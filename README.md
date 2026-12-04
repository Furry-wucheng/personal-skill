# Personal Skill

一组用于 Codex 和其他兼容宿主的 Agent Skills，覆盖 Ren’Py 汉化、游戏攻略制作和图文书翻译。每个技能都有独立的 `SKILL.md`，并随附所需的脚本、参考资料和资源。

## 技能列表

| 技能 | 用途 |
| --- | --- |
| [renpy-chinese-localization](renpy-chinese-localization/SKILL.md) | 为 Ren’Py 源工程、桌面发行包或 Android APK 制作、修订或增量更新简体中文汉化。支持复用既有译文、修复中文显示，以及打包交付。 |
| [renpy-story-guide](renpy-story-guide/SKILL.md) | 从 Ren’Py 脚本或发行包制作游戏内攻略，包括剧情分支、CG 解锁、存档路线和按天探索的 RPG 主线提示。 |
| [translate-illustrated-books](translate-illustrated-books/SKILL.md) | 翻译漫画、插画小说和扫描书。支持 PDF、ZIP/CBZ、单张图片和图片目录，默认在原书旁输出保留版式的逐页 PNG，也可交付 CBZ、栅格 PDF、Markdown、TXT 或可编辑 JSON。 |

## 安装

```sh
git clone https://github.com/Furry-wucheng/personal-skill.git
```

将需要的技能文件夹完整复制到宿主的技能目录。在 Codex 中，可放到项目的 `.agents/skills/`，例如 `.agents/skills/translate-illustrated-books/`。打开项目后，在请求中指定技能和要处理的文件。

> 用 `$translate-illustrated-books` 将 `./示例漫画.cbz` 的第 3–5 页译成简体中文，保留原版式。

各技能的运行环境和使用说明见对应的 `SKILL.md`。图文书翻译的可选依赖和模型会先探测下载源，再从可用源下载。 [图文书翻译运行环境](translate-illustrated-books/references/runtime.md)
