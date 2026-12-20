/* ============================================================
   pages_dashboard.js — 概览 / 模型 / 接入 / 插件 / 配置 / 日志
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var api = CDL.api, ui = CDL.ui, util = CDL.util, charts = CDL.charts;
  var esc = util.esc;

  /* ======================================================================
     概览
     ====================================================================== */
  var FALLBACK_OVERVIEW = {
    ok: true,
    system: { cpu: 12.3, mem: 48.1, mem_used: 7.8, mem_total: 16, gpu: null, gpu_name: '', disk_free: 123.4 },
    metrics: {
      total_calls: 382, total_tokens: 1284630, uptime: 93650, failures: 2,
      models: [
        { id: 'chat_main', name: 'DeepSeek Chat', kind: 'chat', calls: 236, tokens: 862400, latency: 1.2, fail: 1 },
        { id: 'semantic_fast', name: 'Qwen Turbo', kind: 'semantic', calls: 88, tokens: 241800, latency: 0.6, fail: 0 },
        { id: 'vision_main', name: 'Vision Pro', kind: 'image', calls: 34, tokens: 120300, latency: 2.8, fail: 1 },
        { id: 'embed_small', name: 'Embedding Small', kind: 'semantic', calls: 18, tokens: 42100, latency: 0.2, fail: 0 },
        { id: 'rerank_main', name: 'Rerank Light', kind: 'rerank', calls: 6, tokens: 38000, latency: 0.3, fail: 0 }
      ]
    },
    state: { energy: 78.2, hunger: 31.5, emotion: '平静', emotion_color: '#8fb8ff', sleeping: false },
    version: '1.0.0', server_time: ''
  };

  var FALLBACK_HISTORY = {
    ok: true,
    hourly: [
      { t: 1, calls: 8 }, { t: 2, calls: 14 }, { t: 3, calls: 11 }, { t: 4, calls: 19 },
      { t: 5, calls: 26 }, { t: 6, calls: 22 }, { t: 7, calls: 31 }, { t: 8, calls: 27 },
      { t: 9, calls: 38 }, { t: 10, calls: 33 }, { t: 11, calls: 45 }, { t: 12, calls: 41 }
    ],
    system: []
  };

  function hourLabelsFrom(series) {
    var now = new Date();
    return series.map(function (s, i) {
      var d = s && s.t ? new Date(Number(s.t) * (Number(s.t) < 1e12 ? 1000 : 1)) : null;
      if (d && !isNaN(d.getTime())) return util.pad2(d.getHours()) + ':00';
      var h = (now.getHours() - (series.length - 1 - i) + 24) % 24;
      return util.pad2(h) + ':00';
    });
  }

  CDL.register('overview', {
    title: '概览',
    desc: '一眼看清核心指标、模型调用与生命状态。',
    mount: function (root) {
      root.innerHTML = ui.head('概览', '一眼看清核心指标、模型调用与生命状态。',
        '<button class="btn btn-ghost sm" id="ov-refresh">' + ui.icon('refresh') + '<span>刷新</span></button>') +
        '<div id="ov-body"><div class="page-loading"><span class="spinner"></span>正在读取运行数据…</div></div>';

      var chart = null;
      var data = null;
      var history = null;
      var selectedModel = null;
      var uptimeTimer = 0;
      var uptimeBase = 0;
      var uptimeAt = 0;

      function fmtUptimeTick(sec) {
        sec = Math.max(0, Math.floor(Number(sec) || 0));
        var d = Math.floor(sec / 86400);
        var h = Math.floor((sec % 86400) / 3600);
        var m = Math.floor((sec % 3600) / 60);
        var s = sec % 60;
        var parts = [];
        if (d > 0) parts.push(d + ' 天');
        parts.push(h + ' 小时');
        parts.push(m + ' 分');
        parts.push(s + ' 秒');
        return parts.join(' ');
      }

      function stopUptime() {
        if (uptimeTimer) { clearInterval(uptimeTimer); uptimeTimer = 0; }
      }

      function startUptime(sec) {
        stopUptime();
        uptimeBase = Number(sec) || 0;
        uptimeAt = Date.now();
        var el = root.querySelector('#ov-uptime');
        function tick() {
          var target = root.querySelector('#ov-uptime');
          if (!target) { stopUptime(); return; }
          var elapsed = (Date.now() - uptimeAt) / 1000;
          target.textContent = fmtUptimeTick(uptimeBase + elapsed);
        }
        tick();
        uptimeTimer = setInterval(tick, 1000);
      }

      function renderBody() {
        var sys = data.system || {};
        var metrics = data.metrics || {};
        var models = metrics.models || [];
        var totalCalls = Number(metrics.total_calls) || models.reduce(function (a, m) { return a + (Number(m.calls) || 0); }, 0);
        if (!selectedModel && models.length) {
          selectedModel = models.slice().sort(function (a, b) { return (b.calls || 0) - (a.calls || 0); })[0].id;
        }
        var gpu = sys.gpu;
        var gpuPct = gpu == null ? 0 : util.clamp(Number(gpu), 0, 100);
        var memTotal = Number(sys.mem_total) || 0;
        var memUsed = Number(sys.mem_used) || 0;

        var metricCards =
          '<div class="card metric-card">' +
            charts.ring(sys.cpu, '#8fb8ff', (Number(sys.cpu) || 0).toFixed(1) + '%', 'CPU') +
            '<div class="metric-info"><span class="metric-label">CPU</span>' +
              '<div class="metric-value">' + (sys.cpu == null ? '—' : util.fmtPct(sys.cpu)) + '</div>' +
              '<span class="metric-sub">' + (sys.disk_free != null ? '磁盘可用 ' + sys.disk_free + ' GB' : '处理器占用') + '</span>' +
            '</div>' +
          '</div>' +
          '<div class="card metric-card">' +
            charts.ring(gpuPct, '#b79bff', gpu == null ? '—' : gpuPct.toFixed(1) + '%', 'GPU') +
            '<div class="metric-info"><span class="metric-label">GPU</span>' +
              '<div class="metric-value">' + (gpu == null ? '未检测到' : util.fmtPct(gpu)) + '</div>' +
              '<span class="metric-sub">' + esc(sys.gpu_name || (gpu == null ? '无可用显卡' : '图形处理器')) + '</span>' +
            '</div>' +
          '</div>' +
          '<div class="card metric-card">' +
            charts.ring(sys.mem, '#7fe0b0', (Number(sys.mem) || 0).toFixed(1) + '%', 'MEM') +
            '<div class="metric-info"><span class="metric-label">内存</span>' +
              '<div class="metric-value">' + (sys.mem == null ? '—' : util.fmtPct(sys.mem)) + '</div>' +
              '<span class="metric-sub">' + (memTotal ? memUsed + ' / ' + memTotal + ' GB' : '系统内存占用') + '</span>' +
            '</div>' +
          '</div>';

        var options = models.length
          ? models.map(function (m) {
            return '<option value="' + esc(m.id) + '"' + (m.id === selectedModel ? ' selected' : '') + '>' +
              esc(m.name || m.id) + ' · ' + util.num(m.calls || 0) + ' 次</option>';
          }).join('')
          : '<option value="">全部模型</option>';

        root.querySelector('#ov-body').innerHTML =
          '<section class="metric-grid">' + metricCards + '</section>' +
          '<section class="overview-mid">' +
            '<div class="card chart-card">' +
              '<div class="card-head"><div><h3>模型调用量</h3><p class="small muted">近 12 小时调用次数 · 可切换模型</p></div>' +
                '<select class="select select-sm" id="ov-model" style="width:180px">' + options + '</select></div>' +
              '<div class="chart-box"><canvas id="ov-bars"></canvas></div>' +
            '</div>' +
            '<div class="overview-side">' +
              '<div class="card stat-card">' +
                '<div><div class="card-head" style="margin-bottom:0"><h3>服务运行时长</h3><span class="tag green">稳定</span></div>' +
                '<div class="stat-big" id="ov-uptime">' + fmtUptimeTick(metrics.uptime) + '</div></div>' +
                charts.miniBars((history.hourly || []).map(function (h) { return h.calls || 0; }), 22) +
                '<div class="stat-foot"><span>失败请求</span><b class="' + (metrics.failures ? 'red' : 'muted') + '">' + util.num(metrics.failures || 0) + ' 次</b></div>' +
              '</div>' +
              '<div class="card stat-card">' +
                '<div><div class="card-head" style="margin-bottom:0"><h3>总模型调用量（tokens）</h3><span class="tag gold">累计</span></div>' +
                '<div class="stat-big">' + util.fmtTokens(metrics.total_tokens) + '<small>tokens</small></div></div>' +
                '<div class="stat-foot"><span>调用 ' + util.num(totalCalls) + ' 次</span><span>均值 ' + (totalCalls ? Math.round((Number(metrics.total_tokens) || 0) / totalCalls).toLocaleString('zh-CN') : '—') + ' / 次</span></div>' +
              '</div>' +
            '</div>' +
          '</section>';

        if (chart) chart.destroy();
        var canvas = root.querySelector('#ov-bars');
        chart = charts.bar(canvas, buildSeries(), {});
        startUptime(metrics.uptime);
        root.querySelector('#ov-model').addEventListener('change', function (e) {
          selectedModel = e.target.value || null;
          chart.setData(buildSeries());
        });
      }

      function buildSeries() {
        var hourly = (history.hourly || []);
        var models = (data.metrics || {}).models || [];
        var total = models.reduce(function (a, m) { return a + (Number(m.calls) || 0); }, 0);
        var model = null;
        for (var i = 0; i < models.length; i++) if (models[i].id === selectedModel) model = models[i];
        var share = 1;
        if (model && total > 0) share = (Number(model.calls) || 0) / total;
        if (!hourly.length) {
          hourly = [];
          for (var h = 0; h < 12; h++) hourly.push({ t: 0, calls: 0 });
        }
        var list = hourly.slice(-12);
        var labels = hourLabelsFrom(list);
        return list.map(function (s, idx) {
          var v = Number(s.calls != null ? s.calls : s.tokens) || 0;
          if (!v && model) v = Math.round((Number(model.calls) || 0) * (0.5 + (idx / 12)) * 0.12);
          return { label: labels[idx], value: Math.round(v * share) };
        });
      }

      async function load() {
        data = await api.soft('/api/overview', FALLBACK_OVERVIEW);
        history = await api.soft('/api/metrics/history', FALLBACK_HISTORY, { minutes: 120 });
        renderBody();
      }

      load().catch(function (e) {
        ui.fail(e, '概览加载失败');
        root.querySelector('#ov-body').innerHTML = ui.empty('暂时无法读取数据', '请确认后端服务已启动');
      });

      var refreshBtn = root.querySelector('#ov-refresh');
      refreshBtn && refreshBtn.addEventListener('click', function () {
        refreshBtn.disabled = true;
        load().then(function () { ui.ok('已刷新'); }).catch(function (e) { ui.fail(e); })
          .then(function () { refreshBtn.disabled = false; });
      });

      return function () {
        stopUptime();
        if (chart) { chart.destroy(); chart = null; }
      };
    }
  });

  /* ======================================================================
     模型
     ====================================================================== */
  var MODEL_KINDS = [
    { key: 'chat', name: '聊天' },
    { key: 'voice', name: '语音' },
    { key: 'image', name: '图像' },
    { key: 'semantic', name: '语义' },
    { key: 'embedding', name: '嵌入' },
    { key: 'rerank', name: '重排序' }
  ];

  var FALLBACK_MODELS = {
    ok: true,
    groups: {
      chat: [
        { id: 'chat_main', name: 'DeepSeek Chat', base_url: 'https://api.deepseek.com/v1', api_key: '••••', model: 'deepseek-chat', temperature: 0.8, max_tokens: 2048, enabled: true },
        { id: 'chat_local', name: '本地 Ollama', base_url: 'http://127.0.0.1:11434/v1', api_key: '', model: 'qwen2.5:7b', temperature: 0.7, max_tokens: 1024, enabled: false }
      ],
      voice: [
        { id: 'voice_main', name: 'OpenAI TTS', base_url: 'https://api.openai.com/v1', api_key: '••••', model: 'tts-1', voice: 'alloy', temperature: 0, max_tokens: 0, enabled: true }
      ],
      image: [
        { id: 'vision_main', name: 'Vision Pro', base_url: 'https://api.example.com/v1', api_key: '', model: 'vision-1', temperature: 1, max_tokens: 0, enabled: true }
      ],
      semantic: [
        { id: 'semantic_main', name: 'Semantic Judge', base_url: 'https://api.deepseek.com/v1', api_key: '••••', model: 'deepseek-chat', temperature: 0.3, max_tokens: 2048, enabled: true }
      ],
      embedding: [
        { id: 'embed_small', name: 'Embedding Small', base_url: 'https://api.example.com/v1', api_key: '', model: 'text-embedding-3-small', temperature: 0, max_tokens: 0, enabled: true }
      ],
      rerank: [
        { id: 'rerank_main', name: 'Rerank Light', base_url: 'http://127.0.0.1:8765/v1', api_key: '', model: 'bge-reranker', temperature: 0, max_tokens: 0, enabled: true }
      ]
    }
  };

  function modelCard(m, kind) {
    var kindLabel = (MODEL_KINDS.filter(function (k) { return k.key === kind; })[0] || {}).name || kind;
    return '<div class="card model-card" data-mid="' + esc(m.id) + '">' +
      '<div class="model-head row between">' +
        '<div class="model-title"><span class="dot ' + (m.enabled ? 'on' : 'off') + '"></span>' +
          '<strong>' + esc(m.name || m.id) + '</strong>' +
          '<span class="tag">' + esc(kindLabel) + '</span>' +
          '<span class="small faint mono">' + esc(m.model || '') + '</span></div>' +
        '<div class="row">' + ui.switch(!!m.enabled, 'data-field="enabled"') + '</div>' +
      '</div>' +
      '<div class="form-grid">' +
        ui.field('名称', '<input class="input" data-field="name" value="' + esc(m.name) + '">') +
        ui.field('接口地址', '<input class="input" data-field="base_url" value="' + esc(m.base_url) + '" placeholder="https://...">') +
        ui.field('密钥', '<input class="input" type="password" data-field="api_key" value="' + esc(m.api_key) + '" placeholder="sk-...">') +
        ui.field('模型名', '<input class="input" data-field="model" value="' + esc(m.model) + '">') +
        (kind === 'voice' ? ui.field('音色', '<input class="input" data-field="voice" value="' + esc(m.voice || 'alloy') + '" placeholder="alloy">') : '') +
        ui.field('温度', '<input class="input" type="number" step="0.1" min="0" max="2" data-field="temperature" value="' + esc(m.temperature != null ? m.temperature : 0.7) + '">') +
        ui.field('最大 token', '<input class="input" type="number" step="64" min="0" data-field="max_tokens" value="' + esc(m.max_tokens != null ? m.max_tokens : 2048) + '">') +
      '</div>' +
      '<div class="model-foot row">' +
        '<span class="test-result muted" data-role="test"></span><span class="spacer"></span>' +
        '<button class="btn btn-ghost sm" data-act="test-model">' + ui.icon('plug') + '<span>测试连接</span></button>' +
        '<button class="btn btn-ghost sm" data-act="save-model">' + ui.icon('save') + '<span>保存</span></button>' +
        '<button class="btn btn-danger sm" data-act="delete-model">' + ui.icon('trash') + '<span>删除</span></button>' +
      '</div>' +
    '</div>';
  }

  CDL.register('models', {
    title: '模型',
    desc: '按用途管理模型接入：聊天、语音、图像、语义、嵌入与重排序。',
    mount: function (root) {
      var groups = null;
      var kind = 'chat';

      function all() {
        return (groups && groups.groups) || {};
      }

      function render() {
        var g = all();
        var list = g[kind] || [];
        var tabs = MODEL_KINDS.map(function (k) {
          var count = (g[k.key] || []).length;
          return '<button class="tab ' + (k.key === kind ? 'active' : '') + '" data-kind="' + k.key + '">' +
            esc(k.name) + (count ? ' <span class="small faint">' + count + '</span>' : '') + '</button>';
        }).join('');
        var cards = list.length
          ? list.map(function (m) { return modelCard(m, kind); }).join('')
          : '<div class="card flat">' + ui.empty('该分类还没有模型', '点击右上角「新增模型」添加一个。') + '</div>';

        root.innerHTML = ui.head('模型', '按用途管理模型接入：聊天、语音、图像、语义、嵌入与重排序。') +
          '<div class="tabs" id="model-tabs">' + tabs + '</div>' +
          '<div class="row between" style="margin-bottom:14px"><span class="small muted">' +
            '共 ' + list.length + ' 个模型 · 密钥仅保存在本地服务</span>' +
            '<button class="btn btn-primary sm" data-act="add-model">' + ui.icon('plus') + '<span>新增模型</span></button></div>' +
          '<div class="model-list" id="model-list">' + cards + '</div>';

        root.querySelector('#model-tabs').addEventListener('click', function (e) {
          var btn = e.target.closest('[data-kind]');
          if (!btn) return;
          kind = btn.getAttribute('data-kind');
          render();
        });
      }

      function cardOf(el) {
        return el.closest('.model-card');
      }
      function collectModel(card) {
        var m = {
          name: ui.fieldVal(card, 'name'),
          base_url: ui.fieldVal(card, 'base_url'),
          api_key: ui.fieldVal(card, 'api_key'),
          model: ui.fieldVal(card, 'model'),
          temperature: Number(ui.fieldVal(card, 'temperature')) || 0,
          max_tokens: Number(ui.fieldVal(card, 'max_tokens')) || 0,
          enabled: !!ui.fieldVal(card, 'enabled')
        };
        if (kind === 'voice') m.voice = ui.fieldVal(card, 'voice') || 'alloy';
        return m;
      }

      function bind() {
        ui.bind(root, {
          'add-model': function () {
            openAddModel();
          },
          'test-model': function (btn) {
            var card = cardOf(btn);
            var id = card.getAttribute('data-mid');
            var out = card.querySelector('[data-role="test"]');
            out.className = 'test-result busy';
            out.textContent = '正在测试连接…';
            btn.disabled = true;
            var testModel = collectModel(card);
            testModel.id = id;
            api.post('/api/models', { action: 'test', kind: kind, id: id, model: testModel })
              .then(function (res) {
                var t = res.test || res;
                out.className = 'test-result ' + (t.ok ? 'ok' : 'err');
                out.textContent = (t.ok ? '连接正常' : '连接失败') + (t.latency != null ? ' · ' + Number(t.latency).toFixed(2) + 's' : '') + (t.msg ? ' · ' + t.msg : '');
                t.ok ? ui.ok('连接正常') : ui.err(t.msg || '连接失败');
              })
              .catch(function (e) {
                out.className = 'test-result err';
                out.textContent = '连接失败：' + (e.message || '未知错误');
                ui.fail(e, '测试连接失败');
              })
              .then(function () { btn.disabled = false; });
          },
          'save-model': function (btn) {
            var card = cardOf(btn);
            var id = card.getAttribute('data-mid');
            var model = collectModel(card);
            model.id = id;
            btn.disabled = true;
            api.post('/api/models', { action: 'update', kind: kind, id: id, model: model })
              .then(function (res) {
                if (res.groups) groups = res;
                ui.ok('已保存模型配置');
                render();
              })
              .catch(function (e) { ui.fail(e, '保存失败'); })
              .then(function () { btn.disabled = false; });
          },
          'delete-model': function (btn) {
            var card = cardOf(btn);
            var id = card.getAttribute('data-mid');
            var name = (card.querySelector('[data-field="name"]') || {}).value || id;
            ui.confirm('删除模型', '确定删除「' + name + '」吗？删除后需要重新添加。', function () {
              return api.post('/api/models', { action: 'delete', kind: kind, id: id }).then(function (res) {
                if (res.groups) groups = res;
                ui.ok('已删除');
                render();
              }).catch(function (e) { ui.fail(e, '删除失败'); return false; });
            }, true);
          }
        });
      }

      function openAddModel() {
        ui.openModal({
          title: '新增模型 · ' + (MODEL_KINDS.filter(function (k) { return k.key === kind; })[0] || {}).name,
          okText: '添加',
          body: '<div class="form-grid">' +
            ui.field('名称', '<input class="input" data-field="name" placeholder="例如 DeepSeek Chat">') +
            ui.field('接口地址', '<input class="input" data-field="base_url" placeholder="https://api.example.com/v1">') +
            ui.field('密钥', '<input class="input" type="password" data-field="api_key" placeholder="sk-...">') +
            ui.field('模型名', '<input class="input" data-field="model" placeholder="model-id">') +
            (kind === 'voice' ? ui.field('音色', '<input class="input" data-field="voice" value="alloy" placeholder="alloy">') : '') +
            ui.field('温度', '<input class="input" type="number" step="0.1" min="0" max="2" data-field="temperature" value="0.7">') +
            ui.field('最大 token', '<input class="input" type="number" data-field="max_tokens" value="2048">') +
            '<div class="field span-2">' + ui.switch(true, 'data-field="enabled"', '创建后启用') + '</div>' +
          '</div>',
          onOk: function (modal) {
            var model = collectModel(modal);
            if (!model.name) { ui.err('请填写模型名称'); return false; }
            model.id = util.uid('m');
            return api.post('/api/models', { action: 'add', kind: kind, id: model.id, model: model }).then(function (res) {
              if (res.groups) groups = res;
              ui.ok('已添加模型');
              render();
            });
          }
        });
      }

      api.soft('/api/models', FALLBACK_MODELS).then(function (res) {
        groups = res;
        render();
        bind();
      }).catch(function (e) {
        ui.fail(e, '模型列表加载失败');
      });
    }
  });


  /* ======================================================================
     插件
     ====================================================================== */
  var FALLBACK_PLUGINS = {
    ok: true,
    plugins: [
      { name: 'mood_echo', version: '1.0.3', description: '让回复带上当前情绪色彩，并在长时间对话后自然回落。', enabled: true, hooks: ['on_msg', 'on_reply'], loaded: true },
      { name: 'dream_journal', version: '0.9.1', description: '夜间睡眠时生成梦境片段，次日写入日记。', enabled: true, hooks: ['on_sleep', 'on_wake'], loaded: true },
      { name: 'sticker_kit', version: '1.2.0', description: '按概率自动插入表情包，阈值由产出规则控制。', enabled: false, hooks: ['on_reply'], loaded: false },
      { name: 'weather_sync', version: '1.0.0', description: '从和风天气拉取实时天气，同步虚拟环境。', enabled: false, hooks: ['on_env_tick'], loaded: false }
    ]
  };

  CDL.register('plugins', {
    title: '插件',
    desc: '用插件扩展数字生命的能力，启停即时生效。',
    mount: function (root) {
      var list = [];

      function render() {
        root.innerHTML = ui.head('插件', '用插件扩展数字生命的能力，启停即时生效。',
          '<button class="btn btn-primary" data-act="open-install">' + ui.icon('plus') + '<span>添加插件</span></button>') +
          '<div class="row between" style="margin-bottom:14px"><span class="small muted">共 ' + list.length +
            ' 个插件 · 已启用 ' + list.filter(function (p) { return p.enabled; }).length + ' 个</span>' +
          '<button class="btn btn-ghost sm" data-act="reload-all">' + ui.icon('refresh') + '<span>全部重载</span></button></div>' +
          '<div class="plugin-grid">' + list.map(function (p) {
            return '<div class="card plugin-card ' + (p.enabled ? '' : 'disabled') + '" data-name="' + esc(p.name) + '">' +
              '<div class="plugin-head"><div><div class="plugin-name">' + esc(p.name) + '</div>' +
                '<div class="small faint mono">v' + esc(p.version || '1.0') + (p.loaded ? ' · 已加载' : ' · 未加载') + '</div></div>' +
                '<span class="dot ' + (p.enabled ? 'on' : 'off') + '"></span></div>' +
              '<div class="plugin-desc">' + esc(p.description || '暂无描述') + '</div>' +
              '<div class="plugin-hooks">' + (p.hooks || []).map(function (h) { return ui.badge(h, 'violet'); }).join('') + '</div>' +
              '<div class="plugin-foot">' + ui.switch(!!p.enabled, 'data-field="enabled"', p.enabled ? '已启用' : '已停用') +
                '<div class="row gap-6">' +
                  '<button class="btn btn-ghost sm" data-act="reload-plugin">' + ui.icon('refresh') + '<span>重载</span></button>' +
                  '<button class="btn btn-ghost sm" data-act="toggle-plugin">' + ui.icon('plug') + '<span>' + (p.enabled ? '停用' : '启用') + '</span></button>' +
                '</div></div>' +
            '</div>';
          }).join('') + '</div>';
      }

      /* ---------------- 添加插件（拖拽安装） ---------------- */
      function openInstall() {
        var selected = null;
        var modal = ui.openModal({
          title: '添加插件',
          okText: '安装',
          body: '<div class="plugin-install">' +
            '<div class="plugin-drop" id="plugin-drop">' +
              '<div class="plugin-drop-icon">' + ui.icon('upload') + '</div>' +
              '<strong>把 .py 插件拖到这里</strong>' +
              '<span class="small faint">或</span>' +
              '<button type="button" class="btn btn-ghost sm" id="plugin-choose">' + ui.icon('upload') + '<span>从电脑选择</span></button>' +
              '<input type="file" id="plugin-file-input" accept=".py" hidden>' +
              '<span class="tiny faint">仅支持单个 .py 文件 · ≤512KB</span>' +
            '</div>' +
            '<div class="plugin-file hidden" id="plugin-file">' +
              '<div class="plugin-file-head"><b id="plugin-file-name"></b><span id="plugin-file-size" class="small faint"></span>' +
                '<button type="button" class="btn btn-ghost sm" id="plugin-file-clear">重新选择</button></div>' +
              '<pre class="plugin-preview" id="plugin-preview"></pre>' +
            '</div>' +
            '<div class="plugin-install-error hidden" id="plugin-error"></div>' +
            '<div class="plugin-install-opts">' + ui.switch(true, 'id="plugin-enable"', '安装后立即启用') + '</div>' +
            '<div class="plugin-install-note">' +
              '<b>安装说明</b>' +
              '目前只支持单个 .py 文件（不支持 zip）；文件大小 ≤512KB；' +
              '必须包含 <code class="mono">PLUGIN = {...}</code> 元信息；同名安装会先备份旧文件。' +
            '</div>' +
          '</div>',
          onOk: function () {
            if (!selected) { ui.err('请先选择 .py 插件文件'); return false; }
            var enableEl = modal.overlay.querySelector('#plugin-enable');
            return api.post('/api/plugins', {
              action: 'install',
              filename: selected.name,
              content: selected.content,
              enable: enableEl ? enableEl.checked : false
            }).then(function (res) {
              if (res.plugins) list = res.plugins;
              ui.ok(res.message || ('插件 ' + (res.installed || selected.name) + ' 已安装'));
              modal.close();
              render();
            }).catch(function (e) {
              var errEl = modal.overlay.querySelector('#plugin-error');
              if (errEl) { errEl.classList.remove('hidden'); errEl.textContent = '安装失败：' + (e.message || '未知错误'); }
              ui.fail(e, '插件安装失败');
              return false;
            });
          }
        });

        var drop = modal.overlay.querySelector('#plugin-drop');
        var fileInput = modal.overlay.querySelector('#plugin-file-input');
        var fileBox = modal.overlay.querySelector('#plugin-file');
        var nameEl = modal.overlay.querySelector('#plugin-file-name');
        var sizeEl = modal.overlay.querySelector('#plugin-file-size');
        var previewEl = modal.overlay.querySelector('#plugin-preview');
        var errEl = modal.overlay.querySelector('#plugin-error');

        function showError(msg) {
          errEl.classList.remove('hidden');
          errEl.textContent = msg;
          ui.err(msg);
        }
        function clearError() { errEl.classList.add('hidden'); errEl.textContent = ''; }

        function acceptFile(file) {
          if (!file) return;
          clearError();
          var name = file.name || '';
          if (!/\.py$/i.test(name)) {
            showError('目前只支持单个 .py 文件（不支持 zip 或其他格式）');
            return;
          }
          if (file.size > 512 * 1024) {
            showError('文件超过 512KB，已拒绝');
            return;
          }
          var reader = new FileReader();
          reader.onload = function () {
            var content = String(reader.result || '');
            if (content.indexOf('PLUGIN') < 0) {
              showError('看起来不是合法插件：缺少 PLUGIN = {...} 元信息');
              return;
            }
            selected = { name: name, content: content, size: file.size };
            fileBox.classList.remove('hidden');
            nameEl.textContent = name;
            sizeEl.textContent = util.fmtBytes(file.size);
            var lines = content.split('\n').slice(0, 6).join('\n');
            previewEl.textContent = lines + (content.split('\n').length > 6 ? '\n…' : '');
          };
          reader.onerror = function () { showError('读取文件失败，请重试'); };
          reader.readAsText(file, 'utf-8');
        }

        modal.overlay.querySelector('#plugin-choose').addEventListener('click', function () { fileInput.click(); });
        fileInput.addEventListener('change', function () { acceptFile(fileInput.files && fileInput.files[0]); });
        modal.overlay.querySelector('#plugin-file-clear').addEventListener('click', function () {
          selected = null;
          fileBox.classList.add('hidden');
          fileInput.value = '';
          clearError();
        });
        ['dragenter', 'dragover'].forEach(function (ev) {
          drop.addEventListener(ev, function (e) { e.preventDefault(); e.stopPropagation(); drop.classList.add('dragover'); });
        });
        ['dragleave', 'dragend'].forEach(function (ev) {
          drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.remove('dragover'); });
        });
        drop.addEventListener('drop', function (e) {
          e.preventDefault();
          e.stopPropagation();
          drop.classList.remove('dragover');
          var files = e.dataTransfer && e.dataTransfer.files;
          if (files && files.length > 1) { showError('一次只能安装一个 .py 文件'); return; }
          acceptFile(files && files[0]);
        });
        drop.addEventListener('click', function (e) {
          if (e.target.closest('button')) return;
          fileInput.click();
        });
      }

      function doAction(name, action) {
        return api.post('/api/plugins', { action: action, name: name }).then(function (res) {
          if (res.plugins) list = res.plugins;
          ui.ok('插件「' + name + '」' + (action === 'reload' ? '已重载' : action === 'enable' ? '已启用' : '已停用'));
          render();
        }).catch(function (e) { ui.fail(e, '插件操作失败'); });
      }

      function bind() {
        ui.bind(root, {
          'open-install': openInstall,
          'toggle-plugin': function (btn) {
            var name = btn.closest('.plugin-card').getAttribute('data-name');
            var p = list.filter(function (x) { return x.name === name; })[0];
            doAction(name, p && p.enabled ? 'disable' : 'enable');
          },
          'reload-plugin': function (btn) {
            doAction(btn.closest('.plugin-card').getAttribute('data-name'), 'reload');
          },
          'reload-all': function () {
            var enabled = list.filter(function (p) { return p.enabled; });
            Promise.all(enabled.map(function (p) {
              return api.post('/api/plugins', { action: 'reload', name: p.name }).catch(function () { return null; });
            })).then(function () {
              ui.ok('已重载 ' + enabled.length + ' 个插件');
              return api.soft('/api/plugins', FALLBACK_PLUGINS);
            }).then(function (res) {
              if (res && res.plugins) list = res.plugins;
              render();
            }).catch(function (e) { ui.fail(e); });
          }
        });
      }

      api.soft('/api/plugins', FALLBACK_PLUGINS).then(function (res) {
        list = res.plugins || [];
        render();
        bind();
      }).catch(function (e) { ui.fail(e, '插件列表加载失败'); });
    }
  });

  /* ======================================================================
     日志
     ====================================================================== */
  var FALLBACK_LOGS = {
    lines: [
      { ts: 1, time: '21:04:11', level: 'INFO', module: 'life_state', msg: '精力自然恢复 +2.3，当前 78.2' },
      { ts: 2, time: '21:04:15', level: 'INFO', module: 'memory_system', msg: '召回记忆 5 条，最高权重 0.83' },
      { ts: 3, time: '21:04:22', level: 'WARNING', module: 'llm_client', msg: '主模型响应缓慢（2.4s），已切换备用线路' },
      { ts: 4, time: '21:04:31', level: 'INFO', module: 'think_engine', msg: '主动思考完成：评分 0.62，倾向等待' },
      { ts: 5, time: '21:05:02', level: 'ERROR', module: 'platform.onebot', msg: 'WebSocket 连接断开，10 秒后重连' },
      { ts: 6, time: '21:05:04', level: 'INFO', module: 'platform.onebot', msg: '重连成功，进入待机' },
      { ts: 7, time: '21:05:17', level: 'INFO', module: 'emotion_system', msg: '情绪由「平静」变为「期待」' },
      { ts: 8, time: '21:05:30', level: 'INFO', module: 'dream_system', msg: '梦境概率检查：0.21，未触发' },
      { ts: 9, time: '21:05:44', level: 'INFO', module: 'web_backend', msg: 'GET /api/state 200 · 12ms' },
      { ts: 10, time: '21:06:01', level: 'WARNING', module: 'memory_system', msg: '检测到 2 组相似记忆，可在星图中合并' },
      { ts: 11, time: '21:06:12', level: 'INFO', module: 'plugin.mood_echo', msg: '钩子 on_msg 执行完成 · 3ms' },
      { ts: 12, time: '21:06:25', level: 'INFO', module: 'life_state', msg: '饥饿值 +1.1，当前 31.5' }
    ]
  };

  CDL.register('logs', {
    title: '日志',
    desc: '实时查看运行日志，每 2 秒自动刷新。',
    mount: function (root) {
      var level = 'ALL';
      var keyword = '';
      var autoScroll = true;
      var timer = 0;
      var clearTs = 0;
      var loading = false;
      var lastLines = [];

      root.innerHTML = ui.head('日志', '实时查看运行日志，每 2 秒自动刷新。') +
        '<div class="card">' +
          '<div class="log-toolbar">' +
            '<div class="segmented" id="log-levels">' +
              ['ALL', 'INFO', 'WARNING', 'ERROR'].map(function (lv) {
                return '<button data-level="' + lv + '" class="' + (lv === level ? 'active' : '') + '">' +
                  (lv === 'ALL' ? '全部' : lv) + '</button>';
              }).join('') +
            '</div>' +
            '<div class="search-box">' + ui.icon('search') +
              '<input class="input" id="log-search" placeholder="搜索关键字…" autocomplete="off"></div>' +
            '<span class="spacer"></span>' +
            '<label class="switch">' + '<input type="checkbox" id="log-auto" checked><span class="track"></span><span class="switch-text">自动滚动</span></label>' +
            '<button class="btn btn-ghost sm" id="log-clear">' + ui.icon('trash') + '<span>清空显示</span></button>' +
          '</div>' +
          '<div class="log-meta"><span id="log-count">正在加载…</span><span class="spacer"></span>' +
            '<span>轮询间隔 2s</span><span id="log-refresh-at"></span></div>' +
          '<div class="log-list" id="log-list"><div class="log-empty">正在读取日志…</div></div>' +
        '</div>';

      var listEl = root.querySelector('#log-list');
      var countEl = root.querySelector('#log-count');

      function lineKey(l) { return String(l.ts) + '|' + l.time + '|' + l.msg; }

      function renderLines(lines) {
        var shown = lines.filter(function (l) { return !clearTs || (Number(l.ts) || 0) > clearTs; });
        lastLines = shown;
        countEl.textContent = shown.length ? '共 ' + shown.length + ' 条' + (keyword ? ' · 关键字「' + keyword + '」' : '') : '没有匹配的日志';
        if (!shown.length) {
          listEl.innerHTML = '<div class="log-empty">' + (keyword ? '没有匹配的日志' : '暂无日志') + '</div>';
          return;
        }
        listEl.innerHTML = shown.map(function (l) {
          var lv = String(l.level || 'INFO').toUpperCase();
          return '<div class="log-line ' + esc(lv) + '">' +
            '<span class="log-time">' + esc(l.time || util.fmtTime(l.ts)) + '</span>' +
            '<span class="log-level ' + esc(lv) + '">' + esc(lv) + '</span>' +
            '<span class="log-module" title="' + esc(l.module || '') + '">' + esc(l.module || '-') + '</span>' +
            '<span class="log-msg">' + esc(l.msg || '') + '</span></div>';
        }).join('');
      }

      function fetchLogs() {
        if (loading) return;
        loading = true;
        api.get('/api/logs', { level: level, q: keyword, limit: 300, offset: 0 })
          .then(function (res) {
            renderLines(res.lines || []);
          })
          .catch(function () {
            ui.sample();
            var lines = FALLBACK_LOGS.lines.filter(function (l) {
              return (level === 'ALL' || l.level === level) &&
                (!keyword || (l.msg + l.module).toLowerCase().indexOf(keyword.toLowerCase()) >= 0);
            });
            renderLines(lines);
          })
          .then(function () {
            loading = false;
            if (autoScroll) listEl.scrollTop = listEl.scrollHeight;
          });
      }

      root.querySelector('#log-levels').addEventListener('click', function (e) {
        var btn = e.target.closest('[data-level]');
        if (!btn) return;
        level = btn.getAttribute('data-level');
        root.querySelectorAll('#log-levels [data-level]').forEach(function (b) {
          b.classList.toggle('active', b.getAttribute('data-level') === level);
        });
        fetchLogs();
      });
      var searchTimer = 0;
      root.querySelector('#log-search').addEventListener('input', function (e) {
        clearTimeout(searchTimer);
        var v = e.target.value;
        searchTimer = setTimeout(function () { keyword = v.trim(); fetchLogs(); }, 260);
      });
      root.querySelector('#log-auto').addEventListener('change', function (e) {
        autoScroll = e.target.checked;
        if (autoScroll) listEl.scrollTop = listEl.scrollHeight;
      });
      root.querySelector('#log-clear').addEventListener('click', function () {
        clearTs = lastLines.length ? Math.max.apply(null, lastLines.map(function (l) { return Number(l.ts) || 0; })) : Date.now() / 1000;
        listEl.innerHTML = '<div class="log-empty">显示已清空，新日志会继续出现</div>';
        countEl.textContent = '显示已清空';
        ui.info('已清空当前显示');
      });

      fetchLogs();
      timer = setInterval(fetchLogs, 2000);

      return function () {
        clearInterval(timer);
        clearTimeout(searchTimer);
      };
    }
  });

})();
