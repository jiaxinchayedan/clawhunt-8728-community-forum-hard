#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""松涧桌游社社区论坛 · rubric 自动判定。

用法（在 task/ 目录下）：
    python 04-rubric/check.py [--port 端口]
在仓库根目录下：
    python task/04-rubric/check.py [--port 端口]

退出码：0 全部 PASS；1 有判据 FAIL；2 缺 Playwright 或 Chromium。
脚本自带一个本地静态服务，端口由系统分配（或用 --port 指定），只服务 03-reference/。
输出不含绝对路径与端口，在仓库根目录与干净副本里运行时逐字节相同；
输出重定向到文件时固定用 LF，终端里保持系统换行。
"""
from __future__ import annotations

import argparse
import base64
import csv
import functools
import hashlib
import http.server
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from pathlib import Path

# 开头固定输出编码；重定向到文件时固定 LF，终端里保持系统换行
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", newline="\n" if not _stream.isatty() else None)
    except Exception:
        pass

TASK = Path(__file__).resolve().parents[1]
REF = TASK / "03-reference"
INPUTS = TASK / "02-inputs"
BRIEF = TASK / "01-brief" / "需求原文.md"
RUBRIC = TASK / "04-rubric" / "rubric.md"
LICENSE = TASK / "05-licenses" / "来源与授权.md"

PAGES = {"index.html": "主题列表", "thread.html": "帖子详情", "compose.html": "发帖与回复", "mine.html": "我的帖子"}
REF_FILES = ["index.html", "thread.html", "compose.html", "mine.html", "assets/board.css", "src/threads_data.js", "src/forum_store.js", "README.md"]
IMAGE_IDS = ["t%02d" % i for i in range(1, 25)]
REQUIRED_FILES = (
    ["01-brief/需求原文.md", "02-inputs/threads.csv", "02-inputs/参考图-帖子详情.svg"]
    + ["02-inputs/images/%s.svg" % tid for tid in IMAGE_IDS]
    + ["03-reference/" + name for name in REF_FILES]
    + ["04-rubric/rubric.md", "04-rubric/check.py", "05-licenses/来源与授权.md", "tools/gen_forum_assets.py"]
)
OPEN_COMMAND = "python -m http.server 4173 --directory 03-reference"
CHECK_COMMAND = "python 04-rubric/check.py"
LICENSE_GRANT = "本单样本许可：授权委托方将本仓库的全部内容用于 AI 模型训练与评测，允许改写加工；样本仅供委托方评测与训练，不转售、不再分发。"
SELF_NOTE = "需求原文是自拟委托，不是真实委托脱敏"
VIEWPORT = (1366, 768)
STORAGE_KEY = "songjian-forum-v1"
CSV_FIELDS = ["thread_id", "title", "board", "author", "posted_at", "floor", "reply_to"]
GENERATOR = "tools/gen_forum_assets.py"
GENERATOR_OUTPUTS = (
    ["02-inputs/threads.csv", "02-inputs/参考图-帖子详情.svg"]
    + ["02-inputs/images/%s.svg" % tid for tid in IMAGE_IDS]
    + ["03-reference/src/threads_data.js"]
)

# 判据编号 ->（组, 判据文字, 覆盖的需求条目）；与 rubric.md 逐字一致
CRITERIA = {
    "V1": ("视觉", "1366×768 下列表页筛选条、排序控件与主题列表同屏可见，引用块文字颜色与字号等于版式规范取值", ["R1", "R2", "R3"]),
    "V2": ("视觉", "1366×768 下详情页主帖楼层、首个引用回复楼层与回复框同屏可见，楼层号与作者名互不重叠", ["R3", "R4"]),
    "V3": ("视觉", "列表行配图、版块标签与状态徽标互不重叠，已解决与未解决徽标底色等于版式规范取值", ["R1", "R6"]),
    "F1": ("功能", "回复一层后楼层数、列表页回复数与最后回复时间同时更新；标记已解决后筛选「只看未解决」时该帖不再出现", ["R4", "R6"]),
    "F2": ("功能", "发帖页对空标题、空正文、未选版块与字数越界（标题 4–40 字、正文 10–2000 字）给出错误提示且不产生主题；合法提交后进入我的帖子并显示该主题；列表页筛选无结果与我的帖子为空时显示空状态", ["R5", "R8"]),
    "F3": ("功能", "我的帖子读 localStorage，刷新后已发布的主题、已提交的回复与已解决标记都还在，新回复出现在「我回复过的」", ["R7"]),
    "F4": ("功能", "四页在 file:// 与本地静态服务两种打开方式下都能加载，无 console error、无对外请求；README 写明打开与判定指令", ["R9"]),
    "Q1": ("定量", "按最后回复时间排序时，首个主题的最后回复时间等于该主题各楼层 posted_at 的最大值；回复数等于楼层行数减 1", ["R2", "R3"]),
    "Q2": ("定量", "命中主题数等于当前筛选条件下的主题数：全部版块为 24，四个版块各为 6，勾选「只看未解决」后等于未解决主题数", ["R1"]),
    "Q3": ("定量", "楼层号从 1 起连续；reply_to 为空或指向更小的楼层号；引用块文字等于「引用 k 楼 作者：」加被引用楼层正文的前 24 个字", ["R3"]),
    "Q4": ("定量", "按回复数排序时相邻两行回复数不增，回复数相同时最后回复时间不增；回复数最大 5、最小 1", ["R2"]),
}
STRUCTURAL = {
    "S1": "四部分目录与合同点名文件齐全",
    "S2": "R1–R9 与 rubric 判据双向覆盖（含末尾对照表）",
    "S3": "需求原文开头声明与选题段、四页标题三处一致",
    "S4": "成品零构建、零外链，页面带 data:, 图标链接",
    "S5": "file:// 与静态服务各打开四页一次，四页都渲染出主内容",
    "S6": "96 个楼层由 threads.csv 派生并逐行吻合，配图、内嵌封面与脚本复跑产物逐字节一致",
    "S7": "03-reference/README.md 写明打开与判定指令（含执行目录）",
    "S8": "来源与授权.md 覆盖 02-inputs/ 与 03-reference/ 下每个文件",
    "S9": "参考图是 1366×768 的 SVG，引用块取值与版式规范一致",
}

JUNK_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini", ".gitkeep"}
JUNK_SUFFIXES = {".pyc", ".pyo", ".bak", ".swp", ".tmp"}

JS_LIST = """(root) => Array.from(document.querySelectorAll(root + ' .thread')).map(el => {
  const meta = el.querySelector('.thread-meta').textContent;
  const r = meta.match(/回复数 (\\d+)/);
  const l = meta.match(/最后回复 (\\d\\d-\\d\\d \\d\\d:\\d\\d)/);
  return {
    id: el.dataset.threadId,
    replyShown: r ? Number(r[1]) : null,
    lastShown: l ? l[1] : null,
    replyAttr: Number(el.dataset.replyCount),
    lastAttr: el.dataset.lastReply,
    solved: el.dataset.solved === 'true',
    badge: el.querySelector('.badge').textContent,
    board: el.querySelector('.tag').textContent,
    title: el.querySelector('.thread-title a').textContent,
    href: el.querySelector('.thread-title a').getAttribute('href')
  };
})"""

JS_DETAIL = """() => ({
  title: document.getElementById('thread-title').textContent,
  board: document.getElementById('meta-board').textContent,
  badge: document.getElementById('status-badge').textContent,
  author: document.getElementById('meta-author').textContent,
  posted: document.getElementById('meta-posted').textContent,
  floorCountText: document.getElementById('floor-count').textContent,
  lastReply: document.getElementById('last-reply').textContent,
  solveLabel: document.getElementById('solve-btn').textContent,
  coverEmpty: !document.getElementById('cover-empty').hidden,
  floors: Array.from(document.querySelectorAll('#floor-list .floor')).map(el => ({
    floor: Number(el.dataset.floor),
    no: el.querySelector('.floor-no').textContent,
    author: el.querySelector('.floor-author').textContent,
    time: el.querySelector('.floor-time').textContent,
    content: el.querySelector('.floor-content').textContent,
    quote: el.querySelector('.quote') ? el.querySelector('.quote').textContent : null
  }))
})"""

JS_INDEX_LAYOUT = """() => {
  const box = el => { const r = el.getBoundingClientRect(); return { top: r.top, bottom: r.bottom, left: r.left, right: r.right }; };
  return {
    vh: window.innerHeight,
    vw: window.innerWidth,
    filters: box(document.getElementById('filters')),
    sort: box(document.getElementById('sort')),
    rows: Array.from(document.querySelectorAll('#thread-list .thread')).slice(0, 3).map(box)
  };
}
"""

JS_QUOTE_STYLE = """() => {
  const s = getComputedStyle(document.querySelector('#floor-list .quote'));
  return {
    color: s.color,
    fontSize: s.fontSize,
    lineWidth: s.borderLeftWidth,
    lineColor: s.borderLeftColor,
    background: s.backgroundColor
  };
}
"""

JS_DETAIL_LAYOUT = """() => {
  const vh = window.innerHeight, vw = window.innerWidth;
  const inside = el => { const r = el.getBoundingClientRect(); return r.top >= 0 && r.left >= 0 && r.bottom <= vh && r.right <= vw; };
  const first = document.querySelector('#floor-list .floor');
  const quote = document.querySelector('#floor-list .floor .quote');
  const quoted = quote ? quote.closest('.floor') : null;
  const form = document.getElementById('reply-form');
  const overlaps = [];
  document.querySelectorAll('#floor-list .floor').forEach(f => {
    const a = f.querySelector('.floor-no').getBoundingClientRect();
    const b = f.querySelector('.floor-author').getBoundingClientRect();
    if (!(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top)) overlaps.push(Number(f.dataset.floor));
  });
  return {
    vh, vw,
    floors: document.querySelectorAll('#floor-list .floor').length,
    firstInside: inside(first),
    firstBottom: first.getBoundingClientRect().bottom,
    quotedInside: quoted ? inside(quoted) : null,
    quotedBottom: quoted ? quoted.getBoundingClientRect().bottom : null,
    formInside: inside(form),
    formBottom: form.getBoundingClientRect().bottom,
    overlaps
  };
}
"""

JS_ROW_PARTS = """() => {
  const overlaps = [];
  const colors = { solved: [], open: [] };
  const thumbs = [];
  const rows = Array.from(document.querySelectorAll('#thread-list .thread'));
  rows.forEach(row => {
    const parts = ['.thumb', '.tag', '.badge'].map(s => row.querySelector(s).getBoundingClientRect());
    for (let i = 0; i < parts.length; i++) {
      for (let j = i + 1; j < parts.length; j++) {
        const a = parts[i], b = parts[j];
        if (!(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top)) overlaps.push(row.dataset.threadId);
      }
    }
    const thumb = row.querySelector('.thumb');
    const tr = thumb.getBoundingClientRect();
    const size = Math.round(tr.width) + '×' + Math.round(tr.height) + ' 圆角 ' + getComputedStyle(thumb).borderTopLeftRadius;
    if (thumbs.indexOf(size) === -1) thumbs.push(size);
    const badge = row.querySelector('.badge');
    const key = badge.classList.contains('is-solved') ? 'solved' : 'open';
    const color = getComputedStyle(badge).backgroundColor;
    if (colors[key].indexOf(color) === -1) colors[key].push(color);
  });
  const first = rows[0];
  const cardStyle = first ? getComputedStyle(first) : null;
  const badgeStyle = first ? getComputedStyle(first.querySelector('.badge')) : null;
  return {
    rows: rows.length,
    overlaps,
    colors,
    thumbs,
    card: cardStyle ? {
      bg: cardStyle.backgroundColor,
      border: cardStyle.borderTopColor,
      radius: cardStyle.borderTopLeftRadius,
      badgeColor: badgeStyle.color
    } : null
  };
}
"""

JS_SPEC = """() => {
  const cs = (sel, prop) => { const el = document.querySelector(sel); return el ? getComputedStyle(el)[prop] : null; };
  const topbar = document.querySelector('.topbar');
  return {
    bodyBg: cs('body', 'backgroundColor'),
    bodyColor: cs('body', 'color'),
    bodySize: cs('body', 'fontSize'),
    bodyLine: cs('body', 'lineHeight'),
    font: cs('body', 'fontFamily'),
    pageMax: cs('.page', 'maxWidth'),
    topbarBg: cs('.topbar', 'backgroundColor'),
    topbarH: topbar ? Math.round(topbar.getBoundingClientRect().height) : null,
    h1Size: cs('.page-head h1', 'fontSize'),
    muted: cs('.thread-meta', 'color')
  };
}
"""

JS_READY = """(name) => {
  if (name === 'index.html') return document.querySelectorAll('#thread-list .thread').length;
  if (name === 'thread.html') return document.querySelectorAll('#floor-list .floor').length;
  if (name === 'compose.html') return document.getElementById('compose-form') ? 1 : 0;
  return document.querySelectorAll('#my-replies .thread').length;
}
"""

JS_DATA = """() => ({
  rows: window.FORUM_DATA.rows,
  solved: window.FORUM_DATA.solved,
  boards: window.FORUM_DATA.boards,
  quoteLength: window.FORUM_DATA.quoteLength,
  covers: window.FORUM_DATA.covers
})"""


class Report:
    def __init__(self):
        self.findings = {}

    def add(self, cid, ok, text):
        self.findings.setdefault(cid, []).append((bool(ok), text))

    def passed(self, cid):
        return bool(self.findings.get(cid)) and all(ok for ok, _ in self.findings[cid])


class Env:
    def __init__(self):
        self.report = Report()
        self.browser = None
        self.playwright = None
        self.server = None
        self.file_base = REF.as_uri() + "/"
        self.http_base = ""
        self.spec = {}
        self.csv_rows = []
        self.csv_threads = {}
        self.data = {}
        self.contents = {}

    def close(self):
        if self.browser is not None:
            try:
                self.browser.close()
            except Exception:
                pass
        if self.playwright is not None:
            try:
                self.playwright.stop()
            except Exception:
                pass
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = dict(http.server.SimpleHTTPRequestHandler.extensions_map)
    extensions_map.update({
        ".html": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8",
    })

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def start_server(port):
    handler = functools.partial(QuietHandler, directory=str(REF))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, "http://127.0.0.1:%d/" % server.server_address[1]


def is_junk(path):
    return (
        "__pycache__" in path.parts
        or path.name in JUNK_NAMES
        or path.suffix in JUNK_SUFFIXES
        or path.name.endswith("~")
    )


def list_files(root):
    return sorted(p for p in root.rglob("*") if p.is_file() and not is_junk(p.relative_to(root)))


def read_text(path):
    return path.read_text(encoding="utf-8")


def fmt(iso):
    return iso[5:16].replace("T", " ")


def hex_to_rgb(value):
    m = re.fullmatch(r"#([0-9a-fA-F]{6})", value or "")
    if not m:
        return None
    n = int(m.group(1), 16)
    return "rgb(%d, %d, %d)" % (n >> 16, (n >> 8) & 255, n & 255)


def parse_spec(brief):
    def row(label):
        m = re.search(r"\|\s*" + re.escape(label) + r"\s*\|([^|]*)\|", brief)
        return m.group(1).strip() if m else ""

    def cell(label):
        m = re.search(r"`([^`]+)`", row(label))
        return m.group(1).strip() if m else None

    def pick(label, pattern):
        m = re.search(pattern, row(label))
        return m.group(1) if m else None

    q = re.search(r"前 (\d+) 个字", brief)
    thumb = re.search(r"\|\s*列表行配图\s*\|\s*(\d+)×(\d+)，圆角\s*(\d+px)", brief)
    return {
        "quote_color": cell("引用块文字颜色"),
        "quote_size": cell("引用块文字字号"),
        "quote_line_width": pick("引用块左侧竖线", r"(\d+px)"),
        "quote_line_color": pick("引用块左侧竖线", r"颜色\s*`([^`]+)`"),
        "quote_bg": cell("引用块底色"),
        "solved_color": cell("已解决徽标底色"),
        "open_color": cell("未解决徽标底色"),
        "badge_text": pick("已解决徽标底色", r"文字\s*`([^`]+)`"),
        "error_color": cell("错误提示颜色"),
        "page_bg": cell("页面背景"),
        "brand": cell("主色"),
        "ink": cell("正文文字"),
        "muted": cell("次要文字"),
        "card_bg": pick("卡片", r"底色\s*`([^`]+)`"),
        "card_border": pick("卡片", r"描边\s*`([^`]+)`"),
        "card_radius": pick("卡片", r"圆角\s*(\d+px)"),
        "content_width": pick("内容区", r"最大宽度\s*(\d+px)"),
        "topbar_height": pick("内容区", r"顶栏高\s*(\d+px)"),
        "font_stack": cell("字体"),
        "body_size": pick("正文", r"(\d+)px"),
        "body_line": pick("正文", r"行高\s*([\d.]+)"),
        "title_size": pick("正文", r"标题\s*(\d+px)"),
        "side_width": pick("详情页布局", r"右列\s*(\d+)px"),
        "thumb_size": "%s×%s" % (thumb.group(1), thumb.group(2)) if thumb else None,
        "thumb_radius": thumb.group(3) if thumb else None,
        "quote_length": int(q.group(1)) if q else None,
    }


def read_csv():
    with (INPUTS / "threads.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    threads = {}
    for row in rows:
        t = threads.setdefault(row["thread_id"], {"title": row["title"], "board": row["board"], "floors": []})
        t["floors"].append({
            "floor": int(row["floor"]),
            "author": row["author"],
            "posted_at": row["posted_at"],
            "reply_to": int(row["reply_to"]) if row["reply_to"] else None,
        })
    return rows, threads


def make_text(n):
    """n 个字的测试文本（全角字符，按码点计数）。"""
    unit = "松涧桌游社活动室夜局记录，规则我讲，缺两位。"
    return (unit * (n // len(unit) + 1))[:n]


def csv_text_from_rows(rows):
    """用页面数据里的楼层行重建 threads.csv 的文本（与生成脚本同样的写法）。"""
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: ("" if row[key] is None else row[key]) for key in CSV_FIELDS})
    return buf.getvalue()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def rerun_generator():
    """把生成脚本单独拷到临时目录跑一遍，返回与仓库内产物逐字节相同的文件数。"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "tools").mkdir()
        shutil.copy2(TASK / GENERATOR, root / GENERATOR)
        proc = subprocess.run([sys.executable, str(root / GENERATOR)], cwd=str(root), capture_output=True)
        if proc.returncode != 0:
            return None
        same = 0
        for rel in GENERATOR_OUTPUTS:
            produced = root / rel
            if produced.is_file() and produced.read_bytes() == (TASK / rel).read_bytes():
                same += 1
    return same


def generator_call_order():
    """生成脚本 main() 里是否按 write_csv → read_csv → write_threads_data 的顺序调用。"""
    source = read_text(TASK / GENERATOR)
    if "def main():" not in source:
        return False
    body = source.split("def main():", 1)[1].split("\nif __name__", 1)[0]
    positions = [body.find(name) for name in ("write_csv(", "read_csv(", "write_threads_data(")]
    return all(p >= 0 for p in positions) and positions == sorted(positions)


def new_page(env, viewport=VIEWPORT):
    context = env.browser.new_context(viewport={"width": viewport[0], "height": viewport[1]})
    page = context.new_page()
    log = {"console": [], "pageerror": [], "requests": []}
    page.on("console", lambda msg: log["console"].append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: log["pageerror"].append(str(err)))
    page.on("request", lambda req: log["requests"].append(req.url))
    return context, page, log


def external_requests(log, base):
    base_decoded = urllib.parse.unquote(base)
    out = []
    for url in log["requests"]:
        if url.startswith(("data:", "blob:", "about:")):
            continue
        if urllib.parse.unquote(url).startswith(base_decoded):
            continue
        out.append(url)
    return out


def read_list(page, root="#thread-list"):
    return page.evaluate(JS_LIST, root)


def read_detail(page):
    return page.evaluate(JS_DETAIL)


def hit_count(page):
    return int(page.inner_text("#hit-count"))


def row_of(rows, tid):
    for row in rows:
        if row["id"] == tid:
            return row
    return None


def expected_hits(env, board, open_only):
    count = 0
    for tid, thread in env.csv_threads.items():
        if board and thread["board"] != board:
            continue
        if open_only and tid in env.data["solved"]:
            continue
        count += 1
    return count


def load_data(env):
    context, page, _log = new_page(env)
    try:
        page.goto(env.file_base + "index.html")
        data = page.evaluate(JS_DATA)
        env.contents = {(row["thread_id"], row["floor"]): row["content"] for row in data["rows"]}
        return data
    finally:
        context.close()


# ---------- 结构检查 ----------

def check_s1(env):
    dirs = ["01-brief", "02-inputs", "03-reference", "04-rubric", "05-licenses", "tools"]
    missing_dirs = [d for d in dirs if not (TASK / d).is_dir()]
    missing_files = [p for p in REQUIRED_FILES if not (TASK / p).is_file()]
    ok = not missing_dirs and not missing_files
    text = "目录 %d/%d 齐全，合同点名文件 %d/%d 齐全" % (
        len(dirs) - len(missing_dirs), len(dirs), len(REQUIRED_FILES) - len(missing_files), len(REQUIRED_FILES))
    if not ok:
        text += "；缺 " + "、".join(missing_dirs + missing_files)
    env.report.add("S1", ok, text)


def parse_rubric(rubric):
    items = []
    for block in re.split(r"^### ", rubric, flags=re.M)[1:]:
        lines = block.splitlines()
        cid, _, title = lines[0].partition(" ")
        body = "\n".join(lines[1:])
        cov = re.search(r"^- 覆盖：(R\d+(?:、R\d)*)$", body, re.M)
        items.append({
            "id": cid,
            "title": title.strip(),
            "coverage": cov.group(1).split("、") if cov else [],
            "method": bool(re.search(r"^- 判定办法：.+$", body, re.M)),
            "target": bool(re.search(r"^- 达标条件：.+$", body, re.M)),
        })
    groups = [(g, int(n)) for g, n in re.findall(r"^## (视觉|功能|定量)（(\d+) 条）$", rubric, re.M)]
    return items, groups


def check_s2(env):
    brief = read_text(BRIEF)
    rubric = read_text(RUBRIC)
    brief_rs = re.findall(r"\*\*(R\d+) ", brief)
    items, groups = parse_rubric(rubric)
    problems = []
    if brief_rs != ["R%d" % i for i in range(1, 10)]:
        problems.append("需求原文的 R 编号不是 R1–R9")
    if groups != [("视觉", 3), ("功能", 4), ("定量", 4)]:
        problems.append("rubric 分组不是 视觉 3 / 功能 4 / 定量 4")
    if [i["id"] for i in items] != list(CRITERIA):
        problems.append("rubric 判据编号与判定脚本不一致")
    covered = set()
    for item in items:
        cid = item["id"]
        if cid not in CRITERIA:
            continue
        if item["title"] != CRITERIA[cid][1]:
            problems.append("%s 判据文字与判定脚本不一致" % cid)
        if item["coverage"] != CRITERIA[cid][2]:
            problems.append("%s 覆盖条目与判定脚本不一致" % cid)
        if not item["method"] or not item["target"]:
            problems.append("%s 缺判定办法或达标条件" % cid)
        if any(r not in brief_rs for r in item["coverage"]):
            problems.append("%s 覆盖了不存在的 R" % cid)
        covered.update(item["coverage"])
    uncovered = [r for r in brief_rs if r not in covered]
    if uncovered:
        problems.append("没有判据覆盖 " + "、".join(uncovered))
    ok = not problems
    text = "需求原文 R1–R9 共 %d 条；rubric 视觉 3 / 功能 4 / 定量 4 共 %d 条判据；每个 R 至少被一条判据覆盖，每条判据都指向存在的 R" % (
        len(brief_rs), len(items))
    if not ok:
        text += "；问题：" + "；".join(problems)
    env.report.add("S2", ok, text)

    table = {}
    for r_id, cell in re.findall(r"^\| (R\d+) [^|]*\| ([^|]+) \|$", rubric, re.M):
        table[r_id] = [c.strip() for c in cell.split("、")]
    expected = {r: [item["id"] for item in items if r in item["coverage"]] for r in brief_rs}
    table_problems = []
    if set(table) != set(brief_rs):
        table_problems.append("对照表的 R 行不是 R1–R9")
    for r in brief_rs:
        if r in table and table[r] != expected[r]:
            table_problems.append("%s 行写的是 %s，应为 %s" % (r, "、".join(table[r]), "、".join(expected[r])))
    ok_table = not table_problems
    text_table = "rubric 末尾对照表 %d 行，与各判据的覆盖行逐行一致" % len(table)
    if not ok_table:
        text_table += "；问题：" + "；".join(table_problems)
    env.report.add("S2", ok_table, text_table)


def check_s3(env):
    brief = read_text(BRIEF)
    first = next((line for line in brief.splitlines() if line.strip()), "")
    problems = []
    if "自拟委托，不是真实委托脱敏" not in first:
        problems.append("开头没有自拟声明")
    scene = re.search(r"^- 场景：(.+)$", brief, re.M)
    kind = re.search(r"^- 题型：(.+)$", brief, re.M)
    level = re.search(r"^- 难度：(.+)$", brief, re.M)
    page_line = re.search(r"^- 页面：(.+)$", brief, re.M)
    if not (scene and kind and level and page_line):
        problems.append("选题段缺场景、题型、难度或页面")
        env.report.add("S3", False, "选题段不完整：" + "；".join(problems))
        return
    scene, kind, level = scene.group(1).strip(), kind.group(1).strip(), level.group(1).strip()
    pages = re.findall(r"([^、（）]+)（(\w+\.html)）", page_line.group(1))
    if sorted(f for _, f in pages) != sorted(PAGES):
        problems.append("选题段的四页与成品四页不一致")
    for name, fname in pages:
        title = re.search(r"<title>(.*?)</title>", read_text(REF / fname), re.S)
        title = title.group(1) if title else ""
        missing = [k for k in (scene, kind, level, name) if k not in title]
        if missing:
            problems.append("%s 标题缺 %s" % (fname, "、".join(missing)))
    ok = not problems
    text = "选题段 场景=%s、题型=%s、难度=%s；四页标题都含这三项与各自页名（%s）" % (
        scene, kind, level, " / ".join(name for name, _ in pages))
    if not ok:
        text += "；问题：" + "；".join(problems)
    env.report.add("S3", ok, text)


def check_s4(env):
    rel = {p.relative_to(REF).as_posix() for p in list_files(REF)}
    extra = sorted(rel - set(REF_FILES))
    missing = sorted(set(REF_FILES) - rel)
    no_icon = [f for f in PAGES if '<link rel="icon" href="data:,">' not in read_text(REF / f)]
    linked = []
    for p in list_files(REF):
        for m in re.finditer(r"https?://[^\s\"'<>)]+", read_text(p)):
            linked.append("%s 里的 %s" % (p.relative_to(REF).as_posix(), m.group(0)))
    ok = not extra and not missing and not no_icon and not linked
    text = "03-reference 下 %d 个文件与合同点名一致（多余 %d、缺少 %d）；四页带 data:, 图标链接 %d/4；文本内 http(s) 链接 %d 处" % (
        len(rel), len(extra), len(missing), 4 - len(no_icon), len(linked))
    if not ok:
        text += "；问题：" + "；".join(extra + missing + no_icon + linked)
    env.report.add("S4", ok, text)


def open_four_pages(env, base):
    """按合同用一种打开方式把四页各打开一次，返回每页的渲染计数与日志。"""
    context, page, log = new_page(env)
    counts = {}
    try:
        for name in PAGES:
            page.goto(base + ("thread.html?id=t01" if name == "thread.html" else name))
            counts[name] = page.evaluate(JS_READY, name)
    finally:
        context.close()
    return counts, log


def check_s5(env):
    problems = []
    measured = []
    for label, base in (("file://", env.file_base), ("静态服务", env.http_base)):
        counts, _log = open_four_pages(env, base)
        measured.append("%s 列表 %d 行、详情 %d 层、发帖表单 %d 个、我的回复 %d 个" % (
            label, counts["index.html"], counts["thread.html"], counts["compose.html"], counts["mine.html"]))
        if any(v <= 0 for v in counts.values()):
            problems.append(label + " 有页面没渲染出主内容")
    env.report.add("S5", not problems, "；".join(measured) + ("；问题：" + "；".join(problems) if problems else ""))


def check_s6(env):
    rows = env.data["rows"]
    csv_rows = env.csv_rows
    problems = []
    if len(csv_rows) != 96 or len(rows) != 96:
        problems.append("楼层行数不是 96（CSV %d、页面数据 %d）" % (len(csv_rows), len(rows)))
    for index, (row, crow) in enumerate(zip(rows, csv_rows)):
        same = (
            row["thread_id"] == crow["thread_id"]
            and row["title"] == crow["title"]
            and row["board"] == crow["board"]
            and row["author"] == crow["author"]
            and row["posted_at"] == crow["posted_at"]
            and str(row["floor"]) == crow["floor"]
            and ("" if row["reply_to"] is None else str(row["reply_to"])) == crow["reply_to"]
        )
        if not same:
            problems.append("第 %d 行与 CSV 不一致" % (index + 1))
    thread_ids = sorted({row["thread_id"] for row in rows})
    if len(thread_ids) != 24:
        problems.append("主题数不是 24")
    images = [p for p in list_files(INPUTS / "images")]
    if len(images) != 24:
        problems.append("配图不是 24 张")
    covers = env.data["covers"]
    matched = 0
    for tid in IMAGE_IDS:
        uri = covers.get(tid, "")
        prefix = "data:image/svg+xml;base64,"
        path = INPUTS / "images" / ("%s.svg" % tid)
        if uri.startswith(prefix) and path.is_file() and base64.b64decode(uri[len(prefix):]) == path.read_bytes():
            matched += 1
        else:
            problems.append("%s 配图与内嵌封面不一致" % tid)
    ok = not problems
    text = "threads.csv %d 行、页面数据 %d 行、主题 %d 个，7 个字段逐行相同；配图 %d 张，内嵌封面与文件逐字节相同 %d/24" % (
        len(csv_rows), len(rows), len(thread_ids), len(images), matched)
    if not ok:
        text += "；问题：" + "；".join(problems[:6])
    env.report.add("S6", ok, text)

    on_disk = (INPUTS / "threads.csv").read_bytes()
    rebuilt = csv_text_from_rows(rows).encode("utf-8")
    ok_sha = sha256_bytes(on_disk) == sha256_bytes(rebuilt)
    env.report.add("S6", ok_sha, "threads.csv 的 sha256 %s 等于用页面数据重建的 CSV 的 sha256 %s" % (
        sha256_bytes(on_disk)[:16], sha256_bytes(rebuilt)[:16]))

    same = rerun_generator()
    ok_rerun = same == len(GENERATOR_OUTPUTS)
    env.report.add("S6", ok_rerun, "生成脚本拷到临时目录复跑，%d/%d 个产物与仓库内文件逐字节相同" % (
        same or 0, len(GENERATOR_OUTPUTS)))

    ok_order = generator_call_order()
    env.report.add("S6", ok_order, "生成脚本 main() 按 write_csv → read_csv → write_threads_data 的顺序调用，threads_data.js 由读回的 threads.csv 派生")


def check_s7(env):
    readme = read_text(REF / "README.md")
    problems = []
    if "03-reference/index.html" not in readme or "双击" not in readme:
        problems.append("缺双击打开说明")
    if OPEN_COMMAND not in readme:
        problems.append("缺静态服务指令")
    if "在 `task/` 目录下" not in readme or "404" not in readme:
        problems.append("缺静态服务指令的执行目录说明")
    if CHECK_COMMAND not in readme:
        problems.append("缺判定指令")
    env.report.add("S7", not problems, "README 含双击打开、静态服务指令（写明在 task/ 目录下执行）与判定指令" + (
        "；问题：" + "；".join(problems) if problems else ""))


def check_s8(env):
    text = read_text(LICENSE)
    files = list_files(INPUTS) + list_files(REF)
    missing = [p.relative_to(TASK).as_posix() for p in files if p.relative_to(TASK).as_posix() not in text]
    problems = []
    if missing:
        problems.append("缺条目 " + "、".join(missing))
    if LICENSE_GRANT not in text:
        problems.append("缺授权段原文")
    if SELF_NOTE not in text:
        problems.append("缺自拟声明一句")
    ok = not problems
    measured = "02-inputs/ 与 03-reference/ 下 %d 个文件都有条目（缺 %d）；授权段与自拟声明齐全" % (len(files), len(missing))
    env.report.add("S8", ok, measured + ("；问题：" + "；".join(problems) if problems else ""))


def check_s9(env):
    text = read_text(INPUTS / "参考图-帖子详情.svg")
    problems = []
    if not text.startswith("<svg"):
        problems.append("不是 SVG")
    if 'viewBox="0 0 1366 768"' not in text:
        problems.append("画布不是 1366×768")
    if 'font-size="14" fill="%s"' % env.spec["quote_color"] not in text:
        problems.append("引用块取值与版式规范不一致")
    env.report.add("S9", not problems, "参考图 viewBox 0 0 1366 768，引用块 font-size 14、fill %s" % env.spec["quote_color"] + (
        "；问题：" + "；".join(problems) if problems else ""))


# ---------- 视觉 ----------

def check_v1(env):
    context, page, _log = new_page(env)
    try:
        page.goto(env.file_base + "index.html")
        layout = page.evaluate(JS_INDEX_LAYOUT)
        vh = layout["vh"]
        boxes = [layout["filters"], layout["sort"]] + layout["rows"]
        inside = all(b["top"] >= 0 and b["left"] >= 0 and b["bottom"] <= vh for b in boxes)
        ordered = layout["filters"]["bottom"] <= layout["rows"][0]["top"]
        sort_in_bar = (
            layout["sort"]["top"] >= layout["filters"]["top"]
            and layout["sort"]["bottom"] <= layout["filters"]["bottom"]
            and layout["sort"]["left"] >= layout["filters"]["left"]
            and layout["sort"]["right"] <= layout["filters"]["right"]
        )
        ok = inside and ordered and sort_in_bar and len(layout["rows"]) == 3
        env.report.add("V1", ok, "筛选条 %d–%dpx、排序控件 %d–%dpx、前三行主题底 %dpx，都落在 %dpx 高的视口内；排序控件在筛选条内，筛选条在主题列表上方" % (
            round(layout["filters"]["top"]), round(layout["filters"]["bottom"]),
            round(layout["sort"]["top"]), round(layout["sort"]["bottom"]),
            round(layout["rows"][-1]["bottom"]), vh))
        page.goto(env.file_base + "thread.html?id=t01")
        style = page.evaluate(JS_QUOTE_STYLE)
        want_color = hex_to_rgb(env.spec["quote_color"])
        want_size = env.spec["quote_size"]
        ok = style["color"] == want_color and style["fontSize"] == want_size
        env.report.add("V1", ok, "引用块 color=%s、font-size=%s（版式规范 %s、%s）" % (
            style["color"], style["fontSize"], env.spec["quote_color"], want_size))
        want_line = hex_to_rgb(env.spec["quote_line_color"])
        want_bg = hex_to_rgb(env.spec["quote_bg"])
        ok_box = (
            style["lineWidth"] == env.spec["quote_line_width"]
            and style["lineColor"] == want_line
            and style["background"] == want_bg
        )
        env.report.add("V1", ok_box, "引用块左侧竖线 %s %s、底色 %s（版式规范 %s %s、%s）" % (
            style["lineWidth"], style["lineColor"], style["background"],
            env.spec["quote_line_width"], env.spec["quote_line_color"], env.spec["quote_bg"]))

        page.goto(env.file_base + "index.html")
        frame = page.evaluate(JS_SPEC)
        spec = env.spec
        want_font = [f.strip().strip('"') for f in (spec["font_stack"] or "").split(",") if f.strip()]
        got_font = [f.strip().strip('"') for f in (frame["font"] or "").split(",") if f.strip()]
        want_line = "%.1fpx" % (float(spec["body_line"]) * int(spec["body_size"])) if spec["body_line"] and spec["body_size"] else None
        want_topbar = int(spec["topbar_height"][:-2]) if spec["topbar_height"] else None
        ok_frame = (
            frame["bodyBg"] == hex_to_rgb(spec["page_bg"])
            and frame["bodyColor"] == hex_to_rgb(spec["ink"])
            and frame["bodySize"] == "%spx" % spec["body_size"]
            and frame["bodyLine"] == want_line
            and got_font == want_font
            and frame["pageMax"] == spec["content_width"]
            and frame["topbarH"] == want_topbar
            and frame["topbarBg"] == hex_to_rgb(spec["brand"])
            and frame["h1Size"] == spec["title_size"]
            and frame["muted"] == hex_to_rgb(spec["muted"])
        )
        env.report.add("V1", ok_frame, "版式：页面背景 %s（%s）、内容区最大宽 %s、顶栏高 %spx 底色 %s（%s）、正文 %s/%s %s（%s）、次要文字 %s（%s）、标题 %s、字体栈与规范一致=%s" % (
            frame["bodyBg"], spec["page_bg"], frame["pageMax"], frame["topbarH"], frame["topbarBg"], spec["brand"],
            frame["bodySize"], frame["bodyLine"], frame["bodyColor"], spec["ink"],
            frame["muted"], spec["muted"], frame["h1Size"], "是" if got_font == want_font else "否"))
    finally:
        context.close()


def check_v2(env):
    context, page, _log = new_page(env)
    try:
        problems = []
        first_bottom = quoted_bottom = form_bottom = 0.0
        floors = 0
        vh = VIEWPORT[1]
        for tid in env.csv_threads:
            page.goto(env.file_base + "thread.html?id=%s" % tid)
            layout = page.evaluate(JS_DETAIL_LAYOUT)
            floors += layout["floors"]
            first_bottom = max(first_bottom, layout["firstBottom"])
            quoted_bottom = max(quoted_bottom, layout["quotedBottom"] or 0.0)
            form_bottom = max(form_bottom, layout["formBottom"])
            if not layout["firstInside"] or not layout["quotedInside"] or not layout["formInside"]:
                problems.append("%s 的 1 楼、首个引用楼层或回复框不在视口内" % tid)
            if layout["overlaps"]:
                problems.append("%s 的楼层号与作者名重叠" % tid)
        ok = not problems
        text = "24 个主题：1 楼底最大 %dpx、首个引用楼层底最大 %dpx、回复框底最大 %dpx（视口高 %dpx）；%d 层的楼层号与作者名都不重叠" % (
            round(first_bottom), round(quoted_bottom), round(form_bottom), vh, floors)
        env.report.add("V2", ok, text + ("；问题：" + "；".join(problems[:4]) if problems else ""))
        page.goto(env.file_base + "thread.html?id=t01")
        side = page.evaluate("() => getComputedStyle(document.querySelector('.detail-side')).width")
        ok_side = side == "%spx" % env.spec["side_width"]
        env.report.add("V2", ok_side, "详情页右列宽 %s（版式规范 %spx）" % (side, env.spec["side_width"]))
    finally:
        context.close()


def check_v3(env):
    context, page, _log = new_page(env)
    try:
        page.goto(env.file_base + "index.html")
        parts = page.evaluate(JS_ROW_PARTS)
        want_solved = hex_to_rgb(env.spec["solved_color"])
        want_open = hex_to_rgb(env.spec["open_color"])
        ok_overlap = parts["rows"] == 24 and not parts["overlaps"]
        env.report.add("V3", ok_overlap, "%d 行主题的配图、版块标签、状态徽标两两不相交" % parts["rows"])
        ok_color = parts["colors"]["solved"] == [want_solved] and parts["colors"]["open"] == [want_open]
        env.report.add("V3", ok_color, "已解决徽标底色 %s（规范 %s），未解决徽标底色 %s（规范 %s）" % (
            "/".join(parts["colors"]["solved"]), env.spec["solved_color"],
            "/".join(parts["colors"]["open"]), env.spec["open_color"]))
        want_thumb = "%s 圆角 %s" % (env.spec["thumb_size"], env.spec["thumb_radius"])
        ok_thumb = parts["thumbs"] == [want_thumb]
        env.report.add("V3", ok_thumb, "24 行配图尺寸 %s（版式规范 %s）" % ("/".join(parts["thumbs"]), want_thumb))
        card = parts["card"] or {}
        ok_card = (
            card.get("bg") == hex_to_rgb(env.spec["card_bg"])
            and card.get("border") == hex_to_rgb(env.spec["card_border"])
            and card.get("radius") == env.spec["card_radius"]
            and card.get("badgeColor") == hex_to_rgb(env.spec["badge_text"])
        )
        env.report.add("V3", ok_card, "列表卡片底色 %s（%s）、描边 %s（%s）、圆角 %s；徽标文字 %s（%s）" % (
            card.get("bg"), env.spec["card_bg"], card.get("border"), env.spec["card_border"],
            card.get("radius"), card.get("badgeColor"), env.spec["badge_text"]))
    finally:
        context.close()


# ---------- 功能 ----------

def check_f1(env):
    context, page, _log = new_page(env)
    try:
        page.goto(env.http_base + "index.html")
        rows_before = read_list(page)
        row_before = row_of(rows_before, "t01")
        page.check("#open-only")
        open_before = hit_count(page)
        page.uncheck("#open-only")

        page.goto(env.http_base + "thread.html?id=t01")
        before = read_detail(page)
        reply_text = "那我们这局按支援动作的规则来，弃一张手牌换队友移动一格。"
        page.select_option("#reply-quote", "2")
        page.fill("#reply-content", reply_text)
        page.click("#reply-form button[type=submit]")
        after = read_detail(page)
        newest = after["floors"][-1]
        ok_detail = (
            before["floorCountText"] == "4 层"
            and after["floorCountText"] == "5 层"
            and newest["floor"] == 5
            and newest["no"] == "5 楼"
            and newest["author"] == "苔米"
            and newest["content"] == reply_text
            and (newest["quote"] or "").startswith("引用 2 楼 北窗客：")
            and after["lastReply"] > before["lastReply"]
        )
        env.report.add("F1", ok_detail, "回复前 楼层数 %s、最后回复 %s；回复后 楼层数 %s、新楼层 %s、引用块「引用 2 楼 北窗客：…」出现、最后回复更晚" % (
            before["floorCountText"], before["lastReply"], after["floorCountText"], newest["no"]))

        page.goto(env.http_base + "index.html")
        rows_after = read_list(page)
        row_after = row_of(rows_after, "t01")
        ok_list = (
            row_before["replyShown"] == 3
            and row_after["replyShown"] == 4
            and row_after["lastShown"] == after["lastReply"]
            and rows_after[0]["id"] == "t01"
        )
        env.report.add("F1", ok_list, "列表页 t01 回复数 %d→%d，最后回复与详情页一致，按最后回复时间排序排第一" % (
            row_before["replyShown"], row_after["replyShown"]))

        page.goto(env.http_base + "thread.html?id=t01")
        page.click("#solve-btn")
        solved_detail = read_detail(page)
        page.goto(env.http_base + "index.html")
        row_solved = row_of(read_list(page), "t01")
        ok_solved = (
            before["badge"] == "未解决"
            and solved_detail["badge"] == "已解决"
            and row_before["badge"] == "未解决"
            and row_solved["badge"] == "已解决"
        )
        env.report.add("F1", ok_solved, "标记已解决后 详情页徽标=%s、列表页状态=%s" % (
            solved_detail["badge"], row_solved["badge"]))

        page.check("#open-only")
        rows_open = read_list(page)
        open_after = hit_count(page)
        ok_open = row_of(rows_open, "t01") is None and open_after == open_before - 1
        env.report.add("F1", ok_open, "勾选「只看未解决」后命中数 %d→%d，结果里没有 t01" % (open_before, open_after))

        page.goto(env.http_base + "thread.html?id=t22")
        start = read_detail(page)
        results = []
        for text, blocked, message in (
            (make_text(1), True, "回复内容至少 2 个字"),
            (make_text(2), False, ""),
            (make_text(500), False, ""),
            (make_text(501), True, "回复内容最多 500 个字"),
        ):
            page.fill("#reply-content", text)
            page.click("#reply-form button[type=submit]")
            shown = page.evaluate("() => { const el = document.getElementById('reply-error'); return el ? el.innerText : null; }")
            now = read_detail(page)
            results.append((shown, now["floorCountText"], now["floors"][-1]["content"] == text))
        ok_bounds = (
            start["floorCountText"] == "2 层"
            and results[0] == ("回复内容至少 2 个字", "2 层", False)
            and results[1] == ("", "3 层", True)
            and results[2] == ("", "4 层", True)
            and results[3] == ("回复内容最多 500 个字", "4 层", False)
        )
        env.report.add("F1", ok_bounds, "回复字数边界（t22）：1 字被拦「%s」仍 %s；2 字可提交到 %s；500 字可提交到 %s；501 字被拦「%s」仍 %s" % (
            results[0][0], results[0][1], results[1][1], results[2][1], results[3][0], results[3][1]))
    finally:
        context.close()


def check_f2(env):
    context, page, _log = new_page(env)
    try:
        title = "周五夜局带一盒轻策，缺两位"
        content = "周五晚七点活动室开一盒轻策，规则我讲，缺两位，来的在帖里接龙。"
        page.goto(env.http_base + "compose.html")
        page.click("#compose-form button[type=submit]")
        errors = {
            "标题": page.inner_text("#title-error"),
            "版块": page.inner_text("#board-error"),
            "正文": page.inner_text("#content-error"),
        }
        error_color = page.evaluate("() => getComputedStyle(document.getElementById('title-error')).color")
        ok_color = error_color == hex_to_rgb(env.spec["error_color"])
        env.report.add("F2", ok_color, "三处提示文字颜色 %s（版式规范 %s）" % (error_color, env.spec["error_color"]))
        still_compose = page.evaluate("() => document.getElementById('compose-form') !== null")
        page.goto(env.http_base + "mine.html")
        mine_empty = page.evaluate("() => document.getElementById('my-threads').hidden && !document.getElementById('my-threads-empty').hidden")
        ok_empty = all(errors[k] for k in errors) and all(k in errors[k] for k in errors) and still_compose and mine_empty
        env.report.add("F2", ok_empty, "空提交：标题提示「%s」、版块提示「%s」、正文提示「%s」，仍停在发帖页，我的帖子仍为空" % (
            errors["标题"], errors["版块"], errors["正文"]))

        page.goto(env.http_base + "compose.html")
        page.fill("#title", title)
        page.select_option("#board", "约局拼桌")
        page.fill("#content", content)
        page.click("#compose-form button[type=submit]")
        page.wait_for_function("() => document.querySelectorAll('#my-threads .thread').length === 1")
        on_mine = page.evaluate("() => location.pathname.endsWith('/mine.html')")
        rows = read_list(page, "#my-threads")
        ok_created = on_mine and len(rows) == 1 and rows[0]["title"] == title and rows[0]["href"] == "thread.html?id=m1"
        page.click("#my-threads .thread-title a")
        page.wait_for_function("() => document.getElementById('floor-list') !== null && document.getElementById('floor-list').children.length > 0")
        detail = read_detail(page)
        ok_created = ok_created and (
            detail["title"] == title
            and detail["board"] == "约局拼桌"
            and detail["author"] == "苔米"
            and detail["floorCountText"] == "1 层"
            and len(detail["floors"]) == 1
            and detail["floors"][0]["content"] == content
            and detail["coverEmpty"]
        )
        env.report.add("F2", ok_created, "合法提交后跳到 mine.html，「我发布的主题」出现 %s；点进去标题、版块、1 楼正文与表单一致" % (
            rows[0]["id"] if rows else "无"))

        count = 1
        ok_bounds = True
        measured = []
        for title_text, content_text, blocked, selector, message, label in (
            (make_text(3), content, True, "#title-error", "标题至少 4 个字", "3 字标题"),
            (make_text(4), content, False, None, "", "4 字标题"),
            (make_text(40), content, False, None, "", "40 字标题"),
            (make_text(41), content, True, "#title-error", "标题最多 40 个字", "41 字标题"),
            ("周五夜局带一盒轻策", make_text(9), True, "#content-error", "正文至少 10 个字", "9 字正文"),
            ("周五夜局带一盒轻策", make_text(10), False, None, "", "10 字正文"),
            ("周五夜局带一盒轻策", make_text(2000), False, None, "", "2000 字正文"),
            ("周五夜局带一盒轻策", make_text(2001), True, "#content-error", "正文最多 2000 个字", "2001 字正文"),
        ):
            page.goto(env.http_base + "compose.html")
            page.fill("#title", title_text)
            page.select_option("#board", "约局拼桌")
            page.fill("#content", content_text)
            page.click("#compose-form button[type=submit]")
            if blocked:
                shown = page.evaluate("(sel) => { const el = document.querySelector(sel); return el ? el.innerText : null; }", selector)
                still = page.evaluate("() => document.getElementById('compose-form') !== null")
                authored = page.evaluate("() => window.ForumStore.getThreads().filter(t => t.author === window.ForumStore.getCurrentUser()).length")
                step_ok = shown == message and still and authored == count
                measured.append("%s被拦「%s」" % (label, shown))
            else:
                count += 1
                try:
                    page.wait_for_function("() => document.querySelectorAll('#my-threads .thread').length === %d" % count, timeout=5000)
                    rows = read_list(page, "#my-threads")
                    step_ok = len(rows) == count and rows[0]["title"] == title_text and rows[0]["href"] == "thread.html?id=m%d" % count
                except Exception:
                    step_ok = False
                measured.append("%s可提交" % label)
            ok_bounds = ok_bounds and step_ok
        env.report.add("F2", ok_bounds, "字数边界：%s；四次被拦后「我发布的主题」主题数不变，最终 %d 个" % (
            "、".join(measured), count))
    finally:
        context.close()

    context, page, _log = new_page(env)
    try:
        page.goto(env.http_base + "index.html")
        page.select_option("#board-filter", "社团事务")
        page.check("#open-only")
        zero_hit = hit_count(page)
        empty_shown = page.evaluate("() => !document.getElementById('empty').hidden && document.getElementById('thread-list').hidden")
        page.click("#reset-filters")
        restored = page.evaluate("() => document.querySelectorAll('#thread-list .thread').length")
        ok_zero = zero_hit == 0 and empty_shown and restored == 24
        env.report.add("F2", ok_zero, "全新会话下列表页「社团事务 + 只看未解决」命中 %d 且空状态可见，点「清除筛选」后恢复 %d 个主题" % (
            zero_hit, restored))

        page.goto(env.http_base + "mine.html")
        state = page.evaluate("""() => ({
          emptyShown: !document.getElementById('my-threads-empty').hidden,
          emptyText: document.getElementById('my-threads-empty').textContent,
          mineRows: document.querySelectorAll('#my-threads .thread').length,
          replyRows: document.querySelectorAll('#my-replies .thread').length
        })""")
        ok_fresh = state["emptyShown"] and state["mineRows"] == 0 and "还没有发布过主题" in state["emptyText"] and state["replyRows"] == 4
        env.report.add("F2", ok_fresh, "全新会话下「我发布的主题」显示空状态（%d 行），「我回复过的」有 %d 个主题" % (
            state["mineRows"], state["replyRows"]))
    finally:
        context.close()


def check_f3(env):
    context, page, _log = new_page(env)
    try:
        title = "周六下午复盘局，带计分本"
        content = "周六下午两点复盘上周那局，计分本我带，想来的在帖里接龙。"
        page.goto(env.http_base + "compose.html")
        page.fill("#title", title)
        page.select_option("#board", "战报复盘")
        page.fill("#content", content)
        page.click("#compose-form button[type=submit]")
        page.wait_for_function("() => document.querySelectorAll('#my-threads .thread').length === 1")

        page.goto(env.http_base + "thread.html?id=t06")
        reply_text = "行动格占满这条我记下了，下次开局前先说清楚。"
        page.fill("#reply-content", reply_text)
        page.click("#reply-form button[type=submit]")
        page.click("#solve-btn")
        stored = json.loads(page.evaluate("() => localStorage.getItem('%s')" % STORAGE_KEY))
        ok_store = (
            [m["title"] for m in stored["mine"]] == [title]
            and len(stored["replies"].get("t06", [])) == 1
            and stored["replies"]["t06"][0]["content"] == reply_text
            and stored["solved"].get("t06") is True
        )
        env.report.add("F3", ok_store, "localStorage 键 %s 里有新主题「%s」、t06 的 1 条新回复与已解决标记" % (STORAGE_KEY, title))

        page.goto(env.http_base + "mine.html")
        page.reload()
        mine_rows = read_list(page, "#my-threads")
        ok_mine = len(mine_rows) == 1 and mine_rows[0]["title"] == title
        env.report.add("F3", ok_mine, "刷新我的帖子：新主题仍在（%d 个）" % len(mine_rows))

        reply_line = page.evaluate("""() => {
          const row = document.querySelector('#my-replies .thread[data-thread-id="t06"]');
          return row ? row.querySelector('.my-reply').textContent : null;
        }""")
        reply_rows = page.evaluate("() => document.querySelectorAll('#my-replies .thread').length")
        ok_replies = reply_line is not None and reply_line.startswith("我在 5 楼回复") and reply_text in reply_line and reply_rows == 5
        env.report.add("F3", ok_replies, "刷新我的帖子：t06 出现在「我回复过的」（共 %d 个），显示「我在 5 楼回复」" % reply_rows)

        page.goto(env.http_base + "thread.html?id=t06")
        page.reload()
        detail = read_detail(page)
        ok_detail = (
            detail["floorCountText"] == "5 层"
            and detail["badge"] == "已解决"
            and detail["floors"][-1]["content"] == reply_text
            and detail["floors"][-1]["no"] == "5 楼"
        )
        env.report.add("F3", ok_detail, "刷新 t06 详情页：楼层数 %s、徽标「%s」、新回复仍在" % (
            detail["floorCountText"], detail["badge"]))

        page.goto(env.http_base + "index.html")
        page.reload()
        row = row_of(read_list(page), "t06")
        ok_list = row["replyShown"] == 4 and row["badge"] == "已解决"
        env.report.add("F3", ok_list, "刷新列表页：t06 回复数 %d、状态「%s」" % (row["replyShown"], row["badge"]))
    finally:
        context.close()


def check_f4(env):
    problems = []
    measured = []
    for label, base in (("file://", env.file_base), ("静态服务", env.http_base)):
        counts, log = open_four_pages(env, base)
        outside = external_requests(log, base)
        measured.append("%s 四页 console error %d、页面异常 %d、对外请求 %d" % (
            label, len(log["console"]), len(log["pageerror"]), len(outside)))
        if any(v <= 0 for v in counts.values()) or log["console"] or log["pageerror"] or outside:
            problems.append(label + " 有页面没加载出内容或有 error / 对外请求")
    readme = read_text(REF / "README.md")
    has_open = OPEN_COMMAND in readme
    has_check = CHECK_COMMAND in readme
    has_dir = "在 `task/` 目录下" in readme and "404" in readme
    if not (has_open and has_check and has_dir):
        problems.append("README 缺打开或判定指令")
    env.report.add("F4", not problems, "；".join(measured) + "；README 含打开指令=%s、写明在 task/ 目录下执行=%s、判定指令=%s" % (
        "是" if has_open else "否", "是" if has_dir else "否", "是" if has_check else "否"))


# ---------- 定量 ----------

def check_q1(env):
    context, page, _log = new_page(env)
    try:
        page.goto(env.file_base + "index.html")
        rows = read_list(page)
        first = rows[0]
        thread = env.csv_threads[first["id"]]
        want_last = fmt(max(f["posted_at"] for f in thread["floors"]))
        want_replies = len(thread["floors"]) - 1
        ok_first = (
            first["lastShown"] == want_last == fmt(first["lastAttr"])
            and first["replyShown"] == want_replies == first["replyAttr"]
        )
        env.report.add("Q1", ok_first, "首行 %s：显示最后回复 %s = CSV 各楼层 posted_at 最大值 %s；显示回复数 %d = 楼层行数 %d − 1" % (
            first["id"], first["lastShown"], want_last, first["replyShown"], len(thread["floors"])))
        bad = []
        for row in rows:
            want = len(env.csv_threads[row["id"]]["floors"]) - 1
            if row["replyShown"] != want:
                bad.append(row["id"])
        env.report.add("Q1", not bad and len(rows) == 24, "24 个主题显示的回复数都等于各自楼层行数减 1" + (
            "；不一致：" + "、".join(bad) if bad else ""))
    finally:
        context.close()


def check_q2(env):
    context, page, _log = new_page(env)
    try:
        page.goto(env.file_base + "index.html")
        boards = [""] + list(env.data["boards"])
        bad = []
        measured = []
        for board in boards:
            page.select_option("#board-filter", board)
            for open_only in (False, True):
                if open_only:
                    page.check("#open-only")
                else:
                    page.uncheck("#open-only")
                hits = hit_count(page)
                rendered = len(read_list(page))
                want = expected_hits(env, board, open_only)
                if not (hits == rendered == want):
                    bad.append("%s%s" % (board or "全部版块", "+只看未解决" if open_only else ""))
                if not open_only:
                    measured.append("%s %d" % (board or "全部版块", hits))
        page.uncheck("#open-only")
        page.select_option("#board-filter", "")
        page.check("#open-only")
        measured.append("只看未解决 %d" % hit_count(page))
        env.report.add("Q2", not bad, "命中数 = 渲染行数 = 按 CSV 推算的主题数，十种组合都相等（%s）；不一致 %d 种" % (
            "、".join(measured), len(bad)))
    finally:
        context.close()


def check_q3(env):
    context, page, _log = new_page(env)
    try:
        problems = []
        floors_total = 0
        quoted_total = 0
        n = env.spec["quote_length"]
        for tid, thread in env.csv_threads.items():
            page.goto(env.file_base + "thread.html?id=%s" % tid)
            detail = read_detail(page)
            floors = detail["floors"]
            floors_total += len(floors)
            want_numbers = list(range(1, len(thread["floors"]) + 1))
            if [f["floor"] for f in floors] != want_numbers:
                problems.append("%s 楼层号不连续" % tid)
                continue
            for shown, want in zip(floors, thread["floors"]):
                if shown["no"] != "%d 楼" % want["floor"] or shown["author"] != want["author"] or shown["time"] != fmt(want["posted_at"]):
                    problems.append("%s %d 楼的楼层号、作者或时间与 CSV 不一致" % (tid, want["floor"]))
                if want["reply_to"] is not None and not (1 <= want["reply_to"] < want["floor"]):
                    problems.append("%s %d 楼的 reply_to 不合法" % (tid, want["floor"]))
                if want["reply_to"] is None:
                    if shown["quote"] is not None:
                        problems.append("%s %d 楼不该有引用块" % (tid, want["floor"]))
                    continue
                quoted_total += 1
                ref = thread["floors"][want["reply_to"] - 1]
                content = env.contents[(tid, ref["floor"])]
                want_quote = "引用 %d 楼 %s：%s" % (ref["floor"], ref["author"], content[:n] + ("…" if len(content) > n else ""))
                if shown["quote"] != want_quote:
                    problems.append("%s %d 楼的引用块文字不吻合" % (tid, want["floor"]))
        ok = not problems and floors_total == 96
        text = "%d 层：楼层号从 1 起连续，作者与时间与 CSV 逐层相同；%d 层带引用，引用块文字全部等于「引用 k 楼 作者：」加被引用正文前 %d 个字；reply_to 都指向更小的楼层号" % (
            floors_total, quoted_total, n)
        env.report.add("Q3", ok, text + ("；问题：" + "；".join(problems[:4]) if problems else ""))
    finally:
        context.close()


def check_q4(env):
    context, page, _log = new_page(env)
    try:
        page.goto(env.file_base + "index.html")
        page.click("[data-sort='replies']")
        rows = read_list(page)
        counts = [row["replyShown"] for row in rows]
        order_ok = all(a >= b for a, b in zip(counts, counts[1:]))
        tie_ok = all(
            a["lastShown"] >= b["lastShown"]
            for a, b in zip(rows, rows[1:])
            if a["replyShown"] == b["replyShown"]
        )
        csv_counts = [len(t["floors"]) - 1 for t in env.csv_threads.values()]
        ok = order_ok and tie_ok and max(counts) == max(csv_counts) == 5 and min(counts) == min(csv_counts) == 1 and len(rows) == 24
        env.report.add("Q4", ok, "按回复数排序（显示值）：%s；回复数相同时显示的最后回复时间不增；最大 %d、最小 %d，与 CSV 一致" % (
            ",".join(str(c) for c in counts), max(counts), min(counts)))
        shown_ok = all(
            row["lastShown"] == fmt(row["lastAttr"]) and row["replyShown"] == row["replyAttr"]
            for row in rows
        )
        env.report.add("Q4", shown_ok, "24 行显示的回复数与最后回复时间都等于各自的 data 属性（data-reply-count、data-last-reply）")
    finally:
        context.close()


CHECKS = [
    ("S1", check_s1), ("S2", check_s2), ("S3", check_s3), ("S4", check_s4), ("S5", check_s5),
    ("S6", check_s6), ("S7", check_s7), ("S8", check_s8), ("S9", check_s9),
    ("V1", check_v1), ("V2", check_v2), ("V3", check_v3),
    ("F1", check_f1), ("F2", check_f2), ("F3", check_f3), ("F4", check_f4),
    ("Q1", check_q1), ("Q2", check_q2), ("Q3", check_q3), ("Q4", check_q4),
]


def run_check(env, cid, fn):
    try:
        fn(env)
    except Exception as exc:
        env.report.add(cid, False, "判定过程中出现异常 %s：%s" % (type(exc).__name__, str(exc).replace("\n", " ")))
    if not env.report.findings.get(cid):
        env.report.add(cid, False, "没有任何断言结果")


def print_report(env):
    report = env.report
    print("松涧桌游社社区论坛 · rubric 自动判定")
    print("判定对象：task/（按 04-rubric/check.py 所在位置定位）")
    print("打开方式：file:// 与本地静态服务（127.0.0.1，系统分配端口）")
    print()
    sections = [("结构检查", list(STRUCTURAL))]
    for group, prefix, _count in (("视觉", "V", 3), ("功能", "F", 4), ("定量", "Q", 4)):
        sections.append(("%s（%d 条）" % (group, _count), [cid for cid in CRITERIA if cid.startswith(prefix)]))
    for title, ids in sections:
        print("== %s ==" % title)
        for cid in ids:
            name = STRUCTURAL[cid] if cid in STRUCTURAL else CRITERIA[cid][1]
            print("[%s] %s %s" % ("PASS" if report.passed(cid) else "FAIL", cid, name))
            for ok, text in report.findings.get(cid, []):
                print("       %s %s" % ("断言通过：" if ok else "断言失败：", text))
        print()

    print("== R1–R9 覆盖 ==")
    items, _groups = parse_rubric(read_text(RUBRIC))
    brief = read_text(BRIEF)
    for r in re.findall(r"\*\*(R\d+) ([^*]+)\*\*", brief):
        covering = [item["id"] for item in items if r[0] in item["coverage"]]
        ok = bool(covering) and all(report.passed(cid) for cid in covering)
        print("[%s] %s %s → %s" % ("PASS" if ok else "FAIL", r[0], r[1].strip(), "、".join(covering) or "无"))
    print()

    print("== 汇总 ==")
    all_ok = True
    for title, ids in sections:
        passed = sum(1 for cid in ids if report.passed(cid))
        all_ok = all_ok and passed == len(ids)
        print("%s %d/%d PASS" % (title.split("（")[0], passed, len(ids)))
    print("全部 PASS" if all_ok else "有判据 FAIL")
    return all_ok


def main():
    parser = argparse.ArgumentParser(description="松涧桌游社社区论坛 rubric 自动判定")
    parser.add_argument("--port", type=int, default=0, help="本地静态服务端口，缺省由系统分配")
    args = parser.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("无法判定：未安装 Playwright（pip install playwright && playwright install chromium）。")
        return 2

    env = Env()
    try:
        env.playwright = sync_playwright().start()
        env.browser = env.playwright.chromium.launch()
    except Exception as exc:
        print("无法判定：Playwright 起不来 Chromium（%s）。" % type(exc).__name__)
        env.close()
        return 2
    try:
        env.server, env.http_base = start_server(args.port)
    except OSError as exc:
        print("无法判定：本地静态服务起不来（%s）。" % type(exc).__name__)
        env.close()
        return 2

    try:
        env.spec = parse_spec(read_text(BRIEF))
        env.csv_rows, env.csv_threads = read_csv()
        env.data = load_data(env)
        for cid, fn in CHECKS:
            run_check(env, cid, fn)
        ok = print_report(env)
    finally:
        env.close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
