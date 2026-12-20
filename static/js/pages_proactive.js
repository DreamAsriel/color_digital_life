/* ============================================================
   pages_proactive.js — 主动与联系（权重拖动 / 档位联动 / 表盘预览 / 统一保存）
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var api = CDL.api, ui = CDL.ui, util = CDL.util;
  var esc = util.esc;

  var DEFAULT_WEIGHTS = [0.22, 0.16, 0.12, 0.1, 0.1, 0.14, 0.28, 0.5, 0.66, 0.72, 0.78, 0.92,
    1.0, 0.94, 0.82, 0.74, 0.78, 0.92, 1.0, 0.98, 0.88, 0.7, 0.48, 0.32];
  var PRESET_INFO = [
    { name: '关闭', interval: 0, factor: 0, desc: '不主动发起联系' },
    { name: '均衡', interval: 12, factor: 0.8, desc: '默认节奏，白天活跃' },
    { name: '高频私聊', interval: 7, factor: 1.2, desc: '私聊更主动，间隔更短' },
    { name: '高频群聊', interval: 13, factor: 1.0, desc: '群聊更活跃，私聊收敛' },
    { name: '实时', interval: 3, factor: 2.0, desc: '权重放大，几乎实时' },
    { name: '自定义', interval: null, factor: 1.0, desc: '手动设置间隔与权重' }
  ];

  function clamp01(v) { return Math.max(0, Math.min(1, Number(v) || 0)); }
  function round2(v) { return Math.round(clamp01(v) * 100) / 100; }
  function fmtWeightsText(weights) {
    return (weights || []).map(function (w) { return round2(w).toFixed(2); }).join(', ');
  }
  function parseWeights(text) {
    var arr = String(text || '').split(/[,，\s]+/).filter(Boolean).map(Number);
    if (arr.length !== 24 || arr.some(function (v) { return isNaN(v) || v < 0 || v > 1; })) return null;
    return arr.map(round2);
  }
  function isLightTheme() {
    return document.documentElement.getAttribute('data-theme') === 'astr-light';
  }
  function weightColor(w, alpha) {
    w = clamp01(w);
    var light = isLightTheme();
    var r = Math.round(light ? (100 + (37 - 100) * w) : (96 + (255 - 96) * w));
    var g = Math.round(light ? (116 + (99 - 116) * w) : (118 + (212 - 118) * w));
    var b = Math.round(light ? (139 + (235 - 139) * w) : (160 + (121 - 160) * w));
    return 'rgba(' + r + ',' + g + ',' + b + ',' + (alpha != null ? alpha : (0.35 + w * 0.6)).toFixed(2) + ')';
  }
  function inWindow(hour, start, end) {
    function hm(s) {
      var p = String(s || '').split(':');
      return (Number(p[0]) || 0) * 60 + (Number(p[1]) || 0);
    }
    var a = hm(start), b = hm(end), m = hour * 60;
    if (a <= b) return m >= a && m <= b;
    return m >= a || m <= b;
  }

  CDL.register('proactive', {
    title: '主动与联系',
    desc: '按小时权重、强度档位与免打扰规则，决定她什么时候主动找你。',
    mount: function (root) {
      var status = null;
      var relations = { private: {}, group: {} };
      var presetWeights = {};
      var weights = DEFAULT_WEIGHTS.slice();
      var intensity = '均衡';
      var interval = 12;
      var enabled = true, auto = true, dndEnabled = true;
      var dndStart = '23:00', dndEnd = '07:00';
      var greetings = { enabled: true, morning: '07:45-10:20', noon: '12:05-13:35', evening: '18:30-21:30' };
      var previewHour = -1;
      var dirty = false;
      var dragIndex = -1;
      var raf = 0;
      var ro = null;
      var pointerBound = false;

      root.innerHTML = ui.head('主动与联系', '按小时权重、强度档位与免打扰规则，决定她什么时候主动找你。') +
        '<div class="page-loading"><span class="spinner"></span>正在读取主动联系配置…</div>';

      function initFromStatus() {
        if (!status) status = {};
        presetWeights = status.preset_weights || {};
        enabled = status.enabled !== false;
        auto = status.auto !== false;
        dndEnabled = status.dnd_enabled !== false;
        dndStart = status.dnd_start || '23:00';
        dndEnd = status.dnd_end || '07:00';
        weights = (Array.isArray(status.weights) && status.weights.length === 24)
          ? status.weights.map(round2) : DEFAULT_WEIGHTS.slice();
        intensity = status.intensity || '均衡';
        interval = Number(status.contact_interval_minutes) || 12;
        var g = status.greetings || {};
        greetings = {
          enabled: g.enabled !== false,
          morning: g.morning || '07:45-10:20',
          noon: g.noon || '12:05-13:35',
          evening: g.evening || '18:30-21:30'
        };
        var rel = relations || {};
        relations = {
          private: Object.assign({ reply_probability: 0.9, proactive: true, tone: '亲近自然' }, rel.private || {}),
          group: Object.assign({ reply_probability: 0.5, proactive: false, tone: '看气氛' }, rel.group || {})
        };
        previewHour = -1;
        dirty = false;
      }

      function markDirty() {
        dirty = true;
        document.querySelectorAll('#pa-dirty, #pa-dirty-2').forEach(function (el) {
          el.classList.remove('hidden');
        });
      }

      function clearDirty() {
        dirty = false;
        document.querySelectorAll('#pa-dirty, #pa-dirty-2').forEach(function (el) {
          el.classList.add('hidden');
        });
      }

      function load() {
        return api.soft('/api/proactive', { status: {}, relations: {} }).then(function (res) {
          status = res.status || {};
          relations = res.relations || { private: {}, group: {} };
          initFromStatus();
          render();
        });
      }

      function isDnd(hour) {
        return dndEnabled && inWindow(hour, dndStart, dndEnd);
      }

      function render() {
        root.innerHTML = ui.head('主动与联系', '按小时权重、强度档位与免打扰规则，决定她什么时候主动找你。',
          '<span class="pa-dirty-badge hidden" id="pa-dirty">有未保存的更改</span>') +
          '<div class="proactive-grid">' +
            '<div class="card proactive-dial-card">' +
              '<div class="card-head"><div><h3>24 小时权重表盘</h3>' +
                '<p class="small muted">点击某一段查看该小时预览 · 颜色越暖越可能主动联系</p></div>' +
                '<span class="tag ' + (enabled ? 'green' : '') + '">' + (enabled ? '已开启' : '未开启') + '</span></div>' +
              '<div class="proactive-dial-wrap"><canvas id="pa-dial"></canvas></div>' +
              '<div class="proactive-dial-legend"><span>0</span><span>6</span><span>12</span><span>18</span><span>23</span></div>' +
              '<div class="pa-preview hidden" id="pa-preview"></div>' +
            '</div>' +
            '<div class="card">' +
              '<div class="card-head"><div><h3>全局默认</h3><p class="small muted">总开关与联系节奏</p></div>' +
                '<span class="tag">' + esc(intensity || '—') + '</span></div>' +
              '<div class="field-row"><span class="field-label">允许主动联系</span>' + ui.switch(enabled, 'data-pa="enabled"') + '</div>' +
              '<div class="field-row"><span class="field-label">后台自动联系</span>' + ui.switch(auto, 'data-pa="auto"') + '</div>' +
              '<div class="form-grid" style="margin-top:12px">' +
                '<div class="field"><label>联系间隔（分钟）</label><input class="input" type="number" min="1" max="1440" data-pa="interval" value="' + esc(interval) + '"></div>' +
                '<div class="field"><label>对话后等候（分钟）</label><input class="input" type="number" value="' + esc(status.post_chat_wait_minutes != null ? status.post_chat_wait_minutes : 15) + '" readonly></div>' +
              '</div>' +
              '<div class="pa-status-line"><span class="dot ' + (status.eligible ? 'on' : 'off') + '"></span>' +
                '<span>' + (status.eligible ? '当前允许主动联系' : esc(status.reason || '暂不联系')) + '</span></div>' +
              '<div class="pa-meta">' +
                '<span>当前时段权重 <b id="pa-weight-now">' + Number(weights[new Date().getHours()] || 0).toFixed(2) + '</b></span>' +
                '<span>距上次联系 <b>' + esc(status.since_last_contact_min != null ? status.since_last_contact_min + ' 分钟' : '—') + '</b></span>' +
                '<span>距上次聊天 <b>' + esc(status.since_last_chat_min != null ? status.since_last_chat_min + ' 分钟' : '—') + '</b></span>' +
              '</div>' +
            '</div>' +
            '<div class="card">' +
              '<div class="card-head"><div><h3>免打扰</h3><p class="small muted">此时段不主动发起联系</p></div>' +
                ui.switch(dndEnabled, 'data-pa="dnd_enabled"') + '</div>' +
              '<div class="form-grid">' +
                '<div class="field"><label>开始时间</label><input class="input" type="time" data-pa="dnd_start" value="' + esc(dndStart) + '"></div>' +
                '<div class="field"><label>结束时间</label><input class="input" type="time" data-pa="dnd_end" value="' + esc(dndEnd) + '"></div>' +
              '</div>' +
              '<div class="pa-meta" style="margin-top:12px">' +
                '<span>当前状态 <b id="pa-dnd-now" class="' + (isDnd(new Date().getHours()) ? 'gold' : 'green') + '">' +
                  (isDnd(new Date().getHours()) ? '免打扰中' : '未在免打扰时段') + '</b></span>' +
                '<span>时区 <b>' + esc((status.timezone === 'local' || !status.timezone) ? '系统本地（宿主机）' : status.timezone) + '</b></span>' +
              '</div>' +
              '<p class="small faint">免打扰时间保存后生效；表盘预览会标注该小时是否处于免打扰。</p>' +
            '</div>' +
          '</div>' +
          '<div class="card proactive-weights-card">' +
            '<div class="card-head"><div><h3>按小时权重</h3>' +
              '<p class="small muted">拖动柱子上下调整该小时权重（0-1），实时同步下方文本；保存前不会写入后端</p></div>' +
              '<div class="row"><button class="btn btn-ghost sm" data-act="weights-default">' + ui.icon('refresh') + '<span>恢复默认曲线</span></button>' +
                '<button class="btn btn-ghost sm" data-act="weights-flat">' + ui.icon('config') + '<span>拉平</span></button></div></div>' +
            '<div class="pa-bars" id="pa-bars">' + buildBars() + '</div>' +
            '<div class="pa-bars-hint small faint">按住柱子上下拖动 · 拖动时显示小时与数值</div>' +
            '<div class="field" style="margin-top:10px"><label>权重（逗号分隔，共 24 个，0-1）</label>' +
              '<textarea class="textarea mono" id="pa-weights-text" style="min-height:58px">' + esc(fmtWeightsText(weights)) + '</textarea>' +
            '</div>' +
          '</div>' +
          '<div class="card">' +
            '<div class="card-head"><div><h3>强度档位</h3><p class="small muted">点击档位会在本地切换整条权重曲线与间隔，保存后生效</p></div>' +
              '<span class="tag gold" id="pa-intensity-tag">' + esc(intensity || '—') + '</span></div>' +
            '<div class="pa-presets">' + PRESET_INFO.map(function (p) {
              return '<button type="button" class="pa-preset ' + (intensity === p.name ? 'active' : '') + '" data-act="pa-preset" data-preset="' + esc(p.name) + '">' +
                '<b>' + esc(p.name) + '</b>' +
                '<span class="small faint">间隔 ' + (p.interval != null ? p.interval + ' 分钟' : '自定义') + ' · 倍数 ' + p.factor + '</span>' +
                '<span class="tiny faint">' + esc(p.desc) + '</span></button>';
            }).join('') + '</div>' +
            '<div class="row wrap" style="margin-top:12px;gap:14px">' +
              '<div class="field" style="max-width:200px"><label>当前间隔（分钟）</label>' +
                '<input class="input" type="number" min="1" max="1440" data-pa="interval" value="' + esc(interval) + '"></div>' +
              '<div class="small faint" style="max-width:420px">选择「自定义」会保留当前权重，仅允许修改间隔；其他档位会套用对应预设曲线。</div>' +
            '</div>' +
          '</div>' +
          '<div class="grid cols-2">' +
            '<div class="card"><div class="card-head"><div><h3>问候窗口</h3>' +
              '<p class="small muted">在时间区间内优先使用早/午/晚问候</p></div>' +
              ui.switch(greetings.enabled, 'data-pa="greetings_enabled"') + '</div>' +
              '<div class="form-grid">' +
                '<div class="field"><label>早间</label><input class="input" data-pa="greeting_morning" value="' + esc(greetings.morning) + '"></div>' +
                '<div class="field"><label>午间</label><input class="input" data-pa="greeting_noon" value="' + esc(greetings.noon) + '"></div>' +
                '<div class="field span-2"><label>晚间</label><input class="input" data-pa="greeting_evening" value="' + esc(greetings.evening) + '"></div>' +
              '</div>' +
              '<p class="small faint">格式 HH:MM-HH:MM；随统一保存提交。</p>' +
            '</div>' +
            '<div class="card"><div class="card-head"><div><h3>私聊与群聊策略</h3>' +
              '<p class="small muted">随统一保存写入关系策略</p></div></div>' +
              '<div class="pa-rel-grid">' + relPanel('private', '私聊') + relPanel('group', '群聊') + '</div>' +
            '</div>' +
          '</div>' +
          '<div class="card proactive-foot">' +
            '<div><div class="cfg-block-title" style="margin:0">立即试探一次</div>' +
              '<p class="small muted">直接调用发送接口，不受未保存设置影响</p></div>' +
            '<span class="test-result muted" data-role="send-result"></span>' +
            '<button class="btn btn-primary sm" data-act="send-proactive">' + ui.icon('send') + '<span>立即试探一次</span></button>' +
          '</div>' +
          '<div class="pa-savebar">' +
            '<span class="pa-dirty-badge hidden" id="pa-dirty-2">有未保存的更改</span>' +
            '<span class="small faint">本地编辑 · 一次性提交</span>' +
            '<button class="btn btn-primary" data-act="save-proactive">' + ui.icon('save') + '<span>保存设置</span></button>' +
          '</div>';

        if (dirty) { document.querySelectorAll('#pa-dirty, #pa-dirty-2').forEach(function (el) { el.classList.remove('hidden'); }); }
        wire();
        drawDial();
        renderPreview();
      }

      function relPanel(kind, label) {
        var rel = relations[kind] || {};
        return '<div class="pa-rel-panel"><div class="cfg-block-title">' + esc(label) + '</div>' +
          '<div class="field"><label>回复概率（0-1）</label><input class="input" type="number" min="0" max="1" step="0.01" data-rel="' + kind + '.reply_probability" value="' + esc(rel.reply_probability != null ? rel.reply_probability : 0.5) + '"></div>' +
          '<div class="field-row"><span class="field-label">允许主动联系</span>' + ui.switch(!!rel.proactive, 'data-rel-switch="' + kind + '.proactive"') + '</div>' +
          '<div class="field"><label>语气</label><input class="input" data-rel="' + kind + '.tone" value="' + esc(rel.tone || '') + '"></div>' +
        '</div>';
      }

      function buildBars() {
        return weights.map(function (w, h) {
          var pct = Math.round(clamp01(w) * 100);
          return '<div class="pa-bar-col" data-hour="' + h + '" title="' + util.pad2(h) + ':00 · ' + pct + '%">' +
            '<div class="pa-bar" style="height:' + Math.max(6, pct) + '%;background:' + weightColor(w, 0.8) + '"></div>' +
            '<span class="pa-bar-hour">' + (h % 3 === 0 ? util.pad2(h) : '') + '</span></div>';
        }).join('');
      }

      function updateBar(h) {
        var col = root.querySelector('.pa-bar-col[data-hour="' + h + '"]');
        if (!col) return;
        var bar = col.querySelector('.pa-bar');
        var pct = Math.round(clamp01(weights[h]) * 100);
        bar.style.height = Math.max(6, pct) + '%';
        bar.style.background = weightColor(weights[h], 0.8);
        col.title = util.pad2(h) + ':00 · ' + pct + '%';
      }

      function syncWeightsUI() {
        var text = root.querySelector('#pa-weights-text');
        if (text) text.value = fmtWeightsText(weights);
        var bars = root.querySelector('#pa-bars');
        if (bars) bars.innerHTML = buildBars();
        var now = root.querySelector('#pa-weight-now');
        if (now) now.textContent = Number(weights[new Date().getHours()] || 0).toFixed(2);
        drawDial();
        renderPreview();
      }

      /* ---------- 表盘 ---------- */
      function dialMetrics() {
        var canvas = root.querySelector('#pa-dial');
        if (!canvas) return null;
        var box = canvas.parentElement.getBoundingClientRect();
        var W = box.width || 300, H = box.height || 260, size = Math.min(W, H);
        return { canvas: canvas, W: W, H: H, cx: W / 2, cy: H / 2, r: size * 0.34, lineW: size * 0.075, step: (Math.PI * 2) / 24 };
      }

      function drawDial() {
        var m = dialMetrics();
        if (!m) return;
        cancelAnimationFrame(raf);
        raf = requestAnimationFrame(function () {
          if (!m.canvas.isConnected) return;
          var canvas = m.canvas;
          var dpr = Math.min(window.devicePixelRatio || 1, 2);
          canvas.width = Math.floor(m.W * dpr);
          canvas.height = Math.floor(m.H * dpr);
          var ctx = canvas.getContext('2d');
          ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
          ctx.clearRect(0, 0, m.W, m.H);
          var nowHour = new Date().getHours();
          var light = isLightTheme();
          for (var i = 0; i < 24; i++) {
            var start = -Math.PI / 2 + i * m.step + m.step * 0.06;
            var end = start + m.step * 0.88;
            var w = clamp01(weights[i]);
            ctx.beginPath();
            ctx.arc(m.cx, m.cy, m.r, start, end);
            ctx.strokeStyle = (i === previewHour) ? (light ? 'rgba(17,24,39,0.92)' : 'rgba(255,255,255,0.95)') : weightColor(w, light ? 0.55 + w * 0.42 : 0.35 + w * 0.62);
            ctx.lineWidth = (i === previewHour) ? m.lineW + 4 : m.lineW;
            ctx.lineCap = 'butt';
            ctx.stroke();
            if (i === nowHour) {
              ctx.beginPath();
              ctx.arc(m.cx, m.cy, m.r, start - 0.02, end + 0.02);
              ctx.strokeStyle = light ? 'rgba(217,119,6,0.88)' : 'rgba(255,212,121,0.85)';
              ctx.lineWidth = m.lineW + 3;
              ctx.stroke();
            }
          }
          ctx.fillStyle = light ? 'rgba(17,24,39,0.58)' : 'rgba(200,214,245,0.6)';
          ctx.font = Math.max(10, m.W * 0.033) + 'px system-ui, "Microsoft YaHei"';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          [0, 6, 12, 18].forEach(function (h) {
            var ang = -Math.PI / 2 + h * m.step + m.step / 2;
            var lr = m.r + m.lineW * 0.95;
            ctx.fillText(util.pad2(h) + ':00', m.cx + Math.cos(ang) * lr, m.cy + Math.sin(ang) * lr);
          });
          ctx.fillStyle = light ? '#111827' : '#e8eeff';
          ctx.font = '600 ' + Math.max(13, m.W * 0.05) + 'px system-ui, "Microsoft YaHei"';
          ctx.fillText(enabled ? '全局默认已开启' : '全局默认未开启', m.cx, m.cy - m.W * 0.035);
          ctx.fillStyle = light ? 'rgba(109,40,217,0.92)' : 'rgba(183,155,255,0.9)';
          ctx.font = Math.max(11, m.W * 0.038) + 'px system-ui, "Microsoft YaHei"';
          ctx.fillText(intensity || '—', m.cx, m.cy + m.W * 0.02);
          ctx.fillStyle = light ? 'rgba(17,24,39,0.52)' : 'rgba(200,214,245,0.5)';
          ctx.font = Math.max(9, m.W * 0.03) + 'px system-ui, "Microsoft YaHei"';
          ctx.fillText('当前权重 ' + Number(weights[nowHour] || 0).toFixed(2), m.cx, m.cy + m.W * 0.07);
        });
      }

      function renderPreview() {
        var el = root.querySelector('#pa-preview');
        if (!el) return;
        if (previewHour < 0) { el.classList.add('hidden'); el.innerHTML = ''; return; }
        var nowHour = new Date().getHours();
        var w = clamp01(weights[previewHour]);
        el.classList.remove('hidden');
        el.innerHTML = '<div class="pa-preview-head"><b>' + util.pad2(previewHour) + ':00</b>' +
            '<span class="tag ' + (w >= 0.6 ? 'gold' : '') + '">权重 ' + w.toFixed(2) + '</span>' +
            '<button class="icon-btn sm" data-act="close-preview" title="取消预览">' + ui.icon('close') + '</button></div>' +
          '<div class="pa-preview-rows">' +
            '<span>' + (isDnd(previewHour) ? '<span class="tag red">免打扰时段</span>' : '<span class="tag green">可联系时段</span>') + '</span>' +
            '<span>' + (previewHour === nowHour ? '<span class="tag violet">当前时刻</span>' : '<span class="small faint">非当前时刻</span>') + '</span>' +
            '<span class="small faint">概率约 ' + Math.round(w * 100) + '%</span>' +
          '</div>';
      }

      function handleDialClick(e) {
        var m = dialMetrics();
        if (!m) return;
        var rect = m.canvas.getBoundingClientRect();
        var x = e.clientX - rect.left - m.cx;
        var y = e.clientY - rect.top - m.cy;
        var dist = Math.sqrt(x * x + y * y);
        if (dist < m.r - m.lineW || dist > m.r + m.lineW) {
          previewHour = -1;
          drawDial();
          renderPreview();
          return;
        }
        var ang = Math.atan2(y, x); // -PI..PI，0 在正右方
        var rel = ang + Math.PI / 2;
        if (rel < 0) rel += Math.PI * 2;
        var idx = Math.floor(rel / m.step) % 24;
        previewHour = (previewHour === idx) ? -1 : idx;
        drawDial();
        renderPreview();
      }

      /* ---------- 权重拖动 ---------- */
      function barsRect() {
        var bars = root.querySelector('#pa-bars');
        return bars ? bars.getBoundingClientRect() : null;
      }
      function weightFromY(y) {
        var rect = barsRect();
        if (!rect || !rect.height) return 0;
        return round2((rect.bottom - 4 - y) / (rect.height - 8));
      }
      function hourFromX(x) {
        var rect = barsRect();
        if (!rect) return 0;
        var h = Math.floor(((x - rect.left) / rect.width) * 24);
        return Math.max(0, Math.min(23, h));
      }
      function showDragTip(e, h, w) {
        var tip = root.querySelector('#pa-drag-tip');
        if (!tip) {
          tip = document.createElement('div');
          tip.id = 'pa-drag-tip';
          tip.className = 'pa-drag-tip';
          document.body.appendChild(tip);
        }
        tip.textContent = util.pad2(h) + ':00 · ' + w.toFixed(2);
        tip.style.left = (e.clientX + 14) + 'px';
        tip.style.top = (e.clientY - 30) + 'px';
        tip.classList.remove('hidden');
      }
      function hideDragTip() {
        var tip = document.getElementById('pa-drag-tip');
        if (tip) tip.classList.add('hidden');
      }
      function applyDrag(e) {
        var h = hourFromX(e.clientX);
        var w = weightFromY(e.clientY);
        if (h < 0) return;
        weights[h] = w;
        updateBar(h);
        var text = root.querySelector('#pa-weights-text');
        if (text) text.value = fmtWeightsText(weights);
        var now = root.querySelector('#pa-weight-now');
        if (now) now.textContent = Number(weights[new Date().getHours()] || 0).toFixed(2);
        drawDial();
        if (previewHour === h) renderPreview();
        showDragTip(e, h, w);
        markDirty();
      }
      function onDragMove(e) { applyDrag(e); }
      function onDragUp() {
        window.removeEventListener('pointermove', onDragMove);
        window.removeEventListener('pointerup', onDragUp);
        hideDragTip();
        dragIndex = -1;
      }
      function beginDrag(e) {
        if (e.button != null && e.button !== 0) return;
        var col = e.target.closest && e.target.closest('.pa-bar-col');
        if (!col) return;
        e.preventDefault();
        dragIndex = Number(col.getAttribute('data-hour'));
        applyDrag(e);
        window.addEventListener('pointermove', onDragMove);
        window.addEventListener('pointerup', onDragUp);
      }

      function applyPreset(name) {
        intensity = name;
        if (name !== '自定义') {
          var pw = presetWeights[name];
          if (Array.isArray(pw) && pw.length === 24) weights = pw.map(round2);
        }
        var info = PRESET_INFO.filter(function (p) { return p.name === name; })[0];
        if (info && info.interval != null) interval = info.interval;
        markDirty();
        syncWeightsUI();
        render();
      }

      function collectState() {
        return {
          enabled: enabled,
          auto: auto,
          dnd_enabled: dndEnabled,
          dnd_start: dndStart,
          dnd_end: dndEnd,
          weights: weights.map(round2),
          intensity: intensity,
          contact_interval_minutes: interval,
          post_chat_wait_minutes: Number(status.post_chat_wait_minutes) || 15,
          greetings: greetings
        };
      }

      function saveAll(btn) {
        var text = root.querySelector('#pa-weights-text');
        if (text) {
          var parsed = parseWeights(text.value);
          if (!parsed) { ui.err('权重需要 24 个 0-1 的数字，用逗号分隔'); return; }
          weights = parsed;
        }
        var payload = {
          action: 'save',
          patch: collectState(),
          relations: { private: relations.private, group: relations.group }
        };
        btn.disabled = true;
        api.post('/api/proactive', payload).then(function (res) {
          if (res.status) status = res.status;
          if (res.relations) relations = res.relations;
          initFromStatus();
          clearDirty();
          ui.ok('已保存');
          render();
        }).catch(function (e) { ui.fail(e, '保存失败'); })
          .then(function () { btn.disabled = false; });
      }

      function sendNow(btn) {
        btn.disabled = true;
        var out = root.querySelector('[data-role="send-result"]');
        if (out) { out.className = 'test-result busy'; out.textContent = '正在试探…'; }
        api.post('/api/proactive', { action: 'send' }).then(function (res) {
          var item = res.item || {};
          var msg = item.text ? '已写入 outbox：' + item.text : '已进入 outbox';
          if (out) { out.className = 'test-result ok'; out.textContent = msg; }
          ui.ok('已试探一次，内容进入 outbox');
        }).catch(function (e) {
          if (out) { out.className = 'test-result err'; out.textContent = e.message || '失败'; }
          ui.fail(e, '试探失败');
        }).then(function () { btn.disabled = false; });
      }

      function wire() {
        // 普通开关 / 时间 / 问候 / 间隔
        root.querySelectorAll('[data-pa]').forEach(function (el) {
          if (el.getAttribute('data-pa') === 'interval') return;
          el.addEventListener(el.type === 'checkbox' || el.type === 'time' ? 'change' : 'input', function () {
            var key = el.getAttribute('data-pa');
            if (key === 'enabled') enabled = el.checked;
            else if (key === 'auto') auto = el.checked;
            else if (key === 'dnd_enabled') { dndEnabled = el.checked; var d = root.querySelector('#pa-dnd-now'); if (d) { d.textContent = isDnd(new Date().getHours()) ? '免打扰中' : '未在免打扰时段'; d.className = isDnd(new Date().getHours()) ? 'gold' : 'green'; } drawDial(); renderPreview(); }
            else if (key === 'dnd_start') dndStart = el.value;
            else if (key === 'dnd_end') dndEnd = el.value;
            else if (key === 'greetings_enabled') greetings.enabled = el.checked;
            else if (key === 'greeting_morning') greetings.morning = el.value;
            else if (key === 'greeting_noon') greetings.noon = el.value;
            else if (key === 'greeting_evening') greetings.evening = el.value;
            markDirty();
          });
        });
        root.querySelectorAll('[data-pa="interval"]').forEach(function (el) {
          el.addEventListener('input', function () {
            interval = Math.max(1, Math.min(1440, Number(el.value) || 1));
            markDirty();
          });
        });
        root.querySelectorAll('[data-rel]').forEach(function (el) {
          el.addEventListener(el.type === 'number' ? 'input' : 'input', function () {
            var parts = el.getAttribute('data-rel').split('.');
            relations[parts[0]][parts[1]] = el.type === 'number' ? Number(el.value) || 0 : el.value;
            markDirty();
          });
        });
        root.querySelectorAll('[data-rel-switch]').forEach(function (el) {
          el.addEventListener('change', function () {
            var parts = el.getAttribute('data-rel-switch').split('.');
            relations[parts[0]][parts[1]] = el.checked;
            markDirty();
          });
        });
        // 权重文本
        var text = root.querySelector('#pa-weights-text');
        if (text) {
          text.addEventListener('input', function () {
            var parsed = parseWeights(text.value);
            if (!parsed) return;
            weights = parsed;
            var bars = root.querySelector('#pa-bars');
            if (bars) bars.innerHTML = buildBars();
            var now = root.querySelector('#pa-weight-now');
            if (now) now.textContent = Number(weights[new Date().getHours()] || 0).toFixed(2);
            drawDial();
            if (previewHour >= 0) renderPreview();
            markDirty();
          });
        }
        // 拖动权重
        var barsEl = root.querySelector('#pa-bars');
        if (barsEl) {
          barsEl.addEventListener('pointerdown', beginDrag);
          barsEl.addEventListener('pointermove', function (e) {
            if (dragIndex < 0) return;
          });
        }
        // 表盘点击
        var dial = root.querySelector('#pa-dial');
        if (dial) dial.addEventListener('pointerdown', handleDialClick);
        drawDial();
        renderPreview();
      }

      function bind() {
        ui.bind(root, {
          'save-proactive': function (btn) { saveAll(btn); },
          'send-proactive': function (btn) { sendNow(btn); },
          'close-preview': function () { previewHour = -1; drawDial(); renderPreview(); },
          'weights-default': function () {
            weights = (presetWeights['均衡'] || DEFAULT_WEIGHTS).slice().map(round2);
            syncWeightsUI();
            markDirty();
            ui.info('已恢复均衡曲线，保存后生效');
          },
          'weights-flat': function () {
            var avg = weights.reduce(function (a, b) { return a + (Number(b) || 0); }, 0) / 24;
            weights = weights.map(function () { return round2(avg); });
            syncWeightsUI();
            markDirty();
            ui.info('已拉平为 ' + round2(avg).toFixed(2) + '，保存后生效');
          },
          'pa-preset': function (btn) { applyPreset(btn.getAttribute('data-preset')); }
        });
      }

      function onBeforeUnload(e) {
        if (!dirty) return;
        e.preventDefault();
        e.returnValue = '有未保存的主动联系设置';
        return e.returnValue;
      }
      window.addEventListener('beforeunload', onBeforeUnload);

      load().then(function () {
        bind();
        if (window.ResizeObserver) {
          ro = new ResizeObserver(function () { drawDial(); });
          var wrap = root.querySelector('.proactive-dial-wrap');
          if (wrap) ro.observe(wrap);
        }
      }).catch(function (e) {
        ui.fail(e, '主动联系配置加载失败');
        root.innerHTML = ui.head('主动与联系', '') + ui.empty('暂时无法读取主动联系配置', '请确认后端服务已启动');
      });

      return function () {
        cancelAnimationFrame(raf);
        if (ro) ro.disconnect();
        hideDragTip();
        window.removeEventListener('beforeunload', onBeforeUnload);
        window.removeEventListener('pointermove', onDragMove);
        window.removeEventListener('pointerup', onDragUp);
      };
    }
  });
})();
