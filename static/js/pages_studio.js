/* ============================================================
   pages_studio.js — 创作（生图 / 主动创作 / 画作画廊）
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var api = CDL.api, ui = CDL.ui, util = CDL.util;
  var esc = util.esc;

  var FALLBACK_CREATION = {
    ok: true, ready: false, ready_reason: '创作数据未加载',
    config: {
      enabled: false, allow_generate: true, allow_publish: false,
      private_enabled: true, group_enabled: false,
      image_model_id: '', ratio: '1:1', style: 'soft', prompt_prefix: '',
      negative_prompt: '', steps: 24, count: 1,
      active_creation: false, active_start: '07:00', active_end: '23:30',
      energy_threshold: 35, proactive_interval_minutes: 180,
      send_to_onebot: true, share_target_id: '', share_min_prob: 10, share_max_prob: 90
    },
    artworks: [], image_models: [],
    proactive: { blockers: ['创作数据未加载'], share_probability: 10, last_reason: '' }
  };

  var RATIOS = [
    { key: '1:1', name: '1:1 方形' }, { key: '4:3', name: '4:3 横向' },
    { key: '3:4', name: '3:4 纵向' }, { key: '16:9', name: '16:9 宽屏' },
    { key: '9:16', name: '9:16 竖屏' }, { key: '2:3', name: '2:3 竖幅' }
  ];
  var STYLES = [
    { key: 'soft', name: '柔和' }, { key: 'anime', name: '动漫' },
    { key: 'realistic', name: '写实' }, { key: 'minimal', name: '极简' },
    { key: 'photo', name: '摄影' }, { key: 'ink', name: '水墨' },
    { key: 'pixel', name: '像素' }
  ];
  var STATUS_NAME = { done: '已完成', running: '生成中', failed: '失败', queued: '排队中' };

  CDL.register('creation', {
    title: '创作',
    desc: '配置图像模型、主动创作与画作画廊。',
    mount: function (root) {
      var state = util.clone(FALLBACK_CREATION);
      var config = state.config;
      var artworks = [];
      var imageModels = [];
      var proactive = state.proactive;

      function selectedModelName() {
        var found = imageModels.filter(function (m) { return m.id === config.image_model_id; })[0];
        return found ? (found.name || found.id) : '未选择';
      }

      function fmtTime(ts) {
        if (!ts) return '—';
        try { return new Date(Number(ts) * 1000).toLocaleString('zh-CN', { hour12: false }); }
        catch (e) { return '—'; }
      }

      function render() {
        var cfg = config || {};
        var pro = proactive || {};
        var blockers = pro.blockers || [];
        var imageOptions = '<option value="">未选择（请到模型页添加图像模型）</option>' +
          imageModels.map(function (m) {
            return '<option value="' + esc(m.id) + '"' + (cfg.image_model_id === m.id ? ' selected' : '') + '>' +
              esc(m.name || m.id) + (m.model ? ' · ' + esc(m.model) : '') + '</option>';
          }).join('');
        var lastShare = pro.last_share || {};
        var statusHtml = '<div class="card flat" style="padding:12px;margin-top:10px">' +
          '<div class="small"><strong>主动创作状态：</strong>' +
            (blockers.length ? '<span class="tag">暂不可触发</span>' : '<span class="tag gold">条件已满足</span>') + '</div>' +
          '<div class="small muted" style="margin-top:6px">' +
            '当前精力 ' + esc(pro.energy != null ? pro.energy : '—') + '% / 门槛 ' + esc(pro.energy_threshold != null ? pro.energy_threshold : cfg.energy_threshold) + '%' +
            ' · 分享概率 ' + esc(pro.share_probability != null ? pro.share_probability : '—') + '%' +
            ' · 间隔 ' + esc(pro.interval_minutes != null ? pro.interval_minutes : cfg.proactive_interval_minutes) + ' 分钟</div>' +
          '<div class="small muted" style="margin-top:4px">上次创作：' + esc(fmtTime(pro.last_at)) +
            (pro.last_art_id ? ' · 作品 #' + esc(pro.last_art_id) : '') +
            (pro.last_reason ? ' · ' + esc(pro.last_reason) : '') + '</div>' +
          (pro.last_share && (pro.last_share.reason || pro.last_share.sent != null)
            ? '<div class="small muted" style="margin-top:4px">最近分享：' + esc(lastShare.sent ? '已发送' : (lastShare.reason || '未发送')) +
              (lastShare.roll != null ? '（随机 ' + esc(lastShare.roll) + ' / 概率 ' + esc(lastShare.probability) + '%）' : '') + '</div>'
            : '') +
          (pro.last_error ? '<div class="small" style="color:var(--danger);margin-top:4px">最近错误：' + esc(pro.last_error) + '</div>' : '') +
          (blockers.length ? '<div class="small muted" style="margin-top:4px">待满足：' + esc(blockers.join('；')) + '</div>' : '') +
          '</div>';

        root.innerHTML = ui.head('创作', '配置图像模型、主动创作与画作画廊。') +
          '<div class="create-layout">' +
            '<aside class="card create-side">' +
              '<div class="card-head"><h3>生成配置</h3><span class="tag gold">' + esc((STYLES.filter(function (s) { return s.key === cfg.style; })[0] || {}).name || cfg.style || '柔和') + '</span></div>' +
              '<div class="field-row"><span class="field-label">启用绘画</span>' + ui.switch(!!cfg.enabled, 'data-field="enabled"') + '</div>' +
              '<div class="field-row"><span class="field-label">允许生成</span>' + ui.switch(cfg.allow_generate !== false, 'data-field="allow_generate"') + '</div>' +
              '<div class="field-row"><span class="field-label">允许对外发布</span>' + ui.switch(!!cfg.allow_publish, 'data-field="allow_publish"') + '</div>' +
              '<div class="field-row"><span class="field-label">私聊/Web 可画</span>' + ui.switch(cfg.private_enabled !== false, 'data-field="private_enabled"') + '</div>' +
              '<div class="field-row"><span class="field-label">群聊可画</span>' + ui.switch(!!cfg.group_enabled, 'data-field="group_enabled"') + '</div>' +
              ui.field('生图模型（来自模型页）', '<select class="select" data-field="image_model_id">' + imageOptions + '</select>') +
              '<p class="small faint" style="margin-top:-6px">当前选择：' + esc(selectedModelName()) +
                (state.ready ? ' · 已就绪' : ' · ' + esc(state.ready_reason || '未就绪')) + '</p>' +
              ui.field('画面比例', '<select class="select" data-field="ratio">' + RATIOS.map(function (r) {
                return '<option value="' + r.key + '"' + (cfg.ratio === r.key ? ' selected' : '') + '>' + r.name + '</option>';
              }).join('') + '</select>') +
              ui.field('风格模板', '<select class="select" data-field="style">' + STYLES.map(function (s) {
                return '<option value="' + s.key + '"' + (cfg.style === s.key ? ' selected' : '') + '>' + s.name + '</option>';
              }).join('') + '</select>') +
              ui.field('提示词前缀', '<input class="input" data-field="prompt_prefix" value="' + esc(cfg.prompt_prefix || '') + '">') +
              ui.field('负面词', '<textarea class="textarea" data-field="negative_prompt" style="min-height:58px">' + esc(cfg.negative_prompt || '') + '</textarea>') +
              '<div class="form-grid">' +
                ui.field('推理步数', '<input class="input" type="number" min="1" max="150" data-field="steps" value="' + esc(cfg.steps != null ? cfg.steps : 24) + '">') +
                ui.field('数量', '<input class="input" type="number" min="1" max="8" data-field="count" value="' + esc(cfg.count != null ? cfg.count : 1) + '">') +
              '</div>' +
              '<div class="row gap-8" style="margin-top:14px">' +
                '<button class="btn btn-ghost sm" data-act="save-creation">' + ui.icon('save') + '<span>保存配置</span></button>' +
                '<button class="btn btn-primary sm" data-act="test-creation">' + ui.icon('play') + '<span>测试生成</span></button>' +
              '</div>' +
              '<hr style="opacity:.15;margin:16px 0">' +
              '<div class="card-head"><h3>主动创作</h3></div>' +
              '<div class="field-row"><span class="field-label">开启主动创作</span>' + ui.switch(!!cfg.active_creation, 'data-field="active_creation"') + '</div>' +
              '<div class="form-grid">' +
                ui.field('活跃开始', '<input class="input" type="time" data-field="active_start" value="' + esc(cfg.active_start || '07:00') + '">') +
                ui.field('活跃结束', '<input class="input" type="time" data-field="active_end" value="' + esc(cfg.active_end || '23:30') + '">') +
                ui.field('精力门槛（%）', '<input class="input" type="number" min="0" max="100" data-field="energy_threshold" value="' + esc(cfg.energy_threshold != null ? cfg.energy_threshold : 35) + '">') +
                ui.field('创作最小间隔（分钟）', '<input class="input" type="number" min="1" data-field="proactive_interval_minutes" value="' + esc(cfg.proactive_interval_minutes != null ? cfg.proactive_interval_minutes : 180) + '">') +
                ui.field('分享概率下限（%）', '<input class="input" type="number" min="0" max="100" data-field="share_min_prob" value="' + esc(cfg.share_min_prob != null ? cfg.share_min_prob : 10) + '">') +
                ui.field('分享概率上限（%）', '<input class="input" type="number" min="0" max="100" data-field="share_max_prob" value="' + esc(cfg.share_max_prob != null ? cfg.share_max_prob : 90) + '">') +
              '</div>' +
              '<div class="field-row"><span class="field-label">按情绪概率分享到 QQ</span>' + ui.switch(!!cfg.send_to_onebot, 'data-field="send_to_onebot"') + '</div>' +
              ui.field('接收者 QQ 号（OneBot）', '<input class="input" data-field="share_target_id" value="' + esc(cfg.share_target_id || '') + '" placeholder="私聊目标 QQ">') +
              statusHtml +
              '<div class="row gap-8" style="margin-top:10px">' +
                '<button class="btn btn-ghost sm" data-act="proactive-run">' + ui.icon('play') + '<span>立即主动创作</span></button>' +
              '</div>' +
              '<p class="small faint" style="margin-top:10px">主动创作会在活跃时段、精力达标、间隔已满时由生命心跳自动触发；记忆优先选正向、高权重内容。</p>' +
            '</aside>' +
            '<div class="stack">' +
              '<div class="row between"><div><h3 style="font-size:15px">画作画廊</h3>' +
                '<p class="small muted">共 ' + artworks.length + ' 件 · 服务端本地保存</p></div>' +
                '<button class="btn btn-ghost sm" data-act="refresh-art">' + ui.icon('refresh') + '<span>刷新</span></button></div>' +
              '<div class="card" style="padding:12px">' +
                '<textarea class="textarea" id="creation-prompt" style="min-height:72px" placeholder="写下想画的内容，例如：雨后的街道，暖色路灯，一只蹲在屋檐下的猫"></textarea>' +
                '<div class="row gap-8" style="margin-top:8px"><button class="btn btn-primary sm" data-act="generate-art">' + ui.icon('play') + '<span>生成画作</span></button>' +
                '<span class="small muted">也支持在聊天里说“帮我画一张……”</span></div>' +
              '</div>' +
              '<div class="art-grid" id="art-grid">' +
                (artworks.length ? artworks.map(artCard).join('') : ui.empty('还没有作品', '在上方写下画面描述后点击「生成画作」')) +
              '</div>' +
            '</div>' +
          '</div>';
        root.querySelectorAll('.art-thumb img').forEach(function (img) {
          img.addEventListener('error', function () {
            img.style.display = 'none';
            var thumb = img.closest('.art-thumb');
            if (thumb) thumb.classList.add('placeholder');
          });
        });
      }

      function artCard(a) {
        var status = a.status || 'done';
        var title = (a.user_prompt || a.prompt || '').replace(/\s+/g, ' ').slice(0, 80);
        var image = a.url
          ? '<img src="' + esc(a.url) + '" alt="' + esc(title) + '" loading="lazy">'
          : '';
        var sourceName = { manual: '手动', chat: '聊天', proactive: '主动创作' }[a.source] || '';
        return '<div class="card art-card" data-id="' + esc(a.id) + '">' +
          '<div class="art-thumb ' + (a.url ? '' : 'placeholder') + '">' +
            image +
            '<span class="status-pill ' + esc(status) + '">' + esc(STATUS_NAME[status] || status) + '</span>' +
            '<div class="art-thumb-actions">' +
              '<button class="btn btn-ghost sm" data-act="redraw-art">' + ui.icon('refresh') + '<span>重绘</span></button>' +
              '<button class="btn btn-danger sm" data-act="delete-art">' + ui.icon('trash') + '</button>' +
            '</div>' +
          '</div>' +
          '<div class="art-body">' +
            '<div class="art-prompt" title="' + esc(a.caption || a.prompt) + '">' + esc(title || '无提示词') + '</div>' +
            (a.caption ? '<div class="small muted" style="margin-bottom:4px">' + esc(a.caption) + '</div>' : '') +
            '<div class="art-meta"><span>' + esc(a.model || '—') + (sourceName ? ' · ' + esc(sourceName) : '') + '</span><span>' + esc(util.fmtDateTime(a.created_at)) + '</span></div>' +
            (a.notice ? '<div class="small faint" style="margin-top:4px">' + esc(a.notice) + '</div>' : '') +
          '</div>' +
        '</div>';
      }

      function num(v, fallback) {
        var n = Number(v);
        return isFinite(n) && v !== '' ? n : fallback;
      }

      function collectConfig() {
        return {
          enabled: !!ui.fieldVal(root, 'enabled'),
          allow_generate: !!ui.fieldVal(root, 'allow_generate'),
          allow_publish: !!ui.fieldVal(root, 'allow_publish'),
          private_enabled: !!ui.fieldVal(root, 'private_enabled'),
          group_enabled: !!ui.fieldVal(root, 'group_enabled'),
          image_model_id: ui.fieldVal(root, 'image_model_id'),
          ratio: ui.fieldVal(root, 'ratio'),
          style: ui.fieldVal(root, 'style'),
          prompt_prefix: ui.fieldVal(root, 'prompt_prefix'),
          negative_prompt: ui.fieldVal(root, 'negative_prompt'),
          steps: num(ui.fieldVal(root, 'steps'), 24),
          count: Math.max(1, Math.min(8, num(ui.fieldVal(root, 'count'), 1))),
          active_creation: !!ui.fieldVal(root, 'active_creation'),
          active_start: ui.fieldVal(root, 'active_start') || '07:00',
          active_end: ui.fieldVal(root, 'active_end') || '23:30',
          energy_threshold: Math.max(0, Math.min(100, num(ui.fieldVal(root, 'energy_threshold'), 35))),
          proactive_interval_minutes: Math.max(1, num(ui.fieldVal(root, 'proactive_interval_minutes'), 180)),
          send_to_onebot: !!ui.fieldVal(root, 'send_to_onebot'),
          share_target_id: String(ui.fieldVal(root, 'share_target_id') || '').trim(),
          share_min_prob: Math.max(0, Math.min(100, num(ui.fieldVal(root, 'share_min_prob'), 10))),
          share_max_prob: Math.max(0, Math.min(100, num(ui.fieldVal(root, 'share_max_prob'), 90)))
        };
      }

      function fetchState() {
        return api.soft('/api/creation', FALLBACK_CREATION).then(function (res) {
          state = Object.assign({}, FALLBACK_CREATION, res || {});
          config = Object.assign({}, FALLBACK_CREATION.config, state.config || {});
          artworks = state.artworks || [];
          imageModels = state.image_models || [];
          proactive = state.proactive || {};
        });
      }

      function bind() {
        ui.bind(root, {
          'save-creation': function (btn) {
            var next = collectConfig();
            btn.disabled = true;
            api.post('/api/creation', { action: 'config', patch: next }).then(function () {
              return fetchState();
            }).then(function () {
              ui.ok('配置已保存');
              render();
            }).catch(function (e) { ui.fail(e, '保存失败'); })
              .then(function () { btn.disabled = false; });
          },
          'test-creation': function (btn) {
            btn.disabled = true;
            api.post('/api/creation', { action: 'generate', prompt: '测试画面：清晨窗边的一杯热牛奶，柔和的光线' })
              .then(function (res) {
                if (res.ok === false) { ui.err(res.error || '生成失败'); return; }
                if (res.art) ui.ok('生成成功');
                return fetchState().then(function () { render(); });
              }).catch(function (e) { ui.fail(e, '生成失败'); })
              .then(function () { btn.disabled = false; });
          },
          'generate-art': function (btn) {
            var box = root.querySelector('#creation-prompt');
            var prompt = box ? String(box.value || '').trim() : '';
            if (!prompt) { ui.err('请先写下画面描述'); return; }
            btn.disabled = true;
            api.post('/api/creation', { action: 'generate', prompt: prompt }).then(function (res) {
              if (res.ok === false) { ui.err(res.error || '生成失败'); return; }
              ui.ok('已生成画作');
              return fetchState().then(function () { render(); });
            }).catch(function (e) { ui.fail(e, '生成失败'); })
              .then(function () { btn.disabled = false; });
          },
          'proactive-run': function (btn) {
            btn.disabled = true;
            api.post('/api/creation', { action: 'proactive_run' }).then(function (res) {
              if (res.ok === false) { ui.err(res.error || '未触发主动创作'); }
              else { ui.ok('主动创作已执行' + (res.run && res.run.art ? '，生成作品 #' + res.run.art.id : '')); }
              return fetchState().then(function () { render(); });
            }).catch(function (e) { ui.fail(e, '主动创作失败'); })
              .then(function () { btn.disabled = false; });
          },
          'refresh-art': function (btn) {
            btn.disabled = true;
            fetchState().then(function () {
              render();
              ui.ok('已刷新');
            }).catch(function (e) { ui.fail(e, '刷新失败'); })
              .then(function () { btn.disabled = false; });
          },
          'delete-art': function (btn) {
            var card = btn.closest('.art-card');
            var id = card.getAttribute('data-id');
            ui.confirm('删除作品', '删除后无法恢复，确定继续吗？', function () {
              return api.post('/api/creation', { action: 'delete', id: id }).then(function () {
                ui.ok('作品已删除');
                return fetchState().then(function () { render(); });
              }).catch(function (e) { ui.fail(e, '删除失败'); return false; });
            }, true);
          },
          'redraw-art': function (btn) {
            var card = btn.closest('.art-card');
            var id = card.getAttribute('data-id');
            var art = artworks.filter(function (a) { return String(a.id) === String(id); })[0];
            if (!art) return;
            btn.disabled = true;
            api.post('/api/creation', { action: 'generate', prompt: art.user_prompt || art.prompt || '' }).then(function (res) {
              if (res.ok === false) { ui.err(res.error || '重绘失败'); return; }
              ui.ok('已重绘');
              return fetchState().then(function () { render(); });
            }).catch(function (e) { ui.fail(e, '重绘失败'); })
              .then(function () { btn.disabled = false; });
          }
        });
      }

      Promise.all([
        fetchState(),
        api.soft('/api/models', { groups: { image: [] } }).then(function (res) {
          var list = ((res.groups || {}).image || []);
          if (!imageModels.length) {
            imageModels = list.map(function (m) {
              return { id: m.id, name: m.name || m.id, model: m.model || '' };
            });
          }
        })
      ]).then(function () {
        render();
        bind();
      }).catch(function (e) { ui.fail(e, '创作数据加载失败'); });
    }
  });
})();
