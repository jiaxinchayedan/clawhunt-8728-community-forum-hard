#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成「松涧桌游社」社区论坛的输入素材与页面数据。

产出（全部由本脚本生成，固定随机种子，可复跑，产物逐字节相同）：
  02-inputs/threads.csv               24 个主题、96 个楼层行
  02-inputs/images/t01.svg … t24.svg  24 张主题配图
  02-inputs/参考图-帖子详情.svg         帖子详情页自绘参考图（1366×768）
  03-reference/src/threads_data.js    页面数据（楼层行、已解决名单、内嵌配图）

顺序：先按固定参数写 02-inputs/threads.csv，再读回这份 threads.csv 派生
03-reference/src/threads_data.js。CSV 只有 7 个字段，正文不在 CSV 里，
按（thread_id, floor）从参数表挂到读回的行上。

用法（在仓库任意位置）：
  python tools/gen_forum_assets.py

社团、用户、主题与楼层内容全部虚构，不含真实社团、用户头像或桌游商标。
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import math
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

SEED = 20261231
TZ = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parents[1]
INPUTS = ROOT / "02-inputs"
IMAGES = INPUTS / "images"
REF_SRC = ROOT / "03-reference" / "src"

CSV_FIELDS = ["thread_id", "title", "board", "author", "posted_at", "floor", "reply_to"]
BOARDS = ["规则答疑", "约局拼桌", "战报复盘", "社团事务"]
CURRENT_USER = "苔米"
QUOTE_LEN = 24
ROSTER = [
    "松果不耐放", "阿槐", "三点半", "苔米", "北窗客", "棋子落地", "木纹",
    "夜航船票", "纸鹤", "青柠苏打", "河岸", "白露未晞", "小满", "霁青",
]

PALETTES = {
    "规则答疑": {"bg": "#e8f0e6", "accent": "#2f5d4a", "ink": "#22302a", "soft": "#a9c4b3"},
    "约局拼桌": {"bg": "#e6eef2", "accent": "#3d6b7d", "ink": "#1f2f36", "soft": "#a8c4d0"},
    "战报复盘": {"bg": "#f5ebe0", "accent": "#b3541e", "ink": "#3a2a1f", "soft": "#e0b999"},
    "社团事务": {"bg": "#eceaf2", "accent": "#5b4b7a", "ink": "#2a2636", "soft": "#bdb5d3"},
}

# 每个主题：id、版块、配图母题、是否已解决、起始时间、楼层列表。
# 楼层 = (作者, 距起始时间的分钟数, 引用楼层或 None, 正文)
THREADS = [
    dict(
        id="t01", board="规则答疑", motif="pawns", solved=False,
        title="合作类桌游里，队友的回合能替我移动棋子吗？",
        start="2026-12-02 19:40",
        floors=[
            ("松果不耐放", 0, None, "上周五那局合作桌游打到第三回合，队友说他的回合可以替我移动棋子，我记得规则里没有这一条。请问这类规则是通用约定，还是得看具体哪一盒？"),
            ("北窗客", 55, 1, "得看具体规则书。多数合作类桌游只允许在自己回合移动自己的棋子，个别盒有支援动作可以帮队友移动一格。"),
            ("苔米", 1620, 2, "我们那盒的规则书第 7 页写了支援动作，代价是弃一张手牌。下次开局前我把这页拍下来发群里。"),
            ("松果不耐放", 3240, None, "明白了，是我记错了。那这局按规则书来，支援动作每回合限一次。"),
        ],
    ),
    dict(
        id="t02", board="规则答疑", motif="cards", solved=True,
        title="卡牌构筑里弃掉的牌什么时候回到牌库？",
        start="2026-12-01 20:15",
        floors=[
            ("木纹", 0, None, "新手提问：牌库抽空之后，弃牌堆是整堆洗回去，还是只洗一部分？昨晚我们打到一半牌库空了，面面相觑。"),
            ("三点半", 40, 1, "整堆洗回去。一般是弃牌堆全部洗混成新牌库，原来的牌库不参与。"),
            ("木纹", 200, None, "好的，那昨晚那局是我们弄错了，下次牌库空了就整堆洗。谢了。"),
        ],
    ),
    dict(
        id="t03", board="规则答疑", motif="hexmap", solved=False,
        title="版图拼接时，放下的板块必须挨着已有板块吗？",
        start="2026-12-03 14:20",
        floors=[
            ("纸鹤", 0, None, "周末拼桌那局，有人把板块放到了离版图两格远的地方，说是要留个缺口。我印象里板块必须挨着已有板块，求确认。"),
            ("阿槐", 70, 1, "必须挨着。留缺口是后来才有的变体规则，原版没有。"),
            ("小满", 300, None, "我们上周玩的那盒说明书写的是相邻或叠放，叠放只允许在特定地形上。"),
            ("纸鹤", 1500, 3, "叠放那条我们这盒也有，但只限河流板块。看来还得按盒看。"),
            ("霁青", 3000, None, "留缺口那个变体我们试过两次，地图会断成两半，不太推荐。"),
        ],
    ),
    dict(
        id="t04", board="规则答疑", motif="dice", solved=False,
        title="骰子驱动游戏里，重掷次数是每回合还是每轮？",
        start="2026-12-04 18:05",
        floors=[
            ("河岸", 0, None, "说明书写每轮可重掷一次，我们几个理解不一：有人说是每个玩家每轮一次，有人说是全桌一轮共用一次。"),
            ("棋子落地", 35, 1, "按我们常玩的那盒，是每个玩家每轮一次。全桌共用一次的写法我没见过。"),
            ("白露未晞", 1500, None, "看规则书的用词：写每轮一般指每个玩家自己的轮，写每回合才是全桌共用。"),
            ("河岸", 1800, 3, "我翻了一下原文，确实是每轮，那就是每个玩家一次。"),
            ("夜航船票", 4320, None, "补充一句：有的盒会写重掷标记，每人每轮发一个，用完就没了。"),
        ],
    ),
    dict(
        id="t05", board="规则答疑", motif="scoretrack", solved=True,
        title="双人对战里，先手玩家要不要让分？",
        start="2026-12-05 15:30",
        floors=[
            ("夜航船票", 0, None, "社团里双人对战越来越多，先手优势到底有多大？我们打算定个让分规则，比如先手开局少拿一分，想听听大家的经验。"),
            ("北窗客", 50, 1, "先手优势在抢位置类对战里很明显，让一分算温和的；有的盒直接让先手少走一步。"),
            ("青柠苏打", 240, None, "我们统计过二十多局，先手胜率大概六成。让一分之后基本回到五五开。"),
            ("松果不耐放", 1440, 3, "六成那个数我信。不过轻策对战里先手优势小一些，让分反而会偏向后手。"),
            ("苔米", 3060, None, "那不如分类型：抢位置类让一分，轻策类不让。写在社团的对战约定里。"),
            ("夜航船票", 4380, 5, "采纳。我把这几条写进十二月对战约定，下周公示。"),
        ],
    ),
    dict(
        id="t06", board="规则答疑", motif="tokens", solved=False,
        title="工放桌游里，工人被占满后还能不能执行行动？",
        start="2026-12-06 10:00",
        floors=[
            ("小满", 0, None, "昨天那局，行动格上工人已经满了，有人还想去执行那个行动。规则书只说放置工人，没说满了怎么办。"),
            ("三点半", 25, 1, "满了就不能放了，这是这类桌游的通则。规则书没写通常按没有空位就不能选处理。"),
            ("木纹", 360, None, "也有的盒允许挤走别人的工人，代价是付资源。我们那盒没有。"),
            ("小满", 1680, 2, "那昨天是有人违规了。下次我先把行动格占满的情况说清楚。"),
        ],
    ),
    dict(
        id="t07", board="约局拼桌", motif="hexmap", solved=False,
        title="周五夜局还差两个人，缺一块版图",
        start="2026-12-07 12:10",
        floors=[
            ("阿槐", 0, None, "这周五晚七点活动室，夜局开一盒四人版图拼接，目前两个人，还差两位。版图我们只有一块，谁再带一块？"),
            ("纸鹤", 120, 1, "我带一块过去，顺便带一盒轻策当备选。"),
            ("阿槐", 1440, None, "好，目前三人，还差一位。有意直接在帖里接龙。"),
        ],
    ),
    dict(
        id="t08", board="约局拼桌", motif="tokens", solved=True,
        title="周六下午茶局，新人友好，来吗？",
        start="2026-12-08 09:30",
        floors=[
            ("白露未晞", 0, None, "周六下午两点，茶局两盒家庭向桌游，规则我现场讲一遍，新人友好。目前四位里还有两个位置。"),
            ("青柠苏打", 60, 1, "我带一盒卡牌构筑，新人也能上手，两盒换着玩。"),
            ("霁青", 300, None, "报一个名，没玩过这类，听讲规则就好。"),
            ("白露未晞", 1560, 3, "满六位了，周六见。位置表我贴在活动室门口。"),
        ],
    ),
    dict(
        id="t09", board="约局拼桌", motif="cards", solved=False,
        title="想拼一局五人的阵营推理，缺三位",
        start="2026-12-09 20:40",
        floors=[
            ("棋子落地", 0, None, "下周三晚想开一局五人阵营推理，需要一位主持人，我们四个人里出，缺三位玩家。有兴趣的留个名。"),
            ("河岸", 60, 1, "我来当主持人，规则我熟。周三几点开始？"),
            ("棋子落地", 180, None, "七点半开始，九点半前结束，不拖太晚。"),
            ("苔米", 1440, 2, "那我也报一个，第一次玩这类，麻烦河岸多讲两句。"),
            ("河岸", 2880, None, "好，目前三缺二，周二晚上我再问一次。"),
        ],
    ),
    dict(
        id="t10", board="约局拼桌", motif="scoretrack", solved=False,
        title="周日下午双人对战，有没有人带棋盘？",
        start="2026-12-10 16:00",
        floors=[
            ("北窗客", 0, None, "周日下午三点想在活动室约几盘双人对战，棋盘和棋子我这边只有一副。有没有人再带一副，轮着下？"),
            ("夜航船票", 120, 1, "我带一副，附一套备用棋子。周日见。"),
        ],
    ),
    dict(
        id="t11", board="约局拼桌", motif="dice", solved=True,
        title="跨年夜的通宵局，报名接龙",
        start="2026-12-11 21:00",
        floors=[
            ("青柠苏打", 0, None, "跨年夜活动室通宵局，从晚八点到次日两点，四盒桌游轮着开。想来的在帖里接龙，我按顺序排位置。"),
            ("松果不耐放", 40, 1, "接龙一。我带一盒合作类和一副扑克。"),
            ("小满", 120, None, "接龙二。带一盒版图拼接。"),
            ("阿槐", 1440, 1, "接龙三。我带零食和茶，桌游就不带了。"),
            ("纸鹤", 3180, None, "接龙四。带一盒骰子驱动的，节奏快。"),
            ("青柠苏打", 5760, 5, "八位满员，位置表已定。跨年夜见，零食别带太多。"),
        ],
    ),
    dict(
        id="t12", board="约局拼桌", motif="pawns", solved=False,
        title="雨天改到活动室，求带一盒轻策",
        start="2026-12-12 08:50",
        floors=[
            ("霁青", 0, None, "原定户外的那局因为下雨改到活动室，时间不变。手上只有一盒派对桌游，求带一盒轻策。"),
            ("木纹", 180, 1, "带一盒工放，规则我讲，半小时能上手。"),
            ("霁青", 1440, None, "太好了，那天我早点去开门。"),
        ],
    ),
    dict(
        id="t13", board="战报复盘", motif="tokens", solved=True,
        title="上周五那局合作桌游，我们差一回合就通了",
        start="2026-12-13 22:15",
        floors=[
            ("三点半", 0, None, "复盘上周五那局合作桌游：我们撑到最后一轮，只差一回合就能通关。问题出在第二回合有人把关键牌当资源弃了。"),
            ("松果不耐放", 60, 1, "那手牌是我弃的，当时想换两张行动牌，结果后面全靠它翻盘。"),
            ("白露未晞", 300, None, "第二回合的弃牌确实太早。这类合作局，前两回合应该优先保关键牌。"),
            ("苔米", 1560, 3, "同意。我们可以把关键牌不弃写进开局的约定里，降低新人的失误。"),
            ("三点半", 2880, None, "这周再开一局，按新约定来。通关了请大家喝茶。"),
        ],
    ),
    dict(
        id="t14", board="战报复盘", motif="hexmap", solved=False,
        title="复盘：第三回合我是不是该先抢那块板块",
        start="2026-12-14 19:25",
        floors=[
            ("纸鹤", 0, None, "上周那局版图拼接，第三回合我犹豫了，没抢那块关键板块，结果被北窗客拿走，后面全盘被动。请大家帮我复盘。"),
            ("北窗客", 75, 1, "那块板块当时看着不起眼，但它连着两个路口。我拿的时候其实也犹豫了。"),
            ("棋子落地", 1440, None, "第三回合的板块价值最难判断。我一般看它能不能同时接上两种地形。"),
            ("纸鹤", 3360, 3, "记住了：能接两种地形的板块优先抢。"),
        ],
    ),
    dict(
        id="t15", board="战报复盘", motif="scoretrack", solved=True,
        title="五局三胜的双人对战，终于赢了北窗客",
        start="2026-12-15 20:30",
        floors=[
            ("小满", 0, None, "五局三胜的双人对战，我三比二赢了北窗客。前两局我全输，后面靠调整开局扳回来，记一下思路。"),
            ("北窗客", 120, 1, "第三局之后你把开局改成保守路线，我确实没反应过来。"),
            ("夜航船票", 1440, None, "五局三胜的好处就是能中途调策略。恭喜。"),
        ],
    ),
    dict(
        id="t16", board="战报复盘", motif="pawns", solved=False,
        title="新人第一次开局，记一下规则讲错的地方",
        start="2026-12-16 21:10",
        floors=[
            ("河岸", 0, None, "第一次给新人讲规则，讲错了两处：一是行动顺序，二是回合结束的清理。记在这里，下次不会再错。"),
            ("白露未晞", 45, 1, "清理那步最容易漏。我讲规则时会先讲回合结构，再讲行动。"),
            ("霁青", 240, None, "作为新人，其实更怕讲太细。能把第一回合走一遍，比讲完所有规则有用。"),
            ("河岸", 1620, 3, "有道理。下次我先带一局示范，再让新人上手。"),
            ("青柠苏打", 4320, None, "可以录一段十分钟的示范局，放在社团共享盘里。"),
        ],
    ),
    dict(
        id="t17", board="战报复盘", motif="dice", solved=True,
        title="骰子运太差的夜晚，记分轨停在倒数第二格",
        start="2026-12-17 22:40",
        floors=[
            ("木纹", 0, None, "昨晚那局骰子运差到离谱，记分轨停在倒数第二格，全场六个人一起笑。发个帖纪念一下。"),
            ("阿槐", 30, 1, "我连续三回合掷出一点的时候，大家都说这盒在针对我。"),
            ("松果不耐放", 120, None, "倒数第二格其实就差一分，下周再战。"),
            ("木纹", 1440, 3, "约好了，下周同一时间。"),
        ],
    ),
    dict(
        id="t18", board="战报复盘", motif="cards", solved=False,
        title="阵营推理局复盘：首夜信息给错了",
        start="2026-12-18 21:55",
        floors=[
            ("棋子落地", 0, None, "上周阵营推理局复盘：主持人首夜把信息给错了，导致好人方第二天全盘误判。规则里这种失误该怎么处理？"),
            ("河岸", 60, 1, "按我们常用的约定，主持人给错信息要当场说明并重开首夜。"),
            ("夜航船票", 1560, None, "重开首夜最稳妥，不过会让节奏断一下。也可以只更正信息，不重开。"),
            ("棋子落地", 2880, 3, "这次我们选了更正信息，后面还是好人方输了。下次直接重开首夜。"),
        ],
    ),
    dict(
        id="t19", board="社团事务", motif="scoretrack", solved=True,
        title="十二月活动室排班表，请认领",
        start="2026-12-01 09:00",
        floors=[
            ("松果不耐放", 0, None, "十二月活动室排班表出来了，每周五、周六各需一位开门和一位收尾。请在帖里认领，写明日期和时段。"),
            ("阿槐", 240, 1, "认领 12-12 周五开门，晚上七点前到。"),
            ("松果不耐放", 2880, None, "排班表已更新，还剩 12-26 收尾没人认领。"),
        ],
    ),
    dict(
        id="t20", board="社团事务", motif="cards", solved=True,
        title="社团借的计分本不见了，谁最后用过",
        start="2026-12-02 12:30",
        floors=[
            ("白露未晞", 0, None, "社团那本计分本不见了，上周五还在活动室。麻烦最后用过的同学在帖里说一声，我好找。"),
            ("小满", 120, 1, "我上周五用过，散场时放在靠窗那张桌的抽屉里。"),
            ("白露未晞", 1440, 2, "找到了，就在那个抽屉里，压在一盒卡牌下面。"),
            ("小满", 1620, None, "太好了，下次用完我放回书架。"),
        ],
    ),
    dict(
        id="t21", board="社团事务", motif="pawns", solved=True,
        title="松涧杯春季赛报名开始，赛制见正文",
        start="2026-12-06 09:20",
        floors=[
            ("夜航船票", 0, None, "松涧杯春季赛开始报名，八人制双人对战，五局三胜，决赛在三月。报名在帖里接龙，赛制细节见正文。"),
            ("北窗客", 180, 1, "报名一。先手让分按上次的约定来吗？"),
            ("夜航船票", 360, None, "对，抢位置类让一分，轻策类不让。"),
            ("棋子落地", 1440, 1, "报名二。裁判抽签我建议用随机数表，别用掷骰。"),
            ("夜航船票", 4320, None, "报名截止，本周六公布对阵表。"),
        ],
    ),
    dict(
        id="t22", board="社团事务", motif="hexmap", solved=True,
        title="活动室空调滤网该换了",
        start="2026-12-09 08:30",
        floors=[
            ("三点半", 0, None, "活动室的空调滤网该换了，最近开暖气有点味道。周三我去买滤网，有人一起帮忙拆装吗？"),
            ("霁青", 300, 1, "我周三下午有空，四点过去。"),
        ],
    ),
    dict(
        id="t23", board="社团事务", motif="tokens", solved=True,
        title="旧桌游交换角，本周六收摊",
        start="2026-12-10 10:05",
        floors=[
            ("纸鹤", 0, None, "交换角本周六收摊，还没换出去的盒子请在周六前取回。剩下的我会贴标签留给新人。"),
            ("木纹", 240, 1, "我那盒卡牌构筑还在，周六上午来取。"),
            ("青柠苏打", 1440, None, "剩的那盒家庭向的留给新人吧，我再带一盒来。"),
            ("纸鹤", 4320, None, "收摊完成，剩下三盒已贴标签放进新人角。"),
        ],
    ),
    dict(
        id="t24", board="社团事务", motif="dice", solved=True,
        title="十二月会费明细公示",
        start="2026-12-20 19:00",
        floors=[
            ("阿槐", 0, None, "十二月会费明细公示：场地分摊、茶点、耗材三项，共支出见正文。有疑问在帖里提，核对无误后归档。"),
            ("白露未晞", 120, 1, "茶点那项比十一月多，是多了跨年夜那场吗？"),
            ("阿槐", 1440, 2, "对，多了跨年夜的茶点。已补充说明，明细无误后归档。"),
        ],
    ),
]

PIPS = {
    1: [(0.5, 0.5)],
    2: [(0.28, 0.28), (0.72, 0.72)],
    3: [(0.28, 0.28), (0.5, 0.5), (0.72, 0.72)],
    4: [(0.28, 0.28), (0.72, 0.28), (0.28, 0.72), (0.72, 0.72)],
    5: [(0.28, 0.28), (0.72, 0.28), (0.5, 0.5), (0.28, 0.72), (0.72, 0.72)],
    6: [(0.28, 0.28), (0.72, 0.28), (0.28, 0.5), (0.72, 0.5), (0.28, 0.72), (0.72, 0.72)],
}


def motif_dice(rng, pal):
    out = [f'<ellipse cx="300" cy="322" rx="176" ry="18" fill="{pal["soft"]}" opacity="0.6"/>']
    specs = [
        (228, 212, 136, -14, rng.randint(1, 6), "#ffffff", pal["accent"]),
        (376, 228, 120, 12, rng.randint(1, 6), pal["accent"], "#ffffff"),
    ]
    for cx, cy, size, rot, value, fill, pip in specs:
        x0 = cx - size / 2
        y0 = cy - size / 2
        out.append(f'<g transform="rotate({rot} {cx} {cy})">')
        out.append(
            f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{size}" height="{size}" rx="{size * 0.18:.1f}" '
            f'fill="{fill}" stroke="{pal["ink"]}" stroke-width="3"/>'
        )
        for px, py in PIPS[value]:
            out.append(f'<circle cx="{x0 + px * size:.1f}" cy="{y0 + py * size:.1f}" r="{size * 0.085:.1f}" fill="{pip}"/>')
        out.append("</g>")
    return out


def motif_cards(rng, pal):
    out = [f'<ellipse cx="300" cy="332" rx="184" ry="16" fill="{pal["soft"]}" opacity="0.6"/>']
    cards = [(-104, -20, pal["soft"], pal["ink"]), (0, 0, "#ffffff", pal["accent"]), (104, 20, pal["accent"], "#ffffff")]
    for dx, rot, fill, mark in cards:
        x = 300 + dx - 58
        cx = x + 58
        out.append(f'<g transform="rotate({rot} 300 346)">')
        out.append(f'<rect x="{x}" y="92" width="116" height="168" rx="12" fill="{fill}" stroke="{pal["ink"]}" stroke-width="3"/>')
        out.append(f'<circle cx="{cx}" cy="150" r="22" fill="none" stroke="{mark}" stroke-width="5"/>')
        out.append(f'<path d="M{cx} 134 L{cx + 14} 164 L{cx - 14} 164 Z" fill="{mark}"/>')
        out.append(f'<rect x="{x + 22}" y="198" width="72" height="8" rx="4" fill="{mark}" opacity="0.8"/>')
        out.append(f'<rect x="{x + 22}" y="218" width="48" height="8" rx="4" fill="{mark}" opacity="0.55"/>')
        out.append("</g>")
    return out


def motif_pawns(rng, pal):
    p0, p1, p2 = (60.0, 312.0), (300.0, 226.0), (540.0, 306.0)
    road = f'M{p0[0]:.0f} {p0[1]:.0f} Q {p1[0]:.0f} {p1[1]:.0f} {p2[0]:.0f} {p2[1]:.0f}'
    out = [
        f'<path d="{road}" fill="none" stroke="{pal["soft"]}" stroke-width="30" stroke-linecap="round"/>',
        f'<path d="{road}" fill="none" stroke="#ffffff" stroke-width="4" stroke-dasharray="14 16" stroke-linecap="round" opacity="0.9"/>',
    ]
    fills = [pal["accent"], "#ffffff", pal["ink"]]
    for t, fill in zip((0.18, 0.5, 0.82), fills):
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
        jx = rng.randint(-8, 8)
        out.append(f'<g transform="translate({x + jx:.1f} {y + 6:.1f})">')
        out.append(f'<ellipse cx="0" cy="0" rx="36" ry="11" fill="{pal["ink"]}"/>')
        out.append(f'<path d="M-24 -6 L-13 -62 L13 -62 L24 -6 Z" fill="{fill}" stroke="{pal["ink"]}" stroke-width="3" stroke-linejoin="round"/>')
        out.append(f'<circle cx="0" cy="-82" r="22" fill="{fill}" stroke="{pal["ink"]}" stroke-width="3"/>')
        out.append(f'<rect x="-17" y="-68" width="34" height="8" rx="4" fill="{pal["ink"]}"/>')
        out.append("</g>")
    return out


def hex_points(cx, cy, r):
    pts = []
    for k in range(6):
        ang = math.radians(30 + 60 * k)
        pts.append(f"{cx + r * math.cos(ang):.1f},{cy + r * math.sin(ang):.1f}")
    return " ".join(pts)


def motif_hexmap(rng, pal):
    r = 56.0
    w = math.sqrt(3) * r
    centers = [
        (300, 200), (300 - w, 200), (300 + w, 200),
        (300 - w / 2, 200 - 1.5 * r), (300 + w / 2, 200 - 1.5 * r),
        (300 - w / 2, 200 + 1.5 * r), (300 + w / 2, 200 + 1.5 * r),
    ]
    fills = [pal["accent"], "#ffffff", pal["soft"], "#ffffff", pal["soft"], pal["accent"], "#ffffff"]
    rng.shuffle(fills)
    out = []
    for (cx, cy), fill in zip(centers, fills):
        out.append(
            f'<polygon points="{hex_points(cx, cy, r - 2)}" fill="{fill}" stroke="{pal["ink"]}" '
            f'stroke-width="3" stroke-linejoin="round"/>'
        )
    mx, my = centers[rng.randrange(len(centers))]
    out.append(f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="18" fill="{pal["ink"]}"/>')
    out.append(f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="7" fill="#ffffff"/>')
    return out


def motif_scoretrack(rng, pal):
    n, size, gap = 8, 46, 10
    total = n * size + (n - 1) * gap
    x0 = (600 - total) / 2
    y = 196
    filled = rng.randint(3, 6)
    out = [f'<rect x="{x0 - 14:.0f}" y="{y - 14}" width="{total + 28:.0f}" height="{size + 28}" rx="16" fill="{pal["soft"]}" opacity="0.6"/>']
    for i in range(n):
        x = x0 + i * (size + gap)
        fill = pal["accent"] if i < filled else "#ffffff"
        dot = "#ffffff" if i < filled else pal["soft"]
        out.append(f'<rect x="{x:.1f}" y="{y}" width="{size}" height="{size}" rx="9" fill="{fill}" stroke="{pal["ink"]}" stroke-width="3"/>')
        out.append(f'<circle cx="{x + size / 2:.1f}" cy="{y + size / 2:.1f}" r="6" fill="{dot}"/>')
    tx = x0 + (filled - 1) * (size + gap) + size / 2
    out.append(f'<circle cx="{tx:.1f}" cy="{y - 36}" r="20" fill="#ffffff" stroke="{pal["ink"]}" stroke-width="4"/>')
    out.append(f'<circle cx="{tx:.1f}" cy="{y - 36}" r="8" fill="{pal["accent"]}"/>')
    fx = x0 + total + 14
    out.append(f'<path d="M{fx:.0f} {y + size + 10} L{fx:.0f} {y - 80}" stroke="{pal["ink"]}" stroke-width="5" stroke-linecap="round"/>')
    out.append(
        f'<path d="M{fx:.0f} {y - 80} L{fx + 44:.0f} {y - 64} L{fx:.0f} {y - 48} Z" fill="{pal["accent"]}" '
        f'stroke="{pal["ink"]}" stroke-width="3" stroke-linejoin="round"/>'
    )
    return out


def motif_tokens(rng, pal):
    out = [f'<ellipse cx="300" cy="332" rx="214" ry="18" fill="{pal["soft"]}" opacity="0.6"/>']
    stacks = [(168, 4, pal["accent"]), (300, 6, "#ffffff"), (432, 3, pal["soft"])]
    for cx, count, fill in stacks:
        for i in range(count):
            cy = 308 - i * 20
            out.append(f'<ellipse cx="{cx}" cy="{cy}" rx="62" ry="22" fill="{fill}" stroke="{pal["ink"]}" stroke-width="3"/>')
        top = 308 - (count - 1) * 20
        out.append(f'<ellipse cx="{cx}" cy="{top}" rx="40" ry="12" fill="none" stroke="{pal["ink"]}" stroke-width="3" opacity="0.6"/>')
    return out


MOTIFS = {
    "dice": motif_dice,
    "cards": motif_cards,
    "pawns": motif_pawns,
    "hexmap": motif_hexmap,
    "scoretrack": motif_scoretrack,
    "tokens": motif_tokens,
}


def cover_body(tid, motif, pal):
    rng = random.Random(f"{SEED}-{tid}")
    body = [f'<rect width="600" height="400" fill="{pal["bg"]}"/>']
    body.append(
        f'<circle cx="{rng.randint(80, 520)}" cy="{rng.randint(60, 340)}" r="{rng.randint(120, 190)}" '
        f'fill="{pal["soft"]}" opacity="0.55"/>'
    )
    for _ in range(16):
        body.append(
            f'<circle cx="{rng.randint(20, 580)}" cy="{rng.randint(20, 380)}" r="{rng.randint(3, 7)}" '
            f'fill="{pal["soft"]}" opacity="0.5"/>'
        )
    body.extend(MOTIFS[motif](rng, pal))
    return body


def render_cover(tid, motif, pal):
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400" width="600" height="400">\n'
        + "\n".join(cover_body(tid, motif, pal))
        + "\n</svg>\n"
    )


def clip(text, n):
    return text[:n] + ("…" if len(text) > n else "")


def fmt(iso):
    """2026-12-02T19:40:00+08:00 -> 12-02 19:40"""
    return iso[5:16].replace("T", " ")


def wrap(text, width):
    return [text[i:i + width] for i in range(0, len(text), width)]


def card_lines(text, width=44, limit=2):
    """参考图里每层正文最多画两行，超出部分在第二行末尾补省略号。"""
    lines = wrap(text, width)
    if len(lines) > 1 and len(lines[-1]) <= 2 and len(lines[-2]) + len(lines[-1]) <= width + 2:
        lines[-2] += lines[-1]
        lines.pop()
    shown = lines[:limit]
    if len(lines) > limit:
        shown[-1] = shown[-1][:-1] + "…"
    return shown


def build():
    """按固定参数生成楼层行（只在内存里），用来写 threads.csv。"""
    rows = []
    for th in THREADS:
        start = datetime.strptime(th["start"], "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
        for index, (author, minutes, reply_to, _content) in enumerate(th["floors"], start=1):
            rows.append({
                "thread_id": th["id"],
                "title": th["title"],
                "board": th["board"],
                "author": author,
                "posted_at": (start + timedelta(minutes=minutes)).isoformat(),
                "floor": index,
                "reply_to": reply_to,
            })
    return rows


def verify(rows):
    by_thread = {}
    for row in rows:
        by_thread.setdefault(row["thread_id"], []).append(row)
    assert len(by_thread) == 24, "主题数应为 24"
    assert len(rows) == 96, "楼层行数应为 96"
    for board in BOARDS:
        assert sum(1 for t in by_thread.values() if t[0]["board"] == board) == 6, board
    last_reply = set()
    for tid, floors in by_thread.items():
        assert [f["floor"] for f in floors] == list(range(1, len(floors) + 1)), tid
        for prev, cur in zip(floors, floors[1:]):
            assert cur["posted_at"] > prev["posted_at"], tid
        for f in floors:
            assert f["author"] in ROSTER, f["author"]
            assert f["reply_to"] is None or 1 <= f["reply_to"] < f["floor"], tid
        assert floors[0]["author"] != CURRENT_USER, tid
        assert floors[1]["reply_to"] == 1, tid
        assert all(f["posted_at"] < "2026-12-31T00:00:00+08:00" for f in floors), tid
        last_reply.add(floors[-1]["posted_at"])
    assert len(last_reply) == 24, "最后回复时间应互不相同"
    assert len({t["title"] for t in THREADS}) == 24


def render_reference(rows, cover_elements):
    """帖子详情页自绘参考图：1366×768，内容取自 t01。"""
    floors = [r for r in rows if r["thread_id"] == "t01"]
    f1, f2, f3, f4 = floors
    font = "-apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif"
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1366 768" width="1366" height="768" '
        f'font-family="{font}">',
        "<title>参考图 · 帖子详情 · 1366×768</title>",
        '<rect width="1366" height="768" fill="#f4f1ea"/>',
        '<rect width="1366" height="56" fill="#2f5d4a"/>',
        '<text x="123" y="36" font-size="18" font-weight="700" fill="#ffffff">松涧桌游社</text>',
        '<text x="300" y="35" font-size="14" fill="#d7e5dc">主题列表</text>',
        '<text x="396" y="35" font-size="14" fill="#d7e5dc">发帖与回复</text>',
        '<text x="506" y="35" font-size="14" fill="#d7e5dc">我的帖子</text>',
        '<text x="1243" y="35" text-anchor="end" font-size="13" fill="#d7e5dc">当前用户：苔米</text>',
        '<text x="123" y="92" font-size="13" fill="#5b6b62">主题列表 › 规则答疑</text>',
        f'<text x="123" y="130" font-size="22" font-weight="700" fill="#22302a">{f1["title"]}</text>',
        '<rect x="123" y="146" width="76" height="24" rx="12" fill="#e8f0e6"/>',
        '<text x="161" y="163" text-anchor="middle" font-size="13" fill="#2f5d4a">规则答疑</text>',
        '<rect x="209" y="146" width="64" height="24" rx="12" fill="#b3541e"/>',
        '<text x="241" y="163" text-anchor="middle" font-size="13" fill="#ffffff">未解决</text>',
        f'<text x="285" y="163" font-size="13" fill="#5b6b62">楼主 {f1["author"]} · 发帖 {fmt(f1["posted_at"])}</text>',
    ]

    def card(y, floor, quoted=None):
        parts = [
            f'<rect x="123" y="{y}" width="760" height="{148 if quoted else 112}" rx="10" fill="#ffffff" stroke="#e2ddd0"/>',
            f'<circle cx="157" cy="{y + 30}" r="18" fill="#2f5d4a"/>',
            f'<text x="157" y="{y + 36}" text-anchor="middle" font-size="15" fill="#ffffff">{floor["author"][0]}</text>',
            f'<text x="187" y="{y + 36}" font-size="15" font-weight="700" fill="#22302a">{floor["author"]}</text>',
            f'<rect x="277" y="{y + 20}" width="46" height="22" rx="11" fill="#eef3ee"/>',
            f'<text x="300" y="{y + 36}" text-anchor="middle" font-size="13" fill="#2f5d4a">{floor["floor"]} 楼</text>',
            f'<text x="863" y="{y + 36}" text-anchor="end" font-size="13" fill="#5b6b62">{fmt(floor["posted_at"])}</text>',
        ]
        if quoted:
            ref = floors[quoted - 1]
            parts += [
                f'<rect x="187" y="{y + 54}" width="676" height="44" fill="#f6f8f5"/>',
                f'<rect x="187" y="{y + 54}" width="3" height="44" fill="#c9d6cc"/>',
                f'<text x="203" y="{y + 82}" font-size="14" fill="#56655c">引用 {quoted} 楼 {ref["author"]}：{clip(ref["content"], QUOTE_LEN)}</text>',
            ]
            text_y = y + 126
        else:
            text_y = y + 68
        for i, line in enumerate(card_lines(floor["content"])):
            parts.append(f'<text x="187" y="{text_y + i * 24}" font-size="15" fill="#22302a">{line}</text>')
        return parts

    out += card(186, f1)
    out += card(310, f2, quoted=f2["reply_to"])
    out += card(470, f3, quoted=f3["reply_to"])
    out += card(630, f4)
    out += [
        '<rect x="907" y="76" width="336" height="350" rx="10" fill="#ffffff" stroke="#e2ddd0"/>',
        '<svg x="923" y="92" width="304" height="203" viewBox="0 0 600 400">',
        *cover_elements,
        "</svg>",
        '<text x="923" y="322" font-size="13" fill="#5b6b62">版块</text>',
        '<text x="1227" y="322" text-anchor="end" font-size="14" fill="#22302a">规则答疑</text>',
        '<text x="923" y="346" font-size="13" fill="#5b6b62">楼层数</text>',
        '<text x="1227" y="346" text-anchor="end" font-size="14" fill="#22302a">4 层</text>',
        '<text x="923" y="370" font-size="13" fill="#5b6b62">最后回复</text>',
        f'<text x="1227" y="370" text-anchor="end" font-size="14" fill="#22302a">{fmt(f4["posted_at"])}</text>',
        '<rect x="923" y="384" width="304" height="32" rx="6" fill="#2f5d4a"/>',
        '<text x="1075" y="405" text-anchor="middle" font-size="14" fill="#ffffff">标记已解决</text>',
        '<rect x="907" y="440" width="336" height="262" rx="10" fill="#ffffff" stroke="#e2ddd0"/>',
        '<text x="923" y="470" font-size="15" font-weight="700" fill="#22302a">回复</text>',
        '<text x="923" y="496" font-size="13" fill="#5b6b62">引用楼层</text>',
        '<rect x="923" y="504" width="304" height="32" rx="6" fill="#ffffff" stroke="#e2ddd0"/>',
        '<text x="935" y="525" font-size="13" fill="#22302a">不引用</text>',
        '<rect x="923" y="546" width="304" height="96" rx="6" fill="#ffffff" stroke="#e2ddd0"/>',
        '<rect x="923" y="654" width="304" height="34" rx="6" fill="#2f5d4a"/>',
        '<text x="1075" y="676" text-anchor="middle" font-size="14" fill="#ffffff">提交回复</text>',
        '<text x="1243" y="752" text-anchor="end" font-size="12" fill="#8a948c">自绘参考图 · 帖子详情 · 1366×768</text>',
        "</svg>",
    ]
    return "\n".join(out) + "\n"


def write_csv(rows):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: ("" if row[key] is None else row[key]) for key in CSV_FIELDS})
    (INPUTS / "threads.csv").write_text(buf.getvalue(), encoding="utf-8", newline="")


def read_csv():
    """读回 02-inputs/threads.csv，每行一个 dict（7 个字段，floor 与 reply_to 为整数）。"""
    rows = []
    with (INPUTS / "threads.csv").open(encoding="utf-8", newline="") as fh:
        for item in csv.DictReader(fh):
            rows.append({
                "thread_id": item["thread_id"],
                "title": item["title"],
                "board": item["board"],
                "author": item["author"],
                "posted_at": item["posted_at"],
                "floor": int(item["floor"]),
                "reply_to": int(item["reply_to"]) if item["reply_to"] else None,
            })
    return rows


def attach_content(rows):
    """给读回的 CSV 行按（thread_id, floor）挂上正文；CSV 里出现参数表没有的楼层就报错。"""
    table = {}
    for th in THREADS:
        for index, floor in enumerate(th["floors"], start=1):
            table[(th["id"], index)] = floor[3]
    out = []
    for row in rows:
        key = (row["thread_id"], row["floor"])
        if key not in table:
            raise KeyError("threads.csv 里的 %s %d 楼在参数表里没有正文" % key)
        out.append(dict(row, content=table[key]))
    return out


def thread_params(rows):
    """按 CSV 里出现的主题号取生成参数（已解决标记、配图母题）。"""
    ids = []
    for row in rows:
        if row["thread_id"] not in ids:
            ids.append(row["thread_id"])
    by_id = {th["id"]: th for th in THREADS}
    missing = [tid for tid in ids if tid not in by_id]
    if missing:
        raise KeyError("threads.csv 里的主题 %s 不在参数表里" % "、".join(missing))
    return ids, by_id


def write_threads_data(rows, solved, covers):
    lines = [
        "/* 本文件由 tools/gen_forum_assets.py 生成，请勿手改。 */",
        "(function () {",
        '  "use strict";',
        "  window.FORUM_DATA = {",
        "    boards: " + json.dumps(BOARDS, ensure_ascii=False) + ",",
        "    currentUser: " + json.dumps(CURRENT_USER, ensure_ascii=False) + ",",
        f"    quoteLength: {QUOTE_LEN},",
        "    solved: " + json.dumps(solved, ensure_ascii=False) + ",",
        "    rows: [",
    ]
    lines += ["      " + json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "," for row in rows]
    lines[-1] = lines[-1][:-1]
    lines += ["    ],", "    covers: {"]
    lines += [f'      "{tid}": "{uri}",' for tid, uri in covers.items()]
    lines[-1] = lines[-1][:-1]
    lines += ["    }", "  };", "})();"]
    (REF_SRC / "threads_data.js").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    INPUTS.mkdir(parents=True, exist_ok=True)
    IMAGES.mkdir(parents=True, exist_ok=True)
    REF_SRC.mkdir(parents=True, exist_ok=True)

    write_csv(build())                        # ① 固定参数 → threads.csv
    rows = attach_content(read_csv())         # ② 读回 threads.csv，按楼层挂正文
    ids, by_id = thread_params(rows)
    verify(rows)
    solved = [tid for tid in ids if by_id[tid]["solved"]]
    covers = {}
    for tid in ids:
        th = by_id[tid]
        svg = render_cover(tid, th["motif"], PALETTES[th["board"]])
        (IMAGES / f"{tid}.svg").write_text(svg, encoding="utf-8", newline="")
        covers[tid] = "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
    t01 = by_id["t01"]
    ref = render_reference(rows, cover_body(t01["id"], t01["motif"], PALETTES[t01["board"]]))
    (INPUTS / "参考图-帖子详情.svg").write_text(ref, encoding="utf-8", newline="")
    write_threads_data(rows, solved, covers)  # ③ 用读回的 rows 写 threads_data.js

    outputs = [INPUTS / "threads.csv", INPUTS / "参考图-帖子详情.svg"]
    outputs += [IMAGES / f"{tid}.svg" for tid in ids]
    outputs.append(REF_SRC / "threads_data.js")
    print(f"主题 {len(ids)} 个，楼层行 {len(rows)} 条，已解决 {len(solved)} 个")
    for path in outputs:
        print(f"{sha256(path)}  {path.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
