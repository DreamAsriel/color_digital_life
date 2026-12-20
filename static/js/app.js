/* ============================================================
   app.js — 登录 / 侧边栏 / hash 路由 / 顶栏 / 聊天抽屉
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var ui = CDL.ui, util = CDL.util, api = CDL.api;

  var NAV = [
    { route: 'overview', label: '概览', icon: 'overview' },
    { route: 'models', label: '模型', icon: 'model' },
    { route: 'platforms', label: '接入', icon: 'plug' },
    { route: 'plugins', label: '插件', icon: 'puzzle' },
    { route: 'config', label: '配置', icon: 'config' },
    { route: 'logs', label: '日志', icon: 'log' },
    { sep: true },
    { route: 'state', label: '状态', icon: 'state' },
    { route: 'proactive', label: '主动与联系', icon: 'bubble' },
    { route: 'character', label: '角色', icon: 'role' },
    { route: 'learning', label: '学习', icon: 'learn' },
    { route: 'memory', label: '记忆', icon: 'memory' },
    { route: 'env', label: '环境', icon: 'env' },
    { route: 'think', label: '决策与思维', icon: 'think' },
    { route: 'creation', label: '创作', icon: 'create' },
    { route: 'expression', label: '表达', icon: 'output' },
    { route: 'external', label: '外部连接', icon: 'external' }
  ];

  var navBuilt = false;
  var currentCleanup = null;
  var renderSeq = 0;
  var booted = false;

  var $ = function (sel) { return document.querySelector(sel); };

  /* ---------- 认证 ---------- */
  function getToken() {
    try { return localStorage.getItem('cdl_token') || ''; } catch (e) { return ''; }
  }
  function setToken(t) {
    try {
      if (t) localStorage.setItem('cdl_token', t);
      else localStorage.removeItem('cdl_token');
    } catch (e) { /* ignore */ }
  }

  CDL.auth = {
    expire: function () {
      setToken('');
      if (booted) {
        showLogin();
        ui.err('登录已失效，请重新登录');
      }
    }
  };

  function showLogin() {
    if (currentCleanup) { try { currentCleanup(); } catch (e) { /* ignore */ } currentCleanup = null; }
    var shell = $('#app-shell');
    var login = $('#login-view');
    if (shell) shell.classList.add('hidden');
    if (login) login.classList.remove('hidden');
    setMenuOpen(false);
    closeChat();
    var pwd = $('#login-password');
    if (pwd) { pwd.value = ''; setTimeout(function () { pwd.focus(); }, 60); }
    document.title = '登录 · Color 数字生命';
    loadSessionInfo();
  }

  function showShell() {
    var shell = $('#app-shell');
    var login = $('#login-view');
    if (login) login.classList.add('hidden');
    if (shell) shell.classList.remove('hidden');
    if (!navBuilt) { buildNav(); navBuilt = true; }
    if (!location.hash || location.hash === '#' || location.hash === '#/') {
      try { history.replaceState(null, '', '#/overview'); } catch (e) { location.hash = '#/overview'; }
    }
    renderRoute();
  }

  function loadSessionInfo() {
    // 公共接口：用于展示版本 / 初始化状态；失败则保持静态文案
    fetch('/api/session', { headers: getToken() ? { 'X-Token': getToken() } : {} })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (!data || data.ok === false) return;
        var v = data.version || '1.0.0';
        var lv = $('#login-version');
        if (lv) lv.textContent = 'v' + v;
        var shellVersion = document.querySelector('.sidebar-foot .version-row span:last-child');
        if (shellVersion) shellVersion.textContent = 'v' + v;
      })
      .catch(function () { /* 忽略：登录页仍可提交 */ });
  }

  function login(password) {
    return fetch('/api/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password: password })
    }).then(function (res) {
      return res.json().catch(function () { return null; }).then(function (data) {
        if (!res.ok || !data || data.ok === false) {
          var msg = (data && data.error) || (res.status === 401 ? '密码不正确' : '登录失败');
          throw new Error(msg === 'unauthorized' ? '密码不正确' : msg);
        }
        if (!data.token) throw new Error('登录响应缺少 token');
        setToken(data.token);
        return data;
      });
    });
  }

  function forcePasswordChange(initialOld) {
    ui.openModal({
      title: '首次登录 · 请修改初始密码',
      dismissible: false,
      cancelText: null,
      okText: '修改并进入',
      body:
        '<p class="muted" style="font-size:12.5px;line-height:1.8;margin-bottom:12px">' +
        '系统已生成随机初始密码。修改完成前，其他功能保持锁定。' +
        '初始密码文件位于程序 data/initial_password.txt，修改成功后将自动删除。</p>' +
        '<div class="field"><label>当前初始密码</label>' +
        '<input type="password" id="pwd-old" autocomplete="current-password" value="' + util.esc(initialOld || '') + '"></div>' +
        '<div class="field"><label>新密码（至少 8 位）</label>' +
        '<input type="password" id="pwd-new" autocomplete="new-password"></div>' +
        '<div class="field"><label>确认新密码</label>' +
        '<input type="password" id="pwd-confirm" autocomplete="new-password"></div>' +
        '<div id="pwd-change-error" class="form-error"></div>',
      onOk: function (modal) {
        var oldPwd = modal.querySelector('#pwd-old').value;
        var newPwd = modal.querySelector('#pwd-new').value;
        var confirmPwd = modal.querySelector('#pwd-confirm').value;
        var errEl = modal.querySelector('#pwd-change-error');
        errEl.textContent = '';
        if (!oldPwd) { errEl.textContent = '请输入当前初始密码'; return false; }
        if (newPwd.length < 8) { errEl.textContent = '新密码至少 8 位'; return false; }
        if (newPwd !== confirmPwd) { errEl.textContent = '两次输入的新密码不一致'; return false; }
        if (newPwd === oldPwd) { errEl.textContent = '新密码不能与初始密码相同'; return false; }
        return fetch('/api/settings', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Token': getToken() },
          body: JSON.stringify({ action: 'password', old: oldPwd, new: newPwd })
        }).then(function (res) {
          return res.json().catch(function () { return null; }).then(function (data) {
            if (!res.ok || !data || data.ok === false) {
              throw new Error((data && data.error) || '修改密码失败');
            }
            showShell();
            ui.ok('密码已修改，初始密码文件已清除');
            return true;
          });
        });
      }
    });
  }

  function afterAuthenticated(data, initialOld) {
    if (data && data.must_change_password) {
      var login = $('#login-view');
      if (login) login.classList.add('hidden');
      forcePasswordChange(initialOld || '');
      return;
    }
    showShell();
  }

  function resumeSession() {
    fetch('/api/session', { headers: { 'X-Token': getToken() } })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (!data || !data.logged_in) { setToken(''); showLogin(); return; }
        afterAuthenticated(data, '');
      })
      .catch(function () { showShell(); });
  }

  function initLogin() {
    var form = $('#login-form');
    var pwd = $('#login-password');
    var btn = $('#login-btn');
    var hint = $('#login-hint');
    if (!form) return;
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var value = pwd ? pwd.value : '';
      if (!value) { setHint('请输入访问密码', true); return; }
      btn.disabled = true;
      btn.textContent = '正在验证…';
      login(value).then(function (data) {
        setHint('', false);
        if (pwd) pwd.value = '';
        afterAuthenticated(data, value);
      }).catch(function (err) {
        setHint(err && err.message ? err.message : '登录失败', true);
        var card = $('.login-card');
        if (card) {
          card.classList.remove('login-shake');
          void card.offsetWidth;
          card.classList.add('login-shake');
        }
      }).then(function () {
        btn.disabled = false;
        btn.textContent = '进入后台';
      });
    });
  }

  function setHint(text, isError) {
    var hint = $('#login-hint');
    if (!hint) return;
    hint.textContent = text || '初始随机密码见启动控制台或 data/initial_password.txt，登录后须修改';
    hint.classList.toggle('error', !!isError);
  }

  /* ---------- 导航 ---------- */
  function buildNav() {
    var nav = $('#nav-main');
    if (!nav) return;
    nav.innerHTML = NAV.map(function (item) {
      if (item.sep) return '<div class="nav-sep"></div>';
      return '<a class="nav-item" href="#/' + item.route + '" data-route="' + item.route + '">' +
        ui.icon(item.icon) + '<span>' + util.esc(item.label) + '</span></a>';
    }).join('');
  }

  function setActive(route) {
    document.querySelectorAll('.nav-item[data-route]').forEach(function (el) {
      el.classList.toggle('active', el.getAttribute('data-route') === route);
    });
  }

  /* ---------- 路由 ---------- */
  function currentRoute() {
    var h = decodeURIComponent(location.hash.replace(/^#\/?/, ''));
    var route = h.split('?')[0].split('/')[0];
    if (!route || !CDL.pages[route]) route = 'overview';
    return route;
  }

  function renderRoute() {
    if (!booted) return;
    if ($('#app-shell') && $('#app-shell').classList.contains('hidden')) return;
    // 旧路由 #/output 自动重定向到表达中心
    var raw = location.hash.replace(/^#\/?/, '').split('?')[0].split('/')[0];
    if (raw === 'output') {
      try { history.replaceState(null, '', '#/expression'); } catch (e) { location.hash = '#/expression'; }
    }
    var route = currentRoute();
    var page = CDL.pages[route];
    var view = $('#view');
    if (!page || !view) return;
    var seq = ++renderSeq;

    if (currentCleanup) {
      try { currentCleanup(); } catch (e) { console.warn(e); }
      currentCleanup = null;
    }
    setActive(route);
    document.title = page.title + ' · Color 数字生命';
    view.innerHTML = '<div class="page-loading"><span class="spinner"></span>正在加载…</div>';
    var result;
    try {
      result = page.mount(view);
    } catch (err) {
      console.error('[page] ' + route, err);
      CDL.pushError('[page] ' + route + ': ' + (err && err.message));
      view.innerHTML = ui.head(page.title, page.desc) +
        ui.empty('页面加载出错', (err && err.message) || '请刷新重试');
      return;
    }
    Promise.resolve(result).then(function (cleanup) {
      if (seq !== renderSeq) {
        if (typeof cleanup === 'function') { try { cleanup(); } catch (e) { /* ignore */ } }
        return;
      }
      currentCleanup = typeof cleanup === 'function' ? cleanup : null;
    }).catch(function (err) {
      console.error('[page] ' + route, err);
      CDL.pushError('[page] ' + route + ': ' + (err && err.message));
      if (seq === renderSeq) {
        view.innerHTML = ui.head(page.title, page.desc) +
          ui.empty('页面加载出错', (err && err.message) || '请刷新重试');
      }
    });
  }

  /* ---------- 主题 ---------- */
  var THEMES = [
    { id: 'deep-space', name: '深空', desc: '藏青星空' },
    { id: 'dawn', name: '晨光', desc: '暖棕晨雾' },
    { id: 'forest', name: '苔原', desc: '低饱和墨绿' },
    { id: 'astr-dark', name: '深色', desc: '纯黑背景 · 浅色文字' },
    { id: 'astr-light', name: '浅色', desc: '纯白背景 · 深色文字' }
  ];

  function applyTheme(id, persist) {
    id = id || 'deep-space';
    document.documentElement.setAttribute('data-theme', id);
    try { localStorage.setItem('cdl_theme', id); } catch (e) { /* ignore */ }
    document.querySelectorAll('#theme-options [data-theme-id]').forEach(function (b) {
      b.classList.toggle('active', b.getAttribute('data-theme-id') === id);
    });
    try {
      document.dispatchEvent(new CustomEvent('cdl:themechange', { detail: { theme: id } }));
    } catch (e) { /* 旧浏览器忽略主题事件 */ }
    if (persist) {
      api.post('/api/config', { patch: { web: { theme: id } } }).catch(function () { /* 本地已生效 */ });
    }
  }

  function buildThemeMenu() {
    var wrap = document.getElementById('theme-options');
    if (!wrap) return;
    wrap.innerHTML = THEMES.map(function (t) {
      return '<button type="button" class="menu-item theme-item" data-theme-id="' + t.id + '">' +
        '<span class="theme-swatch theme-' + t.id + '"></span>' +
        '<span class="theme-item-text"><b>' + util.esc(t.name) + '</b><small>' + util.esc(t.desc) + '</small></span>' +
        '<span class="theme-check">' + util.esc('') + '</span></button>';
    }).join('');
  }

  function restoreTheme() {
    var saved = '';
    try { saved = localStorage.getItem('cdl_theme') || ''; } catch (e) { saved = ''; }
    if (saved) { applyTheme(saved, false); return; }
    api.get('/api/config').then(function (res) {
      var theme = util.get(res, 'config.web.theme', '') || util.get(res, 'config.theme', 'deep-space');
      applyTheme(theme, false);
    }).catch(function () { applyTheme('deep-space', false); });
  }

  /* ---------- 顶栏菜单 ---------- */
  function setMenuOpen(open) {
    var menu = $('#more-menu');
    var btn = $('#btn-more');
    if (!menu) return;
    menu.classList.toggle('hidden', !open);
    if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    var themeTrigger = $('#menu-theme');
    if (themeTrigger) {
      themeTrigger.classList.remove('open');
      themeTrigger.setAttribute('aria-expanded', 'false');
    }
  }

  function initTopbar() {
    var btnMore = $('#btn-more');
    if (btnMore) {
      btnMore.addEventListener('click', function (e) {
        e.stopPropagation();
        setMenuOpen($('#more-menu').classList.contains('hidden'));
      });
    }
    var themeTrigger = $('#menu-theme');
    if (themeTrigger) {
      themeTrigger.addEventListener('click', function (e) {
        if (e.target.closest('#theme-options')) return;  // 主题选项交给全局点击处理
        e.stopPropagation();
        var open = !themeTrigger.classList.contains('open');
        themeTrigger.classList.toggle('open', open);
        themeTrigger.setAttribute('aria-expanded', open ? 'true' : 'false');
      });
      themeTrigger.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          themeTrigger.click();
        }
      });
    }
    document.addEventListener('click', function (e) {
      if (!e.target.closest('.topbar-more')) setMenuOpen(false);
      var themeBtn = e.target.closest('#theme-options [data-theme-id]');
      if (themeBtn) {
        var id = themeBtn.getAttribute('data-theme-id');
        applyTheme(id, true);
        setMenuOpen(false);
        var t = THEMES.filter(function (x) { return x.id === id; })[0];
        ui.ok('已切换主题：' + (t ? t.name : id));
      }
    });
    document.addEventListener('click', function (e) {
      var logout = e.target.closest('[data-act="logout"]');
      if (!logout) return;
      setMenuOpen(false);
      fetch('/api/logout', { method: 'POST', headers: getToken() ? { 'X-Token': getToken() } : {} })
        .catch(function () { /* 忽略登出接口失败 */ })
        .then(function () {
          setToken('');
          showLogin();
          ui.ok('已登出');
        });
    });
  }

  /* ---------- 聊天抽屉 ---------- */
  var chatLoaded = false;

  function openChat() {
    var drawer = $('#chat-drawer');
    if (!drawer) return;
    drawer.classList.add('open');
    drawer.setAttribute('aria-hidden', 'false');
    if (!chatLoaded) loadChatHistory();
    setTimeout(function () {
      var text = $('#chat-text');
      if (text) text.focus();
    }, 260);
  }
  function closeChat() {
    var drawer = $('#chat-drawer');
    if (!drawer) return;
    drawer.classList.remove('open');
    drawer.setAttribute('aria-hidden', 'true');
  }
  function toggleChat() {
    var drawer = $('#chat-drawer');
    if (drawer && drawer.classList.contains('open')) closeChat();
    else openChat();
  }

  function chatMessages() { return $('#chat-messages'); }

  function appendChat(role, text, meta) {
    var wrap = chatMessages();
    if (!wrap) return null;
    var empty = wrap.querySelector('.chat-empty');
    if (empty) empty.remove();
    var el = document.createElement('div');
    el.className = 'chat-msg ' + role;
    var tags = '';
    if (meta) {
      if (meta.emotion) {
        tags += '<span class="tag" style="color:' + util.esc(meta.emotion.color || '#8fb8ff') + '">' +
          '<span class="dot" style="background:' + util.esc(meta.emotion.color || '#8fb8ff') + '"></span>' +
          util.esc(meta.emotion.name || '') + '</span>';
      }
      if (meta.memoryUsed && meta.memoryUsed.length) {
        var first = meta.memoryUsed[0] || {};
        tags += '<span class="chat-memory" title="' + util.esc((meta.memoryUsed || []).map(function (m) { return m.text || ''; }).join('\n')) + '">' +
          '记忆命中 ' + meta.memoryUsed.length + ' 条</span>';
      }
      if (meta.sleeping) tags += '<span class="tag violet">睡眠中</span>';
      if (meta.queued) tags += '<span class="tag">稍后回复</span>';
      if (meta.time) tags += '<span class="tiny faint">' + util.fmtTime(meta.time) + '</span>';
    }
    var imgs = '';
    if (meta && meta.images && meta.images.length) {
      imgs = '<div class="chat-arts">' + meta.images.map(function (img) {
        if (!img || !img.url) return '';
        return '<a href="' + util.esc(img.url) + '" target="_blank" rel="noopener" title="' + util.esc(img.caption || '') + '">' +
          '<img src="' + util.esc(img.url) + '" alt="' + util.esc(img.caption || '画作') + '" loading="lazy">' +
          (img.caption ? '<span class="chat-art-cap">' + util.esc(img.caption) + '</span>' : '') + '</a>';
      }).join('') + '</div>';
    }
    el.innerHTML = '<div class="chat-bubble">' + util.esc(text) + '</div>' + imgs +
      (tags ? '<div class="chat-meta">' + tags + '</div>' : '');
    wrap.appendChild(el);
    wrap.scrollTop = wrap.scrollHeight;
    return el;
  }

  function renderChatHistory(messages) {
    var wrap = chatMessages();
    if (!wrap) return;
    if (!messages || !messages.length) {
      wrap.innerHTML = '<div class="chat-empty"><p>说点什么吧。</p><span>她记得你们聊过的事，也会累、会困。</span></div>';
      return;
    }
    wrap.innerHTML = '';
    messages.forEach(function (m) {
      appendChat(m.role === 'user' ? 'user' : 'assistant', m.text || m.content || '',
        m.role === 'user' ? { time: m.at } : { time: m.at, images: m.images || [], emotion: m.emotion ? { name: m.emotion, color: '#b79bff' } : null });
    });
    wrap.scrollTop = wrap.scrollHeight;
  }

  function loadChatHistory() {
    chatLoaded = true;
    api.soft('/api/chat/history', { messages: [] }, { limit: 50 }).then(function (res) {
      renderChatHistory(res.messages || []);
    }).catch(function () {
      chatLoaded = false;
    });
  }

  function typing() {
    var wrap = chatMessages();
    if (!wrap) return;
    var el = document.createElement('div');
    el.className = 'chat-msg assistant';
    el.id = 'chat-typing';
    el.innerHTML = '<div class="chat-typing"><i></i><i></i><i></i></div>';
    wrap.appendChild(el);
    wrap.scrollTop = wrap.scrollHeight;
  }
  function clearTyping() {
    var el = document.getElementById('chat-typing');
    if (el) el.remove();
  }

  var chatPending = 0;

  function sendChat(text) {
    var input = $('#chat-text');
    appendChat('user', text, { time: Date.now() / 1000 });
    if (input) {
      input.value = '';
      // 防抖开启时需要连续输入，发送后保持输入框可用，不等待上一次请求返回。
      input.focus();
    }
    chatPending += 1;
    if (chatPending === 1) typing();
    api.post('/api/chat', { text: text, channel: 'private', user_id: 'owner' }).then(function (res) {
      chatPending = Math.max(0, chatPending - 1);
      if (chatPending === 0) clearTyping();
      if (res.merged) return; // 已合并到前一条批次，由该批次统一生成一条回复
      if (res.blocked) {
        appendChat('assistant', '已被访问控制拦截：' + (res.reason || '无访问权限'), {
          time: Date.now() / 1000,
          blocked: true
        });
        return;
      }
      if (res.ignored) {
        appendChat('assistant', '这轮没有接话' + (res.reason ? '（' + res.reason + '）' : ''), {
          time: Date.now() / 1000
        });
        return;
      }
      appendChat('assistant', res.reply || (res.chunks || []).join('') || '……', {
        time: Date.now() / 1000,
        emotion: res.emotion,
        memoryUsed: res.memory_used,
        images: res.images || [],
        sleeping: res.sleeping,
        queued: res.queued
      });
    }).catch(function (e) {
      chatPending = Math.max(0, chatPending - 1);
      if (chatPending === 0) clearTyping();
      appendChat('assistant', '（暂时无法回复：' + (e.message || '服务未就绪') + '）', { time: Date.now() / 1000 });
      ui.fail(e, '发送失败');
    });
  }

  function initChat() {
    var btn = $('#btn-chat');
    var close = $('#chat-close');
    var form = $('#chat-form');
    var input = $('#chat-text');
    if (btn) btn.addEventListener('click', toggleChat);
    if (close) close.addEventListener('click', closeChat);
    if (form) {
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        var v = input ? input.value.trim() : '';
        if (!v) return;
        sendChat(v);
      });
    }
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        closeChat();
        setMenuOpen(false);
      }
    });
  }

  /* ---------- 启动 ---------- */
  function parseMockLogin() {
    try {
      var q = new URLSearchParams(location.search);
      if (q.get('mock_login') === '1') return true;
      var hash = location.hash;
      var idx = hash.indexOf('?');
      if (idx >= 0) {
        var hq = new URLSearchParams(hash.slice(idx + 1));
        if (hq.get('mock_login') === '1') return true;
      }
    } catch (e) { /* ignore */ }
    return false;
  }

  function boot() {
    booted = true;
    initLogin();
    buildThemeMenu();
    restoreTheme();
    initTopbar();
    initChat();

    // 自测便利：?mock_login=1 注入本地测试 token（仅前端自测使用）
    if (parseMockLogin() && !getToken()) setToken('mock-token');

    window.addEventListener('hashchange', function () {
      renderRoute();
    });

    if (getToken()) {
      resumeSession();
    } else {
      showLogin();
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
