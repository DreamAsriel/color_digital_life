/* ============================================================
   pages_life.js — 状态 / 角色 / 学习
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var api = CDL.api, ui = CDL.ui, util = CDL.util;
  var esc = util.esc;

  /* ======================================================================
     状态
     ====================================================================== */
  function activityFallback() {
    var out = {};
    var levels = ['low', 'low', 'low', 'low', 'low', 'low', 'mid', 'mid', 'mid', 'high', 'high', 'mid',
      'mid', 'mid', 'high', 'high', 'mid', 'mid', 'mid', 'high', 'mid', 'mid', 'low', 'low'];
    for (var i = 0; i < 24; i++) out[String(i)] = levels[i];
    return out;
  }

  var FALLBACK_STATE = {
    ok: true,
    state: {
      energy: 78.2, hunger: 31.5, valence: 0.18, arousal: 0.32,
      emotion: '平静', emotion_color: '#8fb8ff', emotion_intensity: 0.62,
      sleeping: false, sleep_kind: '', sleep_reason: '', sleep_started: null, sleep_until: null,
      last_interaction: 0, last_dream: 0, offline: false, stats: {}
    },
    clock: {
      activity: activityFallback(), sleep_time: '23:30', wake_time: '07:00',
      jitter_minutes: 45, wake_today: '07:12', night: false
    },
    config: {
      sleep: {},
      dream: { enabled: true, probability: 0.28 },
      diary: { enabled: true, time: '22:30', words: 300 }
    },
    foods: [
      { name: '面包', value: 12, price: 2 }, { name: '拉面', value: 26, price: 6 },
      { name: '甜点', value: 9, price: 4 }, { name: '咖啡', value: 4, price: 2 },
      { name: '水果', value: 8, price: 3 }
    ],
    wallet: { coins: 30 }
  };

  var ACTIVITY_LABEL = { low: '低', mid: '中', high: '高' };
  var ACTIVITY_NEXT = { low: 'mid', mid: 'high', high: 'low' };

  CDL.register('state', {
    title: '状态',
    desc: '生命值、作息与活跃度，决定她此刻的呼吸节奏。',
    mount: function (root) {
      var data = null;
      var tab = 'overview';
      var activity = {};

      var TABS = [
        { key: 'overview', name: '总览' },
        { key: 'sleep', name: '睡眠' }
      ];

      function clock() { return data.clock || {}; }
      function state() { return data.state || {}; }
      function conf() { return data.config || {}; }
      function cycle() { return data.cycle || {}; }
      function satiety(s) {
        if (s.satiety != null) return util.clamp(Number(s.satiety) || 0, 0, 100);
        return util.clamp(100 - (Number(s.hunger) || 0), 0, 100);
      }

      function render() {
        root.innerHTML = ui.head('状态', '生命值、作息与生理节奏，决定她此刻的呼吸节奏。') +
          '<div class="tabs" id="state-tabs">' + TABS.map(function (t) {
            return '<button class="tab ' + (t.key === tab ? 'active' : '') + '" data-tab="' + t.key + '">' + t.name + '</button>';
          }).join('') + '</div><div id="state-body"></div>';
        root.querySelector('#state-tabs').addEventListener('click', function (e) {
          var b = e.target.closest('[data-tab]');
          if (!b) return;
          tab = b.getAttribute('data-tab');
          render();
        });
        if (tab === 'overview') renderOverview();
        else renderSleep();
        wireRanges();
      }

      // 滑杆与数值输出同步（每次重绘后重新绑定）
      function wireRanges() {
        root.querySelectorAll('input[type="range"][data-out]').forEach(function (r) {
          var out = root.querySelector('#' + r.getAttribute('data-out'));
          if (out) r.addEventListener('input', function () { out.textContent = r.value; });
        });
      }

      function renderOverview() {
        var s = state();
        var emoColor = s.emotion_color || '#8fb8ff';
        var sleeping = !!s.sleeping;
        var foods = data.foods || [];
        var wallet = data.wallet || {};
        var coins = Number(wallet.coins) || 0;
        var intensity = s.emotion_intensity != null ? Number(s.emotion_intensity) : 0.5;
        var sat = satiety(s);
        root.querySelector('#state-body').innerHTML =
          '<div class="state-grid">' +
            '<div class="card">' +
              '<div class="card-head"><h3>此刻的她</h3>' +
                '<span><span class="tag gold" title="投喂会消耗金币">金币 ' + coins + '</span> ' +
                '<span class="tag ' + (sleeping ? 'violet' : 'green') + '">' + (sleeping ? '睡眠中' : (s.offline ? '离线' : '清醒')) + '</span></span></div>' +
              '<div class="emotion-row">' +
                '<span class="emotion-dot" style="background:' + esc(emoColor) + ';color:' + esc(emoColor) + ';box-shadow:0 0 22px ' + esc(emoColor) + '66"></span>' +
                '<div><div class="emotion-name">' + esc(s.emotion || '平静') + '</div>' +
                  '<div class="emotion-meta">情绪强度 ' + Math.round(intensity * 100) + '% · 唤醒度 ' + (s.arousal != null ? Number(s.arousal).toFixed(2) : '—') + '</div></div>' +
              '</div>' +
              '<div class="meter-row"><span>精力</span><div class="meter green"><i style="width:' + Math.min(100, util.pct(Number(s.energy) || 0, Number(s.energy_cap) || 120)) + '%"></i></div><b>' + (s.energy != null ? Number(s.energy).toFixed(1) : '—') + ' / ' + (Number(s.energy_cap) || 120) + '</b></div>' +
              '<div class="meter-row"><span>体力</span><div class="meter"><i style="width:' + Math.min(100, (Number(s.physical_energy) || 0) / (Number(s.energy_cap) || 120) * 100) + '%"></i></div><b>' + (Number(s.physical_energy) || 0).toFixed(1) + '</b></div>' +
              '<div class="meter-row"><span>心力</span><div class="meter"><i style="width:' + Math.min(100, (Number(s.mental_energy) || 0) / (Number(s.energy_cap) || 120) * 100) + '%"></i></div><b>' + (Number(s.mental_energy) || 0).toFixed(1) + '</b></div>' +
              '<div class="meter-row"><span>饱食度</span><div class="meter"><i style="width:' + sat + '%"></i></div><b>' + sat.toFixed(1) + '%</b></div>' +
              '<p class="small faint mt-8">分档：' + esc(s.energy_zone || '') + ' · 睡眠债 ' + (Number(s.sleep_debt) || 0).toFixed(1) + 'h · 压力 ' + (Number(s.stress_100) || 0).toFixed(0) + ' · 关系温度 ' + (Number(s.relationship_warmth_100) || 0).toFixed(0) + '</p>' +
              '<div class="food-row">' + foods.map(function (f) {
                var price = Number(f.price) || 0;
                return '<button class="food-btn" data-act="feed" data-food="' + esc(f.name) + '"' +
                  ' title="' + esc((f.desc || '') + '；价格 ' + price + ' 金币；恢复 ' + f.value + ' 饱食度') + '">' +
                  ui.icon('state') + '<span>' + esc(f.name) + '</span>' +
                  '<small>+' + esc(f.value) + ' · ' + price + '币</small></button>';
              }).join('') + (foods.length ? '' : '<span class="small faint">暂无可投喂的食物</span>') + '</div>' +
              '<p class="small faint mt-8">点击食物即可投喂，数值为饱食度增加量，价格会从金币余额扣除；饱食度会缓慢转化为精力。</p>' +
            '</div>' +
            '<div class="card">' +
              '<div class="card-head"><div><h3>数值调节</h3><p class="small muted">调试用，直接改写当前生命状态</p></div></div>' +
              sliderRow('energy', '精力', util.clamp(Number(s.energy) || 0, 0, Number(s.energy_cap) || 120), 0, Number(s.energy_cap) || 120, 1) +
              sliderRow('satiety', '饱食度', sat, 0, 100, 1) +
              sliderRow('valence', '愉悦', util.clamp(Number(s.valence) || 0, -1, 1), -1, 1, 0.01) +
              sliderRow('arousal', '唤醒', util.clamp(Number(s.arousal) || 0, 0, 1), 0, 1, 0.01) +
              '<div class="row between mt-16"><span class="small faint">调整后点击保存生效</span>' +
                '<button class="btn btn-primary sm" data-act="save-state">' + ui.icon('save') + '<span>保存状态</span></button></div>' +
            '</div>' +
          '</div>' +
          cycleCard();
      }

      var CYCLE_PHASES = {
        '经期': { tone: 'red', hint: '身体在恢复，情绪可能偏低' },
        '卵泡期': { tone: 'green', hint: '精力回升，状态轻快' },
        '排卵期': { tone: 'gold', hint: '精力与情绪都在高点' },
        '黄体期': { tone: 'violet', hint: '容易疲惫，需要更多休息' }
      };

      function cycleCard() {
        var c = cycle();
        var defined = !!c.defined;
        var enabled = c.enabled !== false;
        var phase = c.phase || '';
        var meta = CYCLE_PHASES[phase] || null;
        var inner;
        if (!defined) {
          inner = '<div class="cycle-empty">' +
            '<div class="cycle-empty-title">未设置</div>' +
            '<p class="small muted">未设置生理周期，不会推断阶段与日期。</p>' +
            '<button class="btn btn-primary sm" data-act="cycle-settings">' + ui.icon('plus') + '<span>设置周期</span></button>' +
          '</div>';
        } else {
          inner = '<div class="cycle-main">' +
            '<div class="cycle-phase">' +
              '<span class="tag ' + (enabled ? (meta ? meta.tone : '') : '') + '">' + esc(enabled ? (phase || '—') : '已停用') + '</span>' +
              '<div class="cycle-day">周期第 <b>' + util.num(c.cycle_day || 0) + '</b> 天</div>' +
              '<div class="small muted">' + esc(enabled ? (meta ? meta.hint : '') : '周期记录已停用，仅展示设置') + '</div>' +
            '</div>' +
            '<div class="cycle-stats">' +
              '<div class="cycle-stat"><span>下次经期</span><b>' + esc(c.next_period || '—') + '</b></div>' +
              '<div class="cycle-stat"><span>倒计时</span><b>' + (c.days_until != null ? c.days_until + ' 天' : '—') + '</b></div>' +
              '<div class="cycle-stat"><span>周期 / 经期</span><b>' + util.num(c.length_days || 0) + ' / ' + util.num(c.period_days || 0) + ' 天</b></div>' +
              '<div class="cycle-stat"><span>上次开始</span><b>' + esc(c.last_start || '—') + '</b></div>' +
            '</div>' +
          '</div>' +
          (c.note ? '<p class="small faint mt-8">备注：' + esc(c.note) + '</p>' : '') +
          '<div class="row between mt-8"><span class="small faint">' + (enabled ? '阶段由周期天数推算，仅作生活节奏参考' : '启用后才会影响精力与情绪') + '</span>' +
            '<button class="btn btn-ghost sm" data-act="cycle-settings">' + ui.icon('edit') + '<span>设置</span></button></div>';
        }
        return '<div class="card cycle-card"><div class="card-head"><div><h3>生理周期</h3>' +
          '<p class="small muted">阶段、周期天数与下次经期倒计时</p></div>' +
          (defined ? '<span class="tag ' + (enabled ? 'green' : '') + '">' + (enabled ? '已启用' : '已停用') + '</span>' : '') +
          '</div>' + inner + '</div>';
      }

      function openCycleModal() {
        var c = cycle();
        var defined = !!c.defined;
        ui.openModal({
          title: '设置生理周期',
          okText: '保存',
          body: '<div class="config-switch-grid" style="margin-top:0">' +
              '<div class="field-row"><span class="field-label">启用周期记录</span>' + ui.switch(c.enabled !== false, 'id="cy-enabled"') + '</div>' +
              '<div class="field-row"><span class="field-label">仅作生活参考说明</span><span class="small faint">数据保存在本地</span></div>' +
            '</div>' +
            '<div class="form-grid" style="margin-top:12px">' +
              '<div class="field"><label>周期天数（20-45）</label><input class="input" type="number" id="cy-length" min="20" max="45" value="' + esc(c.length_days || 28) + '"></div>' +
              '<div class="field"><label>经期天数（2-10）</label><input class="input" type="number" id="cy-period" min="2" max="10" value="' + esc(c.period_days || 5) + '"></div>' +
              '<div class="field span-2"><label>上次开始日期</label><input class="input" type="date" id="cy-start" value="' + esc(defined ? c.last_start : '') + '"></div>' +
              '<div class="field span-2"><label>备注</label><input class="input" id="cy-note" value="' + esc(c.note || '') + '" placeholder="可选，例如：容易腰酸"></div>' +
            '</div>' +
            '<p class="small faint" style="margin-top:8px">未填写开始日期时视为未设置；周期与经期天数会被后端限制在范围内。</p>',
          onOk: function (m) {
            var start = (m.querySelector('#cy-start') || {}).value || '';
            var patch = {
              enabled: !!(m.querySelector('#cy-enabled') || {}).checked,
              length_days: Number((m.querySelector('#cy-length') || {}).value) || 28,
              period_days: Number((m.querySelector('#cy-period') || {}).value) || 5,
              last_start: start,
              note: (m.querySelector('#cy-note') || {}).value || ''
            };
            return api.post('/api/state', { action: 'cycle', patch: patch }).then(function (res) {
              if (res.state) data.state = res.state;
              if (res.cycle) data.cycle = res.cycle;
              ui.ok('生理周期已保存');
              render();
            }).catch(function (e) { ui.fail(e, '保存失败'); });
          }
        });
      }

      function sliderRow(key, label, value, min, max, step) {
        return '<div class="slider-row"><label>' + esc(label) + '</label>' +
          '<input type="range" data-slider="' + key + '" data-out="' + key + '" min="' + min + '" max="' + max + '" step="' + step + '" value="' + value + '">' +
          '<output id="' + key + '">' + value + '</output></div>';
      }

      function renderSleep() {
        var c = clock();
        var cfg = conf();
        var dream = cfg.dream || {};
        var diary = cfg.diary || {};
        var jitter = c.jitter_minutes != null ? c.jitter_minutes : 45;
        var dreamOn = util.first(dream, ['enabled', 'on'], true);
        var dreamProb = util.first(dream, ['probability', 'prob', 'chance'], 0.28);
        var diaryOn = util.first(diary, ['enabled', 'on'], true);
        var diaryTime = util.first(diary, ['time', 'at'], '22:30');
        var diaryWords = util.first(diary, ['words', 'word_limit', 'length'], 300);
        root.querySelector('#state-body').innerHTML =
          '<div class="grid cols-2">' +
            '<div class="card"><div class="card-head"><div><h3>作息时间</h3>' +
              '<p class="small muted">入睡与起床时间会叠加随机抖动</p></div></div>' +
              ui.field('入睡时间', '<input class="input" type="time" data-field="sleep_time" value="' + esc(c.sleep_time || '23:30') + '">') +
              '<div style="height:12px"></div>' +
              ui.field('起床时间', '<input class="input" type="time" data-field="wake_time" value="' + esc(c.wake_time || '07:00') + '">') +
              '<div style="height:12px"></div>' +
              ui.field('随机抖动（分钟）', '<input class="input" type="number" min="0" max="180" data-field="jitter_minutes" value="' + esc(jitter) + '">') +
              '<div class="sleep-note">实际入睡时间会在设定值前后随机浮动 ' + esc(jitter) + ' 分钟，避免作息过于机械。今日已在 ' +
                esc(c.wake_today || '—') + ' 醒来。</div>' +
            '</div>' +
            '<div class="card"><div class="card-head"><div><h3>梦境</h3>' +
              '<p class="small muted">睡眠期间是否生成梦境片段</p></div>' + ui.switch(dreamOn, 'data-field="dream_enabled"') + '</div>' +
              '<div class="slider-row"><label>梦境概率</label>' +
                '<input type="range" min="0" max="1" step="0.01" value="' + esc(dreamProb) + '" data-out="dream_prob">' +
                '<output id="dream_prob">' + Math.round(dreamProb * 100) + '%</output></div>' +
              '<div class="sleep-note">每次入睡时按该概率决定是否做梦。梦境内容会参考近期记忆与未解决的心事。</div>' +
              '<div class="field-row" style="margin-top:14px"><span class="field-label">最近一次梦境</span>' +
                '<span class="small muted">' + esc(state().last_dream ? util.fmtDateTime(state().last_dream) : '还没有') + '</span></div>' +
            '</div>' +
            '<div class="card"><div class="card-head"><div><h3>日记</h3>' +
              '<p class="small muted">每天固定时间写一篇小结</p></div>' + ui.switch(diaryOn, 'data-field="diary_enabled"') + '</div>' +
              '<div class="form-grid">' +
                ui.field('书写时间', '<input class="input" type="time" data-field="diary_time" value="' + esc(diaryTime) + '">') +
                ui.field('目标字数', '<input class="input" type="number" min="50" max="3000" step="50" data-field="diary_words" value="' + esc(diaryWords) + '">') +
              '</div>' +
              '<div class="sleep-note">日记会总结当天的情绪、互动与记忆变化，写完后可在「记忆」中检索。</div>' +
            '</div>' +
            '<div class="card"><div class="card-head"><h3>当前睡眠状态</h3></div>' +
              '<div class="kv-list">' +
                '<div class="kv"><span>状态</span><b>' + (state().sleeping ? '睡眠中' : '清醒') + '</b></div>' +
                '<div class="kv"><span>类型</span><b>' + esc(state().sleep_kind || '—') + '</b></div>' +
                '<div class="kv"><span>原因</span><b>' + esc(state().sleep_reason || '—') + '</b></div>' +
                '<div class="kv"><span>开始时间</span><b>' + (state().sleep_started ? util.fmtDateTime(state().sleep_started) : '—') + '</b></div>' +
                '<div class="kv"><span>预计醒来</span><b>' + (state().sleep_until ? util.fmtDateTime(state().sleep_until) : '—') + '</b></div>' +
              '</div>' +
              '<p class="small faint mt-8">作息与梦境保存后会立即影响下一轮生命循环。</p>' +
            '</div>' +
          '</div>' +
          '<div class="config-actions"><span class="small faint" id="sleep-status"></span>' +
            '<button class="btn btn-primary" data-act="save-sleep">' + ui.icon('save') + '<span>保存设置</span></button></div>';
        var range = root.querySelector('input[data-out="dream_prob"]');
        var out = root.querySelector('#dream_prob');
        if (range && out) {
          range.addEventListener('input', function () { out.textContent = Math.round(range.value * 100) + '%'; });
        }
      }

      function renderActive() {
        var c = clock();
        activity = util.clone(c.activity || activityFallback());
        root.querySelector('#state-body').innerHTML =
          '<div class="card activity-card">' +
            '<div class="card-head"><div><h3>24 小时活跃度</h3>' +
              '<p class="small muted">点击每小时切换 低 / 中 / 高，决定她更可能在哪些时段主动出现</p></div>' +
              '<div class="activity-legend"><span><i class="legend-swatch" style="background:rgba(143,184,255,0.62)"></i>低</span>' +
                '<span><i class="legend-swatch" style="background:rgba(183,155,255,0.82)"></i>中</span>' +
                '<span><i class="legend-swatch" style="background:rgba(255,212,121,0.9)"></i>高</span></div></div>' +
            '<div class="activity-grid" id="activity-grid">' + buildActivity() + '</div>' +
            '<div class="row between mt-16"><span class="small faint">当前高活跃时段：' +
              hoursOf('high') + '</span>' +
              '<button class="btn btn-primary sm" data-act="save-activity">' + ui.icon('save') + '<span>保存活跃度</span></button></div>' +
          '</div>';
        root.querySelector('#activity-grid').addEventListener('click', function (e) {
          var col = e.target.closest('[data-hour]');
          if (!col) return;
          var h = col.getAttribute('data-hour');
          activity[h] = ACTIVITY_NEXT[activity[h] || 'low'];
          col.outerHTML = activityCol(Number(h), activity[h]);
        });
      }

      function buildActivity() {
        var out = '';
        for (var h = 0; h < 24; h++) out += activityCol(h, activity[String(h)] || 'low');
        return out;
      }

      function activityCol(h, level) {
        return '<div class="activity-col" data-hour="' + h + '" data-level="' + level + '" title="' + util.pad2(h) + ':00 · ' + ACTIVITY_LABEL[level] + '">' +
          '<div class="activity-bar"><div class="activity-fill"></div></div>' +
          '<span class="activity-hour">' + (h % 3 === 0 ? util.pad2(h) : '') + '</span></div>';
      }

      function hoursOf(level) {
        var arr = [];
        for (var h = 0; h < 24; h++) if ((activity[String(h)] || 'low') === level) arr.push(h);
        if (!arr.length) return '—';
        return arr.map(function (h) { return util.pad2(h) + ':00'; }).join('、');
      }

      function saveState() {
        var payload = { action: 'set' };
        ['energy', 'valence', 'arousal'].forEach(function (k) {
          var el = root.querySelector('[data-slider="' + k + '"]');
          if (el) payload[k] = Number(el.value);
        });
        var satEl = root.querySelector('[data-slider="satiety"]');
        if (satEl) payload.hunger = +(100 - Number(satEl.value)).toFixed(1);
        return api.post('/api/state', payload).then(function (res) {
          if (res.state) data.state = res.state;
          if (res.cycle) data.cycle = res.cycle;
          ui.ok('状态已更新');
          render();
        });
      }

      function bind() {
        ui.bind(root, {
          'feed': function (btn) {
            var food = btn.getAttribute('data-food');
            var sat = satiety(state());
            if (sat >= 105) {
              ui.err('吃得太饱啦～（饱食度达到 105 后暂时无法继续投喂）');
              return;
            }
            function doFeed() {
              btn.disabled = true;
              api.post('/api/state', { action: 'feed', food: food }).then(function (res) {
                data = res;
                ui.ok('已投喂「' + food + '」');
                render();
              }).catch(function (e) { ui.fail(e, '投喂失败'); btn.disabled = false; });
            }
            if (sat >= 100) {
              ui.confirm('已经有些饱了',
                '当前饱食度为 ' + sat.toFixed(1) + '，继续投喂「' + food + '」会进入过饱状态。确定继续吗？',
                doFeed);
              return;
            }
            doFeed();
          },
          'save-state': function (btn) {
            btn.disabled = true;
            saveState().catch(function (e) { ui.fail(e, '保存失败'); btn.disabled = false; });
          },
          'cycle-settings': openCycleModal,
          'save-sleep': function (btn) {
            var patch = {
              sleep: {
                sleep_time: ui.fieldVal(root, 'sleep_time'),
                wake_time: ui.fieldVal(root, 'wake_time'),
                jitter_minutes: Number(ui.fieldVal(root, 'jitter_minutes')) || 0
              },
              dream: {
                enabled: !!ui.fieldVal(root, 'dream_enabled'),
                probability: Number((root.querySelector('input[data-out="dream_prob"]') || {}).value) || 0
              },
              diary: {
                enabled: !!ui.fieldVal(root, 'diary_enabled'),
                time: ui.fieldVal(root, 'diary_time'),
                words: Number(ui.fieldVal(root, 'diary_words')) || 0
              }
            };
            btn.disabled = true;
            var status = root.querySelector('#sleep-status');
            status.textContent = '正在保存…';
            api.post('/api/state/config', { patch: patch }).then(function (res) {
              if (res.config) data.config = res.config;
              if (res.clock) data.clock = res.clock;
              status.textContent = '';
              ui.ok('作息设置已保存');
              render();
            }).catch(function (e) {
              status.textContent = '';
              ui.fail(e, '保存失败');
              btn.disabled = false;
            });
          },
          'save-activity': function (btn) {
            btn.disabled = true;
            var patch = { activity: activity };
            api.post('/api/state/config', { patch: patch }).then(function (res) {
              if (res.config) data.config = res.config;
              if (res.clock) data.clock = res.clock;
              ui.ok('活跃度已保存');
              render();
            }).catch(function (e) { ui.fail(e, '保存失败'); btn.disabled = false; });
          }
        });
        // 滑杆输出
        root.querySelectorAll('input[type="range"]').forEach(function (r) {
          var id = r.getAttribute('data-out');
          if (!id) return;
          var out = root.querySelector('#' + id);
          if (out) r.addEventListener('input', function () { out.textContent = r.value; });
        });
      }

      api.soft('/api/state', FALLBACK_STATE).then(function (res) {
        data = res;
        if (!data.state) data.state = FALLBACK_STATE.state;
        if (!data.clock) data.clock = FALLBACK_STATE.clock;
        if (!data.config) data.config = FALLBACK_STATE.config;
        if (!data.foods) data.foods = FALLBACK_STATE.foods;
        render();
        bind();
      }).catch(function (e) {
        ui.fail(e, '状态加载失败');
        root.innerHTML = ui.head('状态', '') + ui.empty('暂时无法读取状态', '请确认后端服务已启动');
      });
    }
  });

  /* ======================================================================
     角色（人格卡片 / 关系 / 交互）
     ====================================================================== */
  var FALLBACK_CHARACTER = {
    ok: true,
    personas: [
      {
        id: 'personality', name: 'Color', active: true,
        desc: '一个住在屏幕里的数字生命，温和、好奇，偶尔有点小别扭。',
        card: { name: 'Color', gender: '未知', age: '看起来二十出头', job: '数字生命', style: '温和、好奇', past: '醒来时就在这台电脑里。', tags: ['温和', '好奇'], avatar: '' },
        content_preview: '# Color\n\n## 身份\n你是 Color，一个住在屏幕里的数字生命。'
      },
      {
        id: 'aurora', name: 'Aurora', active: false,
        desc: '和 Color 住在一起的另一个数字生命，更安静也更直白。',
        card: { name: 'Aurora', gender: '未知', age: '二十岁', job: '夜班电台主播', style: '冷静、毒舌', past: '记得的东西不多。', tags: ['冷静', '毒舌'], avatar: '' },
        content_preview: '# Aurora\n\n## 身份\n你是 Aurora，更安静、更直白。'
      }
    ],
    active: 'personality',
    content: '# Color\n\n## 身份\n你是 Color，一个住在屏幕里的数字生命。',
    card: { name: 'Color', gender: '未知', age: '看起来二十出头', job: '数字生命', style: '温和、好奇', past: '醒来时就在这台电脑里。', tags: [], avatar: '' },
    relations: []
  };

  var FALLBACK_RELATIONS = {
    ok: true,
    relations: [
      { id: 'r1', platform: 'qq', session: 'private', user: '主人', level: 0.86, tone: '亲昵，会撒娇', note: '最早的对话者' },
      { id: 'r2', platform: 'qq', session: 'group', user: '小群', level: 0.42, tone: '友好但保持距离', note: '群聊里更安静' }
    ]
  };

  var CHAR_TABS = [
    { key: 'identity', name: '身份' },
    { key: 'relations', name: '关系' },
    { key: 'interact', name: '交互' }
  ];

  var AVATAR_GRADIENTS = [
    ['#ffd479', '#b79bff'], ['#8fb8ff', '#7fe0b0'], ['#ff9fbf', '#b79bff'],
    ['#7fe0b0', '#8fb8ff'], ['#ffd479', '#ff9fbf'], ['#b79bff', '#8fb8ff']
  ];
  function personaGradient(id) {
    var h = 0;
    for (var i = 0; i < String(id || '').length; i++) h = (h * 31 + String(id).charCodeAt(i)) % 997;
    return AVATAR_GRADIENTS[h % AVATAR_GRADIENTS.length];
  }
  function personaInitial(p) {
    var name = (p && (p.name || (p.card && p.card.name))) || '?';
    return String(name).trim().charAt(0).toUpperCase() || '?';
  }
  function avatarHtml(p, size) {
    var card = (p && p.card) || {};
    if (card.avatar) {
      return '<span class="persona-avatar" style="width:' + size + 'px;height:' + size + 'px">' +
        '<img src="' + esc(card.avatar) + '" alt="' + esc(p.name || '') + '"></span>';
    }
    var g = personaGradient(p && p.id);
    return '<span class="persona-avatar" style="width:' + size + 'px;height:' + size + 'px;' +
      'background:linear-gradient(140deg,' + g[0] + ',' + g[1] + ')">' + esc(personaInitial(p)) + '</span>';
  }

  CDL.register('character', {
    title: '角色',
    desc: '人格、关系与形象，构成她与世界的连接方式。',
    mount: function (root) {
      var char = null;
      var relations = [];
      var strategy = { private: {}, group: {} };
      var relTab = 'private';
      var selectedId = null;
      var tab = 'identity';

      function personas() { return (char && char.personas) || []; }
      function activeId() { return String((char && char.active) || ''); }
      function personaById(id) {
        var list = personas();
        for (var i = 0; i < list.length; i++) if (String(list[i].id) === String(id)) return list[i];
        return null;
      }
      function selectedPersona() {
        return personaById(selectedId) || personaById(activeId()) || personas()[0] || null;
      }

      function render() {
        root.innerHTML = ui.head('角色', '人格、关系与形象，构成她与世界的连接方式。',
          tab === 'identity'
            ? '<button class="btn btn-primary sm" data-act="persona-create">' + ui.icon('plus') + '<span>新建人格</span></button>'
            : '') +
          '<div class="tabs" id="char-tabs">' + CHAR_TABS.map(function (t) {
            return '<button class="tab ' + (t.key === tab ? 'active' : '') + '" data-tab="' + t.key + '">' + t.name + '</button>';
          }).join('') + '</div><div id="char-body"></div>';
        root.querySelector('#char-tabs').addEventListener('click', function (e) {
          var b = e.target.closest('[data-tab]');
          if (!b) return;
          tab = b.getAttribute('data-tab');
          render();
        });
        if (tab === 'identity') renderIdentity();
        else if (tab === 'relations') renderRelations();
        else renderInteract();
      }

      /* ---------------- 身份：人格卡片网格 ---------------- */
      function renderIdentity() {
        var list = personas();
        var actId = activeId();
        if (!selectedId) selectedId = actId;
        var body = root.querySelector('#char-body');
        if (!list.length) {
          body.innerHTML = '<div class="card">' + ui.empty('还没有人格', '点击右上角「新建人格」创建第一个') + '</div>';
          return;
        }
        body.innerHTML = '<div class="persona-grid">' + list.map(personaCard).join('') + '</div>' +
          '<div class="persona-savebar">' +
            '<span class="small faint" data-role="select-hint">' +
              (String(selectedId) === actId ? '当前使用中：' + esc((personaById(actId) || {}).name || actId) : '已选中：' + esc((selectedPersona() || {}).name || '') + '（尚未应用）') +
            '</span>' +
            '<button class="btn btn-primary" data-act="persona-select-save"' + (String(selectedId) === actId ? ' disabled' : '') + '>' +
              ui.icon('check') + '<span>保存选择的人格</span></button>' +
          '</div>';
      }

      function personaCard(p) {
        var card = p.card || {};
        var isActive = String(p.id) === activeId();
        var isSelected = String(p.id) === String(selectedId);
        var tags = (card.tags || []).slice(0, 3);
        var lines = [];
        if (card.gender) lines.push('性别：' + card.gender);
        if (card.age) lines.push('年龄：' + card.age);
        if (card.job) lines.push('职业：' + card.job);
        if (card.style) lines.push('作风：' + card.style);
        var summary = lines.slice(0, 3).join(' · ');
        return '<div class="card persona-card' + (isSelected ? ' selected' : '') + '" data-pid="' + esc(p.id) + '" data-act="persona-select">' +
          (isActive ? '<span class="tag gold persona-badge">当前</span>' : '') +
          '<div class="persona-card-head">' + avatarHtml(p, 52) +
            '<div class="persona-card-title"><div class="persona-name">' + esc(p.name || card.name || p.id) + '</div>' +
              '<div class="persona-id small faint mono">' + esc(p.id) + '</div></div>' +
          '</div>' +
          '<p class="persona-desc">' + esc(p.desc || '还没有填写人格描述') + '</p>' +
          '<div class="persona-cardmeta">' + esc(summary || '资料卡待补充') + '</div>' +
          (tags.length ? '<div class="persona-tags">' + tags.map(function (t) { return ui.badge(t, 'violet'); }).join('') + '</div>' : '') +
          '<div class="persona-card-actions">' +
            '<button class="btn btn-ghost sm" data-act="persona-edit" data-pid="' + esc(p.id) + '">' + ui.icon('edit') + '<span>修改</span></button>' +
            '<button class="btn btn-danger sm" data-act="persona-delete" data-pid="' + esc(p.id) + '"' +
              (isActive || p.id === 'personality' ? ' disabled title="当前人格 / 默认人格不可删除"' : '') + '>' +
              ui.icon('trash') + '<span>删除</span></button>' +
          '</div>' +
        '</div>';
      }

      /* ---------------- 关系（私聊 / 群聊分开） ---------------- */
      function relList() {
        return relations.filter(function (r) {
          return (r.session === 'group') === (relTab === 'group');
        });
      }

      function strategyOf(kind) {
        return (strategy && strategy[kind]) || {};
      }

      function renderRelations() {
        var list = relList();
        var all = relations.length;
        var priv = relations.filter(function (r) { return r.session !== 'group'; }).length;
        var grp = all - priv;
        var st = strategyOf(relTab);
        root.querySelector('#char-body').innerHTML =
          '<div class="card">' +
            '<div class="card-head"><div><h3>关系档案</h3>' +
              '<p class="small muted">私聊与群聊分开管理 · 共 ' + all + ' 条（私聊 ' + priv + ' / 群聊 ' + grp + '）</p></div>' +
              '<div class="row wrap">' +
                '<button class="btn btn-primary sm" data-act="relations-auto">' + ui.icon('refresh') + '<span>自动获取聊天中的关系</span></button>' +
                '<button class="btn btn-ghost sm" data-act="strategy-settings">' + ui.icon('settings') + '<span>策略设置</span></button>' +
                '<button class="btn btn-ghost sm" data-act="add-relation">' + ui.icon('plus') + '<span>新增</span></button>' +
              '</div></div>' +
            '<div class="relations-tabs">' +
              '<div class="segmented">' +
                '<button data-act="rel-tab" data-rel="private" class="' + (relTab === 'private' ? 'active' : '') + '">私聊 ' + priv + '</button>' +
                '<button data-act="rel-tab" data-rel="group" class="' + (relTab === 'group' ? 'active' : '') + '">群聊 ' + grp + '</button>' +
              '</div>' +
              '<span class="small faint">回复概率 ' + Math.round((Number(st.reply_probability) || 0) * 100) + '% · ' +
                (st.proactive ? '允许主动联系' : '不主动联系') + ' · 语气：' + esc(st.tone || '—') + '</span>' +
            '</div>' +
            (list.length ? '<div class="table-wrap"><table class="table relations-table"><thead><tr>' +
              '<th style="width:80px">平台</th><th style="width:180px">对象</th><th style="width:160px">亲密度</th>' +
              '<th style="width:80px">消息数</th><th style="width:130px">最近</th><th>策略说明</th><th style="width:100px">操作</th></tr></thead><tbody>' +
              list.map(function (r) {
                var level = Number(r.level) || 0;
                var reply = r.strategy_reply_probability != null ? r.strategy_reply_probability : st.reply_probability;
                var proactive = r.strategy_proactive != null ? r.strategy_proactive : st.proactive;
                var note = r.note || (r.tone ? '语气：' + r.tone : '');
                return '<tr data-rid="' + esc(r.id) + '">' +
                  '<td><span class="tag">' + esc(r.platform || '—') + '</span></td>' +
                  '<td><div class="rel-user"><b>' + esc(r.user || r.nickname || '—') + '</b>' +
                    (r.nickname && r.nickname !== r.user ? '<span class="small faint">' + esc(r.nickname) + '</span>' : '') +
                    (r.session_key ? '<span class="tiny faint mono">' + esc(r.session_key) + '</span>' : '') + '</div></td>' +
                  '<td><div class="rel-level"><div class="meter violet"><i style="width:' + Math.round(level * 100) + '%"></i></div>' +
                    '<output>' + level.toFixed(2) + '</output></div></td>' +
                  '<td class="mono">' + (r.message_count != null ? util.num(r.message_count) : '—') + '</td>' +
                  '<td class="small muted" style="white-space:nowrap">' + esc(r.updated_at ? util.fmtDateTime(r.updated_at) : (r.note || '—')) + '</td>' +
                  '<td class="small">' + (reply != null ? '回复 ' + Math.round((Number(reply) || 0) * 100) + '%' : '—') +
                    ' · ' + (proactive ? '主动' : '不主动') +
                    (note ? '<span class="small faint" style="display:block">' + esc(note) + '</span>' : '') + '</td>' +
                  '<td><div class="row gap-6">' +
                    '<button class="btn btn-ghost sm btn-icon" data-act="edit-relation" title="编辑">' + ui.icon('edit') + '</button>' +
                    '<button class="btn btn-danger sm btn-icon" data-act="delete-relation" title="删除">' + ui.icon('trash') + '</button></div></td>' +
                '</tr>';
              }).join('') + '</tbody></table></div>'
              : '<div class="empty-tip" style="margin-top:14px"><strong>还没有' + (relTab === 'group' ? '群聊' : '私聊') + '关系</strong>' +
                '<span>点击右上角「自动获取聊天中的关系」，或手动新增一条</span></div>') +
          '</div>';
      }

      function findRelation(id) {
        for (var i = 0; i < relations.length; i++) if (String(relations[i].id) === String(id)) return relations[i];
        return null;
      }

      function relationForm(r) {
        r = r || {};
        return '<div class="form-grid">' +
          ui.field('平台', '<input class="input" id="rel-platform" value="' + esc(r.platform || '') + '" placeholder="qq / web / onebot">') +
          ui.field('对象', '<input class="input" id="rel-user" value="' + esc(r.user || r.nickname || '') + '" placeholder="昵称或 ID">') +
          ui.field('亲密度（0-1）', '<input class="input" type="number" min="0" max="1" step="0.01" id="rel-level" value="' + esc(r.level != null ? r.level : 0.5) + '">') +
          ui.field('语气备注', '<input class="input" id="rel-tone" value="' + esc(r.tone || '') + '" placeholder="例如：亲近自然">') +
          '<div class="field span-2"><label>说明</label><input class="input" id="rel-note" value="' + esc(r.note || '') + '"></div>' +
        '</div>';
      }

      function openRelationEdit(row) {
        var isNew = !row;
        var original = isNew ? { session: relTab } : (findRelation(row.getAttribute('data-rid')) || {});
        ui.openModal({
          title: (isNew ? '新增' : '编辑') + (relTab === 'group' ? '群聊' : '私聊') + '关系',
          okText: isNew ? '添加' : '保存',
          body: relationForm(original),
          onOk: function (m) {
            var next = Object.assign({}, original, {
              platform: (m.querySelector('#rel-platform') || {}).value || original.platform || 'qq',
              session: relTab,
              user: (m.querySelector('#rel-user') || {}).value || original.user || '未命名',
              level: Number((m.querySelector('#rel-level') || {}).value) || 0,
              tone: (m.querySelector('#rel-tone') || {}).value || '',
              note: (m.querySelector('#rel-note') || {}).value || ''
            });
            return api.post('/api/character/relations', { action: 'save', relation: next }).then(function (res) {
              relations = res.relations || relations;
              if (res.strategy) strategy = res.strategy;
              ui.ok('关系已保存');
              renderRelations();
            }).catch(function (e) { ui.fail(e, '保存失败'); });
          }
        });
      }

      function openStrategySettings() {
        var priv = strategyOf('private');
        var grp = strategyOf('group');
        function panel(kind, label, st) {
          return '<div class="cfg-block"><div class="cfg-block-title">' + esc(label) + '</div>' +
            '<div class="form-grid">' +
              '<div class="field"><label>回复概率（0-1）</label><input class="input" type="number" min="0" max="1" step="0.01" data-strategy="' + kind + '.reply_probability" value="' + esc(st.reply_probability != null ? st.reply_probability : 0.5) + '"></div>' +
              '<div class="field"><label>允许主动联系</label><div style="padding-top:6px">' + ui.switch(!!st.proactive, 'data-strategy-switch="' + kind + '.proactive"') + '</div></div>' +
              '<div class="field span-2"><label>语气</label><input class="input" data-strategy="' + kind + '.tone" value="' + esc(st.tone || '') + '" placeholder="例如：亲近自然 / 看气氛"></div>' +
            '</div></div>';
        }
        ui.openModal({
          title: '关系策略设置',
          okText: '保存策略',
          body: panel('private', '私聊策略', priv) + panel('group', '群聊策略', grp) +
            '<p class="small faint">回复概率决定是否回应；主动联系决定是否可以主动发起对话；语气会写入关系提示词。</p>',
          onOk: function (m) {
            var patch = { private: {}, group: {} };
            m.querySelectorAll('[data-strategy]').forEach(function (el) {
              var parts = el.getAttribute('data-strategy').split('.');
              patch[parts[0]][parts[1]] = el.type === 'number' ? Number(el.value) || 0 : el.value;
            });
            m.querySelectorAll('[data-strategy-switch]').forEach(function (el) {
              var parts = el.getAttribute('data-strategy-switch').split('.');
              patch[parts[0]][parts[1]] = el.checked;
            });
            return api.post('/api/character/relations', { action: 'strategy', patch: patch }).then(function (res) {
              if (res.strategy) strategy = res.strategy;
              if (res.relations) relations = res.relations;
              ui.ok('关系策略已保存');
              renderRelations();
            }).catch(function (e) { ui.fail(e, '保存失败'); });
          }
        });
      }

      function autoExtractRelations(btn) {
        btn.disabled = true;
        api.post('/api/character/relations', { action: 'auto_extract' }).then(function (res) {
          if (res.relations) relations = res.relations;
          if (res.strategy) strategy = res.strategy;
          var r = res.result || {};
          ui.ok('扫描 ' + (r.scanned || 0) + ' 个会话，新增 ' + (r.created || 0) + '，更新 ' + (r.updated || 0));
          renderRelations();
        }).catch(function (e) { ui.fail(e, '自动获取失败'); })
          .then(function () { btn.disabled = false; });
      }

      function refreshRelations() {
        return api.soft('/api/character/relations', { relations: [], strategy: {} }).then(function (res) {
          if (Array.isArray(res.relations)) relations = res.relations;
          if (res.strategy) strategy = res.strategy;
        });
      }

      /* ---------------- 交互 ---------------- */
      function renderInteract() {
        root.querySelector('#char-body').innerHTML =
          '<div class="grid cols-2">' +
            '<div class="card avatar-card">' +
              '<div class="card-head" style="width:100%"><div><h3>角色形象</h3>' +
                '<p class="small muted">形象文件由后端提供 /api/avatar.svg</p></div></div>' +
              '<div class="avatar-frame"><img id="avatar-img" src="/api/avatar.svg?t=' + Date.now() + '" alt="角色形象"></div>' +
              '<p class="small muted">模型由用户自行提供，形象仅作展示。</p>' +
              '<button class="btn btn-ghost sm mt-8" id="avatar-reload">' + ui.icon('refresh') + '<span>重新加载形象</span></button>' +
            '</div>' +
            '<div class="card">' +
              '<div class="card-head"><h3>交互说明</h3></div>' +
              '<ul class="hint-list">' +
                '<li>角色形象与语音、模型均由用户自行提供，本项目不内置任何模型。</li>' +
                '<li>对话通道包括 OneBot v11、微信、抖音与 B 站，可在「接入」中配置。</li>' +
                '<li>不同会话按「关系」中的亲密度与语气调整回复风格。</li>' +
                '<li>聊天时会自动召回相关记忆，并在气泡下方标注命中数量。</li>' +
                '<li>人格切换后，新对话会使用新的人格设定与资料卡。</li>' +
              '</ul>' +
              '<div class="section-title">当前人格</div>' +
              '<div class="kv-list">' +
                '<div class="kv"><span>人格</span><b>' + esc((personaById(activeId()) || {}).name || '—') + '</b></div>' +
                '<div class="kv"><span>身份</span><b>' + esc(((char.card || {}).name) || '') + ' · ' + esc(((char.card || {}).job) || '') + '</b></div>' +
                '<div class="kv"><span>形象</span><b>/api/avatar.svg</b></div>' +
              '</div>' +
            '</div>' +
          '</div>';
        var img = root.querySelector('#avatar-img');
        if (img) img.addEventListener('error', function () { img.classList.add('failed'); });
        var reload = root.querySelector('#avatar-reload');
        if (reload) reload.addEventListener('click', function () {
          var i = root.querySelector('#avatar-img');
          i.classList.remove('failed');
          i.src = '/api/avatar.svg?t=' + Date.now();
          ui.info('正在重新加载形象');
        });
      }

      /* ---------------- 编辑弹窗 ---------------- */
      function openEditPersona(pid) {
        var p = personaById(pid);
        if (!p) return;
        var card = p.card || {};
        var content = p.content != null ? p.content : (p.content_preview || '');
        var tags = (card.tags || []).join(', ');
        var modal = ui.openModal({
          title: '修改人格 · ' + (p.name || pid),
          okText: '保存',
          body: '<div class="persona-edit-grid">' +
            '<div class="field"><label>人格 Markdown</label>' +
              '<textarea class="textarea mono" id="pe-content" style="min-height:260px">' + esc(content) + '</textarea>' +
            '</div>' +
            '<div class="persona-card-form">' +
              ui.field('姓名', '<input class="input" id="pe-name" value="' + esc(card.name) + '">') +
              ui.field('性别', '<input class="input" id="pe-gender" value="' + esc(card.gender) + '">') +
              ui.field('年龄', '<input class="input" id="pe-age" value="' + esc(card.age) + '">') +
              ui.field('职业', '<input class="input" id="pe-job" value="' + esc(card.job) + '">') +
              ui.field('行为作风', '<input class="input" id="pe-style" value="' + esc(card.style) + '">') +
              ui.field('标签（逗号分隔）', '<input class="input" id="pe-tags" value="' + esc(tags) + '">') +
              ui.field('过往经历', '<textarea class="textarea" id="pe-past" style="min-height:88px">' + esc(card.past) + '</textarea>') +
            '</div>' +
          '</div>',
          onOk: function (m) {
            var nextCard = {
              name: (m.querySelector('#pe-name') || {}).value || '',
              gender: (m.querySelector('#pe-gender') || {}).value || '',
              age: (m.querySelector('#pe-age') || {}).value || '',
              job: (m.querySelector('#pe-job') || {}).value || '',
              style: (m.querySelector('#pe-style') || {}).value || '',
              past: (m.querySelector('#pe-past') || {}).value || '',
              tags: String((m.querySelector('#pe-tags') || {}).value || '').split(/[,，]/).map(function (s) { return s.trim(); }).filter(Boolean),
              avatar: card.avatar || ''
            };
            var nextContent = (m.querySelector('#pe-content') || {}).value || '';
            return api.post('/api/character', { action: 'save', id: pid, content: nextContent, card: nextCard }).then(function (res) {
              applyCharacterState(res);
              // 若修改的是当前人格，同步最新内容到本地状态
              if (String(pid) === activeId() && res.content !== undefined) char.content = res.content;
              ui.ok('人格已保存');
              modal.close();
              render();
            }).catch(function (e) { ui.fail(e, '保存失败'); });
          }
        });
        if (modal && modal.overlay) {
          var mEl = modal.overlay.querySelector('.modal');
          if (mEl) mEl.classList.add('modal-wide');
        }
      }

      function openCreatePersona() {
        ui.openModal({
          title: '新建人格',
          okText: '创建',
          body: '<div class="field"><label>人格名称</label>' +
            '<input class="input" id="np-name" placeholder="例如：Aurora">' +
            '<span class="small faint">创建后会生成默认人格模板与资料卡，可在「修改」中完善。</span></div>',
          onOk: function (m) {
            var name = String((m.querySelector('#np-name') || {}).value || '').trim();
            if (!name) { ui.err('请填写人格名称'); return false; }
            return api.post('/api/character', { action: 'create', name: name }).then(function (res) {
              applyCharacterState(res);
              var newest = (res.personas || []).filter(function (x) { return x.name === name; })[0];
              if (newest) selectedId = newest.id;
              ui.ok('已创建人格：' + name);
              render();
            }).catch(function (e) { ui.fail(e, '创建失败'); });
          }
        });
      }

      function deletePersona(pid) {
        var p = personaById(pid);
        if (!p) return;
        ui.confirm('删除人格', '确定删除「' + (p.name || pid) + '」吗？该人格的设定与资料卡会一并删除，且不可恢复。', function () {
          return api.post('/api/character', { action: 'delete', id: pid }).then(function (res) {
            applyCharacterState(res);
            if (String(selectedId) === String(pid)) selectedId = activeId();
            ui.ok('已删除人格');
            render();
          }).catch(function (e) { ui.fail(e, '删除失败'); return false; });
        }, true);
      }

      function applyCharacterState(res) {
        if (!res) return;
        if (res.personas) char.personas = res.personas;
        if (res.active) char.active = res.active;
        if (res.content !== undefined) char.content = res.content;
        if (res.card) char.card = res.card;
        if (Array.isArray(res.relations)) relations = res.relations;
        if (!personas().some(function (p) { return String(p.id) === String(selectedId); })) selectedId = activeId();
      }

      function saveSelection() {
        var pid = selectedId;
        if (!pid || String(pid) === activeId()) return;
        return api.post('/api/character', { action: 'select', id: pid }).then(function (res) {
          if (res.ok === false) throw new Error(res.error || '切换失败');
          applyCharacterState(res);
          selectedId = activeId();
          ui.ok('已切换人格：' + ((personaById(activeId()) || {}).name || activeId()));
          render();
        }).catch(function (e) { ui.fail(e, '切换失败'); });
      }

      function load() {
        return Promise.all([
          api.soft('/api/character', FALLBACK_CHARACTER),
          api.soft('/api/character/relations', { relations: [], strategy: {} })
        ]).then(function (res) {
          char = res[0];
          if (!char.personas || !char.personas.length) char.personas = FALLBACK_CHARACTER.personas;
          if (!char.active) char.active = char.personas[0].id;
          if (!Array.isArray(char.relations)) char.relations = [];
          var relRes = res[1] || {};
          if (Array.isArray(relRes.relations)) relations = relRes.relations;
          else relations = char.relations;
          if (relRes.strategy) strategy = { private: relRes.strategy.private || {}, group: relRes.strategy.group || {} };
          if (!selectedId) selectedId = activeId();
          if (!personaById(selectedId)) selectedId = activeId();
        });
      }

      function bind() {
        ui.bind(root, {
          'persona-select': function (el, ev) {
            if (ev.target.closest('button')) return;
            var pid = el.getAttribute('data-pid');
            if (!pid) return;
            selectedId = pid;
            renderIdentity();
          },
          'persona-select-save': function (btn) {
            btn.disabled = true;
            saveSelection();
          },
          'persona-edit': function (btn) { openEditPersona(btn.getAttribute('data-pid')); },
          'persona-delete': function (btn) { deletePersona(btn.getAttribute('data-pid')); },
          'persona-create': openCreatePersona,
          'rel-tab': function (btn) {
            relTab = btn.getAttribute('data-rel') === 'group' ? 'group' : 'private';
            renderRelations();
          },
          'relations-auto': function (btn) { autoExtractRelations(btn); },
          'strategy-settings': openStrategySettings,
          'add-relation': function () { openRelationEdit(null); },
          'edit-relation': function (btn) { openRelationEdit(btn.closest('tr')); },
          'delete-relation': function (btn) {
            var tr = btn.closest('tr');
            var rel = findRelation(tr.getAttribute('data-rid'));
            if (!rel) return;
            ui.confirm('删除关系', '确定删除与「' + (rel.user || rel.nickname || rel.id) + '」的关系记录吗？', function () {
              return api.post('/api/character/relations', { action: 'delete', id: rel.id }).then(function (res) {
                relations = res.relations || relations.filter(function (r) { return r.id !== rel.id; });
                ui.ok('已删除');
                renderRelations();
              }).catch(function (e) { ui.fail(e, '删除失败'); return false; });
            }, true);
          }
        });
      }

      load().then(function () {
        render();
        bind();
        if (!relations.length) {
          refreshRelations().then(function () {
            if (tab === 'relations') render();
          });
        }
      }).catch(function (e) {
        ui.fail(e, '角色信息加载失败');
      });
    }
  });
  /* ======================================================================
     学习
     ====================================================================== */
  var FALLBACK_LEARNING = {
    ok: true,
    items: [
      { id: 'k1', title: '她喜欢在深夜说话', content: '夜间对话时语气更轻，愿意分享更多想法；白天则更偏向简短回应。', category: '性格', tags: ['作息', '语气'], mastery: 0.82, hits: 14, created_at: 0 },
      { id: 'k2', title: '主人对咖啡因敏感', content: '下午之后不主动提议咖啡，改推荐温水或气泡水。', category: '偏好', tags: ['饮食'], mastery: 0.65, hits: 6, created_at: 0 },
      { id: 'k3', title: '群聊里不要刷屏', content: '群聊中单次最多发两条，超过时合并为一段。', category: '规则', tags: ['群聊', '边界'], mastery: 0.9, hits: 22, created_at: 0 },
      { id: 'k4', title: '雨天会想起那天', content: '下雨时情绪容易偏低落，可以主动聊些轻松的话题。', category: '记忆', tags: ['情绪', '天气'], mastery: 0.44, hits: 3, created_at: 0 }
    ],
    stats: { count: 4, avg_mastery: 0.7 }
  };

  CDL.register('learning', {
    title: '学习',
    desc: '把对话里学到的事沉淀成可检索的知识。',
    mount: function (root) {
      var items = [];
      var stats = {};
      var cat = '';
      var keyword = '';

      function cats() {
        var map = {};
        items.forEach(function (it) {
          var c = it.category || '未分类';
          map[c] = (map[c] || 0) + 1;
        });
        return map;
      }

      function filtered() {
        return items.filter(function (it) {
          if (cat && (it.category || '未分类') !== cat) return false;
          if (!keyword) return true;
          var hay = (it.title || '') + ' ' + (it.content || '') + ' ' + (it.tags || []).join(' ');
          return hay.toLowerCase().indexOf(keyword.toLowerCase()) >= 0;
        });
      }

      function render() {
        var c = cats();
        var list = filtered();
        var avg = items.length ? items.reduce(function (a, it) { return a + (Number(it.mastery) || 0); }, 0) / items.length : 0;
        root.innerHTML = ui.head('学习', '把对话里学到的事沉淀成可检索的知识。') +
          '<div class="learn-layout">' +
            '<aside class="card learn-side">' +
              '<h3>知识分类</h3>' +
              '<button class="learn-cat ' + (cat === '' ? 'active' : '') + '" data-cat="">全部<span class="count">' + items.length + '</span></button>' +
              Object.keys(c).sort().map(function (name) {
                return '<button class="learn-cat ' + (cat === name ? 'active' : '') + '" data-cat="' + esc(name) + '">' +
                  esc(name) + '<span class="count">' + c[name] + '</span></button>';
              }).join('') +
              '<div class="section-title" style="margin:16px 6px 6px">掌握度</div>' +
              '<div class="learn-mastery" style="padding:0 6px"><div class="meter violet" style="max-width:none"><i style="width:' + (avg * 100).toFixed(0) + '%"></i></div>' +
                '<b style="color:var(--text-dim);font-weight:500">' + Math.round(avg * 100) + '%</b></div>' +
            '</aside>' +
            '<div class="stack">' +
              '<div class="learn-toolbar">' +
                '<div class="search-box">' + ui.icon('search') + '<input class="input" id="learn-search" placeholder="搜索标题、内容或标签…" value="' + esc(keyword) + '"></div>' +
                '<div class="row gap-8"><button class="btn btn-ghost sm" data-act="import-learning">' + ui.icon('upload') + '<span>批量导入</span></button>' +
                  '<button class="btn btn-primary sm" data-act="add-learning">' + ui.icon('plus') + '<span>新增知识</span></button></div>' +
              '</div>' +
              '<div class="learn-list" id="learn-list">' +
                (list.length ? list.map(learnCard).join('') : ui.empty('没有匹配的知识', keyword ? '换个关键字试试' : '点击「新增知识」开始积累')) +
              '</div>' +
            '</div>' +
          '</div>';

        root.querySelectorAll('.learn-cat').forEach(function (b) {
          b.addEventListener('click', function () {
            cat = b.getAttribute('data-cat') || '';
            render();
          });
        });
        var search = root.querySelector('#learn-search');
        var timer = 0;
        search.addEventListener('input', function () {
          clearTimeout(timer);
          timer = setTimeout(function () { keyword = search.value.trim(); render(); }, 240);
        });
      }

      function learnCard(it) {
        var mastery = util.clamp(Number(it.mastery) || 0, 0, 1);
        return '<div class="card learn-item" data-id="' + esc(it.id) + '">' +
          '<div class="learn-item-head"><div>' +
            '<div class="learn-title">' + esc(it.title || '未命名') + '</div>' +
            '<div class="learn-content">' + esc(it.content || '') + '</div>' +
            '<div class="learn-tags">' + ui.badge(it.category || '未分类', 'gold') +
              (it.tags || []).map(function (t) { return ui.badge(t); }).join('') + '</div>' +
          '</div>' +
          '<div class="learn-actions">' +
            '<button class="btn btn-ghost sm btn-icon" data-act="edit-learning" title="编辑">' + ui.icon('edit') + '</button>' +
            '<button class="btn btn-ghost sm btn-icon" data-act="test-learning" title="测试">' + ui.icon('play') + '</button>' +
            '<button class="btn btn-danger sm btn-icon" data-act="delete-learning" title="删除">' + ui.icon('trash') + '</button>' +
          '</div></div>' +
          '<div class="learn-foot">' +
            '<div class="learn-mastery"><span>掌握度</span><div class="meter violet"><i style="width:' + (mastery * 100).toFixed(0) + '%"></i></div>' +
              '<b>' + Math.round(mastery * 100) + '%</b></div>' +
            '<span class="small faint">命中 ' + util.num(it.hits || 0) + ' 次</span>' +
            '<span class="small faint">' + (it.created_at ? util.fmtDateTime(it.created_at) : '') + '</span>' +
          '</div>' +
        '</div>';
      }

      function itemOf(el) {
        var id = el.closest('.learn-item').getAttribute('data-id');
        for (var i = 0; i < items.length; i++) if (String(items[i].id) === String(id)) return items[i];
        return null;
      }

      function itemForm(it) {
        it = it || {};
        return '<div class="field"><label>标题</label><input class="input" data-field="title" value="' + esc(it.title) + '" placeholder="一句话概括"></div>' +
          '<div class="field"><label>内容</label><textarea class="textarea" data-field="content" placeholder="具体的知识或规则">' + esc(it.content) + '</textarea></div>' +
          '<div class="grid cols-2" style="gap:12px">' +
            ui.field('分类', '<input class="input" data-field="category" value="' + esc(it.category) + '" placeholder="性格 / 偏好 / 规则">') +
            ui.field('标签（逗号分隔）', '<input class="input" data-field="tags" value="' + esc((it.tags || []).join(', ')) + '">') +
          '</div>';
      }

      function readItemForm(modal) {
        var tags = (ui.fieldVal(modal, 'tags') || '').split(/[,，]/).map(function (s) { return s.trim(); }).filter(Boolean);
        return {
          title: ui.fieldVal(modal, 'title') || '',
          content: ui.fieldVal(modal, 'content') || '',
          category: ui.fieldVal(modal, 'category') || '未分类',
          tags: tags
        };
      }

      function saveResult(res) {
        if (res.items) items = res.items;
        if (res.stats) stats = res.stats;
        render();
      }

      function bind() {
        ui.bind(root, {
          'add-learning': function () {
            ui.openModal({
              title: '新增知识',
              okText: '保存',
              body: itemForm({}),
              onOk: function (modal) {
                var item = readItemForm(modal);
                if (!item.title) { ui.err('请填写标题'); return false; }
                item.id = util.uid('k');
                item.mastery = 0.2;
                item.hits = 0;
                return api.post('/api/learning', { action: 'add', item: item }).then(function (res) {
                  if (res.items) items = res.items;
                  if (!res.items) items = items.concat([item]);
                  ui.ok('已新增知识');
                  render();
                });
              }
            });
          },
          'edit-learning': function (btn) {
            var it = itemOf(btn);
            if (!it) return;
            ui.openModal({
              title: '编辑知识',
              okText: '保存',
              body: itemForm(it),
              onOk: function (modal) {
                var patch = readItemForm(modal);
                var item = Object.assign({}, it, patch);
                return api.post('/api/learning', { action: 'update', item: item }).then(function (res) {
                  if (res.items) items = res.items;
                  else if (res.item) items = items.map(function (x) { return String(x.id) === String(it.id) ? res.item : x; });
                  ui.ok('已保存');
                  render();
                });
              }
            });
          },
          'test-learning': function (btn) {
            var it = itemOf(btn);
            if (!it) return;
            btn.disabled = true;
            api.post('/api/learning', { action: 'test', item: it }).then(function (res) {
              var r = res.result || res;
              ui.ok('测试完成' + (r && r.msg ? '：' + r.msg : (r && r.ok != null ? (r.ok ? '：命中正常' : '：未命中') : '')));
            }).catch(function (e) { ui.fail(e, '测试失败'); })
              .then(function () { btn.disabled = false; });
          },
          'delete-learning': function (btn) {
            var it = itemOf(btn);
            if (!it) return;
            ui.confirm('删除知识', '确定删除「' + (it.title || it.id) + '」吗？', function () {
              return api.post('/api/learning', { action: 'delete', item: it }).then(function (res) {
                if (res.items) items = res.items;
                else items = items.filter(function (x) { return String(x.id) !== String(it.id); });
                ui.ok('已删除');
                render();
              }).catch(function (e) { ui.fail(e, '删除失败'); return false; });
            }, true);
          },
          'import-learning': function () {
            ui.openModal({
              title: '批量导入知识',
              okText: '导入',
              body: '<p class="small muted" style="line-height:1.8">每行一条，格式：<code class="mono">标题 | 内容 | 分类 | 标签1,标签2</code>，分类与标签可省略。</p>' +
                '<textarea class="textarea mono" id="import-text" style="min-height:200px" placeholder="群聊规则 | 群聊中最多连发两条 | 规则 | 群聊,边界"></textarea>',
              onOk: function (modal) {
                var text = (modal.querySelector('#import-text') || {}).value || '';
                if (!text.trim()) { ui.err('请填写导入内容'); return false; }
                return api.post('/api/learning', { action: 'import', text: text }).then(function (res) {
                  if (res.items) items = res.items;
                  ui.ok('已导入 ' + (res.imported != null ? res.imported : '') + ' 条知识');
                  render();
                });
              }
            });
          }
        });
      }

      api.soft('/api/learning', FALLBACK_LEARNING).then(function (res) {
        items = res.items || [];
        stats = res.stats || {};
        render();
        bind();
      }).catch(function (e) { ui.fail(e, '知识库加载失败'); });
    }
  });

})();
