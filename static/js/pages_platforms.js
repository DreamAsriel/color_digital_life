/* ============================================================
   pages_platforms.js — 接入（扫码登录 / 浏览配置 / 分享 / 最近动作）
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var api = CDL.api, ui = CDL.ui, util = CDL.util;
  var esc = util.esc;

  var META = [
    { key: 'onebot', name: 'OneBot v11', desc: 'QQ 机器人 · 连接你已有的 OneBot v11 服务端（正向 WebSocket）', type: 'onebot' },
    { key: 'wechat', name: '微信', desc: '个人号 · 需要自建 gewechat / wechatpadpro 网关', type: 'wechat' },
    { key: 'douyin', name: '抖音', desc: '浏览、点赞、评论与分享，可配置浏览时间段', type: 'browse' },
    { key: 'bilibili', name: 'B站', desc: '浏览热榜、点赞、投币、评论与分享', type: 'browse' }
  ];
  var AGGRESSIVENESS = ['积极', '适中', '少分享'];
  var SHARE_TARGETS = [
    ['douyin_private', '抖音私信（默认）'],
    ['qq', 'QQ'],
    ['both', '抖音+QQ（两边）'],
    ['wechat', '微信'],
    ['all', '全部']
  ];
  var ACTION_LABEL = {
    view: '浏览', like: '点赞', coin: '投币', comment: '评论',
    share: '分享', send_private: '私信', send_video: '视频', follow: '关注'
  };
  var PLATFORM_LABEL = { onebot: 'OneBot', wechat: '微信', douyin: '抖音', bilibili: 'B站' };

  function defaultBrowse() {
    return {
      windows: ['12:00-13:30', '19:00-22:30'],
      per_session: 6, daily_max: 30,
      dwell_min: 8, dwell_max: 25,
      like_prob: 0.45, comment_prob: 0.15, comment_at_prob: 0.05, coin_prob: 0.2,
      aggressiveness: '适中',
      action_interval_min: 40, action_interval_max: 120
    };
  }
  function defaultShare(platform) {
    return {
      target: platform === 'bilibili' ? 'qq' : 'douyin_private',
      recipients: 'owner',
      send_video: false,
      owner_id: '', friend_ids: '', qq_number: '', wxid: ''
    };
  }
  function fallbackState() {
    return {
      ok: true,
      platforms: {
        onebot: { enabled: false, ws_url: '', token: '', self_id: '' },
        wechat: { enabled: false, gateway: 'gewechat', base_url: '', token: '', app_id: '', wxid: '' },
        douyin: { enabled: false, sign_service: '', browse: defaultBrowse(), share: defaultShare('douyin'), api_url: '', token: '', daily_limit: 30 },
        bilibili: { enabled: false, browse: defaultBrowse(), share: defaultShare('bilibili'), api_url: '', token: '', daily_limit: 20 }
      },
      auth: {},
      logged_in: {},
      capabilities: {},
      browse: {},
      recent_actions: [],
      ffmpeg: { available: false, version: '' },
      server_time: ''
    };
  }

  function normalize(res) {
    var data = res && res.platforms ? res : fallbackState();
    var fb = fallbackState();
    data.platforms = data.platforms || {};
    data.platforms.onebot = Object.assign({}, fb.platforms.onebot, data.platforms.onebot);
    if (!data.platforms.onebot.ws_url && data.platforms.onebot.api_url) {
      data.platforms.onebot.ws_url = data.platforms.onebot.api_url;
    }
    data.onebot = data.onebot || null;
    data.platforms.wechat = Object.assign({}, fb.platforms.wechat, data.platforms.wechat);
    ['douyin', 'bilibili'].forEach(function (k) {
      var cur = data.platforms[k] || {};
      data.platforms[k] = Object.assign({}, fb.platforms[k], cur, {
        browse: Object.assign({}, fb.platforms[k].browse, cur.browse || {}),
        share: Object.assign({}, fb.platforms[k].share, cur.share || {})
      });
    });
    data.auth = data.auth || {};
    data.logged_in = data.logged_in || {};
    data.capabilities = data.capabilities || {};
    data.browse = data.browse || {};
    data.recent_actions = data.recent_actions || [];
    data.ffmpeg = data.ffmpeg || {};
    return data;
  }

  /* ---------- 底层请求：允许 ok:false 时仍返回 JSON（QR / Cookie 接口需要） ---------- */
  function raw(method, path, body, query) {
    var headers = {};
    var token = api.token ? api.token() : '';
    if (token) headers['X-Token'] = token;
    var url = path;
    if (query) {
      var qs = Object.keys(query).filter(function (k) { return query[k] != null && query[k] !== ''; })
        .map(function (k) { return encodeURIComponent(k) + '=' + encodeURIComponent(query[k]); }).join('&');
      if (qs) url += (url.indexOf('?') >= 0 ? '&' : '?') + qs;
    }
    var init = { method: method, headers: headers, cache: 'no-store' };
    if (body !== undefined) {
      headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
    }
    return fetch(url, init).then(function (res) {
      if (res.status === 401) {
        if (CDL.auth && CDL.auth.expire) CDL.auth.expire();
        throw new Error('登录已失效，请重新登录');
      }
      return res.text().then(function (txt) {
        var data = null;
        try { data = txt ? JSON.parse(txt) : null; } catch (e) { data = null; }
        if (!res.ok || !data) throw new Error((data && (data.error || data.message)) || ('请求失败（HTTP ' + res.status + '）'));
        return data;
      });
    });
  }

  function qrStatusText(status) {
    return {
      waiting: '等待扫码',
      scanned: '已扫码，请在手机确认',
      success: '登录成功',
      expired: '二维码已过期',
      unsupported: '该平台不支持扫码',
      failed: '登录失败'
    }[status] || status || '等待扫码';
  }

  /* ---------- 字段构造 ---------- */
  function inputField(label, path, value, opts) {
    opts = opts || {};
    return '<div class="field' + (opts.span ? ' span-2' : '') + '"><label>' + esc(label) + '</label>' +
      '<input class="input" ' + (opts.type ? 'type="' + opts.type + '" ' : '') +
      'data-cfield="' + path + '" value="' + esc(value) + '"' +
      (opts.placeholder ? ' placeholder="' + esc(opts.placeholder) + '"' : '') + '>' +
      (opts.hint ? '<span class="plat-field-hint">' + esc(opts.hint) + '</span>' : '') +
      '</div>';
  }
  function numberField(label, path, value, min, max, hint) {
    return '<div class="field"><label>' + esc(label) + '</label>' +
      '<input class="input" type="number" min="' + min + '" max="' + max + '" data-cfield="' + path + '" value="' + esc(value) + '">' +
      (hint ? '<span class="plat-field-hint">' + esc(hint) + '</span>' : '') + '</div>';
  }
  function selectField(label, path, value, options) {
    return '<div class="field"><label>' + esc(label) + '</label><select class="select" data-cfield="' + path + '">' +
      options.map(function (o) {
        var v = Array.isArray(o) ? o[0] : o;
        var t = Array.isArray(o) ? o[1] : o;
        return '<option value="' + esc(v) + '"' + (String(value) === String(v) ? ' selected' : '') + '>' + esc(t) + '</option>';
      }).join('') + '</select></div>';
  }
  function rangeField(label, path, value, hint) {
    var v = Number(value);
    if (isNaN(v)) v = 0;
    return '<div class="field"><label>' + esc(label) + '</label>' +
      '<div class="plat-range"><input type="range" min="0" max="1" step="0.01" data-cfield="' + path + '" value="' + v + '">' +
      '<output>' + Math.round(v * 100) + '%</output></div>' +
      (hint ? '<span class="plat-field-hint">' + esc(hint) + '</span>' : '') + '</div>';
  }
  function switchField(label, path, checked, hint) {
    return '<div class="field' + (hint ? ' span-2' : '') + '"><label>' + esc(label) + '</label>' +
      '<div>' + ui.switch(!!checked, 'data-cfield="' + path + '"') + '</div>' +
      (hint ? '<span class="plat-field-hint">' + esc(hint) + '</span>' : '') + '</div>';
  }
  function section(title, body) {
    return '<div class="plat-section"><div class="plat-section-title">' + esc(title) + '</div>' + body + '</div>';
  }

  // 兼容 windows 的多种存储形态：字符串、["12:00","13:30"]、{start,end}、{"12":"00-13:30"}
  function windowText(w) {
    if (w == null) return '';
    if (typeof w === 'string') return w;
    if (Array.isArray(w)) return w.map(function (x) { return String(x); }).join('-');
    if (typeof w === 'object') {
      if (w.start != null || w.end != null) return String(w.start || '') + '-' + String(w.end || '');
      var keys = Object.keys(w);
      if (keys.length === 1) return keys[0] + ':' + w[keys[0]];
      if (keys.length >= 2) return String(w[keys[0]]) + '-' + String(w[keys[1]]);
    }
    return String(w);
  }

  CDL.register('platforms', {
    title: '接入',
    desc: '扫码登录第三方平台，配置浏览与分享节奏。',
    mount: function (root) {
      var state = null;
      var actionsList = [];
      var expanded = {};
      var qrStop = null;
      var onebotWatchTimer = 0;

      function onebotStatus() {
        var s = (state && state.onebot) || {};
        var cfg = (state && state.platforms && state.platforms.onebot) || {};
        return {
          state: s.state || 'stopped',
          connected: !!s.connected,
          self_id: s.self_id || '',
          nickname: s.nickname || '',
          last_error: s.last_error || '',
          detail: s.detail || '',
          ws_url: s.ws_url || cfg.ws_url || '',
          enabled: s.enabled != null ? !!s.enabled : !!cfg.enabled
        };
      }

      function watchOnebot(times) {
        clearTimeout(onebotWatchTimer);
        if (times <= 0 || !state) return;
        onebotWatchTimer = setTimeout(function () {
          api.get('/api/platforms').then(function (res) {
            var before = JSON.stringify((state && state.onebot) || {});
            state = normalize(res);
            var after = JSON.stringify(state.onebot || {});
            if (after !== before) render();
            var ob = onebotStatus();
            if (times > 1 && !ob.connected) watchOnebot(times - 1);
          }).catch(function () { /* 轮询失败忽略 */ });
        }, 1200);
      }

      // 支持 #/platforms?open=douyin 直接展开某张卡片（便于分享定位）
      try {
        var hq = location.hash.indexOf('?') >= 0 ? new URLSearchParams(location.hash.slice(location.hash.indexOf('?') + 1)) : null;
        if (hq && hq.get('open')) expanded[hq.get('open')] = true;
      } catch (e) { /* ignore */ }

      root.innerHTML = ui.head('接入', '扫码登录第三方平台，配置浏览与分享节奏。') +
        '<div class="stack" id="plat-root"><div class="page-loading"><span class="spinner"></span>正在读取平台状态…</div></div>';

      function load() {
        return Promise.all([
          api.soft('/api/platforms', fallbackState()),
          api.get('/api/platform/actions', { limit: 30 }).catch(function () {
            return { actions: [] };
          })
        ]).then(function (res) {
          state = normalize(res[0]);
          actionsList = (res[1] && res[1].actions && res[1].actions.length)
            ? res[1].actions
            : (state.recent_actions || []);
          render();
        });
      }

      function applyState(res) {
        if (res && res.platforms) {
          state = normalize(res);
          if (res.recent_actions && res.recent_actions.length) actionsList = res.recent_actions;
          render();
          return true;
        }
        return false;
      }

      /* ---------- 顶部状态条 ---------- */
      function statusBar() {
        var f = state.ffmpeg || {};
        var ffOk = !!f.available;
        var m = /ffmpeg version (\S+)/.exec(f.version || '');
        var ver = m ? m[1] : (f.version || '');
        return '<div class="card plat-statusbar">' +
          '<span class="plat-status-item"><span class="dot ' + (ffOk ? 'on' : 'off') + '"></span>' +
            (ffOk ? 'ffmpeg 已就绪' + (ver ? ' · ' + esc(ver) : '') : 'ffmpeg 未找到') + '</span>' +
          '<span class="plat-status-sep"></span>' +
          '<span class="small muted">最近动作 ' + actionsList.length + ' 条</span>' +
          '<span class="spacer"></span>' +
          '<span class="small faint">服务时间 ' + esc(state.server_time || '—') + '</span>' +
          '<button class="btn btn-ghost sm" data-act="refresh">' + ui.icon('refresh') + '<span>刷新</span></button>' +
        '</div>';
      }

      /* ---------- 状态与说明 ---------- */
      function statusBadge(key, logged, enabled, cfg, cap) {
        var label, tone;
        if (key === 'onebot') {
          var ob = onebotStatus();
          if (ob.connected) return '<span class="tag green plat-badge"><span class="dot on"></span>已连接</span>';
          if (ob.state === 'connecting') return '<span class="tag gold plat-badge"><span class="dot off"></span>连接中</span>';
          return '<span class="tag plat-badge"><span class="dot off"></span>' + (enabled ? '未连接' : '未启用') + '</span>';
        }
        if (logged) { label = '已登录'; tone = 'green'; }
        else if (key === 'wechat') {
          label = cap.ready ? '待扫码登录' : '未配置网关';
          tone = cap.ready ? 'gold' : 'red';
        } else if (key === 'douyin') {
          label = enabled ? '演示模式' : '未登录';
          tone = enabled ? 'gold' : '';
        } else { label = '未登录'; tone = ''; }
        return '<span class="tag ' + tone + ' plat-badge"><span class="dot ' + (logged ? 'on' : 'off') + '"></span>' + label + '</span>';
      }

      function notice(key, logged, auth, cfg, cap) {
        var cls = 'plat-note', text = '';
        if (key === 'douyin') {
          if (logged) {
            cls += ' ok';
            text = '已登录' + (auth.nickname ? '：' + auth.nickname : '') +
              (cfg.sign_service ? ' · 签名服务已配置，可执行真实操作' : ' · 演示模式：动作不会发送到真实账号');
          } else {
            cls += ' warn';
            text = '演示模式：动作不会发送到真实账号' +
              (cfg.sign_service ? '（签名服务已填写，登录后仍可能走真实接口）' : '（未配置签名服务）');
          }
        } else if (key === 'bilibili') {
          if (logged) { cls += ' ok'; text = '已登录' + (auth.nickname ? '：' + auth.nickname : '') + ' · 点赞/投币/评论为真实操作'; }
          else { cls += ' warn'; text = '未登录：仅可浏览热榜，互动动作不会执行'; }
        } else if (key === 'wechat') {
          if (logged) { cls += ' ok'; text = '已登录（网关模式）'; }
          else {
            cls += ' warn';
            text = cap.ready
              ? '网关已就绪，可扫码登录'
              : '未配置网关：微信官方无个人号接口，需要自建 gewechat / wechatpadpro 网关（AstrBot 同款方案）';
          }
        } else {
          var ob = onebotStatus();
          var ep = ob.ws_url || cfg.ws_url || '';
          if (ob.connected) {
            cls += ' ok';
            text = '已连接' + (ob.self_id ? '：QQ ' + ob.self_id + (ob.nickname ? '（' + ob.nickname + '）' : '') : '') +
              (ep ? ' · 节点 ' + ep : '');
          } else if (ob.state === 'connecting') {
            cls += ' warn';
            text = '正在连接 ' + (ep || 'OneBot 服务端') + '…';
          } else if (cfg.enabled && !ep) {
            cls += ' warn';
            text = '已启用但还没填节点地址：填写 OneBot 服务端的正向 WebSocket 地址与授权 Token，保存后自动连接';
          } else {
            cls += ' warn';
            text = '未连接：填写 OneBot 服务端的正向 WebSocket 节点地址与授权 Token，保存后自动连接' +
              (ob.last_error ? '（上次失败：' + ob.last_error + '）' : '');
          }
        }
        return '<p class="' + cls + '"><span class="dot ' + (logged ? 'on' : 'off') + '"></span><span>' + esc(text) + '</span></p>';
      }

      function browseLine(key) {
        var b = state.browse[key] || {};
        var last = b.last_action ? util.fmtDateTime(b.last_action) : '暂无';
        return '<div class="plat-browse-line">' +
          '<span class="plat-stat"><span class="small faint">今日已看</span><b>' + util.num(b.today_count || 0) + '</b>' +
            '<span class="faint">/ ' + esc(b.daily_max != null ? b.daily_max : '—') + '</span></span>' +
          '<span class="plat-stat"><span class="dot ' + (b.in_window ? 'on' : 'off') + '"></span>' +
            (b.in_window ? '在时间段内' : '不在时间段') + '</span>' +
          '<span class="plat-stat"><span class="small faint">最近动作</span>' + esc(last) + '</span>' +
          (b.running ? '<span class="tag gold">运行中</span>' : '') +
          (b.reason ? '<span class="small faint">' + esc(b.reason) + '</span>' : '') +
        '</div>';
      }

      /* ---------- 配置区 ---------- */
      function browseSection(cfg, platform) {
        var b = Object.assign({}, defaultBrowse(), cfg.browse || {});
        var windows = (Array.isArray(b.windows) ? b.windows : []).map(windowText).join('\n');
        return section('浏览设置',
          '<div class="field span-2" style="grid-column:1/-1"><label>浏览时间段</label>' +
            '<textarea class="textarea mono" data-cfield="browse.windows" style="min-height:76px" placeholder="12:00-13:30\n19:00-22:30">' + esc(windows) + '</textarea>' +
            '<span class="plat-field-hint">每行一个时间段 HH:MM-HH:MM，仅在时间段内自动浏览</span></div>' +
          '<div class="form-grid">' +
            numberField('一次看几个', 'browse.per_session', b.per_session, 1, 20) +
            numberField('每天最多', 'browse.daily_max', b.daily_max, 1, 200) +
            numberField('视频停留 · 最短（秒）', 'browse.dwell_min', b.dwell_min, 1, 300) +
            numberField('视频停留 · 最长（秒）', 'browse.dwell_max', b.dwell_max, 1, 300) +
            rangeField('点赞概率', 'browse.like_prob', b.like_prob) +
            rangeField('评论概率', 'browse.comment_prob', b.comment_prob) +
            rangeField('评论 @你 概率', 'browse.comment_at_prob', b.comment_at_prob) +
            (platform === 'bilibili' ? rangeField('投币概率', 'browse.coin_prob', b.coin_prob) : '') +
            numberField('两次动作间隔 · 最短（秒）', 'browse.action_interval_min', b.action_interval_min, 1, 600) +
            numberField('两次动作间隔 · 最长（秒）', 'browse.action_interval_max', b.action_interval_max, 1, 1200) +
            selectField('分享积极程度', 'browse.aggressiveness', b.aggressiveness, AGGRESSIVENESS) +
          '</div>'
        );
      }

      function shareSection(cfg, platform) {
        var s = Object.assign({}, defaultShare(platform), cfg.share || {});
        return section('分享设置',
          '<div class="form-grid">' +
            selectField('分享目标', 'share.target', s.target, SHARE_TARGETS) +
            selectField('接收人', 'share.recipients', s.recipients, [
              ['owner', '主人'], ['friends', '好友'], ['both', '两边都发']
            ]) +
            inputField('主人抖音 ID', 'share.owner_id', s.owner_id, { placeholder: '抖音号 / sec_uid' }) +
            inputField('好友 ID 列表', 'share.friend_ids', s.friend_ids, { placeholder: '多个用逗号分隔' }) +
            inputField('QQ 号', 'share.qq_number', s.qq_number, { placeholder: '接收分享的 QQ' }) +
            inputField('微信 wxid', 'share.wxid', s.wxid, { placeholder: '接收分享的 wxid' }) +
            switchField('分享视频文件', 'share.send_video', s.send_video,
              'B站视频会下载后用内置 ffmpeg 转 720P 再通过 QQ / 微信 发送；抖音私信没有公开上传接口，只发链接') +
          '</div>' +
          '<p class="plat-field-hint" style="margin-top:8px">分享 = 发送视频链接到目标；「接收人」控制发给主人、好友，或两边都发。</p>'
        );
      }

      function pmTestSection(platform) {
        var recvLabel = platform === 'onebot' ? 'QQ 号' : platform === 'wechat' ? 'wxid' : '抖音 ID';
        var pmHint = platform === 'onebot' ? '通过已连接的 OneBot 服务端发送（未连接会提示失败）'
          : platform === 'wechat' ? '通过微信网关发送' : '未登录或未配置时会以演示模式发送';
        return '<div class="plat-pm">' +
          '<div class="plat-section-title">私信测试</div>' +
          '<div class="form-grid">' +
            '<div class="field"><label>接收方（' + recvLabel + '）</label>' +
              '<input class="input" data-pm-to placeholder="' + recvLabel + '"></div>' +
            '<div class="field"><label>消息文本</label>' +
              '<input class="input" data-pm-text value="这是一条来自 Color 的私信测试。"></div>' +
          '</div>' +
          '<div class="plat-pm-actions">' +
            '<button class="btn btn-ghost sm" data-act="pm-test">' + ui.icon('send') + '<span>发送测试</span></button>' +
            '<span class="test-result muted" data-role="pm-result">' + esc(pmHint) + '</span>' +
          '</div>' +
        '</div>';
      }

      function configHTML(key, cfg, cap) {
        var body = '';
        if (key === 'onebot') {
          body = section('OneBot 服务端连接',
            '<div class="form-grid">' +
              inputField('节点地址', 'ws_url', cfg.ws_url || '', { span: true, placeholder: 'ws://127.0.0.1:3001',
                hint: 'OneBot v11 正向 WebSocket 地址（NapCat / LLOneBot / Lagrange 等）；只填 IP:端口 会自动补 ws://' }) +
              inputField('授权 Token', 'token', cfg.token || '', { type: 'password',
                hint: 'OneBot 服务端配置的 access token；没设置可留空' }) +
              inputField('机器人 QQ（可选）', 'self_id', cfg.self_id || '', { placeholder: '留空不核对',
                hint: '填写后连接时会调用 get_login_info 核对登录 QQ，不一致会拒绝连接' }) +
            '</div>' +
            '<p class="plat-field-hint" style="margin-top:8px">只连接你已有的 OneBot 服务端，不启动、不注入任何进程。保存后自动连接；测试连接会用当前表单里的地址与 Token 临时连一次。</p>');
        } else if (key === 'wechat') {
          body = section('网关连接',
            '<div class="form-grid">' +
              selectField('网关类型', 'gateway', cfg.gateway || 'gewechat', [
                ['gewechat', 'gewechat'], ['wechatpadpro', 'wechatpadpro']
              ]) +
              inputField('网关地址 base_url', 'base_url', cfg.base_url || '', { placeholder: 'http://127.0.0.1:2531' }) +
              inputField('Token', 'token', cfg.token || '', { type: 'password' }) +
              inputField('App ID', 'app_id', cfg.app_id || '') +
            '</div>' +
            '<p class="plat-field-hint" style="margin-top:8px">微信官方无个人号接口，需要自建 gewechat / wechatpadpro 网关（AstrBot 同款方案）。网关就绪后点击「扫码登录」。</p>');
        } else {
          body = (key === 'douyin' ? section('登录与签名',
            '<div class="form-grid">' +
              inputField('签名服务地址 sign_service', 'sign_service', cfg.sign_service || '', {
                span: true, placeholder: 'http://127.0.0.1:8080',
                hint: '不填则演示模式，不会操作真实账号；填写后需配合 Cookie 登录'
              }) +
            '</div>') : '') +
            browseSection(cfg, key) +
            shareSection(cfg, key) +
            (key === 'douyin' ? pmTestSection(key) : '');
        }

        if (key === 'wechat' || key === 'onebot') {
          body += pmTestSection(key);
        }

        var extra = (key === 'douyin' || key === 'bilibili')
          ? '<div class="plat-run-row">' +
              '<button class="btn btn-primary sm" data-act="run">' + ui.icon('play') + '<span>立即刷一轮</span></button>' +
              '<span class="small faint">异步执行，约 3 秒后自动刷新动作列表</span>' +
            '</div>'
          : '';

        var summaryHint = key === 'douyin' ? '浏览 / 点赞 / 评论 / 分享' :
          key === 'bilibili' ? '浏览 / 点赞 / 投币 / 评论 / 分享' :
          key === 'wechat' ? '网关参数' : '连接参数';

        return '<details class="plat-config" data-platform="' + key + '"' + (expanded[key] ? ' open' : '') + '>' +
          '<summary><span>展开配置</span><span class="plat-summary-hint">' + esc(summaryHint) + '</span>' +
            '<span class="plat-chev">' + ui.icon('chev') + '</span></summary>' +
          '<div class="plat-config-body">' + body + extra + '</div>' +
        '</details>';
      }

      function actionRow(key, logged) {
        var canQr = key !== 'onebot';
        var ob = key === 'onebot' ? onebotStatus() : null;
        var canDisconnect = key === 'onebot' ? !!(ob && (ob.connected || ob.state === 'connecting')) : logged;
        return '<div class="platform-actions plat-actions">' +
          (canQr ? '<button class="btn btn-primary sm" data-act="qr-login">' + ui.icon('expand') + '<span>扫码登录</span></button>' : '') +
          '<button class="btn btn-ghost sm" data-act="logout"' + (canDisconnect ? '' : ' disabled') + '>' + ui.icon('close') + '<span>' + (key === 'onebot' ? '断开连接' : '退出登录') + '</span></button>' +
          '<span class="test-result muted" data-role="test"></span>' +
          '<span class="spacer"></span>' +
          '<button class="btn btn-ghost sm" data-act="test">' + ui.icon('plug') + '<span>测试连接</span></button>' +
          '<button class="btn btn-ghost sm" data-act="save">' + ui.icon('save') + '<span>' + (key === 'onebot' ? '保存并连接' : '保存') + '</span></button>' +
        '</div>';
      }

      function card(meta) {
        var cfg = state.platforms[meta.key] || {};
        var logged = !!state.logged_in[meta.key];
        var auth = state.auth[meta.key] || {};
        var cap = state.capabilities[meta.key] || {};
        var enabled = !!cfg.enabled;
        return '<div class="card platform-card plat-card" data-platform="' + meta.key + '">' +
          '<div class="platform-head">' +
            '<div><div class="row gap-8"><h3>' + esc(meta.name) + '</h3>' + statusBadge(meta.key, logged, enabled, cfg, cap) + '</div>' +
              '<p class="small muted">' + esc(meta.desc) + '</p></div>' +
            '<div class="row">' + ui.switch(enabled, 'data-field="enabled"') + '</div>' +
          '</div>' +
          notice(meta.key, logged, auth, cfg, cap) +
          ((meta.key === 'douyin' || meta.key === 'bilibili') ? browseLine(meta.key) : '') +
          actionRow(meta.key, logged) +
          configHTML(meta.key, cfg, cap) +
        '</div>';
      }

      function actionsCard() {
        var list = actionsList || [];
        var rows = list.map(function (a) {
          var score = a.score != null && !isNaN(Number(a.score)) ? Math.round(Number(a.score) * 100) + ' 分' : '—';
          var title = a.title || a.item_id || '—';
          var titleHtml = a.url
            ? '<a href="' + esc(a.url) + '" target="_blank" rel="noopener noreferrer">' + esc(title) + '</a>'
            : esc(title);
          return '<tr>' +
            '<td class="nowrap mono small">' + esc(util.fmtDateTime(a.at || a.created_at)) + '</td>' +
            '<td>' + esc(PLATFORM_LABEL[a.platform] || a.platform || '—') + '</td>' +
            '<td><span class="tag ' + (a.action === 'like' || a.action === 'coin' ? 'gold' : '') + '">' + esc(ACTION_LABEL[a.action] || a.action || '—') + '</span></td>' +
            '<td class="ellipsis" style="max-width:420px" title="' + esc(title) + '">' + titleHtml +
              (a.detail ? '<span class="small faint"> · ' + esc(a.detail) + '</span>' : '') + '</td>' +
            '<td class="mono">' + score + '</td>' +
            '<td>' + (a.simulated ? '<span class="tag gold">模拟</span>' : '<span class="tag green">真实</span>') + '</td>' +
          '</tr>';
        }).join('');
        return '<div class="card">' +
          '<div class="card-head"><div><h3>最近动作</h3>' +
            '<p class="small muted">浏览、互动与分享记录 · 最近 ' + list.length + ' 条</p></div>' +
            '<button class="btn btn-ghost sm" data-act="refresh">' + ui.icon('refresh') + '<span>刷新</span></button></div>' +
          (list.length
            ? '<div class="table-wrap"><table class="table"><thead><tr>' +
                '<th style="width:150px">时间</th><th style="width:80px">平台</th><th style="width:80px">动作</th>' +
                '<th>标题</th><th style="width:80px">打分</th><th style="width:80px">模式</th>' +
              '</tr></thead><tbody>' + rows + '</tbody></table></div>'
            : ui.empty('还没有动作记录', '启用浏览调度后，点击「立即刷一轮」试试')) +
        '</div>';
      }

      function render() {
        var box = root.querySelector('#plat-root');
        if (!box) return;
        box.innerHTML = statusBar() +
          '<div class="grid cols-2 plat-grid">' + META.map(card).join('') + '</div>' +
          actionsCard();

        box.querySelectorAll('details.plat-config').forEach(function (d) {
          d.open = !!expanded[d.getAttribute('data-platform')];
          d.addEventListener('toggle', function () {
            expanded[d.getAttribute('data-platform')] = d.open;
          });
        });
        // 概率滑杆数值同步
        box.querySelectorAll('input[type="range"][data-cfield]').forEach(function (r) {
          var out = r.parentElement.querySelector('output');
          if (!out) return;
          r.addEventListener('input', function () { out.textContent = Math.round(Number(r.value) * 100) + '%'; });
          out.textContent = Math.round(Number(r.value) * 100) + '%';
        });
      }

      /* ---------- 表单收集 ---------- */
      function collectPatch(card, platform) {
        var entries = [];
        var badWindow = null;
        var invalid = false;
        card.querySelectorAll('[data-cfield]').forEach(function (el) {
          var path = el.getAttribute('data-cfield');
          var val;
          if (el.type === 'checkbox') {
            val = el.checked;
          } else if (el.type === 'number' || el.type === 'range') {
            val = Number(el.value);
            if (isNaN(val)) { invalid = true; return; }
          } else if (path === 'browse.windows') {
            var lines = String(el.value || '').split('\n').map(function (s) { return s.trim(); }).filter(Boolean);
            for (var i = 0; i < lines.length; i++) {
              if (!/^\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2}$/.test(lines[i])) { badWindow = lines[i]; break; }
            }
            val = lines.map(function (s) { return s.replace(/\s+/g, ''); });
          } else {
            val = el.value;
          }
          entries.push([path, val]);
        });
        if (invalid) { ui.err('存在无效的数字输入'); return null; }
        if (badWindow) { ui.err('时间段格式不正确：' + badWindow + '（应为 HH:MM-HH:MM）'); return null; }
        var patch = util.buildPatch(entries);
        patch.enabled = !!ui.fieldVal(card, 'enabled');
        return patch;
      }

      /* ---------- 扫码登录 ---------- */
      function platformName(key) {
        for (var i = 0; i < META.length; i++) if (META[i].key === key) return META[i].name;
        return key;
      }

      function openCookieModal(platform, message) {
        var modal = ui.openModal({
          title: platformName(platform) + ' · Cookie 登录',
          body: '<p class="muted" style="font-size:12px;line-height:1.7">' + esc(message || '扫码登录不可用，请改用 Cookie 登录。') + '</p>' +
            '<div class="qr-cookie" style="margin-top:12px"><div class="field"><label>Cookie</label>' +
              '<textarea class="textarea mono" id="cookie-text" placeholder="从浏览器登录 ' + (platform === 'douyin' ? 'douyin.com' : '对应平台') + ' 后，复制请求头中的 Cookie 粘贴到这里"></textarea>' +
              '<span class="plat-field-hint">Cookie 仅保存在本地服务，用于调用平台接口</span></div></div>',
          okText: '保存 Cookie',
          onOk: function (m) {
            var cookie = (m.querySelector('#cookie-text') || {}).value || '';
            cookie = cookie.trim();
            if (!cookie) { ui.err('请先粘贴 Cookie'); return false; }
            return raw('POST', '/api/platform/cookie', { platform: platform, cookie: cookie }).then(function (res) {
              if (res.ok === false) throw new Error(res.error || res.message || 'Cookie 保存失败');
              ui.ok('Cookie 已保存');
              modal.close();
              load();
            });
          }
        });
        return modal;
      }

      function showLoginError(platform, message) {
        var extra = platform === 'wechat'
          ? '<p class="qr-tip">请先在下方「展开配置」中填写网关地址（gewechat / wechatpadpro），再点击扫码登录。</p>'
          : platform === 'douyin'
            ? '<p class="qr-tip">抖音网页扫码接口未公开且经常变更，可改用 Cookie 登录。</p>'
            : '';
        ui.openModal({
          title: platformName(platform) + ' · 扫码登录',
          body: '<p class="muted" style="font-size:12.5px;line-height:1.75">' + esc(message || '扫码登录不可用') + '</p>' + extra,
          okText: '知道了',
          cancelText: null
        });
      }

      function renderQrInto(box, text) {
        if (!box) return;
        try {
          if (typeof window.qrcode !== 'function') throw new Error('二维码组件未加载');
          var qr = window.qrcode(0, 'M');
          qr.addData(text);
          qr.make();
          box.innerHTML = qr.createSvgTag({ cellSize: 6, margin: 8 });
        } catch (e) {
          box.innerHTML = '<div class="qr-fallback">二维码渲染失败<br><span class="small faint">' + esc(e.message || '') + '</span></div>';
        }
      }

      function pollQr(platform, key, modal) {
        var stopped = false;
        var timer = 0;
        function tick() {
          if (stopped) return;
          if (!document.body.contains(modal.overlay)) { stop(); return; }
          raw('GET', '/api/platform/qr/status', undefined, { platform: platform, key: key }).then(function (res) {
            if (stopped) return;
            var status = res.status || 'waiting';
            var chip = modal.overlay.querySelector('#qr-chip');
            var tip = modal.overlay.querySelector('#qr-tip');
            if (chip) {
              chip.textContent = qrStatusText(status);
              chip.className = 'qr-status-chip ' + (status === 'success' ? 'ok' : (status === 'failed' || status === 'expired' || status === 'unsupported') ? 'err' : '');
            }
            if (tip && res.message) tip.textContent = res.message;
            if (status === 'success') {
              stop();
              ui.ok('登录成功' + (res.nickname ? '：' + res.nickname : ''));
              setTimeout(function () {
                modal.close();
                load();
              }, 1000);
            } else if (status === 'expired' || status === 'failed' || status === 'unsupported') {
              stop();
            }
          }).catch(function () {
            // 轮询失败保持静默，避免打断用户
          });
        }
        function stop() {
          stopped = true;
          clearInterval(timer);
          if (qrStop === stop) qrStop = null;
        }
        qrStop = stop;
        timer = setInterval(tick, 2000);
        tick();
      }

      function startQrLogin(platform) {
        raw('POST', '/api/platform/qr', { platform: platform }).then(function (res) {
          if (res.mode === 'cookie' || (res.ok === false && res.mode === 'cookie')) {
            openCookieModal(platform, res.message);
            return;
          }
          if (res.ok === false) {
            showLoginError(platform, res.error || res.message);
            return;
          }
          var body = '<div class="qr-modal">' +
            '<div class="qr-box" id="qr-box">' +
              (res.image ? '<img src="' + esc(res.image) + '" alt="登录二维码">' : '<div class="qr-loading">正在生成二维码…</div>') +
            '</div>' +
            '<div class="qr-info">' +
              '<div class="qr-status-chip" id="qr-chip">等待扫码</div>' +
              '<p class="qr-tip" id="qr-tip">' + esc(res.message || '请使用手机扫码登录') + '</p>' +
              '<p class="qr-tip">扫码后页面每 2 秒自动检测登录状态。</p>' +
              (res.mode ? '<p class="qr-tip">登录方式：' + esc(res.mode) + '</p>' : '') +
            '</div>' +
          '</div>';
          var modal = ui.openModal({
            title: platformName(platform) + ' · 扫码登录',
            body: body,
            okText: '关闭',
            cancelText: null
          });
          if (!res.image && res.qr_url) renderQrInto(modal.overlay.querySelector('#qr-box'), res.qr_url);
          if (res.key) pollQr(platform, res.key, modal);
          else {
            var tip = modal.overlay.querySelector('#qr-tip');
            if (tip) tip.textContent = res.message || '请使用手机扫码登录';
          }
        }).catch(function (e) {
          ui.err(e.message || '扫码登录发起失败');
        });
      }

      /* ---------- 事件 ---------- */
      function bind() {
        ui.bind(root, {
          'refresh': function (btn) {
            btn.disabled = true;
            load().catch(function (e) { ui.fail(e, '刷新失败'); })
              .then(function () { btn.disabled = false; });
          },
          'save': function (btn) {
            var card = btn.closest('.plat-card');
            var platform = card.getAttribute('data-platform');
            var patch = collectPatch(card, platform);
            if (!patch) return;
            btn.disabled = true;
            api.post('/api/platforms', { platform: platform, patch: patch }).then(function (res) {
              expanded[platform] = true;
              if (!applyState(res)) load();
              ui.ok(platform === 'onebot' ? 'OneBot 配置已保存，正在连接服务端…' : '平台配置已保存');
              if (platform === 'onebot') watchOnebot(8);
            }).catch(function (e) { ui.fail(e, '保存失败'); })
              .then(function () { btn.disabled = false; });
          },
          'test': function (btn) {
            var card = btn.closest('.plat-card');
            var platform = card.getAttribute('data-platform');
            var out = card.querySelector('[data-role="test"]');
            var patch = collectPatch(card, platform);
            btn.disabled = true;
            if (out) { out.className = 'test-result busy'; out.textContent = '正在测试…'; }
            api.post('/api/platforms', { platform: platform, patch: patch || {}, test: true }).then(function (res) {
              var t = res.test || {};
              var msg = t.msg || (t.ok ? '连接正常' : '连接失败');
              if (out) {
                out.className = 'test-result ' + (t.ok ? 'ok' : 'err');
                out.textContent = msg + (t.latency != null ? ' · ' + t.latency + 's' : '');
              }
              t.ok ? ui.ok(msg) : ui.err(msg);
              if (!applyState(res)) load();
              if (platform === 'onebot') watchOnebot(6);
            }).catch(function (e) {
              if (out) { out.className = 'test-result err'; out.textContent = '测试失败：' + e.message; }
              ui.fail(e, '测试失败');
            }).then(function () { btn.disabled = false; });
          },
          'logout': function (btn) {
            var card = btn.closest('.plat-card');
            var platform = card.getAttribute('data-platform');
            btn.disabled = true;
            raw('POST', '/api/platform/logout', { platform: platform }).then(function (res) {
              if (res.ok === false) throw new Error(res.error || '退出失败');
              applyState(res);
              ui.ok(platform === 'onebot' ? '已断开 OneBot 连接' : '已退出登录');
            }).catch(function (e) { ui.fail(e, '退出失败'); })
              .then(function () { btn.disabled = false; });
          },
          'qr-login': function (btn) {
            startQrLogin(btn.closest('.plat-card').getAttribute('data-platform'));
          },
          'pm-test': function (btn) {
            var card = btn.closest('.plat-card');
            var platform = card.getAttribute('data-platform');
            var toEl = card.querySelector('[data-pm-to]');
            var textEl = card.querySelector('[data-pm-text]');
            var out = card.querySelector('[data-role="pm-result"]');
            var to = toEl ? toEl.value.trim() : '';
            var text = textEl ? textEl.value : '';
            btn.disabled = true;
            if (out) { out.className = 'test-result busy'; out.textContent = '正在发送…'; }
            raw('POST', '/api/platform/pm', { platform: platform, to: to, text: text }).then(function (res) {
              if (res.ok === false) {
                var msg = res.error || '发送失败';
                if (out) { out.className = 'test-result err'; out.textContent = msg; }
                ui.err(msg);
              } else if (res.simulated) {
                var tip = '演示模式，未真实发送';
                if (out) { out.className = 'test-result busy'; out.textContent = tip; }
                ui.info(tip);
              } else {
                if (out) { out.className = 'test-result ok'; out.textContent = '已发送'; }
                ui.ok('私信已发送');
              }
            }).catch(function (e) {
              if (out) { out.className = 'test-result err'; out.textContent = e.message || '发送失败'; }
              ui.fail(e, '私信发送失败');
            }).then(function () { btn.disabled = false; });
          },
          'run': function (btn) {
            var card = btn.closest('.plat-card');
            var platform = card.getAttribute('data-platform');
            btn.disabled = true;
            btn.classList.add('running');
            api.post('/api/platform/action', { platform: platform, action: 'run' }).then(function (res) {
              if (res.ok === false) throw new Error(res.error || '无法开始浏览');
              ui.ok('已开始一轮浏览，3 秒后刷新动作列表');
              if (res.browse) state.browse[platform] = res.browse;
              render();
              setTimeout(function () {
                load().catch(function () { });
              }, 3000);
            }).catch(function (e) {
              ui.fail(e, '启动失败');
              btn.disabled = false;
              btn.classList.remove('running');
            });
          }
        });
      }

      load().then(function () {
        bind();
        var ob0 = onebotStatus();
        if (ob0.enabled && !ob0.connected) watchOnebot(6);
      }).catch(function (e) {
        ui.fail(e, '平台状态加载失败');
        var box = root.querySelector('#plat-root');
        if (box) box.innerHTML = ui.empty('暂时无法读取平台状态', '请确认后端服务已启动');
      });

      return function () {
        if (qrStop) { qrStop(); qrStop = null; }
        clearTimeout(onebotWatchTimer);
      };
    }
  });

})();
