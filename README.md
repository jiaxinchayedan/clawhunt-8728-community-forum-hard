# 松涧桌游社社区论坛 · 困难（订单 8728）

一道 Visual Coding 网站开发题：虚构「松涧桌游社」社区论坛的困难档。原始需求、输入素材、参考成品、验收 rubric 四部分都在 [`task/`](task/) 下。

| 目录 | 内容 |
| --- | --- |
| `task/01-brief/` | 需求原文（R1–R9、版式规范、状态口径） |
| `task/02-inputs/` | threads.csv、24 张主题配图、参考图-帖子详情.svg |
| `task/03-reference/` | 可运行成品：四页零构建站点 |
| `task/04-rubric/` | rubric.md 与自动判定 check.py |
| `task/05-licenses/` | 来源与授权 |
| `task/tools/` | 素材与页面数据的生成脚本 |

- 打开成品：双击 `task/03-reference/index.html`；或在 `task/` 目录下运行 `python -m http.server 4173 --directory 03-reference`，再访问本机 4173 端口。
- 自动判定：在 `task/` 目录下运行 `python 04-rubric/check.py`（需要 Python 3 与 Playwright，含 Chromium）。

详见 [`task/03-reference/README.md`](task/03-reference/README.md)。
