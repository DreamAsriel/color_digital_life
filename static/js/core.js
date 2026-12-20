/* ============================================================
   Color 数字生命 · 管理后台
   core.js — 运行时基础：API / token / 工具 / UI 组件
   ============================================================ */
(function () {
  'use strict';

  var CDL = window.CDL = window.CDL || {};
  CDL.pages = CDL.pages || {};
  CDL.errors = [];

  /* ---------- 错误采集（便于自测，不上报） ---------- */
  function pushError(msg) {
    if (CDL.errors.length > 40) CDL.errors.shift();
    CDL.errors.push(String(msg));
    var el = document.getElementById('__errors');
    if (el) el.textContent = CDL.errors.join('\n');
  }
  CDL.pushError = pushError;
  window.addEventListener('error', function (e) {
    pushError((e.message || 'error') + (e.filename ? ' @ ' + e.filename + ':' + e.lineno : ''));
  });
  window.addEventListener('unhandledrejection', function (e) {
    var r = e.reason;
    pushError('unhandled rejection: ' + (r && r.message ? r.message : String(r)));
  });

  /* ---------- 页面注册 ---------- */
  CDL.register = function (route, def) {
    CDL.pages[route] = def;
  };

  /* ---------- 小工具 ---------- */
  var ESC_MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

  var util = CDL.util = {
    esc: function (s) {
      return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return ESC_MAP[c]; });
    },
    clone: function (obj) {
      if (obj == null) return obj;
      try { return JSON.parse(JSON.stringify(obj)); } catch (e) { return obj; }
    },
    clamp: function (v, lo, hi) {
      v = Number(v);
      if (isNaN(v)) v = lo;
      return Math.min(hi, Math.max(lo, v));
    },
    lerp: function (a, b, t) { return a + (b - a) * t; },
    debounce: function (fn, ms) {
      var t = 0;
      var wrapped = function () {
        var args = arguments, ctx = this;
        clearTimeout(t);
        t = setTimeout(function () { fn.apply(ctx, args); }, ms || 200);
      };
      wrapped.cancel = function () { clearTimeout(t); };
      return wrapped;
    },
    // 从对象按候选路径取值（用于配置结构不完全确定时的兼容）
    get: function (obj, path, def) {
      if (obj == null) return def;
      var parts = Array.isArray(path) ? path : String(path).split('.');
      var cur = obj;
      for (var i = 0; i < parts.length; i++) {
        if (cur == null || typeof cur !== 'object' || !(parts[i] in cur)) return def;
        cur = cur[parts[i]];
      }
      return cur === undefined || cur === null || cur === '' ? def : cur;
    },
    first: function (obj, paths, def) {
      for (var i = 0; i < paths.length; i++) {
        var v = util.get(obj, paths[i], undefined);
        if (v !== undefined && v !== null && v !== '') return v;
      }
      return def;
    },
    buildPatch: function (entries) {
      var patch = {};
      entries.forEach(function (p) {
        var path = Array.isArray(p[0]) ? p[0] : String(p[0]).split('.');
        var cur = patch;
        for (var i = 0; i < path.length - 1; i++) {
          if (typeof cur[path[i]] !== 'object' || cur[path[i]] === null) cur[path[i]] = {};
          cur = cur[path[i]];
        }
        cur[path[path.length - 1]] = p[1];
      });
      return patch;
    },
    num: function (n) {
      if (n == null || isNaN(Number(n))) return '—';
      return Number(n).toLocaleString('zh-CN');
    },
    fmtTokens: function (n) {
      n = Number(n) || 0;
      if (n >= 1e8) return (n / 1e8).toFixed(2) + ' 亿';
      if (n >= 1e4) return (n / 1e4).toFixed(2) + ' 万';
      return String(Math.round(n));
    },
    fmtBytes: function (n) {
      n = Number(n) || 0;
      if (!n) return '0 B';
      var units = ['B', 'KB', 'MB', 'GB', 'TB'];
      var i = Math.floor(Math.log(n) / Math.log(1024));
      i = Math.min(i, units.length - 1);
      return (n / Math.pow(1024, i)).toFixed(i === 0 ? 0 : 1) + ' ' + units[i];
    },
    fmtUptime: function (sec) {
      sec = Math.max(0, Math.round(Number(sec) || 0));
      var d = Math.floor(sec / 86400);
      var h = Math.floor((sec % 86400) / 3600);
      var m = Math.floor((sec % 3600) / 60);
      var s = sec % 60;
      if (d > 0) return d + ' 天 ' + h + ' 小时';
      if (h > 0) return h + ' 小时 ' + m + ' 分';
      if (m > 0) return m + ' 分 ' + s + ' 秒';
      return s + ' 秒';
    },
    pad2: function (n) { return (n < 10 ? '0' : '') + n; },
    fmtTime: function (v, withDate) {
      if (v == null || v === '') return '—';
      if (typeof v === 'string' && !/^\d+(\.\d+)?$/.test(v)) return v;
      var n = Number(v);
      if (!isFinite(n)) return String(v);
      if (n < 1e12) n *= 1000;
      var d = new Date(n);
      if (isNaN(d.getTime())) return String(v);
      var t = util.pad2(d.getHours()) + ':' + util.pad2(d.getMinutes());
      if (withDate) return (d.getMonth() + 1) + '/' + d.getDate() + ' ' + t;
      return t;
    },
    fmtDateTime: function (v) {
      if (v == null || v === '') return '—';
      if (typeof v === 'string' && !/^\d+(\.\d+)?$/.test(v)) return v;
      var n = Number(v);
      if (n < 1e12) n *= 1000;
      var d = new Date(n);
      if (isNaN(d.getTime())) return String(v);
      return d.getFullYear() + '-' + util.pad2(d.getMonth() + 1) + '-' + util.pad2(d.getDate()) +
        ' ' + util.pad2(d.getHours()) + ':' + util.pad2(d.getMinutes());
    },
    fmtPct: function (v, digits) {
      if (v == null || isNaN(Number(v))) return '—';
      return Number(v).toFixed(digits == null ? 1 : digits) + '%';
    },
    pct: function (v, max) {
      var n = Number(v) || 0;
      if (max) n = (n / max) * 100;
      return util.clamp(n, 0, 100);
    },
    uid: function (prefix) {
      return (prefix || 'id') + '_' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
    },
    color: function (c, fallback) { return c || fallback || '#8fb8ff'; },
    // 把对象值读成字符串，用于输入框
    str: function (v) { return v == null ? '' : String(v); }
  };

  /* ---------- API ---------- */
  var api = CDL.api = {};

  function readToken() {
    try { return localStorage.getItem('cdl_token') || ''; } catch (e) { return ''; }
  }
  function writeToken(v) {
    try {
      if (v) localStorage.setItem('cdl_token', v);
      else localStorage.removeItem('cdl_token');
    } catch (e) { /* ignore */ }
  }
  api.token = readToken;
  api.setToken = writeToken;

  api.request = function (path, opts) {
    opts = opts || {};
    var headers = {};
    var token = readToken();
    if (token) headers['X-Token'] = token;
    var init = { method: opts.method || 'GET', headers: headers, cache: 'no-store' };
    if (opts.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    if (opts.signal) init.signal = opts.signal;
    var url = path;
    if (opts.query) {
      var qs = Object.keys(opts.query).filter(function (k) {
        return opts.query[k] !== undefined && opts.query[k] !== null && opts.query[k] !== '';
      }).map(function (k) {
        return encodeURIComponent(k) + '=' + encodeURIComponent(opts.query[k]);
      }).join('&');
      if (qs) url += (url.indexOf('?') >= 0 ? '&' : '?') + qs;
    }
    return fetch(url, init).then(function (res) {
      return res.text().then(function (txt) {
        var data = null;
        if (txt) {
          try { data = JSON.parse(txt); } catch (e) { data = null; }
        }
        if (res.status === 401) {
          var err = new Error('登录已失效，请重新登录');
          err.code = 'unauthorized';
          if (CDL.auth && CDL.auth.expire) CDL.auth.expire();
          throw err;
        }
        if (!res.ok) {
          var e2 = new Error((data && data.error) || ('请求失败（HTTP ' + res.status + '）'));
          e2.code = 'http';
          e2.status = res.status;
          e2.data = data;
          throw e2;
        }
        if (!data) {
          var e3 = new Error('接口返回格式异常');
          e3.code = 'parse';
          throw e3;
        }
        if (data.ok === false) {
          var e4 = new Error(data.error || '操作失败');
          e4.code = 'api';
          throw e4;
        }
        return data;
      });
    });
  };

  api.get = function (path, query) {
    return api.request(path, { query: query });
  };
  api.post = function (path, body) {
    return api.request(path, { method: 'POST', body: body || {} });
  };

  // 失败时返回内置示例数据，保证空后端也能看到界面
  api.soft = function (path, fallback, query) {
    return api.get(path, query).catch(function (e) {
      if (e && e.code === 'unauthorized') throw e;
      console.warn('[api] 使用示例数据:', path, e && e.message);
      ui.sample();
      return util.clone(fallback);
    });
  };
  api.softPost = function (path, body, fallback) {
    return api.post(path, body).catch(function (e) {
      if (e && e.code === 'unauthorized') throw e;
      console.warn('[api] 示例回退:', path, e && e.message);
      ui.sample();
      return fallback != null ? util.clone(fallback) : { ok: true, mock: true };
    });
  };

  /* ---------- UI ---------- */
  var ui = CDL.ui = {};

  ui.icon = function (name, cls) {
    return '<svg class="ico ' + (cls || '') + '"><use href="#i-' + name + '"></use></svg>';
  };

  ui.esc = util.esc;

  ui.head = function (title, desc, actions) {
    return '<header class="page-head">' +
      '<div><h1>' + util.esc(title) + '</h1>' +
      (desc ? '<p class="page-desc">' + util.esc(desc) + '</p>' : '') + '</div>' +
      (actions ? '<div class="page-head-actions">' + actions + '</div>' : '') +
      '</header>';
  };

  ui.switch = function (checked, attrs, text) {
    return '<label class="switch">' +
      '<input type="checkbox" ' + (checked ? 'checked ' : '') + (attrs || '') + '>' +
      '<span class="track"></span>' +
      (text ? '<span class="switch-text">' + util.esc(text) + '</span>' : '') +
      '</label>';
  };

  ui.badge = function (text, tone) {
    return '<span class="tag ' + (tone || '') + '">' + util.esc(text) + '</span>';
  };

  ui.field = function (label, control, cls) {
    return '<div class="field ' + (cls || '') + '"><label>' + util.esc(label) + '</label>' + control + '</div>';
  };

  var toastWrap = null;
  ui.toast = function (msg, type, ms) {
    if (!toastWrap) toastWrap = document.getElementById('toast-wrap');
    if (!toastWrap) return;
    var el = document.createElement('div');
    el.className = 'toast ' + (type || 'ok');
    el.innerHTML = '<span class="dot"></span><span>' + util.esc(msg) + '</span>';
    toastWrap.appendChild(el);
    setTimeout(function () {
      el.classList.add('out');
      setTimeout(function () { el.remove(); }, 260);
    }, ms || 2800);
  };
  ui.ok = function (msg) { ui.toast(msg, 'ok'); };
  ui.err = function (msg) { ui.toast(msg || '操作失败', 'err'); };
  ui.info = function (msg) { ui.toast(msg, 'info'); };

  // 示例数据提示
  var sampleCount = 0;
  ui.sample = function () {
    sampleCount += 1;
    var el = document.getElementById('sample-flag');
    if (!el) return;
    el.textContent = '示例数据';
    el.title = '后端接口暂不可用，已使用内置示例数据（' + sampleCount + ' 处）';
    el.classList.remove('hidden');
  };

  // 统一错误提示
  ui.fail = function (e, prefix) {
    console.warn(e);
    ui.err((prefix ? prefix + '：' : '') + (e && e.message ? e.message : '操作失败'));
  };

  /* 事件委托：data-act="xxx" → handlers.xxx(el, ev) */
  ui.bind = function (root, handlers) {
    function dispatch(ev) {
      var el = ev.target && ev.target.closest ? ev.target.closest('[data-act]') : null;
      if (!el || !root.contains(el)) return;
      var act = el.getAttribute('data-act');
      if (handlers[act]) {
        ev.preventDefault();
        handlers[act](el, ev);
      }
    }
    root.addEventListener('click', dispatch);
    return function () { root.removeEventListener('click', dispatch); };
  };

  /* Modal */
  ui.openModal = function (opts) {
    opts = opts || {};
    var root = document.getElementById('modal-root');
    var overlay = document.createElement('div');
    overlay.className = 'modal-overlay';
    overlay.innerHTML =
      '<div class="modal" role="dialog" aria-modal="true">' +
        '<div class="modal-head"><h3>' + util.esc(opts.title || '编辑') + '</h3>' +
          '<button type="button" class="icon-btn sm" data-modal-close aria-label="关闭">' + ui.icon('close') + '</button>' +
        '</div>' +
        '<div class="modal-body">' + (opts.body || '') + '</div>' +
        '<div class="modal-foot">' +
          (opts.cancelText === null ? '' : '<button type="button" class="btn btn-ghost" data-modal-close>' + util.esc(opts.cancelText || '取消') + '</button>') +
          '<button type="button" class="btn btn-primary" data-modal-ok>' + util.esc(opts.okText || '确定') + '</button>' +
        '</div>' +
      '</div>';
    root.appendChild(overlay);
    var modalEl = overlay.querySelector('.modal');
    var okBtn = overlay.querySelector('[data-modal-ok]');
    var closed = false;

    function close() {
      if (closed) return;
      closed = true;
      overlay.remove();
      document.removeEventListener('keydown', onKey);
    }
    function onKey(e) { if (e.key === 'Escape' && opts.dismissible !== false) close(); }
    document.addEventListener('keydown', onKey);

    if (opts.dismissible !== false) {
      overlay.addEventListener('mousedown', function (e) {
        if (e.target === overlay) close();
      });
      overlay.querySelectorAll('[data-modal-close]').forEach(function (b) {
        b.addEventListener('click', close);
      });
    } else {
      overlay.querySelectorAll('[data-modal-close]').forEach(function (b) { b.style.display = 'none'; });
    }
    okBtn.addEventListener('click', function () {
      if (!opts.onOk) return close();
      var r;
      try { r = opts.onOk(modalEl); } catch (e) { ui.fail(e); return; }
      if (r && typeof r.then === 'function') {
        okBtn.disabled = true;
        okBtn.textContent = '处理中…';
        r.then(function (keep) {
          okBtn.disabled = false;
          okBtn.textContent = opts.okText || '确定';
          if (keep !== false) close();
        }).catch(function (e) {
          okBtn.disabled = false;
          okBtn.textContent = opts.okText || '确定';
          ui.fail(e);
        });
      } else if (r !== false) {
        close();
      }
    });
    setTimeout(function () {
      var focusEl = modalEl.querySelector('input, textarea, select');
      if (focusEl) focusEl.focus();
    }, 30);
    return { overlay: overlay, modal: modalEl, close: close };
  };

  ui.confirm = function (title, text, onOk, danger) {
    return ui.openModal({
      title: title,
      body: '<p class="muted" style="font-size:12.5px;line-height:1.8">' + util.esc(text) + '</p>',
      okText: danger ? '确认删除' : '确定',
      onOk: onOk
    });
  };

  /* 通用表单取值 */
  ui.val = function (root, sel) {
    var el = root.querySelector(sel);
    return el ? el.value : '';
  };
  ui.fieldVal = function (root, name) {
    var el = root.querySelector('[data-field="' + name + '"]');
    if (!el) return undefined;
    if (el.type === 'checkbox') return el.checked;
    return el.value;
  };
  ui.collect = function (root, fields) {
    var out = {};
    fields.forEach(function (f) {
      var el = root.querySelector('[data-field="' + f + '"]');
      if (!el) return;
      if (el.type === 'checkbox') out[f] = el.checked;
      else if (el.type === 'number' || el.type === 'range') {
        out[f] = el.value === '' ? null : Number(el.value);
      } else out[f] = el.value;
    });
    return out;
  };

  /* 数字输入 / 滑杆同步辅助 */
  ui.syncRangeOutput = function (root) {
    root.querySelectorAll('input[type="range"][data-out]').forEach(function (r) {
      var out = root.querySelector('#' + r.getAttribute('data-out'));
      if (!out) return;
      var apply = function () {
        out.textContent = r.getAttribute('data-unit') === '%' ? r.value + '%' : r.value;
      };
      r.addEventListener('input', apply);
      apply();
    });
  };

  /* fetch / avatar 等失败重试（用于环境、聊天、头像） */
  ui.bindImgFallback = function (img, placeholderClass) {
    if (!img) return;
    img.addEventListener('error', function () {
      img.classList.add(placeholderClass || 'failed');
    });
  };

  /* 空状态 */
  ui.empty = function (title, desc) {
    return '<div class="empty-tip"><strong>' + util.esc(title) + '</strong>' + (desc ? '<span>' + util.esc(desc) + '</span>' : '') + '</div>';
  };

  /* 时间范围选项 */
  ui.hourLabel = function (h) { return util.pad2(h) + ':00'; };

})();
