/* ============================================================
   pages_config.js — 配置中心：配置档案 / LLM / 平台消息 / 访问控制 / 插件 / 扩展
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var api = CDL.api, ui = CDL.ui, util = CDL.util;
  var esc = util.esc;

  var SECTIONS = [
    { key: 'llm', label: 'LLM 与系统', icon: 'settings', hint: '模型、记忆、身份与备份' },
    { key: 'platform', label: '平台与消息', icon: 'bubble', hint: '表达与平台消息行为' },
    { key: 'acl', label: '访问控制', icon: 'role', hint: '黑白名单与拦截策略' },
    { key: 'plugins', label: '插件', icon: 'puzzle', hint: '启停与重载插件' },
    { key: 'ext', label: '扩展功能', icon: 'external', hint: '外部连接与创作等开关' }
  ];
  var MENU_GROUPS = [['llm', 'platform'], ['acl'], ['plugins', 'ext']];
  var THEME_HINT = { 'deep-space': '深空', dawn: '晨光', forest: '苔原', 'astr-dark': '深色', 'astr-light': '浅色' };

  function setPath(obj, path, value) {
    var parts = String(path).split('.');
    var cur = obj;
    for (var i = 0; i < parts.length - 1; i++) {
      if (typeof cur[parts[i]] !== 'object' || cur[parts[i]] === null) cur[parts[i]] = {};
      cur = cur[parts[i]];
    }
    cur[parts[parts.length - 1]] = value;
  }
  function cfg(path, def) {
    var v = util.get(state.config, path, undefined);
    return v === undefined ? def : v;
  }
  function cfgInput(label, path, value, opts) {
    opts = opts || {};
    var type = opts.type || 'text';
    return '<div class="field' + (opts.span ? ' span-2' : '') + '"><label>' + esc(label) + '</label>' +
      '<input class="input" type="' + type + '" data-cfg="' + esc(path) + '" value="' + esc(value) + '"' +
      (opts.placeholder ? ' placeholder="' + esc(opts.placeholder) + '"' : '') +
      (opts.min != null ? ' min="' + opts.min + '"' : '') + (opts.max != null ? ' max="' + opts.max + '"' : '') +
      (opts.step != null ? ' step="' + opts.step + '"' : '') + '>' +
      (opts.hint ? '<span class="small faint">' + esc(opts.hint) + '</span>' : '') + '</div>';
  }
  function cfgSwitch(label, path, checked, hint) {
    return '<div class="field-row"><span class="field-label">' + esc(label) +
      (hint ? '<span class="small faint" style="display:block;margin-top:2px">' + esc(hint) + '</span>' : '') +
      '</span>' + ui.switch(!!checked, 'data-cfg="' + esc(path) + '"') + '</div>';
  }
  function cfgSelect(label, path, value, options) {
    return '<div class="field"><label>' + esc(label) + '</label><select class="select" data-cfg="' + esc(path) + '">' +
      options.map(function (o) {
        var v = Array.isArray(o) ? o[0] : o, t = Array.isArray(o) ? o[1] : o;
        return '<option value="' + esc(v) + '"' + (String(value) === String(v) ? ' selected' : '') + '>' + esc(t) + '</option>';
      }).join('') + '</select></div>';
  }
  function saveFooter(label) {
    return '<div class="config-actions"><span class="small faint" data-role="cfg-status"></span>' +
      '<button class="btn btn-primary" data-act="save-cfg">' + ui.icon('save') + '<span>' + esc(label || '保存配置') + '</span></button></div>';
  }
  function sectionTitle(title, desc) {
    return '<div class="cfg-section-head"><div><h3>' + esc(title) + '</h3>' +
      (desc ? '<p class="small muted">' + esc(desc) + '</p>' : '') + '</div></div>';
  }

  var state = {
    config: null, profiles: null, acl: null,
    plugins: [], external: null, creation: null, identities: [],
    context: null, contextPreview: '',
    section: 'llm'
  };

  function activeProfileName() {
    return (state.profiles && state.profiles.active) || 'default';
  }

  function loadAll() {
    return Promise.all([
      api.soft('/api/config', { config: {} }),
      api.soft('/api/config/profiles', { profiles: { active: 'default', items: [] } }),
      api.soft('/api/acl', { rules: {}, sources: [], logs: [] }),
      api.soft('/api/plugins', { plugins: [] }),
      api.soft('/api/external', { connections: [] }),
      api.soft('/api/creation', { config: {} }),
      api.soft('/api/identity', { identities: [] }),
      api.soft('/api/llm/context', {})
    ]).then(function (res) {
      state.config = (res[0] && res[0].config) || {};
      state.profiles = (res[1] && res[1].profiles) || { active: 'default', items: [] };
      state.acl = res[2] || { rules: {}, sources: [], logs: [] };
      state.plugins = (res[3] && res[3].plugins) || [];
      state.external = res[4] || { connections: [] };
      state.creation = res[5] || { config: {} };
      state.identities = (res[6] && res[6].identities) || [];
      state.context = res[7] || {};
    });
  }

  CDL.register('config', {
    title: '配置',
    desc: '集中管理系统、平台、访问控制与扩展功能。',
    mount: function (root) {
      var saveTimers = [];
      var destroyed = false;

      root.innerHTML = ui.head('配置', '集中管理系统、平台、访问控制与扩展功能。') +
        '<div class="page-loading"><span class="spinner"></span>正在读取配置…</div>';

      function render() {
        if (destroyed) return;
        root.innerHTML = ui.head('配置', '集中管理系统、平台、访问控制与扩展功能。') +
          profileBar() +
          '<div class="config-layout">' +
            menuHTML() +
            '<section class="config-content card" id="cfg-content"></section>' +
          '</div>';
        renderSection();
        wireProfile();
      }

      function profileBar() {
        var items = (state.profiles.items || []).slice();
        var active = activeProfileName();
        var exists = items.some(function (i) { return i.name === active; });
        return '<div class="card config-profilebar">' +
          '<div class="config-profile-main">' +
            '<label class="small muted" for="cfg-profile">默认配置文件</label>' +
            '<select class="select select-sm" id="cfg-profile">' +
              (exists ? '' : '<option value="__none">未保存的当前配置</option>') +
              items.map(function (i) {
                return '<option value="' + esc(i.name) + '"' + (i.name === active ? ' selected' : '') + '>' +
                  esc(i.name) + '</option>';
              }).join('') +
            '</select>' +
            '<button class="btn btn-ghost sm" data-act="profile-save-as">' + ui.icon('save') + '<span>保存为…</span></button>' +
            '<button class="btn btn-danger sm" data-act="profile-delete">' + ui.icon('trash') + '<span>删除</span></button>' +
          '</div>' +
          '<span class="spacer"></span>' +
          '<span class="small faint">配置档案共 ' + items.length + ' 个 · 保存会写入当前档案</span>' +
        '</div>';
      }

      function menuHTML() {
        return '<aside class="config-menu">' +
          MENU_GROUPS.map(function (group, gi) {
            return (gi > 0 ? '<div class="config-menu-sep"></div>' : '') +
              group.map(function (key) {
                var sec = SECTIONS.filter(function (s) { return s.key === key; })[0];
                return '<button class="config-menu-item ' + (state.section === key ? 'active' : '') + '" data-section="' + key + '">' +
                  '<span class="config-menu-icon">' + ui.icon(sec.icon) + '</span>' +
                  '<span class="config-menu-text"><b>' + esc(sec.label) + '</b><small>' + esc(sec.hint) + '</small></span>' +
                '</button>';
              }).join('');
          }).join('') +
          '<div class="config-menu-foot small faint">配置保存后立即生效，部分服务会在下一次循环读取。</div>' +
        '</aside>';
      }

      function renderSection() {
        var box = root.querySelector('#cfg-content');
        if (!box) return;
        var html = '';
        if (state.section === 'llm') html = renderLLM();
        else if (state.section === 'platform') html = renderPlatform();
        else if (state.section === 'acl') html = renderACL();
        else if (state.section === 'plugins') html = renderPlugins();
        else html = renderExtensions();
        box.innerHTML = html;
        wireSection();
      }

      /* ---------------- LLM 与系统 ---------------- */
      function renderIdentities() {
        var list = state.identities || [];
        var accountCount = 0;
        list.forEach(function (ident) { accountCount += (ident.accounts || []).length; });
        var html = '<div class="identity-summary small faint">当前共 ' + list.length + ' 个统一身份，关联 ' + accountCount + ' 个平台账号。</div>';
        if (!list.length) {
          html += '<div class="identity-empty small faint">暂未识别到身份。可在下方手动绑定账号，或在首次对话后查看自动识别结果。</div>';
        } else {
          html += '<div class="identity-list">' + list.slice(0, 30).map(function (ident) {
            var accounts = (ident.accounts || []).map(function (a) {
              return '<span class="tag">' + esc((a.nickname ? a.nickname + ' · ' : '') + a.platform + ':' + a.account) +
                ' <button class="identity-unlink" title="解绑此账号" data-act="identity-unlink" data-id="' + esc(ident.id) +
                '" data-platform="' + esc(a.platform) + '" data-account="' + esc(a.account) + '">×</button></span>';
            }).join(' ');
            return '<div class="identity-row"><div class="identity-name"><b>' + esc(ident.name || ident.id) + '</b>' +
              '<span class="small faint">' + esc(ident.id || '') + '</span></div>' +
              '<div class="identity-accounts">' + (accounts || '<span class="small faint">暂无平台账号</span>') + '</div></div>';
          }).join('') + '</div>';
        }
        html += '<div class="identity-link-row">' +
          (list.length ? '<select class="select select-sm" id="identity-link-target">' +
            list.map(function (ident) {
              return '<option value="' + esc(ident.id) + '">' + esc(ident.name || ident.id) + '</option>';
            }).join('') + '</select>' : '') +
          '<input class="input input-sm" id="identity-link-platform" placeholder="平台（onebot / wechat）">' +
          '<input class="input input-sm" id="identity-link-account" placeholder="平台账号 ID">' +
          '<input class="input input-sm" id="identity-link-nickname" placeholder="昵称（可选）">' +
          (list.length ? '<button class="btn btn-ghost sm" data-act="identity-link">绑定到所选身份</button>' : '') +
          '<button class="btn btn-ghost sm" data-act="identity-link-test">按账号识别</button>' +
        '</div>' +
        '<p class="small faint">「绑定到所选身份」直接写入所选身份；「按账号识别」会按开关、阈值和自动合并规则创建或关联身份。</p>';
        return html;
      }

      function contextHTML() {
        var c = state.context || {};
        var traces = (c.traces || []).slice(-8).reverse();
        var last = c.last || null;
        var html = '<p class="small muted" style="margin-top:0">每次聊天模型调用前，on_llm_request 钩子会把角色人格设定、角色卡、生命状态、相关记忆和当前环境写入系统消息 [CDL_CONTEXT] 并记录上报；回复后 on_llm_response 补记结果，同时刷新聊天心跳，供环境轮转判断“正在聊天”。</p>';
        html += '<div class="small" style="line-height:1.9">' +
          '<span class="tag">注入器：' + (c.installed ? '已安装' : '未安装') + '</span> ' +
          '<span class="tag">累计上报：' + Number(c.total_reports || 0) + ' 次</span> ' +
          '<span class="tag">聊天心跳：' + ((c.chat_active || (c.chat_presence && c.chat_presence.active)) ? '进行中' : '空闲') + '</span>' +
          (last ? ' <span class="faint">最近：' + esc(new Date((c.last_at || last.at || 0) * 1000).toLocaleString()) + '</span>' : '') +
        '</div>';
        if (last) {
          html += '<div class="small faint" style="margin-top:6px">最近一次：角色 ' + esc(last.persona_name || last.persona_id || '-') +
            ' · 精力 ' + esc(last.energy == null ? '-' : last.energy) + ' · 情绪 ' + esc(last.emotion || '-') +
            ' · 记忆 ' + esc(last.memory_count == null ? 0 : last.memory_count) + ' 条' +
            ' · 环境 ' + esc(last.environment || '-') + ' · ' + esc(last.status || '-') + '</div>';
        }
        if (traces.length) {
          html += '<div class="small faint" style="margin-top:6px">最近上报轨迹：</div>';
          traces.forEach(function (t) {
            html += '<div class="small faint">' + esc(new Date((t.at || 0) * 1000).toLocaleTimeString()) + ' · ' +
              esc(t.status || '-') + ' · 角色 ' + esc(t.persona_name || t.persona_id || '-') +
              ' · 状态 精力 ' + esc(t.energy == null ? '-' : t.energy) + '/' + esc(t.emotion || '-') +
              ' · 记忆 ' + esc(t.memory_count == null ? 0 : t.memory_count) + ' 条' +
              (t.error ? ' · 错误 ' + esc(String(t.error).slice(0, 100)) : '') + '</div>';
          });
        } else {
          html += '<div class="small faint" style="margin-top:6px">尚无聊天模型调用上报。完成一次对话后这里会出现人格、状态和记忆上报记录。</div>';
        }
        if (state.contextPreview) {
          html += '<pre class="small" style="white-space:pre-wrap;margin-top:8px;max-height:260px;overflow:auto">' +
            esc(state.contextPreview) + '</pre>';
        }
        html += '<div class="preview-actions" style="margin-top:8px">' +
          '<button class="btn btn-ghost sm" data-act="context-refresh"><span>刷新上报状态</span></button>' +
          '<button class="btn btn-ghost sm" data-act="context-preview"><span>预览当前注入内容</span></button></div>';
        return html;
      }

      function refreshContext(btn, preview) {
        if (btn) btn.disabled = true;
        var req = preview
          ? api.post('/api/llm/context', { query: '', user_id: 'owner', channel: 'preview' })
          : api.soft('/api/llm/context', {});
        return req.then(function (res) {
          if (preview) {
            state.contextPreview = (res && res.block) || '';
            ui.ok('已按当前人格、状态和记忆生成上下文预览');
          } else if (res) {
            state.context = res;
            if (res.chat_presence) state.context.chat_active = !!res.chat_presence.active;
            ui.ok('已刷新上报状态');
          }
          renderSection();
        }).catch(function (e) {
          ui.fail(e, '读取上下文注入状态失败');
          if (btn) btn.disabled = false;
        });
      }

      function renderLLM() {
        return sectionTitle('LLM 与系统', '模型调用、记忆与身份策略；保存后写入配置文件。') +
          '<div class="config-sections">' +
            '<div class="cfg-block"><div class="cfg-block-title">LLM 调用</div><div class="form-grid">' +
              cfgInput('超时时间（秒）', 'llm.timeout', cfg('llm.timeout', 35), { type: 'number', min: 5, max: 300 }) +
              cfgInput('失败重试次数', 'llm.retries', cfg('llm.retries', 2), { type: 'number', min: 0, max: 10 }) +
              cfgInput('上下文记忆条数', 'llm.max_context_memories', cfg('llm.max_context_memories', 8), { type: 'number', min: 0, max: 50 }) +
              cfgSelect('模型异常兜底', 'llm.fallback_local', cfg('llm.fallback_local', true), [[true, '本地兜底'], [false, '直接失败']]) +
            '</div></div>' +
            '<div class="cfg-block"><div class="cfg-block-title">记忆</div><div class="form-grid">' +
              cfgInput('记忆召回上限', 'memory.recall_limit', cfg('memory.recall_limit', 8), { type: 'number', min: 1, max: 50 }) +
              cfgInput('衰减半衰期（天）', 'memory.decay_half_life_days', cfg('memory.decay_half_life_days', 21), { type: 'number', min: 1, max: 365 }) +
              cfgInput('最低权重', 'memory.min_weight', cfg('memory.min_weight', 0.05), { type: 'number', step: 0.01, min: 0, max: 1 }) +
              cfgSelect('默认隔离等级', 'memory.isolation_default', cfg('memory.isolation_default', 'private'),
                [['private', '私密'], ['group', '群聊隔离'], ['none', '共享']]) +
            '</div>' + cfgSwitch('自动提取记忆', 'memory.auto_extract', cfg('memory.auto_extract', true)) + '</div>' +
            '<div class="cfg-block"><div class="cfg-block-title">跨身份识别</div>' +
              cfgSwitch('启用跨身份识别', 'identity.enabled', cfg('identity.enabled', true),
                '关闭后不再自动把新平台账号关联到已有身份；已有绑定保持不变。') +
              '<div class="form-grid" style="margin-top:10px">' +
                cfgInput('判定阈值（0-1）', 'identity.threshold', cfg('identity.threshold', 0.62), { type: 'number', step: 0.01, min: 0, max: 1 }) +
                cfgSelect('自动合并', 'identity.auto_merge', cfg('identity.auto_merge', true), [[true, '开启'], [false, '关闭']]) +
              '</div>' +
              renderIdentities() +
            '</div>' +
            '<div class="cfg-block"><div class="cfg-block-title">上下文注入（生命周期钩子）</div>' +
              contextHTML() +
            '</div>' +
            '<div class="cfg-block"><div class="cfg-block-title">备份</div>' +
              cfgSwitch('自动备份', 'backup.enabled', cfg('backup.enabled', true)) +
              '<div class="form-grid" style="margin-top:10px">' +
                cfgInput('备份间隔（小时）', 'backup.interval_hours', cfg('backup.interval_hours', 6), { type: 'number', min: 1, max: 168 }) +
                cfgInput('保留份数', 'backup.keep', cfg('backup.keep', 12), { type: 'number', min: 1, max: 100 }) +
              '</div></div>' +
          '</div>' + saveFooter('保存系统配置');
      }

      /* ---------------- 平台与消息 ---------------- */
      function renderPlatform() {
        var t = function (k, d) { return util.get(state.config, 'expression.text.' + k, d); };
        var p = function (k, d) { return util.get(state.config, 'expression.platform.' + k, d); };
        var g = function (k, d) { return util.get(state.config, 'expression.group.' + k, d); };
        var quiet = util.get(state.config, 'expression.group.quiet_hours', []);
        return sectionTitle('平台与消息', '与「表达」页共用同一份配置，在这里修改同样生效。') +
          '<div class="cfg-inline-links"><a class="btn btn-ghost sm" href="#/platforms">' + ui.icon('plug') + '<span>前往接入页</span></a>' +
            '<a class="btn btn-ghost sm" href="#/expression">' + ui.icon('output') + '<span>前往表达页</span></a></div>' +
          '<div class="config-sections">' +
            '<div class="cfg-block"><div class="cfg-block-title">文字与分段</div><div class="form-grid">' +
              cfgInput('逐句延时（毫秒）', 'expression.text.sentence_delay_ms', t('sentence_delay_ms', 550), { type: 'number', min: 0, max: 10000, step: 50 }) +
              cfgInput('单条最大字数', 'expression.text.max_chars_per_message', t('max_chars_per_message', 200), { type: 'number', min: 10, max: 2000 }) +
              cfgInput('前缀', 'expression.text.prefix', t('prefix', ''), { placeholder: '可选' }) +
              cfgInput('后缀', 'expression.text.suffix', t('suffix', ''), { placeholder: '可选' }) +
            '</div>' +
            '<div class="config-switch-grid">' +
              cfgSwitch('智能分段', 'expression.text.split_sentences', t('split_sentences', false)) +
              cfgSwitch('打字模拟', 'expression.text.typing_simulation', t('typing_simulation', true)) +
              cfgSwitch('引用回复', 'expression.text.quote_reply', t('quote_reply', true)) +
              cfgSwitch('去除 Markdown', 'expression.text.strip_markdown', t('strip_markdown', true)) +
            '</div></div>' +
          '<div class="cfg-block"><div class="cfg-block-title">平台动作</div><div class="config-switch-grid">' +
            cfgSwitch('引用回复', 'expression.platform.reply_quote', p('reply_quote', true)) +
            cfgSwitch('@用户', 'expression.platform.mention_user', p('mention_user', true)) +
            cfgSwitch('发送图片', 'expression.platform.send_image', p('send_image', true)) +
            cfgSwitch('发送语音', 'expression.platform.send_voice', p('send_voice', false)) +
            cfgSwitch('输入中提示', 'expression.platform.typing_indicator', p('typing_indicator', true)) +
            cfgSwitch('自动评论', 'expression.platform.auto_comment', p('auto_comment', false)) +
          '</div></div>' +
          '<div class="cfg-block"><div class="cfg-block-title">群聊表达</div>' +
            cfgSwitch('启用群聊表达', 'expression.group.enabled', g('enabled', true)) +
            '<div class="form-grid" style="margin-top:10px">' +
              cfgInput('接话概率（0-1）', 'expression.group.reply_probability', g('reply_probability', 0.35), { type: 'number', step: 0.01, min: 0, max: 1 }) +
              cfgInput('@概率（0-1）', 'expression.group.at_probability', g('at_probability', 0.5), { type: 'number', step: 0.01, min: 0, max: 1 }) +
              cfgInput('每分钟上限', 'expression.group.max_replies_per_minute', g('max_replies_per_minute', 6), { type: 'number', min: 1, max: 60 }) +
              cfgSwitch('仅监听不发言', 'expression.group.listen_only', g('listen_only', false)) +
              '<div class="span-2">' + ui.field('安静时段（每行 HH:MM-HH:MM）',
                '<textarea class="textarea mono" data-quiet-hours style="min-height:66px" placeholder="23:00-07:00">' +
                  esc(Array.isArray(quiet) ? quiet.join('\n') : '') + '</textarea>') + '</div>' +
            '</div></div>' +
          '</div>' + saveFooter('保存消息配置');
      }

      /* ---------------- 访问控制 ---------------- */
      function aclRules() { return (state.acl && state.acl.rules) || {}; }
      function aclSources() { return (state.acl && state.acl.sources) || []; }
      function aclLogs() { return (state.acl && state.acl.logs) || []; }

      function idTags(kind, ids) {
        if (!ids || !ids.length) return '<span class="small faint">暂无</span>';
        return '<div class="acl-tags">' + ids.map(function (id) {
          return '<span class="acl-tag acl-tag-' + kind + '">' + esc(id) +
            '<button type="button" data-act="acl-remove" data-kind="' + kind + '" data-user="' + esc(id) + '" title="移除">' + ui.icon('close') + '</button></span>';
        }).join('') + '</div>';
      }

      function sourceSelect(kind) {
        return '<select class="select select-sm acl-source" data-kind="' + kind + '">' +
          '<option value="">选择会话来源…</option>' +
          aclSources().map(function (s, i) {
            return '<option value="' + i + '">' + esc(s.platform || 'qq') + ' · ' +
              esc(s.nickname || s.user_id) + '（' + esc(s.user_id) + '）</option>';
          }).join('') + '</select>';
      }

      function aclAddRow(kind, placeholder) {
        return '<div class="acl-add-row" data-kind="' + kind + '">' +
          sourceSelect(kind) +
          '<input class="input input-sm acl-input" placeholder="' + esc(placeholder) + '">' +
          '<button class="btn btn-ghost sm" data-act="acl-add" data-kind="' + kind + '">' + ui.icon('plus') + '<span>添加</span></button>' +
        '</div>';
      }

      function aclToggle(key, label, hint) {
        return '<div class="field-row"><span class="field-label">' + esc(label) +
          (hint ? '<span class="small faint" style="display:block;margin-top:2px">' + esc(hint) + '</span>' : '') + '</span>' +
          ui.switch(!!aclRules()[key], 'data-acl-flag="' + key + '"') + '</div>';
      }

      function renderACL() {
        var r = aclRules();
        var logs = aclLogs();
        var logRows = logs.map(function (l) {
          return '<tr><td class="nowrap mono small">' + esc(util.fmtDateTime(l.at)) + '</td>' +
            '<td>' + esc(l.platform || '—') + '</td>' +
            '<td>' + esc(l.nickname || l.user_id || '—') + '<span class="small faint"> ' + esc(l.user_id || '') + '</span></td>' +
            '<td><span class="tag red">' + esc(l.reason || '拦截') + '</span></td></tr>';
        }).join('');
        return sectionTitle('访问控制', '按 QQ 号 / 平台用户 ID 控制谁可以与数字生命对话。') +
          '<div class="acl-master">' +
            '<div><div class="cfg-block-title" style="margin:0">启用访问控制</div>' +
              '<p class="small muted">关闭后所有消息都会被放行，仅保留日志</p></div>' +
            '<div class="row">' + ui.switch(!!r.enabled, 'data-acl-flag="enabled"') + '</div>' +
          '</div>' +
          '<div class="config-grid acl-grid">' +
            '<div class="card flat"><div class="card-head"><div><h3>黑名单</h3>' +
              '<p class="small muted">黑名单中的用户会被直接拦截</p></div>' +
              '<span class="tag red">' + (r.blacklist || []).length + ' 人</span></div>' +
              idTags('black', r.blacklist || []) + aclAddRow('black', '手动输入平台用户 ID') + '</div>' +
            '<div class="card flat"><div class="card-head"><div><h3>白名单</h3>' +
              '<p class="small muted">开启后只允许白名单用户对话</p></div>' +
              '<div class="row">' + ui.switch(!!r.whitelist_enabled, 'data-acl-flag="whitelist_enabled"') + '</div></div>' +
              idTags('white', r.whitelist || []) + aclAddRow('white', '手动输入平台用户 ID') + '</div>' +
            '<div class="card flat"><div class="card-head"><div><h3>管理员</h3>' +
              '<p class="small muted">管理员按 QQ 号识别，可豁免白/黑名单</p></div>' +
              '<span class="tag gold">' + (r.admins || []).length + ' 人</span></div>' +
              idTags('admin', r.admins || []) + aclAddRow('admin', '输入管理员 QQ 号') +
              '<div style="margin-top:10px">' + aclToggle('admin_bypass', '管理员豁免白名单') + '</div></div>' +
            '<div class="card flat"><div class="card-head"><div><h3>拦截策略</h3>' +
              '<p class="small muted">管理员消息可绕过白名单限制</p></div></div>' +
              aclToggle('log_blocked', '记录输出拦截日志', '关闭后拦截不再写入日志') +
              aclToggle('admin_group_ignore', '管理员群组消息无视白名单') +
              aclToggle('admin_private_ignore', '管理员私聊消息无视白名单') +
            '</div>' +
          '</div>' +
          '<div class="card flat acl-logs"><div class="card-head"><div><h3>拦截日志</h3>' +
            '<p class="small muted">最近 ' + logs.length + ' 条拦截记录</p></div>' +
            '<button class="btn btn-ghost sm" data-act="acl-clear-logs">' + ui.icon('trash') + '<span>清空日志</span></button></div>' +
            (logs.length ? '<div class="table-wrap"><table class="table"><thead><tr>' +
              '<th style="width:160px">时间</th><th style="width:90px">平台</th><th>用户</th><th style="width:140px">原因</th>' +
              '</tr></thead><tbody>' + logRows + '</tbody></table></div>'
              : ui.empty('暂无拦截记录', '被拦截的消息会出现在这里')) +
          '</div>';
      }

      /* ---------------- 插件 ---------------- */
      function renderPlugins() {
        return sectionTitle('插件', '启用或重载扩展插件；也可前往插件页查看详情。') +
          '<div class="cfg-inline-links"><a class="btn btn-ghost sm" href="#/plugins">' + ui.icon('puzzle') + '<span>前往插件页</span></a></div>' +
          '<div class="config-plugin-list">' +
            (state.plugins.length ? state.plugins.map(function (p) {
              return '<div class="config-plugin" data-name="' + esc(p.name) + '">' +
                '<div class="config-plugin-main"><div class="row gap-8">' +
                  '<span class="dot ' + (p.enabled ? 'on' : 'off') + '"></span>' +
                  '<strong>' + esc(p.name) + '</strong><span class="tag">v' + esc(p.version || '1.0') + '</span>' +
                  (p.loaded ? '<span class="tag green">已加载</span>' : '') + '</div>' +
                  '<p class="small muted">' + esc(p.description || '暂无描述') + '</p>' +
                  '<div class="row gap-6">' + (p.hooks || []).map(function (h) { return ui.badge(h, 'violet'); }).join('') + '</div></div>' +
                '<div class="row">' + ui.switch(!!p.enabled, 'data-plugin="' + esc(p.name) + '"') +
                  '<button class="btn btn-ghost sm" data-act="plugin-reload" data-name="' + esc(p.name) + '">' + ui.icon('refresh') + '<span>重载</span></button>' +
                '</div>' +
              '</div>';
            }).join('') : ui.empty('暂无插件', '把插件放入 plugins/ 目录后刷新')) +
          '</div>';
      }

      /* ---------------- 扩展功能 ---------------- */
      function externalEnabled(key) {
        var conns = (state.external && state.external.connections) || [];
        for (var i = 0; i < conns.length; i++) if (conns[i].key === key) return !!conns[i].enabled;
        return false;
      }
      function renderExtensions() {
        var creationPrivate = util.get(state.creation, 'config.private_enabled', true);
        return sectionTitle('扩展功能', '外部连接与创作使用各自的接口保存；学习写入配置。') +
          '<div class="config-ext-grid">' +
            '<div class="card flat config-ext-card"><div class="row between"><div><h3>外部连接</h3>' +
              '<p class="small muted">天气 / 传感器 / 本地设备</p></div>' +
              ui.switch(externalEnabled('weather'), 'data-ext="weather"') + '</div>' +
              '<div class="ext-meta small faint">开关控制「和风天气」同步；更多连接请到外部连接页配置。</div>' +
              '<a class="btn btn-ghost sm" href="#/external">' + ui.icon('external') + '<span>前往外部连接</span></a></div>' +
            '<div class="card flat config-ext-card"><div class="row between"><div><h3>创作</h3>' +
              '<p class="small muted">私聊中允许主动生成图片</p></div>' +
              ui.switch(!!creationPrivate, 'data-ext="creation"') + '</div>' +
              '<div class="ext-meta small faint">写入创作配置的 private_enabled；群聊权限请在创作页调整。</div>' +
              '<a class="btn btn-ghost sm" href="#/creation">' + ui.icon('create') + '<span>前往创作</span></a></div>' +
            '<div class="card flat config-ext-card"><div class="row between"><div><h3>学习</h3>' +
              '<p class="small muted">对话中自动沉淀知识</p></div>' +
              ui.switch(cfg('learning.auto_store', false), 'data-cfg="learning.auto_store"') + '</div>' +
              '<div class="ext-meta small faint">写入 learning.auto_store，保存后生效。</div>' +
              '<a class="btn btn-ghost sm" href="#/learning">' + ui.icon('learn') + '<span>前往学习</span></a></div>' +
          '</div>' + saveFooter('保存扩展配置');
      }

      /* ---------------- 交互 ---------------- */
      function wireProfile() {
        var sel = root.querySelector('#cfg-profile');
        if (sel) {
          sel.addEventListener('change', function () {
            var name = sel.value;
            if (!name || name === '__none') return;
            sel.disabled = true;
            api.post('/api/config/profiles', { action: 'load', name: name }).then(function (res) {
              if (res.config) state.config = res.config;
              if (res.profiles) state.profiles = res.profiles;
              ui.ok('已载入配置档案：' + name);
              render();
            }).catch(function (e) { ui.fail(e, '载入失败'); sel.disabled = false; });
          });
        }
      }

      function wireSection() {
        // 安静时段 textarea
        var quiet = root.querySelector('[data-quiet-hours]');
        if (quiet) {
          quiet.addEventListener('input', function () {
            var arr = quiet.value.split('\n').map(function (s) { return s.trim(); }).filter(Boolean);
            setPath(state.config, 'expression.group.quiet_hours', arr);
          });
        }
        // ACL 开关（即时保存）
        root.querySelectorAll('[data-acl-flag]').forEach(function (el) {
          el.addEventListener('change', function () {
            var patch = {};
            patch[el.getAttribute('data-acl-flag')] = el.checked;
            aclPost({ action: 'update', patch: patch }, '已更新访问控制');
          });
        });
        // ACL 来源下拉 → 自动填入用户 ID
        root.querySelectorAll('.acl-source').forEach(function (sel) {
          sel.addEventListener('change', function () {
            var row = sel.closest('.acl-add-row');
            var idx = sel.value;
            if (idx === '' || !row) return;
            var src = aclSources()[Number(idx)];
            var input = row.querySelector('.acl-input');
            if (src && input) {
              input.value = src.user_id || '';
              input.setAttribute('data-platform', src.platform || 'qq');
              input.setAttribute('data-nickname', src.nickname || '');
            }
          });
        });
        // 插件开关
        root.querySelectorAll('[data-plugin]').forEach(function (el) {
          el.addEventListener('change', function () {
            var name = el.getAttribute('data-plugin');
            el.disabled = true;
            api.post('/api/plugins', { action: el.checked ? 'enable' : 'disable', name: name }).then(function (res) {
              if (res.plugins) state.plugins = res.plugins;
              ui.ok('插件「' + name + '」' + (el.checked ? '已启用' : '已停用'));
              renderSection();
            }).catch(function (e) { ui.fail(e, '插件操作失败'); el.checked = !el.checked; el.disabled = false; });
          });
        });
        // 扩展开关
        root.querySelectorAll('[data-ext]').forEach(function (el) {
          el.addEventListener('change', function () {
            var which = el.getAttribute('data-ext');
            el.disabled = true;
            if (which === 'weather') {
              api.post('/api/external', { action: 'save', key: 'weather', patch: { enabled: el.checked } })
                .then(function () { return refreshExternal(); })
                .then(function () { ui.ok('天气同步已' + (el.checked ? '开启' : '关闭')); renderSection(); })
                .catch(function (e) { ui.fail(e, '保存失败'); el.checked = !el.checked; el.disabled = false; });
            } else if (which === 'creation') {
              api.post('/api/creation', { action: 'config', patch: { private_enabled: el.checked } })
                .then(function (res) {
                  if (res && res.config) state.creation = { config: res.config };
                  ui.ok('创作权限已' + (el.checked ? '开启' : '关闭'));
                  renderSection();
                }).catch(function (e) { ui.fail(e, '保存失败'); el.checked = !el.checked; el.disabled = false; });
            }
          });
        });
      }

      function refreshExternal() {
        return api.soft('/api/external', { connections: [] }).then(function (res) { state.external = res; });
      }

      function identityFieldValues() {
        function val(sel) {
          var el = root.querySelector(sel);
          return el ? String(el.value || '').trim() : '';
        }
        return {
          identity: val('#identity-link-target'),
          platform: val('#identity-link-platform'),
          account: val('#identity-link-account'),
          nickname: val('#identity-link-nickname')
        };
      }

      function identityAction(payload, okMsg, btn) {
        if (btn) btn.disabled = true;
        return api.post('/api/identity', payload).then(function (res) {
          if (res.identities) state.identities = res.identities;
          ui.ok(okMsg);
          renderSection();
        }).catch(function (e) {
          ui.fail(e, '跨身份操作失败');
          if (btn) btn.disabled = false;
        });
      }

      function identityLink(btn) {
        var f = identityFieldValues();
        if (!f.identity) { ui.err('请先选择一个已识别身份'); return; }
        if (!f.platform || !f.account) { ui.err('请填写平台和平台账号'); return; }
        identityAction({ action: 'link', id: f.identity, platform: f.platform, account: f.account, nickname: f.nickname },
          '已绑定到所选身份', btn);
      }

      function identityLinkTest(btn) {
        var f = identityFieldValues();
        if (!f.platform || !f.account) { ui.err('请填写平台和平台账号'); return; }
        identityAction({ action: 'judge', platform: f.platform, account: f.account, nickname: f.nickname, text: '' },
          '已按规则识别账号', btn);
      }

      function identityUnlink(btn) {
        var id = btn.getAttribute('data-id') || '';
        var platform = btn.getAttribute('data-platform') || '';
        var account = btn.getAttribute('data-account') || '';
        if (!id || !platform || !account) return;
        identityAction({ action: 'unlink', id: id, platform: platform, account: account }, '已解绑账号', btn);
      }

      function collectPatch() {
        var entries = [];
        root.querySelectorAll('#cfg-content [data-cfg]').forEach(function (el) {
          var path = el.getAttribute('data-cfg');
          var val;
          if (el.type === 'checkbox') val = el.checked;
          else if (el.type === 'number') {
            val = el.value === '' ? null : Number(el.value);
            if (val === null || isNaN(val)) return;
          } else {
            val = el.value;
            if (val === 'true') val = true;
            else if (val === 'false') val = false;
          }
          entries.push([path, val]);
        });
        return util.buildPatch(entries);
      }

      function saveConfig(btn) {
        var patch = collectPatch();
        if (state.section === 'platform') {
          setPath(patch, 'expression.group.quiet_hours', util.get(state.config, 'expression.group.quiet_hours', []));
        }
        var status = root.querySelector('[data-role="cfg-status"]');
        if (status) status.textContent = '正在保存…';
        btn.disabled = true;
        api.post('/api/config', { patch: patch }).then(function (res) {
          if (res.config) state.config = res.config;
          // 平台与消息会进入对话链路（后端在 /api/expression 保存时同步 output），这里补一次同步
          if (state.section === 'platform' && res.config && res.config.expression) {
            api.post('/api/expression', {
              action: 'save',
              config: { expression: res.config.expression, tts: res.config.tts || {} }
            }).catch(function () { /* 同步失败不影响配置保存 */ });
          }
          if (status) status.textContent = '';
          ui.ok('配置已保存');
          renderSection();
        }).catch(function (e) {
          if (status) status.textContent = '';
          ui.fail(e, '保存失败');
        }).then(function () { btn.disabled = false; });
      }

      function aclPost(payload, okMsg) {
        return api.post('/api/acl', payload).then(function (res) {
          if (res.rules) state.acl = { rules: res.rules, sources: res.sources || [], logs: res.logs || [] };
          if (okMsg) ui.ok(okMsg);
          renderSection();
        }).catch(function (e) { ui.fail(e, '访问控制操作失败'); });
      }

      function aclAdd(btn) {
        var kind = btn.getAttribute('data-kind');
        var row = btn.closest('.acl-add-row');
        var input = row.querySelector('.acl-input');
        var uid = (input.value || '').trim();
        if (!uid) { ui.err('请先输入用户 ID 或选择会话来源'); return; }
        var platform = input.getAttribute('data-platform') || 'qq';
        var nickname = input.getAttribute('data-nickname') || '';
        btn.disabled = true;
        aclPost({ action: 'add', kind: kind, platform: platform, user_id: uid, nickname: nickname }, '已添加').then(function () {
          btn.disabled = false;
        });
      }

      function aclRemove(btn) {
        var kind = btn.getAttribute('data-kind');
        var uid = btn.getAttribute('data-user');
        aclPost({ action: 'remove', kind: kind, user_id: uid }, '已移除');
      }

      function saveProfileAs() {
        var name = activeProfileName() === 'default' ? '' : activeProfileName();
        ui.openModal({
          title: '保存为配置档案',
          okText: '保存',
          body: ui.field('档案名称', '<input class="input" id="profile-name" value="' + esc(name) + '" placeholder="例如：工作档">') +
            '<p class="small faint">保存会把当前配置写入一个新的档案，可在顶部下拉中载入。</p>',
          onOk: function (m) {
            var val = (m.querySelector('#profile-name') || {}).value || '';
            val = val.trim();
            if (!val) { ui.err('请填写档案名称'); return false; }
            return api.post('/api/config/profiles', { action: 'save', name: val }).then(function (res) {
              if (res.profiles) state.profiles = res.profiles;
              if (res.config) state.config = res.config;
              ui.ok('已保存配置档案：' + val);
              render();
            });
          }
        });
      }

      function deleteProfile() {
        var name = activeProfileName();
        ui.confirm('删除配置档案', '确定删除配置档案「' + name + '」吗？当前配置不会回滚。', function () {
          return api.post('/api/config/profiles', { action: 'delete', name: name }).then(function (res) {
            if (res.profiles) state.profiles = res.profiles;
            if (res.config) state.config = res.config;
            ui.ok('已删除档案');
            render();
          }).catch(function (e) { ui.fail(e, '删除失败'); return false; });
        }, true);
      }

      function bind() {
        ui.bind(root, {
          'save-cfg': function (btn) { saveConfig(btn); },
          'profile-save-as': saveProfileAs,
          'profile-delete': deleteProfile,
          'acl-add': aclAdd,
          'acl-remove': aclRemove,
          'identity-link': identityLink,
          'identity-link-test': identityLinkTest,
          'identity-unlink': identityUnlink,
          'context-refresh': function (btn) { refreshContext(btn, false); },
          'context-preview': function (btn) { refreshContext(btn, true); },
          'acl-clear-logs': function () {
            ui.confirm('清空拦截日志', '将删除所有访问控制拦截记录，确定继续吗？', function () {
              aclPost({ action: 'clear_logs' }, '已清空拦截日志');
            }, true);
          },
          'plugin-reload': function (btn) {
            var name = btn.getAttribute('data-name');
            btn.disabled = true;
            api.post('/api/plugins', { action: 'reload', name: name }).then(function (res) {
              if (res.plugins) state.plugins = res.plugins;
              ui.ok('插件「' + name + '」已重载');
              renderSection();
            }).catch(function (e) { ui.fail(e, '重载失败'); btn.disabled = false; });
          }
        });
        root.addEventListener('click', function (e) {
          var item = e.target.closest('.config-menu-item');
          if (item) {
            state.section = item.getAttribute('data-section');
            root.querySelectorAll('.config-menu-item').forEach(function (b) {
              b.classList.toggle('active', b === item);
            });
            renderSection();
          }
        });
      }

      loadAll().then(function () {
        render();
        bind();
      }).catch(function (e) {
        ui.fail(e, '配置加载失败');
        root.innerHTML = ui.head('配置', '') + ui.empty('暂时无法读取配置', '请确认后端服务已启动');
      });

      return function () {
        destroyed = true;
        saveTimers.forEach(function (t) { clearTimeout(t); });
      };
    }
  });

})();
