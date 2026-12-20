/* ============================================================
   pages_system.js — 外部连接 / 设置
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var api = CDL.api, ui = CDL.ui, util = CDL.util;
  var esc = util.esc;

  /* ======================================================================
     外部连接
     ====================================================================== */
  var CONN_META = [
    {
      key: 'weather', name: '和风天气', desc: '实时天气与预警，用于同步虚拟环境',
      fields: [
        { name: 'api_key', label: 'API Key', keys: ['api_key', 'key', 'token'], type: 'password' },
        { name: 'city', label: '城市', keys: ['city', 'location', 'area'], type: 'text', placeholder: '例如：杭州' }
      ]
    },
    {
      key: 'sensor', name: '传感器', desc: '读取本地温湿度、光照等数值',
      fields: [
        { name: 'addr', label: '设备地址', keys: ['addr', 'url', 'base_url', 'port'], type: 'text', placeholder: 'http://127.0.0.1:8080' },
        { name: 'interval', label: '采样间隔（秒）', keys: ['interval', 'interval_s', 'period'], type: 'number' }
      ]
    },
    {
      key: 'device', name: '本地设备', desc: '控制桌面端本地能力与状态灯',
      fields: [
        { name: 'addr', label: '设备地址', keys: ['addr', 'url', 'path', 'base_url'], type: 'text' },
        { name: 'token', label: '访问令牌', keys: ['token', 'access_token', 'api_key'], type: 'password' }
      ]
    },
    {
      key: 'openapi', name: '开放接口', desc: '把能力开放给外部脚本或服务调用',
      fields: [
        { name: 'addr', label: '接口地址', keys: ['base_url', 'addr', 'url', 'endpoint'], type: 'text' },
        { name: 'token', label: 'Token', keys: ['token', 'access_token', 'api_key'], type: 'password' }
      ]
    }
  ];

  var FALLBACK_EXTERNAL = {
    ok: true,
    connections: [
      { key: 'weather', name: '和风天气', enabled: false, status: '未启用', last: '', summary: '配置 API Key 后自动获取天气' },
      { key: 'sensor', name: '传感器', enabled: false, status: '未启用', last: '', summary: '未检测到本地传感器' },
      { key: 'device', name: '本地设备', enabled: false, status: '未启用', last: '', summary: '桌面端本地设备未连接' },
      { key: 'openapi', name: '开放接口', enabled: false, status: '未启用', last: '', summary: '接口未开启' }
    ]
  };

  function connOf(key) {
    return (external.connections || []).filter(function (c) { return c.key === key; })[0] || null;
  }

  var external = null;

  CDL.register('external', {
    title: '外部连接',
    desc: '让数字生命读取天气、传感器与本地设备，也能被外部调用。',
    mount: function (root) {
      var connections = [];

      function readField(conn, f) {
        if (!conn) return '';
        for (var i = 0; i < f.keys.length; i++) {
          if (conn[f.keys[i]] !== undefined && conn[f.keys[i]] !== '') return conn[f.keys[i]];
        }
        return '';
      }

      function render() {
        root.innerHTML = ui.head('外部连接', '让数字生命读取天气、传感器与本地设备，也能被外部调用。') +
          '<div class="conn-grid">' + CONN_META.map(function (meta) {
            var conn = connOf(meta.key) || { key: meta.key, name: meta.name, enabled: false, status: '未启用', summary: '' };
            return '<div class="card conn-card" data-key="' + meta.key + '">' +
              '<div class="card-head"><div><h3>' + esc(meta.name) + '</h3>' +
                '<p class="small muted">' + esc(meta.desc) + '</p></div>' + ui.switch(!!conn.enabled, 'data-field="enabled"') + '</div>' +
              '<div class="conn-status"><span class="dot ' + (conn.enabled ? 'on' : 'off') + '"></span>' +
                '<span>' + esc(conn.status || (conn.enabled ? '已启用' : '未启用')) + '</span>' +
                (conn.last ? '<span class="spacer"></span><span class="tiny faint">最近 ' + esc(conn.last) + '</span>' : '') + '</div>' +
              '<div class="form-grid">' + meta.fields.map(function (f) {
                var v = readField(conn, f);
                return ui.field(f.label, '<input class="input" type="' + f.type + '" data-field="' + f.name + '"' +
                  ' value="' + esc(v) + '"' + (f.placeholder ? ' placeholder="' + esc(f.placeholder) + '"' : '') + '>');
              }).join('') + '</div>' +
              '<div class="conn-summary"><b>最近数据</b>' + esc(conn.summary || '暂无数据') + '</div>' +
              '<div class="platform-actions row">' +
                '<span class="test-result muted" data-role="test"></span><span class="spacer"></span>' +
                '<button class="btn btn-ghost sm" data-act="test-conn">' + ui.icon('plug') + '<span>测试</span></button>' +
                '<button class="btn btn-ghost sm" data-act="refresh-conn">' + ui.icon('refresh') + '<span>刷新</span></button>' +
                '<button class="btn btn-primary sm" data-act="save-conn">' + ui.icon('save') + '<span>保存</span></button>' +
              '</div>' +
            '</div>';
          }).join('') + '</div>';
      }

      function patchOf(card) {
        var patch = { enabled: !!ui.fieldVal(card, 'enabled') };
        var meta = CONN_META.filter(function (m) { return m.key === card.getAttribute('data-key'); })[0];
        var conn = connOf(card.getAttribute('data-key'));
        (meta ? meta.fields : []).forEach(function (f) {
          var val = ui.fieldVal(card, f.name);
          var key = f.name;
          if (conn) {
            for (var i = 0; i < f.keys.length; i++) {
              if (conn[f.keys[i]] !== undefined) { key = f.keys[i]; break; }
            }
          }
          patch[key] = f.type === 'number' ? Number(val) || 0 : val;
        });
        return patch;
      }

      function setTest(card, ok, msg) {
        var out = card.querySelector('[data-role="test"]');
        out.className = 'test-result ' + (ok ? 'ok' : 'err');
        out.textContent = (ok ? '连接正常' : '连接失败') + (msg ? ' · ' + msg : '');
      }

      function bind() {
        ui.bind(root, {
          'save-conn': function (btn) {
            var card = btn.closest('.conn-card');
            btn.disabled = true;
            api.post('/api/external', { action: 'save', key: card.getAttribute('data-key'), patch: patchOf(card) })
              .then(function (res) {
                if (res.connections) connections = res.connections;
                ui.ok('已保存连接配置');
                render();
              }).catch(function (e) { ui.fail(e, '保存失败'); btn.disabled = false; });
          },
          'test-conn': function (btn) {
            var card = btn.closest('.conn-card');
            btn.disabled = true;
            api.post('/api/external', { action: 'test', key: card.getAttribute('data-key'), patch: patchOf(card) })
              .then(function (res) {
                if (res.connections) connections = res.connections;
                var t = res.test || res;
                setTest(card, t.ok !== false, t.msg || (t.ok !== false ? '延迟 ' + (t.latency != null ? t.latency + 's' : '正常') : ''));
                t.ok === false ? ui.err('连接失败') : ui.ok('连接正常');
              }).catch(function (e) {
                setTest(card, false, e.message || '');
                ui.fail(e, '测试失败');
              }).then(function () { btn.disabled = false; });
          },
          'refresh-conn': function (btn) {
            var card = btn.closest('.conn-card');
            btn.disabled = true;
            api.post('/api/external', { action: 'refresh', key: card.getAttribute('data-key') })
              .then(function (res) {
                if (res.connections) connections = res.connections;
                ui.ok('已刷新连接状态');
                render();
              }).catch(function (e) { ui.fail(e, '刷新失败'); btn.disabled = false; });
          }
        });
      }

      api.soft('/api/external', FALLBACK_EXTERNAL).then(function (res) {
        external = res;
        connections = res.connections || [];
        render();
        bind();
      }).catch(function (e) { ui.fail(e, '外部连接加载失败'); });
    }
  });

  /* ======================================================================
     设置
     ====================================================================== */
  var FALLBACK_SETTINGS = {
    ok: true,
    account: { username: 'admin' },
    maintenance: {
      backups: [
        { name: 'backup_20261210_0300.zip', size: 48213420, at: Date.now() / 1000 - 86400 * 3 },
        { name: 'backup_20261207_0300.zip', size: 46102030, at: Date.now() / 1000 - 86400 * 6 }
      ],
      data_size: 128934400,
      cache_size: 18764000,
      db: { size: 1298400 }
    },
    about: {
      name: 'color_digital_life',
      version: '1.0.0',
      stack: ['Python 3', '原生 Web', 'JSON 存储', 'WebSocket'],
      changelog: [
        '1.0.0 · 全新深空界面，记忆星图与虚拟环境上线',
        '2.4.0 · 增加跨平台身份与关系档案',
        '2.2.0 · 引入作息、梦境与日记系统',
        '2.0.0 · 插件生态与多模型接入'
      ]
    }
  };

  function actionToast(res, label) {
    var msg = res && res.message ? res.message : label;
    ui.ok(msg);
  }

  CDL.register('settings', {
    title: '设置',
    desc: '账号、安全、维护与关于，管理这套数字生命的运行环境。',
    mount: function (root) {
      var settings = null;
      var section = 'account';
      var SECTIONS = [
        { key: 'account', label: '账号', icon: 'role', hint: '登录与密码' },
        { key: 'security', label: '安全', icon: 'config', hint: '登录限制与审计' },
        { key: 'maintenance', label: '维护', icon: 'save', hint: '备份与清理' },
        { key: 'about', label: '关于', icon: 'external', hint: '版本与更新日志' }
      ];
      var GROUPS = [['account'], ['security'], ['maintenance'], ['about']];

      function auditLevelTag(level) {
        var l = String(level || 'info').toLowerCase();
        var tone = (l === 'warning' || l === 'warn') ? 'gold' : (l === 'error' || l === 'danger' || l === 'critical') ? 'red' : '';
        return '<span class="tag ' + tone + '">' + esc(l) + '</span>';
      }

      function menuHTML() {
        return GROUPS.map(function (group, gi) {
          return (gi > 0 ? '<div class="config-menu-sep"></div>' : '') +
            group.map(function (key) {
              var sec = SECTIONS.filter(function (s) { return s.key === key; })[0];
              return '<button class="config-menu-item ' + (section === key ? 'active' : '') + '" data-section="' + key + '">' +
                '<span class="config-menu-icon">' + ui.icon(sec.icon) + '</span>' +
                '<span class="config-menu-text"><b>' + esc(sec.label) + '</b><small>' + esc(sec.hint) + '</small></span>' +
              '</button>';
            }).join('');
        }).join('');
      }

      function secNum(label, key, value, min, max) {
        return '<div class="field"><label>' + esc(label) + '</label>' +
          '<input class="input" type="number" data-sec="' + key + '" min="' + min + '" max="' + max + '" value="' + esc(value != null ? value : '') + '"></div>';
      }
      function secSwitch(label, key, checked) {
        return '<div class="field-row"><span class="field-label">' + esc(label) + '</span>' +
          ui.switch(!!checked, 'data-sec="' + key + '"') + '</div>';
      }
      function block(title, desc, body) {
        return '<div class="cfg-block"><div class="cfg-block-title">' + esc(title) + '</div>' +
          (desc ? '<p class="small muted" style="margin:-4px 0 12px">' + esc(desc) + '</p>' : '') + body + '</div>';
      }

      function accountHtml() {
        var account = settings.account || {};
        return '<div class="cfg-section-head"><h3>账号</h3><p class="small muted">当前登录账号：' + esc(account.username || 'admin') + '</p></div>' +
          block('登录信息', '', '<div class="field-row"><span class="field-label">用户名</span><span class="mono">' +
            esc(account.username || 'admin') + '</span></div>' +
            '<div class="form-grid" style="margin-top:12px">' +
              ui.field('原密码', '<input class="input" type="password" data-field="old_password" autocomplete="current-password" placeholder="请输入当前密码">') +
              ui.field('新密码', '<input class="input" type="password" data-field="new_password" autocomplete="new-password" placeholder="至少 4 位">') +
            '</div>' +
            '<div class="config-actions" style="margin-top:14px;border-top:none;padding-top:0">' +
              '<button class="btn btn-primary sm" data-act="change-password">' + ui.icon('save') + '<span>修改密码</span></button>' +
            '</div>' +
            '<p class="small faint mt-8">密码仅保存在本地服务，忘记后需要手动重置数据目录。</p>');
      }

      function auditTable() {
        var audit = settings.audit || [];
        return block('审计日志', '最近 ' + audit.length + ' 条系统操作与登录记录',
          (audit.length
            ? '<div class="table-wrap"><table class="table"><thead><tr>' +
                '<th style="width:150px">时间</th><th style="width:160px">操作</th><th>详情</th>' +
                '<th style="width:100px">操作者</th><th style="width:80px">级别</th>' +
              '</tr></thead><tbody>' + audit.map(function (a) {
                return '<tr>' +
                  '<td class="nowrap mono small">' + esc(util.fmtDateTime(a.at)) + '</td>' +
                  '<td>' + esc(a.action || '—') + '</td>' +
                  '<td class="ellipsis" style="max-width:420px" title="' + esc(a.detail || '') + '">' + esc(a.detail || '—') + '</td>' +
                  '<td class="small muted">' + esc(a.actor || '—') + '</td>' +
                  '<td>' + auditLevelTag(a.level) + '</td>' +
                '</tr>';
              }).join('') + '</tbody></table></div>'
            : ui.empty('暂无审计记录', '登录与配置变更会记录在这里')));
      }

      function securityHtml() {
        var sec = settings.security || {};
        return '<div class="cfg-section-head"><h3>安全</h3><p class="small muted">登录限制、会话策略与审计</p></div>' +
          block('登录与会话', '', '<div class="form-grid">' +
              secNum('最大登录尝试（次）', 'login_max_attempts', sec.login_max_attempts, 1, 20) +
              secNum('锁定时长（分钟）', 'login_lock_minutes', sec.login_lock_minutes, 1, 1440) +
              secNum('会话有效期（小时）', 'session_hours', sec.session_hours, 1, 720) +
            '</div>' +
            '<div class="config-switch-grid">' +
              secSwitch('仅允许本机访问', 'local_only', sec.local_only) +
              secSwitch('记录审计日志', 'audit_log', sec.audit_log) +
              secSwitch('危险操作二次确认', 'confirm_danger', sec.confirm_danger) +
            '</div>' +
            '<div class="row gap-8" style="margin-top:14px;flex-wrap:wrap">' +
              '<button class="btn btn-primary sm" data-act="save-security">' + ui.icon('save') + '<span>保存安全设置</span></button>' +
              '<button class="btn btn-danger sm" data-act="clear-sessions">' + ui.icon('refresh') + '<span>重置所有会话令牌</span></button>' +
            '</div>' +
            '<p class="small faint mt-8">重置会话会让所有已登录设备失效，需要重新登录。</p>') +
          auditTable();
      }

      function maintenanceHtml() {
        var mt = settings.maintenance || {};
        var backups = mt.backups || [];
        return '<div class="cfg-section-head"><h3>维护</h3><p class="small muted">备份、恢复与清理，操作会写入日志</p></div>' +
          block('数据与操作', '', '<div class="row between wrap" style="margin-bottom:12px">' +
              '<span class="small faint">数据目录 <b class="mono">' + util.fmtBytes(mt.data_size) + '</b></span>' +
              '<span class="small faint">缓存 <b class="mono">' + util.fmtBytes(mt.cache_size) + '</b></span></div>' +
            '<div class="maintenance-btns">' +
              '<button class="btn btn-primary sm" data-act="backup">' + ui.icon('save') + '<span>立即备份</span></button>' +
              '<button class="btn btn-ghost sm" data-act="clear-cache">' + ui.icon('trash') + '<span>清空缓存</span></button>' +
              '<button class="btn btn-ghost sm" data-act="reset-logs">' + ui.icon('log') + '<span>重置日志</span></button>' +
              '<button class="btn btn-danger sm" data-act="restart">' + ui.icon('refresh') + '<span>重启服务</span></button>' +
            '</div>') +
          block('备份列表', '恢复会用备份覆盖当前数据，操作不可撤销',
            (backups.length ? '<div class="backup-list">' + backups.map(function (b) {
              return '<div class="backup-item"><span class="name">' + esc(b.name) + '</span>' +
                '<span class="size">' + util.fmtBytes(b.size) + '</span>' +
                '<span class="size">' + util.fmtDateTime(b.at) + '</span>' +
                '<button class="btn btn-ghost sm" data-act="restore" data-name="' + esc(b.name) + '">恢复</button></div>';
            }).join('') + '</div>' : '<p class="small faint">还没有备份记录</p>'));
      }

      function aboutHtml() {
        var about = settings.about || {};
        var stack = about.stack || [];
        var changelog = about.changelog || [];
        return '<div class="cfg-section-head"><h3>关于</h3><p class="small muted">' +
            esc(about.name || 'color_digital_life') + ' · v' + esc(about.version || '1.0.0') + '</p></div>' +
          block('项目介绍', '', '<p class="about-intro">一个本地优先的数字生命管理后台：她有作息、情绪、记忆与自己的判断，也能接入你在用的聊天平台。所有模型与形象由用户自行提供，数据保存在本地。</p>' +
            '<div class="stack-tags">' + stack.map(function (s) { return ui.badge(s, 'violet'); }).join('') + '</div>') +
          block('更新日志', '', '<ul class="changelog">' + changelog.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + '</ul>');
      }

      function sectionHtml() {
        if (section === 'account') return accountHtml();
        if (section === 'security') return securityHtml();
        if (section === 'maintenance') return maintenanceHtml();
        return aboutHtml();
      }

      function render() {
        root.innerHTML = ui.head('设置', '账号、安全、维护与关于，管理这套数字生命的运行环境。') +
          '<div class="config-layout settings-layout">' +
            '<aside class="config-menu">' + menuHTML() +
              '<div class="config-menu-foot small faint">设置保存后立即生效，审计记录会写入日志。</div>' +
            '</aside>' +
            '<section class="config-content card" id="settings-content">' + sectionHtml() + '</section>' +
          '</div>';
      }

      function reload() {
        return api.soft('/api/settings', FALLBACK_SETTINGS).then(function (res) {
          settings = res;
          if (!settings.maintenance) settings.maintenance = {};
          if (!settings.security) settings.security = {};
          if (!settings.audit) settings.audit = [];
          render();
        });
      }

      function showSection(key) {
        section = key;
        render();
        root.querySelectorAll('.config-menu-item').forEach(function (b) {
          b.classList.toggle('active', b.getAttribute('data-section') === key);
        });
      }

      function bind() {
        root.addEventListener('click', function (e) {
          var item = e.target.closest('.settings-layout .config-menu-item');
          if (item) { showSection(item.getAttribute('data-section')); }
        });
        ui.bind(root, {
          'change-password': function (btn) {
            var oldP = ui.fieldVal(root, 'old_password');
            var newP = ui.fieldVal(root, 'new_password');
            if (!oldP || !newP) { ui.err('请填写原密码与新密码'); return; }
            if (String(newP).length < 8) { ui.err('新密码至少 8 位'); return; }
            btn.disabled = true;
            api.post('/api/settings', { action: 'password', old: oldP, new: newP }).then(function (res) {
              actionToast(res, '密码已修改');
              root.querySelectorAll('[data-field="old_password"], [data-field="new_password"]').forEach(function (i) { i.value = ''; });
            }).catch(function (e) { ui.fail(e, '修改失败'); })
              .then(function () { btn.disabled = false; });
          },
          'save-security': function (btn) {
            var patch = {};
            root.querySelectorAll('[data-sec]').forEach(function (el) {
              var key = el.getAttribute('data-sec');
              if (el.type === 'checkbox') patch[key] = el.checked;
              else {
                var v = el.value === '' ? null : Number(el.value);
                if (v !== null && !isNaN(v)) patch[key] = v;
              }
            });
            btn.disabled = true;
            api.post('/api/settings', { action: 'security', patch: patch }).then(function (res) {
              actionToast(res, '安全设置已保存');
              return reload();
            }).catch(function (e) { ui.fail(e, '保存失败'); })
              .then(function () { btn.disabled = false; });
          },
          'clear-sessions': function () {
            ui.confirm('重置所有会话令牌', '所有已登录设备都会失效，需要重新登录。确定继续吗？', function () {
              return api.post('/api/settings', { action: 'clear_sessions' }).then(function (res) {
                actionToast(res, '所有会话令牌已重置');
                return reload();
              }).catch(function (e) { ui.fail(e, '重置失败'); return false; });
            }, true);
          },
          'backup': function (btn) {
            btn.disabled = true;
            api.post('/api/settings', { action: 'backup' }).then(function (res) {
              actionToast(res, '备份完成');
              return reload();
            }).catch(function (e) { ui.fail(e, '备份失败'); })
              .then(function () { btn.disabled = false; });
          },
          'restore': function (btn) {
            var name = btn.getAttribute('data-name');
            ui.confirm('恢复备份', '将用「' + name + '」覆盖当前数据，操作不可撤销。', function () {
              return api.post('/api/settings', { action: 'restore', name: name }).then(function (res) {
                actionToast(res, '恢复完成');
                return reload();
              }).catch(function (e) { ui.fail(e, '恢复失败'); return false; });
            }, true);
          },
          'clear-cache': function (btn) {
            btn.disabled = true;
            api.post('/api/settings', { action: 'clear_cache' }).then(function (res) {
              actionToast(res, '缓存已清空');
              return reload();
            }).catch(function (e) { ui.fail(e, '清理失败'); })
              .then(function () { btn.disabled = false; });
          },
          'reset-logs': function (btn) {
            ui.confirm('重置日志', '将清空所有历史日志文件，确定继续吗？', function () {
              return api.post('/api/settings', { action: 'reset_logs' }).then(function (res) {
                actionToast(res, '日志已重置');
                return reload();
              }).catch(function (e) { ui.fail(e, '重置失败'); return false; });
            }, true);
          },
          'restart': function (btn) {
            ui.confirm('重启服务', '重启期间后台会短暂断开，页面会自动重连。确定继续吗？', function () {
              return api.post('/api/settings', { action: 'restart' }).then(function (res) {
                actionToast(res, '服务正在重启');
                ui.info('重启完成后请刷新页面');
              }).catch(function (e) { ui.fail(e, '重启失败'); return false; });
            }, true);
          }
        });
      }

      reload().then(function () {
        bind();
      }).catch(function (e) { ui.fail(e, '设置加载失败'); });
    }
  });

})();
