/* 松涧桌游社社区论坛 · 本地状态层
 *
 * 种子数据来自 src/threads_data.js（由 tools/gen_forum_assets.py 从 threads.csv 生成）。
 * 回复、已解决标记与新发主题写入 localStorage（键名 songjian-forum-v1），
 * 页面只通过这一层读写，不直接碰 localStorage。
 * 另附两页共用的转义、截断与主题行渲染函数。
 */
(function () {
  "use strict";

  var DATA = window.FORUM_DATA;
  var KEY = "songjian-forum-v1";
  var memory = null;

  var RULES = {
    title: { min: 4, max: 40, label: "标题" },
    content: { min: 10, max: 2000, label: "正文" },
    reply: { min: 2, max: 500, label: "回复内容" }
  };

  function blank() {
    return { version: 1, solved: {}, replies: {}, mine: [] };
  }

  function read() {
    var raw = null;
    try {
      raw = window.localStorage.getItem(KEY);
    } catch (e) {
      return memory || blank();
    }
    if (!raw) return blank();
    var state;
    try {
      state = JSON.parse(raw);
    } catch (e) {
      return blank();
    }
    if (!state || state.version !== 1) return blank();
    state.solved = state.solved || {};
    state.replies = state.replies || {};
    state.mine = Array.isArray(state.mine) ? state.mine : [];
    return state;
  }

  function write(state) {
    memory = state;
    try {
      window.localStorage.setItem(KEY, JSON.stringify(state));
    } catch (e) {
      /* 浏览器不让存就留在内存里，本次会话内仍可读 */
    }
  }

  function esc(text) {
    return String(text).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  function clip(text, n) {
    var s = String(text);
    return s.slice(0, n) + (s.length > n ? "…" : "");
  }

  function formatTime(iso) {
    return String(iso).slice(5, 16).replace("T", " ");
  }

  function iso8(ms) {
    var d = new Date(ms + 8 * 3600 * 1000);
    function p(n) { return (n < 10 ? "0" : "") + n; }
    return d.getUTCFullYear() + "-" + p(d.getUTCMonth() + 1) + "-" + p(d.getUTCDate()) +
      "T" + p(d.getUTCHours()) + ":" + p(d.getUTCMinutes()) + ":" + p(d.getUTCSeconds()) + "+08:00";
  }

  /* 新内容的发布时间：不早于站内已有楼层，再晚一分钟，保证时间线单调 */
  function nextTime(list) {
    var latest = 0;
    list.forEach(function (t) {
      t.floors.forEach(function (f) {
        var ms = Date.parse(f.posted_at);
        if (ms > latest) latest = ms;
      });
    });
    return iso8(Math.max(Date.now(), latest + 60000));
  }

  function cloneFloor(f) {
    return { floor: f.floor, author: f.author, posted_at: f.posted_at, reply_to: f.reply_to, content: f.content };
  }

  function decorate(thread) {
    var last = thread.floors[0].posted_at;
    thread.floors.forEach(function (f) {
      if (f.posted_at > last) last = f.posted_at;
    });
    thread.floorCount = thread.floors.length;
    thread.replyCount = thread.floors.length - 1;
    thread.lastReplyAt = last;
    return thread;
  }

  function threads() {
    var state = read();
    var map = {};
    var order = [];
    DATA.rows.forEach(function (row) {
      var t = map[row.thread_id];
      if (!t) {
        t = map[row.thread_id] = {
          id: row.thread_id,
          title: row.title,
          board: row.board,
          author: row.author,
          posted_at: row.posted_at,
          solved: false,
          mine: false,
          cover: DATA.covers[row.thread_id] || "",
          floors: []
        };
        order.push(t);
      }
      t.floors.push({
        floor: row.floor,
        author: row.author,
        posted_at: row.posted_at,
        reply_to: row.reply_to,
        content: row.content
      });
    });
    state.mine.forEach(function (m) {
      order.push({
        id: m.id,
        title: m.title,
        board: m.board,
        author: m.author,
        posted_at: m.posted_at,
        solved: false,
        mine: true,
        cover: "",
        floors: m.floors.map(cloneFloor)
      });
    });
    order.forEach(function (t) {
      if (Object.prototype.hasOwnProperty.call(state.solved, t.id)) {
        t.solved = !!state.solved[t.id];
      } else {
        t.solved = DATA.solved.indexOf(t.id) !== -1;
      }
      (state.replies[t.id] || []).forEach(function (f) {
        t.floors.push(cloneFloor(f));
      });
      decorate(t);
    });
    return order;
  }

  function getThread(id) {
    var found = null;
    threads().forEach(function (t) {
      if (t.id === id) found = t;
    });
    return found;
  }

  /* 降序排序；回复数相同时按最后回复时间降序，再按主题号升序兜底 */
  function sortThreads(list, key) {
    return list.slice().sort(function (a, b) {
      if (key === "replies" && b.replyCount !== a.replyCount) return b.replyCount - a.replyCount;
      if (a.lastReplyAt !== b.lastReplyAt) return a.lastReplyAt < b.lastReplyAt ? 1 : -1;
      if (b.replyCount !== a.replyCount) return b.replyCount - a.replyCount;
      return a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
    });
  }

  function addReply(threadId, content, replyTo) {
    var state = read();
    var list = threads();
    var target = null;
    list.forEach(function (t) {
      if (t.id === threadId) target = t;
    });
    if (!target) return null;
    var floor = {
      floor: target.floorCount + 1,
      author: DATA.currentUser,
      posted_at: nextTime(list),
      reply_to: replyTo ? Number(replyTo) : null,
      content: String(content).trim()
    };
    state.replies[threadId] = (state.replies[threadId] || []).concat([floor]);
    write(state);
    return floor;
  }

  function createThread(input) {
    var state = read();
    var list = threads();
    var posted = nextTime(list);
    var thread = {
      id: "m" + (state.mine.length + 1),
      title: String(input.title).trim(),
      board: input.board,
      author: DATA.currentUser,
      posted_at: posted,
      floors: [{ floor: 1, author: DATA.currentUser, posted_at: posted, reply_to: null, content: String(input.content).trim() }]
    };
    state.mine.push(thread);
    write(state);
    return thread;
  }

  function setSolved(threadId, flag) {
    var state = read();
    state.solved[threadId] = !!flag;
    write(state);
  }

  function quoteText(thread, floor) {
    if (!floor.reply_to) return "";
    var ref = thread.floors[floor.reply_to - 1];
    if (!ref) return "";
    return "引用 " + ref.floor + " 楼 " + ref.author + "：" + clip(ref.content, DATA.quoteLength);
  }

  function countChars(text) {
    return Array.from(String(text)).length;
  }

  function lengthError(text, rule) {
    var n = countChars(text);
    if (!n) return rule.label + "不能为空";
    if (n < rule.min) return rule.label + "至少 " + rule.min + " 个字";
    if (n > rule.max) return rule.label + "最多 " + rule.max + " 个字";
    return "";
  }

  function validateThread(input) {
    return {
      title: lengthError(String(input.title || "").trim(), RULES.title),
      board: DATA.boards.indexOf(input.board) === -1 ? "请选择版块" : "",
      content: lengthError(String(input.content || "").trim(), RULES.content)
    };
  }

  function validateReply(text) {
    return lengthError(String(text || "").trim(), RULES.reply);
  }

  function rowHtml(thread, extra) {
    var thumb = thread.cover
      ? '<img class="thumb" src="' + thread.cover + '" alt="' + esc(thread.id) + ' 主题配图">'
      : '<span class="thumb thumb-empty" aria-hidden="true">' + esc(thread.board.charAt(0)) + '</span>';
    return '<li class="thread" data-thread-id="' + esc(thread.id) + '" data-reply-count="' + thread.replyCount +
      '" data-last-reply="' + esc(thread.lastReplyAt) + '" data-solved="' + (thread.solved ? "true" : "false") + '">' + thumb +
      '<div class="thread-body"><div class="thread-title">' +
      '<a href="thread.html?id=' + encodeURIComponent(thread.id) + '">' + esc(thread.title) + '</a>' +
      '<span class="tag">' + esc(thread.board) + '</span>' +
      '<span class="badge ' + (thread.solved ? "is-solved" : "is-open") + '">' + (thread.solved ? "已解决" : "未解决") + '</span></div>' +
      '<div class="thread-meta"><span>楼主 <b>' + esc(thread.author) + '</b></span>' +
      '<span>发帖 <b>' + formatTime(thread.posted_at) + '</b></span>' +
      '<span>回复数 <b>' + thread.replyCount + '</b></span>' +
      '<span>最后回复 <b>' + formatTime(thread.lastReplyAt) + '</b></span></div>' +
      (extra || "") + '</div></li>';
  }

  window.ForumStore = {
    getBoards: function () { return DATA.boards.slice(); },
    getCurrentUser: function () { return DATA.currentUser; },
    getThreads: threads,
    getThread: getThread,
    sortThreads: sortThreads,
    addReply: addReply,
    createThread: createThread,
    setSolved: setSolved,
    quoteText: quoteText,
    formatTime: formatTime,
    validateThread: validateThread,
    validateReply: validateReply,
    esc: esc,
    clip: clip,
    rowHtml: rowHtml
  };
})();
