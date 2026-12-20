/* ============================================================
   pages_expression.js — 表达中心（文字 / 语音 / 表情 / 平台动作 / 群聊）
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var api = CDL.api, ui = CDL.ui, util = CDL.util;
  var esc = util.esc;

  var TABS = [
    { key: 'text', name: '文字风格与分段' },
    { key: 'voice', name: '语音朗读' },
    { key: 'emoji', name: '表情配图' },
    { key: 'platform', name: '平台动作' },
    { key: 'group', name: '群聊表达' },
    { key: 'debounce', name: '语义防抖' }
  ];
  var MODES = [['auto', '自动（按情绪匹配）'], ['emotion', '仅情绪明显时'], ['off', '关闭']];
  var ENGINE_NAME = { sapi: 'Windows SAPI', edge: 'Edge TTS', azure: 'Azure TTS', gpt: 'GPT-SoVITS' };

  function setPath(obj, path, value) {
    var parts = String(path).split('.');
    var cur = obj;
    for (var i = 0; i < parts.length - 1; i++) {
      if (typeof cur[parts[i]] !== 'object' || cur[parts[i]] === null) cur[parts[i]] = {};
      cur = cur[parts[i]];
    }
    cur[parts[parts.length - 1]] = value;
  }
  function getPath(obj, path, def) {
    var parts = String(path).split('.');
    var cur = obj;
    for (var i = 0; i < parts.length; i++) {
      if (cur == null || typeof cur !== 'object' || !(parts[i] in cur)) return def;
      cur = cur[parts[i]];
    }
    return cur === undefined || cur === null ? def : cur;
  }
  function rawPost(path, body) {
    var headers = { 'Content-Type': 'application/json' };
    var token = api.token ? api.token() : '';
    if (token) headers['X-Token'] = token;
    return fetch(path, { method: 'POST', headers: headers, body: JSON.stringify(body || {}) }).then(function (res) {
      if (res.status === 401) { if (CDL.auth && CDL.auth.expire) CDL.auth.expire(); throw new Error('登录已失效'); }
      return res.text().then(function (txt) {
        var data = null;
        try { data = txt ? JSON.parse(txt) : null; } catch (e) { data = null; }
        if (!res.ok || !data) throw new Error((data && data.error) || ('请求失败（HTTP ' + res.status + '）'));
        return data;
      });
    });
  }

  function defaultExpression() {
    return {
      text: {
        split_sentences: true, sentence_delay_ms: 550, max_chars_per_message: 120,
        typing_simulation: true, typing_speed: 12, paragraph_gap: 1, quote_reply: true,
        punctuation: 'normal', strip_markdown: true, catchphrases: [], forbidden_words: [],
        prefix: '', suffix: ''
      },
      voice: { enabled: true, send_with_text: false, leading_silence: 0.15, waveform: true },
      emoji: { enabled: true, threshold: 0.62, max_per_message: 2, mode: 'auto', mapping: {} },
      platform: {
        reply_quote: true, mention_user: true, send_image: true, send_voice: false,
        auto_comment: false, typing_indicator: true
      },
      group: {
        enabled: true, reply_probability: 0.35, at_probability: 0.5,
        max_replies_per_minute: 6, quiet_hours: [], listen_only: false
      },
      debounce: {
        enabled: false, strategy: 'local', window_seconds: 3.0,
        min_gap: 1.5, max_wait: 5.5, provider: '',
        content_debounce: true, similarity_debounce: true,
        similarity_threshold: 0.82, granularity: 'user',
        whitelist_enabled: false, whitelist: [],
        admin_bypass: true, command_windows: {}, context_turns: 5
      }
    };
  }
  function defaultTts() {
    return { enabled: true, engine: 'sapi', voice: '', rate: 1.0, pitch: 1.0, volume: 0.9, cache: true, max_cache_mb: 200 };
  }
  function deepMerge(base, patch) {
    var out = JSON.parse(JSON.stringify(base));
    Object.keys(patch || {}).forEach(function (k) {
      if (patch[k] && typeof patch[k] === 'object' && !Array.isArray(patch[k]) && out[k] && typeof out[k] === 'object' && !Array.isArray(out[k])) {
        out[k] = deepMerge(out[k], patch[k]);
      } else if (patch[k] !== undefined) out[k] = patch[k];
    });
    return out;
  }

  function splitLocal(text) {
    var t = String(text || '').trim();
    if (!t) return [];
    return t.split(/(?<=[。！？!?；;\n])/).map(function (s) { return s.trim(); }).filter(Boolean);
  }

  CDL.register('expression', {
    title: '表达',
    desc: '文字、语音、表情与平台行为，决定她说话的样子。',
    mount: function (root) {
      var st = {
        expression: defaultExpression(),
        tts: defaultTts(),
        voices: [],
        voiceModel: null,
        tab: 'text',
        mappingRows: [],
        peaks: null,
        peaksInfo: null,
        preview: null,
        previewText: '今天下了很大的雨，我在窗边看了一会儿。你那边呢？要注意别淋湿。晚上早点休息，我会记得提醒你。',
        timers: [],
        audio: null,
        waveTimer: 0,
        waveProgress: -1,
        semanticModels: [],
        debounceStatus: null,
        debounceDetail: false,
        debounceTestText: '我刚刚在想，要不要把今天的事情…',
        debounceTestResult: null
      };

      root.innerHTML = ui.head('表达', '文字、语音、表情与平台行为，决定她说话的样子。') +
        '<div class="page-loading"><span class="spinner"></span>正在读取表达配置…</div>';

      function clearTimers() {
        st.timers.forEach(function (t) { clearTimeout(t); clearInterval(t); });
        st.timers = [];
        clearTimeout(st.waveTimer);
        st.waveTimer = 0;
        if (st.audio) { try { st.audio.pause(); } catch (e) { } st.audio = null; }
      }

      function onThemeChange() {
        if (st.peaks && st.peaks.length) drawWave(st.peaks, st.waveProgress);
        else drawEmptyWave();
      }
      document.addEventListener('cdl:themechange', onThemeChange);

      function syncMappingRows() {
        var map = getPath(st.expression, 'emoji.mapping', {}) || {};
        st.mappingRows = Object.keys(map).map(function (k) { return { k: k, v: map[k] }; });
        if (!st.mappingRows.length) st.mappingRows = [{ k: '开心', v: '😊' }, { k: '困', v: '😴' }];
      }

      function render() {
        syncMappingRowsIfNeeded();
        root.innerHTML = ui.head('表达', '文字、语音、表情与平台行为，决定她说话的样子。',
          '<button class="btn btn-primary" data-act="save-expression">' + ui.icon('save') + '<span>保存表达配置</span></button>') +
          '<div class="tabs" id="expr-tabs">' + TABS.map(function (t) {
            return '<button class="tab ' + (t.key === st.tab ? 'active' : '') + '" data-tab="' + t.key + '">' + t.name + '</button>';
          }).join('') + '</div>' +
          '<div id="expr-body"></div>';
        root.querySelector('#expr-tabs').addEventListener('click', function (e) {
          var b = e.target.closest('[data-tab]');
          if (!b || b.getAttribute('data-tab') === st.tab) return;
          clearTimers();
          st.tab = b.getAttribute('data-tab');
          render();
        });
        renderTab();
      }

      function syncMappingRowsIfNeeded() {
        if (!st.mappingRows.length) syncMappingRows();
      }

      function renderTab() {
        var body = root.querySelector('#expr-body');
        if (!body) return;
        if (st.tab === 'text') body.innerHTML = textTab();
        else if (st.tab === 'voice') body.innerHTML = voiceTab();
        else if (st.tab === 'emoji') body.innerHTML = emojiTab();
        else if (st.tab === 'platform') body.innerHTML = platformTab();
        else if (st.tab === 'group') body.innerHTML = groupTab();
        else body.innerHTML = debounceTab();
        wireTab();
      }

      /* ---------------- 通用控件 ---------------- */
      function sw(label, path, checked, hint) {
        return '<div class="field-row"><span class="field-label">' + esc(label) +
          (hint ? '<span class="small faint" style="display:block;margin-top:2px">' + esc(hint) + '</span>' : '') +
          '</span>' + ui.switch(!!checked, 'data-field="' + path + '"') + '</div>';
      }
      function num(label, path, value, opts) {
        opts = opts || {};
        return '<div class="field"><label>' + esc(label) + '</label>' +
          '<input class="input" type="number" data-field="' + path + '" value="' + esc(value) + '"' +
          (opts.min != null ? ' min="' + opts.min + '"' : '') + (opts.max != null ? ' max="' + opts.max + '"' : '') +
          (opts.step != null ? ' step="' + opts.step + '"' : '') + '>' +
          (opts.hint ? '<span class="small faint">' + esc(opts.hint) + '</span>' : '') + '</div>';
      }
      function inp(label, path, value, hint) {
        return '<div class="field"><label>' + esc(label) + '</label>' +
          '<input class="input" data-field="' + path + '" value="' + esc(value) + '">' +
          (hint ? '<span class="small faint">' + esc(hint) + '</span>' : '') + '</div>';
      }
      function sel(label, path, value, options) {
        return '<div class="field"><label>' + esc(label) + '</label><select class="select" data-field="' + path + '">' +
          options.map(function (o) {
            var v = Array.isArray(o) ? o[0] : o, t = Array.isArray(o) ? o[1] : o;
            return '<option value="' + esc(v) + '"' + (String(value) === String(v) ? ' selected' : '') + '>' + esc(t) + '</option>';
          }).join('') + '</select></div>';
      }
      function range(label, path, value, hint) {
        var v = Number(value);
        if (isNaN(v)) v = 0;
        return '<div class="field"><label>' + esc(label) + '</label>' +
          '<div class="plat-range"><input type="range" min="0" max="1" step="0.01" data-field="' + path + '" value="' + v + '">' +
          '<output>' + Math.round(v * 100) + '%</output></div>' +
          (hint ? '<span class="small faint">' + esc(hint) + '</span>' : '') + '</div>';
      }
      function listArea(label, path, arr, hint) {
        return '<div class="field span-2"><label>' + esc(label) + '</label>' +
          '<textarea class="textarea mono" data-field="' + path + '" data-list="1" style="min-height:64px">' +
          esc((arr || []).join('\n')) + '</textarea>' +
          (hint ? '<span class="small faint">' + esc(hint) + '</span>' : '') + '</div>';
      }

      function wireFields() {
        root.querySelectorAll('#expr-body [data-field]').forEach(function (el) {
          var path = el.getAttribute('data-field');
          var isList = el.hasAttribute('data-list');
          function apply() {
            var val;
            if (el.type === 'checkbox') val = el.checked;
            else if (el.type === 'number' || el.type === 'range') {
              val = el.value === '' ? 0 : Number(el.value);
              if (isNaN(val)) val = 0;
            } else if (isList) {
              val = el.value.split('\n').map(function (s) { return s.trim(); }).filter(Boolean);
            } else val = el.value;
            if (path.indexOf('tts.') === 0) setPath(st.tts, path.slice(4), val);
            else setPath(st.expression, path, val);
          }
          el.addEventListener(el.type === 'checkbox' || el.tagName === 'SELECT' ? 'change' : 'input', apply);
          if (el.type === 'range') {
            var out = el.parentElement.querySelector('output');
            if (out) el.addEventListener('input', function () { out.textContent = Math.round(Number(el.value) * 100) + '%'; });
          }
          apply();
        });
        // emoji 映射行
        root.querySelectorAll('[data-map-key]').forEach(function (el) {
          el.addEventListener('input', collectMapping);
        });
        root.querySelectorAll('[data-map-value]').forEach(function (el) {
          el.addEventListener('input', collectMapping);
        });
      }

      function collectMapping() {
        var rows = [];
        root.querySelectorAll('.emoji-map-row').forEach(function (row) {
          var k = (row.querySelector('[data-map-key]') || {}).value || '';
          var v = (row.querySelector('[data-map-value]') || {}).value || '';
          if (k.trim()) rows.push({ k: k.trim(), v: v });
        });
        st.mappingRows = rows;
        var obj = {};
        rows.forEach(function (r) { obj[r.k] = r.v; });
        setPath(st.expression, 'emoji.mapping', obj);
      }

      /* ---------------- 文字 tab ---------------- */
      function textTab() {
        var t = st.expression.text;
        return '<div class="expr-grid">' +
          '<div class="card"><div class="card-head"><div><h3>文字风格与分段</h3>' +
            '<p class="small muted">决定她一条消息如何拆句、如何发出</p></div></div>' +
            '<div class="form-grid">' +
              num('逐句延时（毫秒）', 'text.sentence_delay_ms', t.sentence_delay_ms, { min: 0, max: 10000, step: 50 }) +
              num('单条最大字数', 'text.max_chars_per_message', t.max_chars_per_message, { min: 10, max: 2000 }) +
              num('打字速度（字/秒）', 'text.typing_speed', t.typing_speed, { min: 1, max: 60 }) +
              num('段落间距', 'text.paragraph_gap', t.paragraph_gap, { min: 0, max: 4 }) +
              inp('前缀', 'text.prefix', t.prefix, '可选，加在整段文字前') +
              inp('后缀', 'text.suffix', t.suffix, '可选，加在整段文字后') +
              listArea('口头禅（每行一条）', 'text.catchphrases', t.catchphrases, '会自然穿插在回复里，可用 [口头禅] 占位') +
              listArea('违禁词（每行一条）', 'text.forbidden_words', t.forbidden_words, '输出前会被过滤或替换') +
            '</div>' +
            '<div class="config-switch-grid">' +
              sw('智能分句', 'text.split_sentences', t.split_sentences) +
              sw('打字模拟', 'text.typing_simulation', t.typing_simulation) +
              sw('引用回复', 'text.quote_reply', t.quote_reply) +
              sw('去除 Markdown', 'text.strip_markdown', t.strip_markdown) +
            '</div>' +
            '<p class="small faint">「分句」与「截断」由后端统一处理，表情与语音在其后拼接。</p>' +
          '</div>' +
          '<div class="card expr-preview-card"><div class="card-head"><div><h3>实时预览</h3>' +
            '<p class="small muted">按当前设置分句并模拟发出</p></div><span class="tag violet" id="expr-meta">—</span></div>' +
            '<textarea class="textarea" id="expr-preview-input">' + esc(st.previewText) + '</textarea>' +
            '<div class="preview-actions">' +
              '<button class="btn btn-ghost sm" data-act="expr-preview">' + ui.icon('expand') + '<span>分句预览</span></button>' +
              '<button class="btn btn-primary sm" data-act="expr-play">' + ui.icon('play') + '<span>模拟发送</span></button>' +
            '</div>' +
            '<div class="preview-body" id="expr-preview-body"><div class="preview-empty">点击「分句预览」查看效果</div></div>' +
          '</div>' +
        '</div>';
      }

      /* ---------------- 语音 tab ---------------- */
      function voiceTab() {
        var v = st.expression.voice;
        var tts = st.tts;
        var engineLabel = st.voiceModel
          ? ('语音模型 · ' + (st.voiceModel.name || st.voiceModel.model || '已配置'))
          : (ENGINE_NAME[tts.engine] || tts.engine || '未知引擎');
        var voiceOptions = st.voices.length
          ? st.voices.map(function (vo) {
            return [vo.name, vo.name + (vo.culture ? ' · ' + vo.culture : '') + (vo.gender ? ' · ' + vo.gender : '')];
          })
          : [['', '无可用音色']];
        var voiceName = st.voiceModel
          ? (st.voiceModel.voice || 'alloy')
          : (tts.voice || (st.voices[0] ? st.voices[0].name : '未选择'));
        return '<div class="expr-grid">' +
          '<div class="card"><div class="card-head"><div><h3>语音朗读</h3>' +
            '<p class="small muted">使用系统 TTS 朗读回复，可与文字一起发送</p></div></div>' +
            (st.voiceModel ? '<div class="expr-warn"><span>当前使用「模型 → 语音」中配置的语音模型合成；若调用失败会自动降级到系统 SAPI。</span></div>' : (st.voices.length ? '' : '<div class="expr-warn">' + ui.icon('output') + '<span>系统未检测到可用 SAPI 音色，试听与语音发送会失败；请安装中文语音包或在系统设置中添加。</span></div>')) +
            '<div class="form-grid">' +
              '<div class="field"><label>音色</label><select class="select" data-field="tts.voice">' +
                voiceOptions.map(function (o) {
                  return '<option value="' + esc(o[0]) + '"' + (String(tts.voice) === String(o[0]) ? ' selected' : '') + '>' + esc(o[1]) + '</option>';
                }).join('') + '</select>' +
                '<span class="small faint">来自 /api/tts/voices；无音色时无法合成</span></div>' +
              num('语速', 'tts.rate', tts.rate, { min: 0.5, max: 2, step: 0.1 }) +
              num('音调 pitch', 'tts.pitch', tts.pitch, { min: 0.5, max: 2, step: 0.1, hint: 'SAPI 引擎不支持音调，此值仅在部分外部引擎生效' }) +
              num('音量', 'tts.volume', tts.volume, { min: 0, max: 1, step: 0.05 }) +
              num('起始静音（秒）', 'voice.leading_silence', v.leading_silence, { min: 0, max: 2, step: 0.05 }) +
              sw('启用 TTS', 'tts.enabled', tts.enabled) +
              sw('与文字同时发送', 'voice.send_with_text', v.send_with_text) +
              sw('生成波形', 'voice.waveform', v.waveform) +
            '</div>' +
            '<div class="voice-model-line">' +
              '<span>当前引擎 <b>' + esc(engineLabel) + '</b></span>' +
              '<span>音色 <b>' + esc(voiceName) + '</b></span>' +
              '<span>缓存 <b>' + (tts.cache ? '开启' : '关闭') + '</b></span>' +
            '</div>' +
            '<div class="preview-actions">' +
              '<button class="btn btn-primary sm" data-act="expr-tts-test">' + ui.icon('play') + '<span>试听</span></button>' +
              '<button class="btn btn-ghost sm" data-act="expr-peaks">' + ui.icon('output') + '<span>生成波形</span></button>' +
              '<span class="test-result muted" id="tts-status"></span>' +
            '</div>' +
          '</div>' +
          '<div class="card"><div class="card-head"><div><h3>朗读波形</h3>' +
            '<p class="small muted">峰值来自 TTS 音频或由文本生成</p></div><span class="tag" id="wave-type">未生成</span></div>' +
            '<canvas id="wave-canvas" class="wave-canvas"></canvas>' +
            '<div class="wave-meta">' +
              '<span id="wave-duration">时长 —</span>' +
              '<span id="wave-engine">引擎 ' + esc(engineLabel) + '</span>' +
              '<span id="wave-voice">音色 ' + esc(voiceName) + '</span>' +
            '</div>' +
            '<p class="small faint" id="wave-note">点击「生成波形」或「试听」后显示频率图；播放时柱状会依次高亮。</p>' +
          '</div>' +
        '</div>';
      }

      /* ---------------- 表情 tab ---------------- */
      function emojiTab() {
        var e = st.expression.emoji;
        return '<div class="expr-grid">' +
          '<div class="card"><div class="card-head"><div><h3>表情配图</h3>' +
            '<p class="small muted">按情绪匹配表情，避免过度使用</p></div>' + ui.switch(!!e.enabled, 'data-field="emoji.enabled"') + '</div>' +
            '<div class="form-grid">' +
              sel('模式', 'emoji.mode', e.mode, MODES) +
              num('每条上限', 'emoji.max_per_message', e.max_per_message, { min: 0, max: 5 }) +
            '</div>' +
            '<div style="margin-top:12px">' + range('匹配阈值', 'emoji.threshold', e.threshold) + '</div>' +
            '<p class="small faint">阈值越高越少发；仅情绪模式下只在情绪明显时附表情。</p>' +
          '</div>' +
          '<div class="card"><div class="card-head"><div><h3>情绪 → 表情映射</h3>' +
            '<p class="small muted">命中情绪时从这里挑选表情</p></div>' +
            '<button class="btn btn-ghost sm" data-act="emoji-add-row">' + ui.icon('plus') + '<span>新增</span></button></div>' +
            '<div class="emoji-map">' + st.mappingRows.map(function (r, i) {
              return '<div class="emoji-map-row" data-row="' + i + '">' +
                '<input class="input input-sm" data-map-key value="' + esc(r.k) + '" placeholder="情绪（如 开心）">' +
                '<span class="map-arrow">→</span>' +
                '<input class="input input-sm" data-map-value value="' + esc(r.v) + '" placeholder="表情，如 😊">' +
                '<button class="btn btn-danger sm btn-icon" data-act="emoji-del-row" data-row="' + i + '">' + ui.icon('trash') + '</button>' +
              '</div>';
            }).join('') + '</div>' +
            '<p class="small faint">留空情绪名的行会被忽略；保存后写入 expression.emoji.mapping。</p>' +
          '</div>' +
        '</div>';
      }

      /* ---------------- 平台动作 tab ---------------- */
      function platformTab() {
        var p = st.expression.platform;
        return '<div class="card"><div class="card-head"><div><h3>平台动作</h3>' +
          '<p class="small muted">不同平台能力不同，未登录或接口不支持时动作会自动降级</p></div></div>' +
          '<div class="config-switch-grid">' +
            sw('引用回复', 'platform.reply_quote', p.reply_quote) +
            sw('@用户', 'platform.mention_user', p.mention_user) +
            sw('发送图片', 'platform.send_image', p.send_image) +
            sw('发送语音', 'platform.send_voice', p.send_voice) +
            sw('自动评论', 'platform.auto_comment', p.auto_comment) +
            sw('输入中提示', 'platform.typing_indicator', p.typing_indicator) +
          '</div>' +
          '<p class="small faint">这些开关会传给平台适配层；OneBot / 微信 / B站的能力差异会在发送时判断。</p>' +
        '</div>';
      }

      /* ---------------- 群聊 tab ---------------- */
      function groupTab() {
        var g = st.expression.group;
        return '<div class="card"><div class="card-head"><div><h3>群聊表达</h3>' +
          '<p class="small muted">控制她在群聊中的接话频率与安静时段</p></div>' + ui.switch(!!g.enabled, 'data-field="group.enabled"') + '</div>' +
          '<div class="expr-grid expr-grid-tight">' +
            '<div>' +
              range('接话概率', 'group.reply_probability', g.reply_probability) +
              '<div style="height:14px"></div>' +
              range('@ 对方概率', 'group.at_probability', g.at_probability) +
              '<div style="height:14px"></div>' +
              num('每分钟上限', 'group.max_replies_per_minute', g.max_replies_per_minute, { min: 1, max: 60 }) +
              sw('仅监听不发言', 'group.listen_only', g.listen_only) +
            '</div>' +
            '<div>' +
              '<div class="field"><label>安静时段（每行 HH:MM-HH:MM）</label>' +
                '<textarea class="textarea mono" data-field="group.quiet_hours" data-list="1" style="min-height:110px">' +
                  esc((g.quiet_hours || []).join('\n')) + '</textarea>' +
                '<span class="small faint">安静时段内不主动接话，仅在被 @ 时回复</span></div>' +
            '</div>' +
          '</div>' +
        '</div>';
      }

      /* ---------------- 语义防抖 tab ---------------- */
      function debounceTab() {
        var d = st.expression.debounce || defaultExpression().debounce;
        var semantic = st.semanticModels || [];
        var providerOptions = [['', '自动选择第一个可用的语言/聊天模型']].concat(semantic.map(function (m) {
          return [m.id, (m.name || m.id) + (m.model ? ' · ' + m.model : '') +
            (m.source_name ? ' · ' + m.source_name : '')];
        }));
        var providerValue = d.provider || '';
        if (providerValue && !providerOptions.some(function (o) { return String(o[0]) === String(providerValue); })) {
          providerOptions.push([providerValue, providerValue + '（已保存，但当前不可用）']);
        }
        var strategy = d.strategy === 'semantic' ? 'semantic' : 'local';
        var granularity = d.granularity || 'user';
        var commandWindows = d.command_windows || {};
        var commandText = Object.keys(commandWindows).map(function (k) {
          return k + '=' + commandWindows[k];
        }).join('\n');
        var testResult = '';
        if (st.debounceTestResult) {
          var tr = st.debounceTestResult;
          testResult = (tr.ok === false ? '调用失败：' : '') + (tr.reason || '') +
            (tr.is_finished === true ? '\n判定：输入已完整' : tr.is_finished === false && tr.ok !== false ? '\n判定：输入尚未完整' : '') +
            (tr.model ? '\n模型：' + tr.model : '') +
            (tr.raw ? '\n模型原始返回：\n' + tr.raw : '');
        }
        var statusText = '';
        if (st.debounceStatus) {
          var totals = st.debounceStatus.totals || {};
          statusText = '累计处理 ' + (st.debounceStatus.total || 0) + ' 次；释放 ' + (totals.release || 0) +
            '，重复合并 ' + (totals.duplicate || 0) + '，白名单跳过 ' + (totals.bypass || 0) +
            '；当前等待批次 ' + ((st.debounceStatus.pending || []).length);
        }
        var detail = '';
        if (st.debounceDetail) {
          detail = '<div class="card" style="margin-top:14px"><div class="card-head"><div><h3>详细设置</h3>' +
            '<p class="small muted">策略、判定开关、全局粒度与白名单</p></div></div>' +
            '<div class="form-grid">' +
              sel('防抖策略', 'debounce.strategy', strategy,
                [['local', '本地策略'], ['semantic', '语义模型辅助理解']]) +
              (strategy === 'local'
                ? num('防抖窗口（秒）', 'debounce.window_seconds', d.window_seconds, {
                    min: 1.5, max: 5.5, step: 0.1, hint: '连续输入间隔达到该窗口后放行；固定最短 1.5 秒、最长 5.5 秒'
                  })
                : sel('语义模型 provider', 'debounce.provider', providerValue, providerOptions)) +
              (strategy === 'semantic'
                ? num('相似度阈值', 'debounce.similarity_threshold', d.similarity_threshold, {
                    min: 0.1, max: 1, step: 0.01, hint: '同一批中文本相似度达到阈值时合并去重'
                  })
                : '') +
              num('带入历史轮数', 'debounce.context_turns', d.context_turns, { min: 0, max: 20, step: 1 }) +
            '</div>' +
            '<div class="config-switch-grid">' +
              (strategy === 'semantic'
                ? sw('内容防抖（调用语义模型判断是否说完）', 'debounce.content_debounce', d.content_debounce) +
                  sw('重复度相似防抖', 'debounce.similarity_debounce', d.similarity_debounce)
                : '') +
              sw('拦截白名单', 'debounce.whitelist_enabled', d.whitelist_enabled,
                '开启后，名单内账号跳过防抖；默认关闭') +
              sw('管理员自动放行', 'debounce.admin_bypass', d.admin_bypass) +
            '</div>' +
            (strategy === 'semantic'
              ? '<div class="expr-warn" style="margin-top:12px">' +
                '<span>语义策略：两次输入间隔达到 ' + d.min_gap + ' 秒后调用语义模型；' +
                '判定未说完则继续收集，最长 ' + d.max_wait + ' 秒后强制放行。</span></div>'
              : '<p class="small faint" style="margin-top:10px">本地策略：两次输入间隔达到窗口后直接放行，不调用语义模型。</p>') +
            '<div class="form-grid" style="margin-top:12px">' +
              sel('全局防抖粒度', 'debounce.granularity', d.granularity, [
                ['user', '按用户维度'],
                ['session', '按会话全局维度'],
                ['command', '按单指令维度']
              ]) +
              '<div class="field"><label>白名单账号（每行一个）</label>' +
                '<textarea class="textarea mono" data-field="debounce.whitelist" data-list="1" style="min-height:70px">' +
                esc((d.whitelist || []).join('\n')) + '</textarea>' +
                '<span class="small faint">仅在上方「拦截白名单」开启时生效</span></div>' +
              (granularity === 'command'
                ? '<div class="field"><label>单指令窗口（每行 指令=秒）</label>' +
                  '<textarea class="textarea mono" id="debounce-command-windows" style="min-height:70px" placeholder="/查询=1.5\n/生成=5">' +
                  esc(commandText) + '</textarea>' +
                  '<span class="small faint">按单指令维度时使用；未列出的指令沿用主策略窗口</span></div>'
                : '') +
            '</div>' +
            '<div class="field" style="margin-top:12px"><label>模型调用测试</label>' +
              '<textarea class="textarea" id="debounce-test-text" style="min-height:70px">' + esc(st.debounceTestText) + '</textarea>' +
              '<div class="preview-actions"><button class="btn btn-primary sm" data-act="debounce-test">' +
              ui.icon('play') + '<span>测试</span></button>' +
              '<span class="small faint">测试框内容会直接发给所选语义模型，并显示判定结果与原始返回</span></div>' +
              '<pre id="debounce-test-result" class="small faint" style="white-space:pre-wrap;margin-top:8px">' +
              esc(testResult || '尚未测试') + '</pre></div>' +
            '</div>';
        }
        return '<div class="card"><div class="card-head"><div><h3>语义防抖</h3>' +
          '<p class="small muted">在消息送入对话大模型前，先判断你是否已经说完，再把连续输入合并成一批</p></div>' +
          ui.switch(!!d.enabled, 'data-field="debounce.enabled"') + '</div>' +
          '<p class="small faint">默认关闭。开启后，普通对话输入会先收集再释放；' +
          '两次输入间隔小于 ' + d.min_gap + ' 秒时保持静默收集，最长等待 ' + d.max_wait + ' 秒。</p>' +
          '<div class="preview-actions"><button class="btn btn-ghost sm" data-act="debounce-toggle">' +
          ui.icon('expand') + '<span>' + (st.debounceDetail ? '收起详细设置' : '详细设置') + '</span></button>' +
          '<span class="small faint" id="debounce-status">' + esc(statusText) + '</span></div>' +
          detail + '</div>';
      }

      function collectDebounceExtras() {
        var ta = root.querySelector('#debounce-command-windows');
        if (!ta) return;
        var out = {};
        ta.value.split(/\r?\n/).forEach(function (line) {
          var idx = line.search(/[=:：]/);
          if (idx <= 0) return;
          var key = line.slice(0, idx).trim();
          var val = Number(line.slice(idx + 1).trim());
          if (key && !isNaN(val)) out[key] = Math.max(1.5, Math.min(5.5, val));
        });
        setPath(st.expression, 'debounce.command_windows', out);
      }

      /* ---------------- 事件绑定 ---------------- */
      function wireTab() {
        wireFields();
        if (st.tab === 'voice') {
          if (st.peaks) drawWave(st.peaks, st.waveProgress);
          else drawEmptyWave();
        }
        if (st.tab === 'debounce') {
          var strategyEl = root.querySelector('[data-field="debounce.strategy"]');
          if (strategyEl) {
            strategyEl.addEventListener('change', function () {
              setTimeout(function () { if (st.tab === 'debounce') renderTab(); }, 0);
            });
          }
          var granularityEl = root.querySelector('[data-field="debounce.granularity"]');
          if (granularityEl) {
            granularityEl.addEventListener('change', function () {
              collectDebounceExtras();
              setTimeout(function () { if (st.tab === 'debounce') renderTab(); }, 0);
            });
          }
          var testInput = root.querySelector('#debounce-test-text');
          if (testInput) {
            testInput.addEventListener('input', function () { st.debounceTestText = testInput.value; });
          }
          var cmdEl = root.querySelector('#debounce-command-windows');
          if (cmdEl) cmdEl.addEventListener('change', collectDebounceExtras);
        }
        if (st.tab === 'text') {
          var previewInput = root.querySelector('#expr-preview-input');
          var debounceTimer = 0;
          if (previewInput) {
            previewInput.addEventListener('input', function () {
              st.previewText = previewInput.value;
              clearTimeout(debounceTimer);
              debounceTimer = setTimeout(function () { if (st.tab === 'text') runPreview(false); }, 380);
              st.timers.push(debounceTimer);
            });
          }
          // 进入文字 tab 时给出一次实时预览
          setTimeout(function () { if (st.tab === 'text') runPreview(false); }, 80);
        }
      }

      function bind() {
        ui.bind(root, {
          'save-expression': function (btn) {
            if (st.tab === 'emoji') collectMapping();
            if (st.tab === 'debounce') collectDebounceExtras();
            btn.disabled = true;
            rawPost('/api/expression', { action: 'save', config: { expression: st.expression, tts: st.tts } }).then(function (res) {
              if (res.expression) st.expression = deepMerge(defaultExpression(), res.expression);
              if (res.tts) st.tts = deepMerge(defaultTts(), res.tts);
              if (res.semantic_models) st.semanticModels = res.semantic_models;
              if (res.debounce_status) st.debounceStatus = res.debounce_status;
              syncMappingRows();
              ui.ok('表达配置已保存');
              render();
            }).catch(function (e) { ui.fail(e, '保存失败'); })
              .then(function () { btn.disabled = false; });
          },
          'debounce-toggle': function () {
            if (st.tab === 'debounce') collectDebounceExtras();
            st.debounceDetail = !st.debounceDetail;
            renderTab();
          },
          'debounce-test': function (btn) {
            var area = root.querySelector('#debounce-test-text');
            var out = root.querySelector('#debounce-test-result');
            var text = area ? area.value.trim() : '';
            st.debounceTestText = text;
            if (!text) { ui.info('先输入一段测试内容'); return; }
            btn.disabled = true;
            if (out) out.textContent = '正在调用语义模型…';
            rawPost('/api/expression', {
              action: 'debounce_test', text: text,
              provider: (st.expression.debounce || {}).provider || ''
            }).then(function (res) {
              var r = res.test || {};
              st.debounceTestResult = r;
              if (out) {
                out.textContent = (r.ok === false ? '调用失败：' : '') + (r.reason || '') +
                  (r.is_finished === true ? '\n判定：输入已完整' : r.is_finished === false && r.ok !== false ? '\n判定：输入尚未完整' : '') +
                  (r.model ? '\n模型：' + r.model : '') +
                  (r.raw ? '\n模型原始返回：\n' + r.raw : '');
              }
              if (res.semantic_models) st.semanticModels = res.semantic_models;
            }).catch(function (e) {
              st.debounceTestResult = { ok: false, reason: e.message || '请求失败' };
              if (out) out.textContent = '调用失败：' + (e.message || '请求失败');
              ui.fail(e, '语义模型测试失败');
            }).then(function () { btn.disabled = false; });
          },
          'expr-preview': function () { runPreview(false); },
          'expr-play': function () { runPreview(true); },
          'expr-peaks': function () { loadPeaks(); },
          'expr-tts-test': function () { ttsTest(); },
          'emoji-add-row': function () {
            collectMapping();
            st.mappingRows.push({ k: '', v: '' });
            renderTab();
          },
          'emoji-del-row': function (btn) {
            collectMapping();
            st.mappingRows.splice(Number(btn.getAttribute('data-row')), 1);
            var obj = {};
            st.mappingRows.forEach(function (r) { if (r.k) obj[r.k] = r.v; });
            setPath(st.expression, 'emoji.mapping', obj);
            renderTab();
          }
        });
      }

      /* ---------------- 文字预览 ---------------- */
      function runPreview(animate) {
        clearTimers();
        var body = root.querySelector('#expr-preview-body');
        var meta = root.querySelector('#expr-meta');
        if (!body) return;
        var text = (root.querySelector('#expr-preview-input') || {}).value || st.previewText;
        st.previewText = text;
        var typing = st.expression.text.typing_simulation;
        var speed = Number(st.expression.text.typing_speed) || 12;
        rawPost('/api/expression', { action: 'preview', text: text }).then(function (res) {
          var p = res.preview || {};
          if (res.expression) st.expression = deepMerge(defaultExpression(), res.expression);
          if (res.tts) st.tts = deepMerge(defaultTts(), res.tts);
          var chunks = (p.chunks && p.chunks.length) ? p.chunks : splitLocal(text);
          if (meta) meta.textContent = chunks.length + ' 段 · 延时 ' + (p.delay_ms != null ? p.delay_ms : st.expression.text.sentence_delay_ms) + 'ms';
          playChunks(body, chunks, animate, typing, speed, p.emoji);
        }).catch(function () {
          var chunks = splitLocal(text);
          if (meta) meta.textContent = chunks.length + ' 段 · 本地预览（接口不可用）';
          playChunks(body, chunks, animate, typing, speed, '');
        });
      }

      function playChunks(body, chunks, animate, typing, speed, emoji) {
        body.innerHTML = '';
        if (!chunks.length) { body.innerHTML = '<div class="preview-empty">输入一段文本试试</div>'; return; }
        var delay = Math.max(180, Number(st.expression.text.sentence_delay_ms) || 550);
        function addChunk(chunk, i) {
          var el = document.createElement('div');
          el.className = 'preview-msg';
          body.appendChild(el);
          var emojiSpan = (emoji && i === chunks.length - 1) ? '<span class="msg-emoji">' + esc(emoji) + '</span>' : '';
          var metaHtml = '<span class="msg-meta">第 ' + (i + 1) + ' / ' + chunks.length + ' 段</span>';
          if (!typing || !animate) {
            el.innerHTML = esc(chunk) + emojiSpan + metaHtml;
            body.scrollTop = body.scrollHeight;
            return;
          }
          var pos = 0;
          var textNode = document.createElement('span');
          el.appendChild(textNode);
          var interval = Math.max(20, 1000 / (speed * 2));
          var timer = setInterval(function () {
            pos += 1;
            textNode.textContent = chunk.slice(0, pos);
            if (pos >= chunk.length) {
              clearInterval(timer);
              el.insertAdjacentHTML('beforeend', emojiSpan + metaHtml);
              body.scrollTop = body.scrollHeight;
            }
          }, interval);
          st.timers.push(timer);
          body.scrollTop = body.scrollHeight;
        }
        if (!animate) {
          chunks.forEach(addChunk);
          return;
        }
        chunks.forEach(function (chunk, i) {
          var t = setTimeout(function () { addChunk(chunk, i); }, i * delay);
          st.timers.push(t);
        });
      }

      /* ---------------- 波形 ---------------- */
      function waveCanvas() { return root.querySelector('#wave-canvas'); }
      function wavePalette() {
        var light = document.documentElement.getAttribute('data-theme') === 'astr-light';
        return light ? {
          emptyBar: 'rgba(17,24,39,0.14)', emptyText: 'rgba(17,24,39,0.46)',
          axis: 'rgba(17,24,39,0.14)',
          active0: 'rgba(37,99,235,0.94)', active1: 'rgba(37,99,235,0.24)',
          idle0: 'rgba(124,58,237,0.72)', idle1: 'rgba(37,99,235,0.18)'
        } : {
          emptyBar: 'rgba(154,172,214,0.18)', emptyText: 'rgba(154,172,214,0.35)',
          axis: 'rgba(154,172,214,0.12)',
          active0: 'rgba(255,212,121,0.95)', active1: 'rgba(255,212,121,0.25)',
          idle0: 'rgba(183,155,255,0.8)', idle1: 'rgba(143,184,255,0.2)'
        };
      }

      function drawEmptyWave() {
        var canvas = waveCanvas();
        if (!canvas) return;
        var ctx = canvas.getContext('2d');
        var dpr = Math.min(window.devicePixelRatio || 1, 2);
        var w = canvas.clientWidth || 420, h = canvas.clientHeight || 140;
        var pal = wavePalette();
        canvas.width = w * dpr; canvas.height = h * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, w, h);
        ctx.strokeStyle = pal.emptyBar;
        ctx.lineWidth = 1;
        for (var i = 0; i < 24; i++) {
          var x = (i + 0.5) * (w / 24);
          var bh = 6 + Math.abs(Math.sin(i * 1.7)) * 26;
          ctx.beginPath();
          ctx.moveTo(x, h / 2 - bh / 2);
          ctx.lineTo(x, h / 2 + bh / 2);
          ctx.stroke();
        }
        ctx.fillStyle = pal.emptyText;
        ctx.font = '11px system-ui';
        ctx.textAlign = 'center';
        ctx.fillText('暂无波形', w / 2, h / 2 + 4);
      }

      function drawWave(peaks, progress) {
        var canvas = waveCanvas();
        if (!canvas || !peaks || !peaks.length) return drawEmptyWave();
        var ctx = canvas.getContext('2d');
        var dpr = Math.min(window.devicePixelRatio || 1, 2);
        var w = canvas.clientWidth || 420, h = canvas.clientHeight || 140;
        var pal = wavePalette();
        canvas.width = w * dpr; canvas.height = h * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, w, h);
        var n = peaks.length;
        var pad = 18, bottom = h - pad, top = pad;
        var bw = Math.max(2, (w - pad * 2) / n - 2);
        for (var i = 0; i < n; i++) {
          var v = Math.max(0.04, Number(peaks[i]) || 0);
          var bh = v * (bottom - top);
          var x = pad + i * ((w - pad * 2) / n);
          var active = progress >= 0 && i <= progress;
          var g = ctx.createLinearGradient(0, bottom - bh, 0, bottom);
          if (active) { g.addColorStop(0, pal.active0); g.addColorStop(1, pal.active1); }
          else { g.addColorStop(0, pal.idle0); g.addColorStop(1, pal.idle1); }
          ctx.fillStyle = g;
          var yy = bottom - bh;
          ctx.beginPath();
          if (ctx.roundRect) ctx.roundRect(x, yy, bw, bh, 2);
          else ctx.rect(x, yy, bw, bh);
          ctx.fill();
        }
        ctx.strokeStyle = pal.axis;
        ctx.beginPath(); ctx.moveTo(pad, bottom + 0.5); ctx.lineTo(w - pad, bottom + 0.5); ctx.stroke();
      }

      function applyPeaks(data, label) {
        var peaks = (data && data.peaks) || [];
        st.peaks = peaks;
        st.peaksInfo = data || {};
        st.waveProgress = -1;
        var typeEl = root.querySelector('#wave-type');
        if (typeEl) {
          var simulated = !!(data && data.simulated);
          typeEl.className = 'tag ' + (simulated ? '' : 'green');
          typeEl.textContent = simulated ? '模拟波形' : '真实波形';
        }
        var dur = root.querySelector('#wave-duration');
        if (dur) dur.textContent = '时长 ' + (data && data.duration ? data.duration + 's' : '—');
        var note = root.querySelector('#wave-note');
        if (note) {
          note.textContent = (data && data.simulated)
            ? (data.tts_error ? 'TTS 不可用，当前显示模拟波形：' + data.tts_error : '当前显示由文本生成的模拟波形')
            : (label || '已生成真实朗读波形');
        }
        drawWave(peaks, -1);
      }

      function loadPeaks() {
        var text = st.previewText || '今晚的风很轻，我把这句话读给你听。';
        api.get('/api/tts/peaks', { text: text, n: 48 }).then(function (res) {
          applyPeaks(res, '已生成朗读波形');
          if (res.tts_error) ui.info('SAPI 不可用，显示模拟波形');
        }).catch(function (e) {
          drawEmptyWave();
          ui.fail(e, '波形生成失败');
        });
      }

      function animateWave(peaks, durationMs) {
        clearTimeout(st.waveTimer);
        var n = peaks.length;
        var stepMs = Math.max(35, Math.min(160, (durationMs || n * 90) / n));
        st.waveProgress = -1;
        function tick() {
          st.waveProgress += 1;
          drawWave(peaks, st.waveProgress);
          if (st.waveProgress < n - 1) st.waveTimer = setTimeout(tick, stepMs);
        }
        tick();
      }

      function ttsTest() {
        var status = root.querySelector('#tts-status');
        var text = st.previewText || '今晚的风很轻，我把这句话读给你听。';
        if (status) { status.className = 'test-result busy'; status.textContent = '正在合成…'; }
        rawPost('/api/expression', { action: 'tts_test', text: text }).then(function (res) {
          var tts = res.tts || {};
          if (res.ok && tts.ok !== false) {
            if (status) { status.className = 'test-result ok'; status.textContent = '合成成功，正在播放'; }
            if (res.peaks) applyPeaks(res.peaks, '真实朗读波形');
            animateWave((res.peaks && res.peaks.peaks) || st.peaks || [], ((res.peaks && res.peaks.duration) || 2) * 1000);
            try {
              var audio = new Audio('/api/tts?text=' + encodeURIComponent(text.slice(0, 120)));
              st.audio = audio;
              audio.onended = function () { if (status) status.textContent = '播放结束'; };
              var p = audio.play();
              if (p && p.catch) p.catch(function () {
                if (status) { status.className = 'test-result err'; status.textContent = 'SAPI 不可用：浏览器无法播放或语音引擎异常'; }
              });
            } catch (e) { /* 忽略音频播放异常，状态已有提示 */ }
          } else {
            var err = (tts && tts.error) || '未知错误';
            if (status) {
              status.className = 'test-result err';
              status.textContent = 'SAPI 不可用：' + err;
            }
            if (res.peaks) applyPeaks(res.peaks);
            animateWave((res.peaks && res.peaks.peaks) || st.peaks || [], 1600);
            ui.err('语音合成失败：' + String(err).slice(0, 80));
          }
        }).catch(function (e) {
          if (status) { status.className = 'test-result err'; status.textContent = 'SAPI 不可用：' + (e.message || '请求失败'); }
          ui.fail(e, '试听失败');
        });
      }

      /* ---------------- 加载 ---------------- */
      Promise.all([
        api.soft('/api/expression', { expression: {}, tts: {} }),
        api.soft('/api/tts/voices', { voices: [] })
      ]).then(function (res) {
        st.expression = deepMerge(defaultExpression(), res[0].expression || {});
        st.tts = deepMerge(defaultTts(), res[0].tts || {});
        st.voices = (res[1] && res[1].voices) || [];
        st.voiceModel = res[0].voice_model || null;
        st.semanticModels = res[0].semantic_models || [];
        st.debounceStatus = res[0].debounce_status || null;
        syncMappingRows();
        render();
        bind();
      }).catch(function (e) {
        ui.fail(e, '表达配置加载失败');
        root.innerHTML = ui.head('表达', '') + ui.empty('暂时无法读取表达配置', '请确认后端服务已启动');
      });

      return function () {
        document.removeEventListener('cdl:themechange', onThemeChange);
        clearTimers();
      };
    }
  });

})();
