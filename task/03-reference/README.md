# 松涧桌游社社区论坛 · 参考成品

虚构「松涧桌游社」的社区论坛，四页零构建站点：主题列表、帖子详情、发帖与回复、我的帖子。社团、用户、主题与楼层内容全部虚构。

## 打开

- 双击 `03-reference/index.html` 即可，四页之间用链接互跳，不需要构建。
- 或者在 `task/` 目录下起一个本地静态服务（仓库根目录下执行会 404）：

  ```
  python -m http.server 4173 --directory 03-reference
  ```

  然后用浏览器访问本机 4173 端口的根路径（`127.0.0.1:4173`）。

## 判定

```
python 04-rubric/check.py
```

在 `task/` 目录下运行；在仓库根目录下运行时写成 `python task/04-rubric/check.py`。脚本需要 Python 3 与 Playwright（含 Chromium），缺 Playwright 或 Chromium 时以退出码 2 结束。全部通过退出码为 0，有判据不过为 1。

## 四页

| 文件 | 页面 | 做什么 |
| --- | --- | --- |
| `index.html` | 主题列表 | 按版块与「只看未解决」筛选并给出命中主题数；按最后回复时间或回复数排序；筛选无结果时给空状态 |
| `thread.html` | 帖子详情 | 楼层与引用回复；右侧显示配图、楼层数、最后回复与「标记已解决」；回复框提交后楼层数与最后回复时间立刻更新 |
| `compose.html` | 发帖与回复 | 发新主题，核验标题、正文与版块，发布后进入我的帖子 |
| `mine.html` | 我的帖子 | 我发布的主题与我回复过的帖子；没有内容时给空状态 |

## 文件

```
03-reference/
├── index.html          主题列表
├── thread.html         帖子详情
├── compose.html        发帖与回复
├── mine.html           我的帖子
├── assets/board.css    全站样式
├── src/threads_data.js 页面数据（tools/gen_forum_assets.py 先写 threads.csv，再读回它派生）
├── src/forum_store.js  本地状态层：读写 localStorage、排序、校验
└── README.md           本文件
```

## 数据与状态

- 种子数据：24 个主题、96 个楼层行，来自 `02-inputs/threads.csv`；配图内嵌在 `src/threads_data.js` 里，页面不请求外部图片。
- 本地状态：回复、已解决标记与新发主题写入浏览器 `localStorage`（键名 `songjian-forum-v1`），刷新后仍在。
- 当前用户固定为「苔米」，不接后端与用户系统；新内容的发布时间不早于站内已有楼层，再晚一分钟。

## 约束

- 零构建：没有打包、没有依赖安装步骤。
- 零外链：不引 CDN、外网字体、外网图片或脚本；字体走系统字体栈；页面带 `<link rel="icon" href="data:,">`。
- 不含真实社团、用户头像或桌游商标；不含移动端适配。
