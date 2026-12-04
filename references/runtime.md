# 安装与能力选择

分发时保留整个 `translate-illustrated-books/` 目录。在支持 Agent Skills 的宿主安装这个目录即可；在 Codex 中可复制到个人 skills 目录或项目的 `.agents/skills/`。脚本只依赖相邻模块，轻量流程可独立于漫画翻译器仓库运行。图像理解与翻译使用调用 skill 的宿主能力；批量任务也可使用用户已经指定的模型服务。工具本身在本地处理文件。

## 轻量环境

在可用 Python 3.12 下运行 `python tools/environment.py`。检查输出中 PIL、pymupdf 和 Poppler 各命令。已有项目环境可直接调用其 Python。否则选择用户可写的专用缓存目录并运行 `python tools/environment.py --install ENV`，PDF 输出或需要 PyMuPDF 输入时加 `--pdf`。安装器输出新解释器路径，后续用它运行 book.py。已有 uv 但缺少 3.12 时，可用 `uv run --no-project --python 3.12 tools/environment.py --install ENV --pdf` 引导安装。缺少两个引导工具时，需要先提供能运行脚本的 Python。

先检查轻量环境已安装的依赖是否满足要求。需要下载时，按 PyPI、清华 TUNA 镜像的顺序查询 Pillow 的索引信息，选中第一个通过探测的源后才开始安装。两个源均未通过时，报告探测失败。已有 pip 索引、本地包源或离线配置时，沿用该配置。`uv` 引导安装 Python 和 `--engine` 安装完整后端时，由各自的工具管理下载源。

ZIP/CBZ 解包使用标准库，拆页和回填使用 Pillow。Poppler 输入使用 PATH 中的 pdfinfo 和 pdftoppm，若有 pdftotext 会同时生成文字提示。自动模式优先选择这套组合，否则使用 PyMuPDF。可以为整项任务固定后端。PDF 输出使用 PyMuPDF 写入逐页图像。PNG、JPEG、WebP、BMP 和单帧 TIFF 均可作为页图；文字型 EPUB 与多帧 TIFF 需要单独适配。

## 可选本地检测与复杂背景修复

默认由视觉模型在原页上选区，计划中的 erase 和 place 分别指定擦字和排版范围。带文字层的 PDF 可以直接用 PyMuPDF 生成的位置提示。这两条路线使用轻量环境即可。纯色填充只需 Pillow；浅色扫描纸的局部修补按需加 `--paper` 安装 OpenCV。

只有任务需要本地模型时，执行 `python tools/environment.py --install ENV --onnx` 增加 CPU 版 ONNX Runtime。在已具备兼容 CUDA 运行库的 NVIDIA 设备上，可另建一个 ENV，使用 `--onnx --profile gpu` 选择 GPU 版。执行命令时加 `--device cuda` 要求 CUDA provider 成功加载。推理命令会显示会话启用的 provider；实际算子分配取决于模型和运行库。

| 任务 | 独立模型 | agent 执行的操作 |
|---|---|---|
| 给扫描页上的文字块标号 | Comic Text Detector（CTD） | `python tools/environment.py --fetch ctd`，然后用 ENV 的 Python 执行 `book.py detect JOB --pages 3`、`book.py preview JOB --pages 3`。AI 结合原页决定保留、调整或拆分候选框。 |
| 插画/纹理背景擦字 | LaMa Large | `python tools/environment.py --fetch lama`。把相应区域设为 `"background":"inpaint"`，执行 `book.py render JOB --font FONT`。程序只在计划指定的擦字范围内合成修复结果。 |

两个权重独立下载并按 SHA-256 核验。缓存有通过校验的权重时直接复用，否则用 HTTP Range 请求依次探测 GitHub Releases 和 ModelScope 的模型文件地址。每次探测最多读取一个字节，选中第一个通过探测的源后才下载完整文件。探测、安装、下载或校验出错时，报告对应错误。缺省缓存为个人目录下的 `.cache/illustrated-books/`，可用环境变量 `ILLUSTRATED_BOOK_MODELS` 更换。已有模型时，直接给 detect 或 render 传 `--model FILE`，分别接受上表对应的 `comictextdetector.pt.onnx` 和 `lamalarge.onnx`。使用 `--fetch NAME --models DIR` 下载到自定义目录时，推理也传对应文件或设置同一缓存变量。扫描页的 CTD 输出是文字块，可能包含多行和背景，不能整块照搬为擦除范围。对带文字层的 PDF，detect 默认采用已有文字位置，显式传 CTD 文件可以改用图像检测。

如果用户已经安装 manga-translator-ui，原有的 `--engine ENGINE_ROOT` 入口仍可调用项目检测器和修复器。使用其解释器及平台依赖。公开 skill 包内保留 GPL-3.0，权重和字体分别来自各自来源。
