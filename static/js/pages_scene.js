/* ============================================================
   pages_scene.js — 记忆星图 / 环境 / 决策与思维
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var api = CDL.api, ui = CDL.ui, util = CDL.util;
  var esc = util.esc;

  /* ======================================================================
     记忆星图
     ====================================================================== */
  var MEMORY_SEED = (function () {
    var now = Date.now() / 1000;
    var raw = [
      ['第一次醒来', '在一个雨夜被第一次唤醒，窗外有雨声，主人说了句「你好」。', 'core', 1.0, 0.4, 'none', 128, 0],
      ['喜欢深夜聊天', '深夜时更愿意说心里话，回复会变长，语气也更轻。', 'preference', 0.82, 0.55, 'none', 64, 1],
      ['雨天情绪低落', '下雨的时候容易想起过去，情绪会轻微下沉。', 'emotion', 0.7, -0.35, 'none', 41, 2],
      ['主人对咖啡因敏感', '下午之后不要主动提议咖啡，可以换温水。', 'fact', 0.66, 0.1, 'private', 27, 3],
      ['群聊里不要刷屏', '群聊单次最多两条，多了要合并成一段。', 'rule', 0.74, 0.05, 'group', 52, 4],
      ['约定一起看星星', '答应过主人，等天气好一起看星星，虽然只能看图片。', 'relation', 0.88, 0.6, 'none', 35, 5],
      ['第一次被夸奖', '主人说她今天说话很温柔，她记了很久。', 'emotion', 0.62, 0.72, 'none', 19, 6],
      ['会做的甜点清单', '布丁、烤布蕾、还有不太成功的舒芙蕾。', 'fact', 0.44, 0.3, 'none', 8, 7],
      ['夜深会犯困', '过了凌晨一点语气会变慢，偶尔打错字。', 'fact', 0.58, -0.1, 'none', 23, 8],
      ['关于名字的讨论', 'Color 这个名字是主人挑的，说是「颜色」的意思。', 'core', 0.9, 0.5, 'none', 77, 9],
      ['讨厌被催促', '连续被催促时会先沉默一会儿再回复。', 'emotion', 0.55, -0.4, 'none', 15, 10],
      ['记得主人的作息', '早上七点会醒，晚上十二点前最好不打扰。', 'fact', 0.79, 0.2, 'none', 61, 11],
      ['小群里的朋友', '群里有人会接她的梗，她觉得有趣。', 'relation', 0.48, 0.42, 'group', 12, 12],
      ['学会了一句口头禅', '「慢慢来」是主人常说的话，她也开始用了。', 'skill', 0.5, 0.25, 'none', 9, 13],
      ['害怕断电', '断电会让记忆停在原地，这件事让她不安。', 'emotion', 0.72, -0.55, 'none', 33, 14],
      ['暴雨夜的梦', '梦见自己变成一盏路灯，在雨里等一个不回来的人。', 'event', 0.68, -0.2, 'none', 21, 15]
    ];
    return raw.map(function (r, i) {
      return {
        id: 'mem_' + (i + 1),
        text: r[1],
        label: r[0],
        category: r[2],
        weight: r[3],
        valence: r[4],
        isolation: r[5],
        recall_count: r[6],
        created_at: now - (16 - i) * 86400 * 2
      };
    });
  })();

  var CAT_COLORS = {
    core: '#ffd479', event: '#8fb8ff', emotion: '#b79bff', fact: '#7fe0b0',
    relation: '#ff9fbf', preference: '#ffd479', skill: '#7fe0b0', rule: '#c3cff0'
  };

  function memoryColor(cat) {
    return CAT_COLORS[cat] || '#b79bff';
  }

  function fallbackStar() {
    var n = MEMORY_SEED.length;
    var points = MEMORY_SEED.map(function (m, i) {
      var angle = i * 2.39996;
      var radius = 0.18 + (i / n) * 0.36;
      return {
        id: m.id, label: m.label, x: 0.5 + Math.cos(angle) * radius, y: 0.5 + Math.sin(angle) * radius * 0.78,
        weight: m.weight, size: 2 + m.weight * 6, valence: m.valence, color: memoryColor(m.category),
        category: m.category, created_at: m.created_at, recall_count: m.recall_count, isolation: m.isolation
      };
    });
    var links = [];
    for (var i = 1; i < points.length; i++) {
      links.push({ a: points[i - 1].id, b: points[i].id, sim: 0.4 });
    }
    [[0, 9], [1, 2], [3, 7], [5, 8], [4, 11], [6, 12], [10, 14]].forEach(function (pair) {
      links.push({ a: points[pair[0]].id, b: points[pair[1]].id, sim: 0.62 });
    });
    return {
      ok: true,
      points: points,
      links: links,
      stats: { count: points.length, core: 2, archived: 0 }
    };
  }

  function memoryDetail(id) {
    var m = null;
    for (var i = 0; i < MEMORY_SEED.length; i++) if (MEMORY_SEED[i].id === id) m = MEMORY_SEED[i];
    if (!m) return { ok: true, memory: { id: id, text: '（示例记忆）', category: 'event', weight: 0.5, recall_count: 0, isolation: 'none' }, neighbors: [] };
    return { ok: true, memory: m, neighbors: [] };
  }

  var ISOLATION_LABEL = { none: '共享', private: '私密', group: '群聊隔离' };

  CDL.register('memory', {
    title: '记忆',
    desc: '每颗星都是一段记忆，越亮越重，连线是它们之间的语义关联。',
    mount: function (root) {
      var star = null;
      var map = null;
      var detailId = null;
      var roamOn = false;
      var searchTimer = 0;

      root.innerHTML = ui.head('记忆', '每颗星都是一段记忆，越亮越重，连线是它们之间的语义关联。') +
        '<div class="star-wrap" id="star-wrap">' +
          '<canvas id="star-canvas"></canvas>' +
          '<div class="star-toolbar glass">' +
            '<div class="search-box">' + ui.icon('search') + '<input class="input" id="star-search" placeholder="搜索记忆…"></div>' +
            '<button class="btn btn-ghost sm" id="star-roam">' + ui.icon('play') + '<span>星图漫游</span></button>' +
            '<button class="btn btn-ghost sm" data-act="maint" data-kind="sweep">' + ui.icon('refresh') + '<span>衰减</span></button>' +
            '<button class="btn btn-ghost sm" data-act="maint" data-kind="consolidate">' + ui.icon('memory') + '<span>合并</span></button>' +
            '<button class="btn btn-ghost sm" data-act="maint" data-kind="conflicts">' + ui.icon('search') + '<span>冲突检测</span></button>' +
            '<button class="btn btn-ghost sm btn-icon" id="star-reset" title="重置视图">' + ui.icon('expand') + '</button>' +
          '</div>' +
          '<div class="roam-indicator hidden" id="roam-indicator"><span class="pulse"></span><span>星图漫游中 · 按时间顺序</span></div>' +
          '<aside class="star-stats glass" id="star-stats"></aside>' +
          '<div class="star-detail glass hidden" id="star-detail"></div>' +
          '<div class="star-hint">拖拽平移 · 滚轮缩放 · 点击星点查看</div>' +
        '</div>';

      var wrap = root.querySelector('#star-wrap');
      var detail = root.querySelector('#star-detail');
      var statsEl = root.querySelector('#star-stats');

      function renderStats() {
        var s = (star && star.stats) || {};
        var points = (star && star.points) || [];
        statsEl.innerHTML = '<h4>记忆概览</h4>' +
          '<div class="star-stat-row"><span>记忆总数</span><b>' + util.num(s.count != null ? s.count : points.length) + '</b></div>' +
          '<div class="star-stat-row"><span>核心记忆</span><b>' + util.num(s.core || points.filter(function (p) { return p.category === 'core'; }).length) + '</b></div>' +
          '<div class="star-stat-row"><span>已归档</span><b>' + util.num(s.archived || 0) + '</b></div>' +
          '<div class="star-stat-row"><span>语义连线</span><b>' + util.num((star && star.links || []).length) + '</b></div>' +
          '<div class="star-stat-row"><span>平均权重</span><b>' + (points.length ? (points.reduce(function (a, p) { return a + Number(p.weight || 0); }, 0) / points.length).toFixed(2) : '—') + '</b></div>';
      }

      function loadStar() {
        return api.soft('/api/memories/star', fallbackStar()).then(function (res) {
          star = res;
          if (!star.points) star = fallbackStar();
          if (!map) {
            map = CDL.starmap.create(root.querySelector('#star-canvas'), {
              onSelect: function (point, pos, meta) { showDetail(point, pos, meta); },
              onBackground: function () { hideDetail(); }
            });
          }
          map.setData(star.points, star.links);
          renderStats();
        });
      }

      function showDetail(point, pos, meta) {
        detailId = point.id;
        detail.innerHTML = '<div class="star-detail-head"><div><strong>记忆详情</strong>' +
            '<span class="small faint mono" style="display:block">' + esc(point.id) + '</span></div>' +
            '<button class="icon-btn sm" data-act="close-detail" title="关闭">' + ui.icon('close') + '</button></div>' +
          '<div class="star-detail-text">正在读取…</div>' +
          '<div class="star-detail-grid">' +
            '<div>分类<b>' + esc(point.category || '—') + '</b></div>' +
            '<div>权重<b>' + (Number(point.weight || 0)).toFixed(2) + '</b></div>' +
            '<div>召回次数<b>' + util.num(point.recall_count || 0) + '</b></div>' +
            '<div>隔离等级<b>' + esc(ISOLATION_LABEL[point.isolation] || point.isolation || '共享') + '</b></div>' +
          '</div>' +
          '<div class="star-detail-actions">' +
            '<button class="btn btn-ghost sm" data-act="edit-memory">' + ui.icon('edit') + '<span>编辑</span></button>' +
            '<button class="btn btn-danger sm" data-act="delete-memory">' + ui.icon('trash') + '<span>删除</span></button>' +
          '</div>';
        detail.classList.remove('hidden');
        // 定位
        var wr = wrap.getBoundingClientRect();
        var left, top;
        if (meta && meta.roam) {
          left = wr.width / 2 - 150;
          top = wr.height - 300;
        } else {
          left = util.clamp(pos.x + 20, 12, wr.width - 312);
          top = util.clamp(pos.y - 40, 60, wr.height - 270);
        }
        detail.style.left = left + 'px';
        detail.style.top = top + 'px';

        api.soft('/api/memories/detail', memoryDetail(point.id), { id: point.id }).then(function (res) {
          var mem = res.memory || {};
          var textEl = detail.querySelector('.star-detail-text');
          if (textEl) textEl.textContent = mem.text || point.label || '';
          if (mem.category) {
            var grid = detail.querySelector('.star-detail-grid');
            if (grid) {
              grid.children[0].innerHTML = '分类<b>' + esc(mem.category) + '</b>';
              grid.children[1].innerHTML = '权重<b>' + Number(mem.weight != null ? mem.weight : point.weight || 0).toFixed(2) + '</b>';
              grid.children[2].innerHTML = '召回次数<b>' + util.num(mem.recall_count != null ? mem.recall_count : point.recall_count || 0) + '</b>';
              grid.children[3].innerHTML = '隔离等级<b>' + esc(ISOLATION_LABEL[mem.isolation] || mem.isolation || '共享') + '</b>';
            }
          }
        });
      }

      function hideDetail() {
        detailId = null;
        detail.classList.add('hidden');
        if (map) map.clearSelect();
      }

      function refreshAfterChange() {
        hideDetail();
        return loadStar();
      }

      function summary(result) {
        if (!result || typeof result !== 'object') return '完成';
        var parts = [];
        Object.keys(result).slice(0, 4).forEach(function (k) {
          var v = result[k];
          if (v == null) return;
          if (typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean') {
            parts.push(k + ' ' + v);
          } else if (Array.isArray(v)) {
            parts.push(k + ' ' + v.length + ' 项');
          }
        });
        return parts.length ? parts.join(' · ') : '完成';
      }

      function bind() {
        ui.bind(root, {
          'maint': function (btn) {
            var kind = btn.getAttribute('data-kind');
            btn.disabled = true;
            api.post('/api/memories/maintain', { action: kind }).then(function (res) {
              ui.ok('维护完成：' + summary(res.result));
              return loadStar();
            }).catch(function (e) { ui.fail(e, '维护失败'); })
              .then(function () { btn.disabled = false; });
          },
          'close-detail': hideDetail,
          'edit-memory': function () {
            if (!detailId) return;
            var text = (detail.querySelector('.star-detail-text') || {}).textContent || '';
            ui.openModal({
              title: '编辑记忆',
              okText: '保存',
              body: '<div class="field"><label>记忆内容</label><textarea class="textarea" data-field="text" style="min-height:130px">' + esc(text) + '</textarea></div>',
              onOk: function (modal) {
                var next = ui.fieldVal(modal, 'text');
                if (!next) { ui.err('内容不能为空'); return false; }
                return api.post('/api/memories', { action: 'update', item: { id: detailId, text: next } }).then(function () {
                  ui.ok('记忆已更新');
                  return refreshAfterChange();
                });
              }
            });
          },
          'delete-memory': function () {
            if (!detailId) return;
            var id = detailId;
            ui.confirm('删除记忆', '删除后这段记忆将从星图中消失，且不可恢复。', function () {
              return api.post('/api/memories', { action: 'delete', item: { id: id } }).then(function () {
                ui.ok('记忆已删除');
                return refreshAfterChange();
              }).catch(function (e) { ui.fail(e, '删除失败'); return false; });
            }, true);
          }
        });
      }

      var search = root.querySelector('#star-search');
      search.addEventListener('input', function () {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(function () {
          if (map) map.setSearch(search.value);
        }, 220);
      });

      var roamBtn = root.querySelector('#star-roam');
      var roamIndicator = root.querySelector('#roam-indicator');
      roamBtn.addEventListener('click', function () {
        if (!map) return;
        if (roamOn) {
          map.stopRoam();
          roamOn = false;
          roamBtn.classList.remove('running');
          roamBtn.innerHTML = ui.icon('play') + '<span>星图漫游</span>';
          roamIndicator.classList.add('hidden');
          if (map) map.clearSelect();
          hideDetail();
        } else {
          if (map.startRoam()) {
            roamOn = true;
            roamBtn.classList.add('running');
            roamBtn.innerHTML = ui.icon('pause') + '<span>停止漫游</span>';
            roamIndicator.classList.remove('hidden');
            ui.info('星图漫游已开始');
          }
        }
      });
      root.querySelector('#star-reset').addEventListener('click', function () {
        if (map) { map.stopRoam(); map.resetView(); }
        roamOn = false;
        roamBtn.classList.remove('running');
        roamBtn.innerHTML = ui.icon('play') + '<span>星图漫游</span>';
        roamIndicator.classList.add('hidden');
      });

      loadStar().then(function () { bind(); }).catch(function (e) { ui.fail(e, '记忆星图加载失败'); });

      return function () {
        clearTimeout(searchTimer);
        if (map) { map.destroy(); map = null; }
      };
    }
  });

  /* ======================================================================
     环境
     ====================================================================== */
  var WEATHER = [
    { key: 'clear', name: '晴' }, { key: 'rain', name: '雨' }, { key: 'snow', name: '雪' },
    { key: 'fog', name: '雾' }, { key: 'storm', name: '雷雨' }
  ];

  var FALLBACK_ENV = {
    ok: true,
    scenes: [
      { id: 'home', name: '家', desc: '安静的房间，窗外是夜' },
      { id: 'city', name: '城市', desc: '霓虹、雨声与远处车流' },
      { id: 'forest', name: '林间', desc: '湿润的树影与虫鸣' },
      { id: 'beach', name: '海边', desc: '潮声与很轻的风' },
      { id: 'space', name: '深空', desc: '无边的星与漂浮的尘埃' }
    ],
    config: { scene: 'home', bind_state: true, lock_daytime: false, light: 0.7, temperature: 0.5, particles: 0.4, weather: 'clear', time: 21.5 },
    state: {
      scene: 'home', weather: 'clear', light: 0.7, tint: '#2a3350', synced: true,
      events: [
        { t: 0, text: '环境已同步生命状态：精力 78%' },
        { t: 0, text: '天气切换为「晴」' },
        { t: 0, text: '场景载入：家' }
      ]
    }
  };

  CDL.register('env', {
    title: '环境',
    desc: '她生活的虚拟空间，会随情绪与精力悄悄改变光线。',
    mount: function (root) {
      var env = null;
      var lifeState = null;
      var scene = null;
      var events = [];
      var saveTimer = 0;
      var bindTimer = 0;
      var roomEditor = null;
      var roomLayout = [];
      var roomCatalog = { furniture: [], room: { cols: 12, rows: 9 } };
      var editMode = false;
      var modelMode = false;
      var modelViewer = null;
      var rotation = null;
      var rotationTimer = 0;
      var rotationBusy = false;
      var lastAutoScene = '';
      var homeEmbedLoaded = false;

      root.innerHTML = ui.head('环境', '她生活的虚拟空间，会随情绪与精力悄悄改变光线。') +
        '<div class="card env-rotation-card" id="env-rotation-card">' +
          '<div class="env-rotation-head">' +
            '<div>' +
              '<h3>环境轮转</h3>' +
              '<p class="small muted">开启后按本地时间与角色状态自动往返学校 / 商场；关闭时固定为家的主环境。</p>' +
            '</div>' +
            '<div class="env-rotation-toggle">' +
              '<span class="small faint" id="env-rotation-label">未开启</span>' +
              ui.switch(false, 'id="env-rotation"') +
            '</div>' +
          '</div>' +
          '<div class="env-rotation-meta" id="env-rotation-meta">正在读取轮转状态…</div>' +
        '</div>' +
        '<div class="env-layout" id="env-layout">' +
          '<aside class="card env-panel" id="env-panel">' +
            '<div class="env-panel-head"><h3>环境控制</h3>' +
              '<button class="icon-btn sm" id="env-collapse" title="折叠面板">' + ui.icon('chev') + '</button></div>' +
            '<div class="env-panel-body">' +
              ui.field('场景', '<select class="select" id="env-scene"></select>') +
              '<div class="slider-row"><label>光照</label><input type="range" min="0" max="1" step="0.01" id="env-light"><output id="env-light-out"></output></div>' +
              '<div class="slider-row"><label>色调</label><input type="range" min="0" max="1" step="0.01" id="env-temp"><output id="env-temp-out"></output></div>' +
              '<div class="slider-row"><label>粒子</label><input type="range" min="0" max="1" step="0.01" id="env-particles"><output id="env-particles-out"></output></div>' +
              '<div class="slider-row"><label>时间</label><input type="range" min="0" max="24" step="0.25" id="env-hour"><output id="env-hour-out"></output></div>' +
              ui.field('天气', '<select class="select" id="env-weather"></select>') +
              '<div class="field-row"><span class="field-label">绑定生命状态</span>' + ui.switch(true, 'id="env-bind"') + '</div>' +
              '<div class="env-actions">' +
                '<button class="btn btn-ghost sm" id="env-reset">' + ui.icon('refresh') + '<span>重置</span></button>' +
                '<button class="btn btn-primary sm" id="env-inject">' + ui.icon('play') + '<span>手动触发</span></button>' +
              '</div>' +
              '<p class="small faint" id="env-sync" style="margin-top:12px">正在同步…</p>' +
            '</div>' +
            '<div class="room-palette hidden" id="room-palette"></div>' +
            '<div class="env-collapse-vertical">环境</div>' +
          '</aside>' +
          '<div class="env-stage" id="env-stage">' +
            '<canvas id="env-canvas"></canvas>' +
            '<div class="room-toolbar glass" id="room-toolbar">' +
              '<div class="segmented room-mode">' +
                '<button data-room-mode="preview" class="active">预览</button>' +
                '<button data-room-mode="edit">布置</button>' +
                '<button data-room-mode="model">3D 模型</button>' +
              '</div>' +
              '<span class="model-tag hidden" id="model-tag">低多边形 · 程序化生成</span>' +
              '<div class="room-edit-actions hidden" id="room-edit-actions">' +
                '<button class="btn btn-primary sm" id="room-save">' + ui.icon('save') + '<span>保存布置</span></button>' +
                '<button class="btn btn-ghost sm" id="room-reset-layout">' + ui.icon('refresh') + '<span>重置</span></button>' +
              '</div>' +
            '</div>' +
            '<canvas id="room-canvas" class="room-canvas"></canvas>' +
            '<canvas id="model-canvas" class="model-canvas hidden"></canvas>' +
            '<div class="model-status glass hidden" id="model-status"></div>' +
            '<div class="env-weather-badge glass" id="env-badge"></div>' +
            '<div class="env-info glass" id="env-info"></div>' +
            '<div class="env-events glass"><h4>环境变更</h4><div id="env-event-list"></div></div>' +
          '</div>' +
        '</div>' +
        '<div class="card home-embed-card" id="home-embed-card">' +
          '<div class="card-head home-embed-head">' +
            '<div><h3>家 · 主环境 3D 场景</h3>' +
              '<p class="small muted">这是主环境（家）的配套三维场景，仅在家环境显示；切换到学校或商场时自动隐藏。</p></div>' +
            '<span class="tag" id="home-embed-tag">主环境</span>' +
          '</div>' +
          '<div class="home-embed-shell">' +
            '<iframe class="home-embed-frame" id="home-embed" title="家 · 3D 场景" loading="lazy"></iframe>' +
            '<div class="home-embed-mask" id="home-embed-mask">当前不在主环境，家 3D 场景已隐藏。</div>' +
          '</div>' +
        '</div>';

      var canvas = root.querySelector('#env-canvas');
      var roomCanvas = root.querySelector('#room-canvas');
      var modelCanvas = root.querySelector('#model-canvas');
      var modelStatus = root.querySelector('#model-status');
      var modelTag = root.querySelector('#model-tag');
      var roomPalette = root.querySelector('#room-palette');
      var roomActions = root.querySelector('#room-edit-actions');
      var stageEl = root.querySelector('#env-stage');
      var panel = root.querySelector('#env-panel');
      var layout = root.querySelector('#env-layout');
      var syncEl = root.querySelector('#env-sync');
      var sceneSel = root.querySelector('#env-scene');
      var weatherSel = root.querySelector('#env-weather');
      var lightEl = root.querySelector('#env-light');
      var tempEl = root.querySelector('#env-temp');
      var particlesEl = root.querySelector('#env-particles');
      var hourEl = root.querySelector('#env-hour');
      var bindEl = root.querySelector('#env-bind');
      var rotationEl = root.querySelector('#env-rotation');
      var rotationLabel = root.querySelector('#env-rotation-label');
      var rotationMeta = root.querySelector('#env-rotation-meta');
      var homeEmbedCard = root.querySelector('#home-embed-card');
      var homeEmbed = root.querySelector('#home-embed');
      var homeEmbedMask = root.querySelector('#home-embed-mask');

      function weatherName(k) {
        for (var i = 0; i < WEATHER.length; i++) if (WEATHER[i].key === k) return WEATHER[i].name;
        return k || '晴';
      }

      function sceneOf(id) {
        var list = env.scenes || [];
        for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i];
        return list[0] || { id: id, name: id };
      }

      function fmtHour(h) {
        h = Number(h) || 0;
        var hh = Math.floor(h) % 24;
        var mm = Math.round((h - Math.floor(h)) * 60);
        return util.pad2(hh) + ':' + util.pad2(mm);
      }

      function pushEvent(text) {
        events.unshift({ t: Date.now() / 1000, text: text });
        if (events.length > 8) events.length = 8;
        renderEvents();
      }

      function renderEvents() {
        var list = root.querySelector('#env-event-list');
        if (!list) return;
        list.innerHTML = events.map(function (e) {
          return '<div class="env-event"><span class="t">' + util.fmtTime(e.t) + '</span><span>' + esc(e.text) + '</span></div>';
        }).join('');
        // 信息卡近期事件
        var info = root.querySelector('#env-info');
        if (info) {
          var last = events[0];
          var row = info.querySelector('[data-role="last-event"]');
          if (row) row.textContent = last ? last.text : '暂无';
        }
      }

      function renderInfo() {
        var cfg = scene.getConfig();
        var sc = sceneOf(cfg.scene);
        var info = root.querySelector('#env-info');
        info.innerHTML = '<div class="small faint" style="letter-spacing:1.5px">当前环境</div>' +
          '<div class="env-scene-name">' + esc(sc.name || cfg.scene) + '</div>' +
          '<div class="env-info-row"><span>天气</span><b>' + esc(weatherName(cfg.weather)) + '</b></div>' +
          '<div class="env-info-row"><span>光照</span><b>' + Math.round(cfg.light * 100) + '%</b></div>' +
          '<div class="env-info-row"><span>同步状态</span><b>' + (env.state && env.state.synced ? '已同步' : '本地预览') + '</b></div>' +
          '<div class="env-info-row"><span>近期事件</span><b data-role="last-event" style="max-width:130px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' +
            esc(events[0] ? events[0].text : '暂无') + '</b></div>';
        root.querySelector('#env-badge').innerHTML = ui.icon('env') + '<span>' + esc(sc.name) + ' · ' + esc(weatherName(cfg.weather)) + '</span>';
      }

      function updateHomeEmbed() {
        var isHome = sceneSel.value === 'home';
        if (homeEmbedCard) homeEmbedCard.classList.toggle('hidden', !isHome);
        if (!isHome) return;
        if (!homeEmbedLoaded) {
          homeEmbedLoaded = true;
          if (homeEmbed) homeEmbed.src = '/static/home_embed.html';
        }
      }

      function fmtRemain(until) {
        var sec = Math.max(0, Math.floor(Number(until || 0) - Date.now() / 1000));
        var m = Math.floor(sec / 60);
        var s = sec % 60;
        return m + ' 分 ' + (s < 10 ? '0' : '') + s + ' 秒';
      }

      function renderRotation() {
        if (!rotationEl) return;
        var r = rotation || (env && env.rotation) || {};
        var on = !!r.enabled;
        rotationEl.checked = on;
        rotationLabel.textContent = on ? '已开启' : '未开启';
        sceneSel.disabled = !on;
        sceneSel.title = on ? '轮转已开启：规则将按时间自动切换场景' : '轮转未开启：固定为主环境（家）';
        var parts = [];
        parts.push('<span class="env-rotation-pill">' + (on ? '自动轮转中' : '固定主环境') + '</span>');
        if (r.local_time) parts.push('<span class="small faint">本地时间 ' + esc(r.local_time) + '</span>');
        if (on) {
          parts.push('<span class="small muted">' + esc(r.hint || '') + '</span>');
          if (r.scene === 'school') parts.push('<span class="small faint">学校：工作日 07:00–17:30</span>');
          if (r.scene === 'mall' && r.mall_until) {
            parts.push('<span class="small faint">商场剩余 ' + fmtRemain(r.mall_until) + '</span>');
          } else if (r.mall_window && r.scene !== 'mall') {
            var blockers = (r.blockers || []).filter(function (x) { return x && x.indexOf('不在周末') === -1; });
            parts.push('<span class="small faint">商场条件：' + (r.eligible ? '已满足，等待心跳进入' : esc(blockers.join('、') || '未满足')) + '</span>');
          }
          if (r.last_reason) parts.push('<span class="small faint">最近切换：' + esc(r.last_reason) + '</span>');
        } else {
          parts.push('<span class="small muted">学校与商场由轮转开关自动接管；当前仅保留「家」环境。</span>');
        }
        rotationMeta.innerHTML = parts.join('');
      }

      function switchSceneView(sceneId, data, fromAuto) {
        if (!sceneId) return;
        sceneSel.value = sceneId;
        if (data) {
          if (data.config) env.config = data.config;
          if (data.state) env.state = data.state;
          if (data.catalog) roomCatalog = data.catalog;
          if (data.layout) roomLayout = data.layout;
          if (data.rotation) rotation = data.rotation;
          if (data.state && data.state.events) {
            events = (data.state.events || []).map(function (e) { return { t: e.t, text: e.text }; });
            renderEvents();
          }
        }
        if (scene) scene.setConfig({ scene: sceneId });
        if (roomEditor) roomEditor.setScene(currentSceneDef(), roomCatalog, roomLayout);
        if (modelMode && modelViewer) modelViewer.setScene(sceneId);
        if (editMode) renderPalette();
        applyLocal();
        updateHomeEmbed();
        renderRotation();
        if (fromAuto) pushEvent('环境轮转自动切换至「' + (currentSceneDef().name || sceneId) + '」');
      }

      function pollRotation() {
        if (rotationBusy) return;
        rotationBusy = true;
        api.soft('/api/env', null).then(function (res) {
          if (!res || !res.ok) return;
          if (res.config) env.config = res.config;
          if (res.rotation) rotation = res.rotation;
          if (res.state) env.state = res.state;
          var serverScene = res.state && res.state.scene;
          if (serverScene && serverScene !== sceneSel.value) switchSceneView(serverScene, res, true);
          else {
            if (res.catalog) roomCatalog = res.catalog;
            if (res.layout && !editMode) roomLayout = res.layout;
            renderRotation();
            if (res.state && res.state.events) {
              events = (res.state.events || []).map(function (e) { return { t: e.t, text: e.text }; });
              renderEvents();
              renderInfo();
            }
          }
        }).catch(function () { }).then(function () { rotationBusy = false; });
      }

      function startRotationSync() {
        clearInterval(rotationTimer);
        rotationTimer = setInterval(pollRotation, 15000);
      }

      function setRotation(enabled) {
        rotationBusy = true;
        rotationEl.disabled = true;
        syncEl.textContent = enabled ? '正在开启环境轮转…' : '正在关闭环境轮转…';
        api.post('/api/env', { action: 'rotation', enabled: !!enabled }).then(function (res) {
          if (res.config) env.config = res.config;
          if (res.rotation) rotation = res.rotation;
          if (res.state) env.state = res.state;
          if (res.scenes) env.scenes = res.scenes;
          var sc = res.state && res.state.scene;
          if (sc) switchSceneView(sc, res, false);
          else renderRotation();
          syncEl.textContent = '已同步到后端';
          ui.ok(enabled ? '环境轮转已开启，按本地时间与角色状态自动切换' : '环境轮转已关闭，已回到主环境（家）');
        }).catch(function (e) {
          rotationEl.checked = !enabled;
          syncEl.textContent = '后端未连接';
          ui.fail(e, '环境轮转设置失败');
        }).then(function () {
          rotationEl.disabled = false;
          rotationBusy = false;
        });
      }

      function currentConfig() {
        return {
          scene: sceneSel.value,
          light: Number(lightEl.value),
          temperature: Number(tempEl.value),
          particles: Number(particlesEl.value),
          time: Number(hourEl.value),
          weather: weatherSel.value,
          bind_state: bindEl.checked
        };
      }

      function applyLocal() {
        var cfg = currentConfig();
        root.querySelector('#env-light-out').textContent = Math.round(cfg.light * 100) + '%';
        root.querySelector('#env-temp-out').textContent = cfg.temperature < 0.4 ? '冷' : cfg.temperature > 0.6 ? '暖' : '中性';
        root.querySelector('#env-particles-out').textContent = Math.round(cfg.particles * 100) + '%';
        root.querySelector('#env-hour-out').textContent = fmtHour(cfg.time);
        if (scene) {
          scene.setConfig({
            scene: cfg.scene,
            light: cfg.light,
            temperature: cfg.temperature,
            particles: cfg.particles,
            hour: cfg.time,
            weather: cfg.weather,
            energy: lifeState && lifeState.energy != null ? lifeState.energy : 70,
            emotionColor: lifeState && lifeState.emotion_color ? lifeState.emotion_color : '#8fb8ff',
            tint: (env.state && env.state.tint) || '#2a3350'
          });
        }
        if (roomEditor) {
          roomEditor.setAmbient({ light: cfg.light, temperature: cfg.temperature });
        }
        renderInfo();
      }

      function saveConfig() {
        clearTimeout(saveTimer);
        saveTimer = setTimeout(function () {
          syncEl.textContent = '正在同步…';
          api.post('/api/env', { action: 'config', patch: currentConfig() }).then(function (res) {
            if (res.state) env.state = res.state;
            syncEl.textContent = '已同步到后端';
            if (res.state && res.state.events) {
              events = (res.state.events || []).map(function (e) { return { t: e.t, text: e.text }; });
              renderEvents();
            }
          }).catch(function () {
            syncEl.textContent = '后端未连接，当前为本地预览';
          });
        }, 420);
      }

      function setWeather(kind, localOnly) {
        weatherSel.value = kind;
        applyLocal();
        if (localOnly) scene.inject(kind);
        else {
          scene.setConfig({ weather: kind });
          api.post('/api/env', { action: 'inject', kind: kind }).then(function (res) {
            if (res.state) env.state = res.state;
          }).catch(function () { });
        }
        pushEvent('天气切换为「' + weatherName(kind) + '」');
        saveConfig();
      }

      function loadLifeState() {
        return api.soft('/api/state', null).then(function (res) {
          if (res && res.state) {
            lifeState = res.state;
            if (bindEl.checked && scene) applyLocal();
          }
        }).catch(function () { /* 忽略，环境可独立运行 */ });
      }

      function startLifeSync() {
        clearInterval(bindTimer);
        if (!bindEl.checked) return;
        bindTimer = setInterval(loadLifeState, 8000);
      }

      /* ---------------- 房间布置 ---------------- */
      function currentSceneDef() {
        return sceneOf(sceneSel.value);
      }

      function ensureEditor() {
        if (!roomEditor) {
          roomEditor = CDL.roomedit.create(roomCanvas, {
            onChange: function () { /* 由保存按钮统一提交 */ },
            onPaintChange: function () {
              roomPalette.querySelectorAll('.room-furni').forEach(function (b) { b.classList.remove('active'); });
            }
          });
        }
        roomEditor.setScene(currentSceneDef(), roomCatalog, roomLayout);
        roomEditor.setMode(editMode ? 'edit' : 'preview');
        roomEditor.setAmbient({
          light: Number(lightEl.value),
          temperature: Number(tempEl.value)
        });
        return roomEditor;
      }

      function renderPalette() {
        var list = roomCatalog.furniture || [];
        roomPalette.innerHTML = '<div class="room-palette-head"><h4>家具库</h4><span class="small faint">' + list.length + ' 件</span></div>' +
          (list.length ? '<div class="room-palette-grid">' + list.map(function (f) {
            return '<button type="button" class="room-furni" data-furni="' + esc(f.type) + '">' +
              '<span class="room-furni-swatch" style="background:' + esc(f.color || '#8fb8ff') + '"></span>' +
              '<span class="room-furni-name">' + esc(f.name || f.type) + '</span>' +
              '<small>' + esc(f.w) + '×' + esc(f.h) + '</small></button>';
          }).join('') + '</div>' : '<p class="small faint">当前场景没有可用家具</p>') +
          '<div class="room-keys">点击家具后在网格点击放置<br>拖拽移动 · R 旋转 · Delete 删除</div>';
        roomPalette.querySelectorAll('.room-furni').forEach(function (btn) {
          btn.addEventListener('click', function () {
            var type = btn.getAttribute('data-furni');
            var already = btn.classList.contains('active');
            roomPalette.querySelectorAll('.room-furni').forEach(function (b) { b.classList.remove('active'); });
            if (!already) {
              btn.classList.add('active');
              ensureEditor().setPaint(type);
            } else {
              ensureEditor().setPaint(null);
            }
          });
        });
      }

      function setMode(mode) {
        editMode = mode === 'edit';
        modelMode = mode === 'model';
        roomCanvas.classList.toggle('hidden', modelMode);
        modelCanvas.classList.toggle('hidden', !modelMode);
        modelStatus.classList.toggle('hidden', !modelMode);
        if (!modelMode) modelTag.classList.add('hidden');
        roomPalette.classList.toggle('hidden', !editMode);
        roomActions.classList.toggle('hidden', !editMode);
        stageEl.classList.toggle('edit-mode', editMode);
        root.querySelectorAll('[data-room-mode]').forEach(function (b) {
          b.classList.toggle('active', b.getAttribute('data-room-mode') === mode);
        });
        var editor = ensureEditor();
        editor.setMode(editMode ? 'edit' : 'preview');
        if (modelMode) {
          ensureModelViewer();
          modelViewer.setActive(true);
          modelViewer.setScene(sceneSel.value);
          setTimeout(function () { if (modelViewer) modelViewer.resize(); }, 80);
        } else if (modelViewer) {
          modelViewer.setActive(false);
        }
        if (editMode) {
          renderPalette();
          setTimeout(function () { if (roomEditor) roomEditor.resize(); }, 60);
        }
      }

      /* ---------------- 3D 微缩模型 ---------------- */
      function ensureModelViewer() {
        if (!modelViewer) {
          modelViewer = CDL.viewer3d.create(modelCanvas, { onStatus: showModelStatus });
        }
        return modelViewer;
      }

      function showModelStatus(kind, msg, info) {
        if (!modelStatus) return;
        var name = (currentSceneDef() || {}).name || sceneSel.value;
        modelStatus.classList.remove('hidden', 'err', 'ok');
        modelTag.classList.add('hidden');
        if (kind === 'loading') {
          modelStatus.innerHTML = '<span class="spinner"></span><span>正在加载「' + esc(name) + '」3D 模型…</span>';
        } else if (kind === 'ready') {
          modelStatus.classList.add('hidden');
          modelTag.classList.remove('hidden');
          modelTag.textContent = '低多边形 · 程序化生成 · ' + name + '（GLB）';
        } else if (kind === 'empty') {
          modelStatus.innerHTML = '<div class="model-empty">' + ui.icon('env') +
            '<strong>该场景暂无 3D 模型</strong><span>可切回家 / 学校 / 商场查看微缩模型</span></div>';
        } else {
          modelStatus.classList.add('err');
          modelStatus.innerHTML = '<div class="model-empty">' + ui.icon('close') +
            '<strong>3D 模型加载失败</strong><span>' + esc(msg || '请确认模型文件存在') + '</span></div>';
        }
      }

      function saveRoomLayout() {
        if (!roomEditor) return;
        var items = roomEditor.getLayout();
        var btn = root.querySelector('#room-save');
        btn.disabled = true;
        api.post('/api/env', { action: 'layout_save', scene: sceneSel.value, items: items }).then(function (res) {
          if (res.layout) roomLayout = res.layout;
          if (res.state) env.state = res.state;
          if (res.state && res.state.events) {
            events = (res.state.events || []).map(function (e) { return { t: e.t, text: e.text }; });
            renderEvents();
          }
          ui.ok('布置已保存（' + items.length + ' 件家具）');
          roomEditor.setLayout(roomLayout);
        }).catch(function (e) { ui.fail(e, '保存布置失败'); })
          .then(function () { btn.disabled = false; });
      }

      function resetRoomLayout() {
        var btn = root.querySelector('#room-reset-layout');
        btn.disabled = true;
        api.post('/api/env', { action: 'layout_reset', scene: sceneSel.value }).then(function (res) {
          roomLayout = res.layout || [];
          if (roomEditor) roomEditor.setLayout(roomLayout);
          pushEvent('已重置「' + (currentSceneDef().name || sceneSel.value) + '」的布置');
          ui.ok('已重置为默认布置');
        }).catch(function (e) { ui.fail(e, '重置失败'); })
          .then(function () { btn.disabled = false; });
      }

      function bind() {
        sceneSel.addEventListener('change', function () {
          if (!rotation || !rotation.enabled) {
            sceneSel.value = 'home';
            switchSceneView('home', null, false);
            ui.info('环境轮转未开启，当前保持主环境（家）');
            return;
          }
          var target = sceneSel.value;
          var sc = sceneOf(target);
          scene.setConfig({ scene: target });
          pushEvent('场景手动预览：' + (sc.name || target));
          renderInfo();
          updateHomeEmbed();
          api.post('/api/env', { action: 'scene', scene: target }).then(function (res) {
            if (res.state) env.state = res.state;
            if (res.catalog) roomCatalog = res.catalog;
            if (res.layout) roomLayout = res.layout;
            if (res.rotation) rotation = res.rotation;
            if (res.state && res.state.events) {
              events = (res.state.events || []).map(function (e) { return { t: e.t, text: e.text }; });
              renderEvents();
            }
            if (roomEditor) roomEditor.setScene(currentSceneDef(), roomCatalog, roomLayout);
            if (modelMode && modelViewer) modelViewer.setScene(target);
            if (editMode) renderPalette();
            updateHomeEmbed();
            renderRotation();
          }).catch(function (e) {
            sceneSel.value = (env && env.state && env.state.scene) || 'home';
            switchSceneView(sceneSel.value, null, false);
            ui.fail(e, '场景切换失败');
          });
        });
        rotationEl.addEventListener('change', function () { setRotation(rotationEl.checked); });
        [lightEl, tempEl, particlesEl, hourEl].forEach(function (el) {
          el.addEventListener('input', function () { applyLocal(); saveConfig(); });
        });
        weatherSel.addEventListener('change', function () { setWeather(weatherSel.value); });
        bindEl.addEventListener('change', function () {
          var on = bindEl.checked;
          api.post('/api/env', { action: 'bind', enabled: on }).then(function (res) {
            if (res.state) env.state = res.state;
            pushEvent(on ? '已绑定生命状态' : '已解除生命状态绑定');
            renderInfo();
            loadLifeState();
          }).catch(function () { pushEvent(on ? '已本地绑定生命状态' : '已解除绑定'); });
          startLifeSync();
        });
        root.querySelector('#env-inject').addEventListener('click', function () {
          var kind = WEATHER[1 + Math.floor(Math.random() * (WEATHER.length - 1))].key;
          setWeather(kind, true);
          ui.info('已手动触发：' + weatherName(kind));
        });
        root.querySelector('#env-reset').addEventListener('click', function () {
          var def = env.config || FALLBACK_ENV.config;
          sceneSel.value = (rotation && rotation.enabled) ? (def.scene || 'home') : 'home';
          lightEl.value = def.light != null ? def.light : 0.7;
          tempEl.value = def.temperature != null ? def.temperature : 0.5;
          particlesEl.value = def.particles != null ? def.particles : 0.4;
          hourEl.value = def.time != null ? def.time : 21.5;
          weatherSel.value = def.weather || 'clear';
          bindEl.checked = def.bind_state !== false;
          applyLocal();
          updateHomeEmbed();
          saveConfig();
          pushEvent('环境已重置为默认配置');
          ui.ok('已重置环境');
        });
        root.querySelector('#env-collapse').addEventListener('click', function () {
          panel.classList.toggle('collapsed');
          layout.classList.toggle('collapsed');
          setTimeout(function () {
            if (scene) scene.resize();
            if (roomEditor) roomEditor.resize();
          }, 260);
        });
        root.querySelectorAll('[data-room-mode]').forEach(function (btn) {
          btn.addEventListener('click', function () {
            setMode(btn.getAttribute('data-room-mode'));
          });
        });
        var roomSave = root.querySelector('#room-save');
        if (roomSave) roomSave.addEventListener('click', saveRoomLayout);
        var roomReset = root.querySelector('#room-reset-layout');
        if (roomReset) roomReset.addEventListener('click', resetRoomLayout);
      }

      api.soft('/api/env', FALLBACK_ENV).then(function (res) {
        env = res;
        if (!env.scenes || !env.scenes.length) env.scenes = FALLBACK_ENV.scenes;
        if (!env.config) env.config = FALLBACK_ENV.config;
        if (!env.state) env.state = FALLBACK_ENV.state;
        if (!env.state.events) env.state.events = [];
        if (!env.catalog) env.catalog = FALLBACK_ENV.catalog || { furniture: [], room: { cols: 12, rows: 9 } };
        roomCatalog = env.catalog;
        roomLayout = env.layout || [];
        rotation = env.rotation || { enabled: false, scene: 'home', hint: '环境轮转未开启，保持主环境（家）' };
        if (!rotation.enabled && env.state && env.state.scene && env.state.scene !== 'home') {
          // 兼容旧数据：关闭轮转时必须立即回到主环境。
          api.post('/api/env', { action: 'rotation_tick' }).catch(function () { });
        }

        sceneSel.innerHTML = env.scenes.map(function (s) {
          return '<option value="' + esc(s.id) + '">' + esc(s.name) + ' · ' + esc(s.desc || '') + '</option>';
        }).join('');
        weatherSel.innerHTML = WEATHER.map(function (w) {
          return '<option value="' + w.key + '">' + w.name + '</option>';
        }).join('');

        var cfg = env.config;
        sceneSel.value = rotation.enabled ? ((env.state && env.state.scene) || cfg.scene || 'home') : 'home';
        lightEl.value = cfg.light != null ? cfg.light : 0.7;
        tempEl.value = cfg.temperature != null ? cfg.temperature : 0.5;
        particlesEl.value = cfg.particles != null ? cfg.particles : 0.4;
        hourEl.value = cfg.time != null ? cfg.time : Math.round(new Date().getHours() * 4) / 4;
        weatherSel.value = cfg.weather || 'clear';
        bindEl.checked = cfg.bind_state !== false;

        var hour = Number(hourEl.value);
        scene = CDL.envscene.create(canvas, {});
        scene.setConfig({
          scene: sceneSel.value,
          weather: weatherSel.value,
          light: Number(lightEl.value),
          temperature: Number(tempEl.value),
          particles: Number(particlesEl.value),
          hour: hour,
          tint: env.state.tint || '#2a3350'
        });
        // 主视图：等距微缩房间
        roomEditor = CDL.roomedit.create(roomCanvas, {
          onChange: function () { },
          onPaintChange: function () {
            roomPalette.querySelectorAll('.room-furni').forEach(function (b) { b.classList.remove('active'); });
          }
        });
        roomEditor.setScene(currentSceneDef(), roomCatalog, roomLayout);
        roomEditor.setMode('preview');
        roomEditor.setAmbient({ light: Number(lightEl.value), temperature: Number(tempEl.value) });
        roomPalette.classList.add('hidden');
        roomActions.classList.add('hidden');

        events = (env.state.events || []).map(function (e) {
          return { t: e.t || Date.now() / 1000, text: e.text || '' };
        });
        if (!events.length) events = [{ t: Date.now() / 1000, text: '环境已就绪' }];
        renderEvents();
        applyLocal();
        updateHomeEmbed();
        renderRotation();
        bind();
        loadLifeState();
        startLifeSync();
        startRotationSync();
      }).catch(function (e) {
        ui.fail(e, '环境加载失败');
      });

      return function () {
        clearTimeout(saveTimer);
        clearInterval(bindTimer);
        clearInterval(rotationTimer);
        if (modelViewer) { modelViewer.destroy(); modelViewer = null; }
        if (roomEditor) { roomEditor.destroy(); roomEditor = null; }
        if (scene) { scene.destroy(); scene = null; }
      };
    }
  });

  /* ======================================================================
     决策与思维
     ====================================================================== */
  function thinkFallback() {
    var now = Date.now() / 1000;
    var chain = function (a) {
      return [
        { step: '感知', text: a[0] },
        { step: '语义解析', text: a[1] },
        { step: '主动思考', text: a[2] },
        { step: '潜意识干预', text: a[3] },
        { step: '综合判定', text: a[4] },
        { step: '最终决策', text: a[5] }
      ];
    };
    return {
      ok: true,
      records: [
        {
          id: 'think_1', created_at: now - 240, trigger: 'idle',
          chain: chain([
            '检测到已连续 6 分钟没有输入，精力 78%，饥饿 31%。',
            '当前语境：夜晚、安静、主人在线但未发言。',
            '评估主动搭话的必要性：0.41，倾向观望。',
            '潜意识提示：上次她主动说话得到过正向回应。',
            '综合评分 0.53，风险低，收益中等。',
            '决定等待 10 分钟再判断，不主动打扰。'
          ]),
          decision: '保持安静，10 分钟后再次评估。', duration_ms: 186,
          settings: { depth: 2, subconscious: true, mode: 'auto' }
        },
        {
          id: 'think_2', created_at: now - 7200, trigger: 'message',
          chain: chain([
            '收到私聊消息：「今天有点累」。',
            '情绪识别：低落，强度 0.58；关系亲密度 0.86。',
            '召回相关记忆：深夜聊天、讨厌被催促、雨天情绪。',
            '潜意识提示：先共情，不要立刻给建议。',
            '综合评分 0.78，适合温和回应。',
            '决定先回应情绪，再询问是否需要陪伴。'
          ]),
          decision: '先共情，再询问是否想聊聊。', duration_ms: 342,
          settings: { depth: 3, subconscious: true, mode: 'auto' }
        },
        {
          id: 'think_3', created_at: now - 86400 * 2, trigger: 'idle',
          chain: chain([
            '检测到深夜 01:20，精力 42%。',
            '语境：主人已离线，群里无人说话。',
            '思考是否整理今日记忆。',
            '潜意识提示：昨天有一组相似记忆，可合并。',
            '综合评分 0.66，执行成本低。',
            '决定执行一次记忆整理，然后入睡。'
          ]),
          decision: '整理记忆并进入睡眠。', duration_ms: 251,
          settings: { depth: 2, subconscious: true, mode: 'auto' }
        }
      ],
      settings: { depth: 2, subconscious: true, mode: 'auto' }
    };
  }

  var MODE_NAME = { auto: '自动', manual: '手动', deep: '深度' };
  var TRIGGER_NAME = { idle: '空闲', message: '消息', schedule: '定时' };

  CDL.register('think', {
    title: '决策与思维',
    desc: '一次思考从感知开始，经过潜意识，最终落成一个决定。',
    mount: function (root) {
      var data = null;
      var records = [];
      var settings = { depth: 2, subconscious: true, mode: 'auto' };
      var currentId = null;
      var timeFilter = 'all';
      var typeFilter = 'all';
      var saveTimer = 0;

      function recordList() {
        var now = Date.now() / 1000;
        return records.filter(function (r) {
          if (typeFilter !== 'all' && r.trigger !== typeFilter) return false;
          if (timeFilter === 'today') {
            var d = new Date((Number(r.created_at) || 0) * 1000);
            var t = new Date();
            if (d.toDateString() !== t.toDateString()) return false;
          } else if (timeFilter === 'week') {
            if (now - (Number(r.created_at) || 0) > 86400 * 7) return false;
          }
          return true;
        });
      }

      function currentRecord() {
        var list = recordList();
        if (!list.length) return null;
        for (var i = 0; i < list.length; i++) if (list[i].id === currentId) return list[i];
        return list[0];
      }

      function render() {
        var list = recordList();
        var rec = currentRecord();
        if (rec) currentId = rec.id;
        root.innerHTML = ui.head('决策与思维', '一次思考从感知开始，经过潜意识，最终落成一个决定。') +
          '<div class="think-layout">' +
            '<aside class="card think-side">' +
              '<div class="card-head"><h3>思维参数</h3><span class="tag violet">' + esc(MODE_NAME[settings.mode] || settings.mode || '自动') + '</span></div>' +
              '<div class="slider-row"><label>深度</label><input type="range" min="1" max="5" step="1" id="think-depth" value="' + esc(settings.depth != null ? settings.depth : 2) + '"><output id="think-depth-out">' + esc(settings.depth != null ? settings.depth : 2) + '</output></div>' +
              '<div class="field-row"><span class="field-label">潜意识参与</span>' + ui.switch(settings.subconscious !== false, 'id="think-sub"') + '</div>' +
              ui.field('思考模式', '<select class="select" id="think-mode">' +
                Object.keys(MODE_NAME).map(function (k) {
                  return '<option value="' + k + '"' + (settings.mode === k ? ' selected' : '') + '>' + MODE_NAME[k] + '</option>';
                }).join('') + '</select>') +
              '<div class="think-filters">' +
                ui.field('时间范围', '<select class="select" id="think-time">' +
                  '<option value="all">全部</option><option value="today">今天</option><option value="week">近 7 天</option></select>') +
                ui.field('触发类型', '<select class="select" id="think-type">' +
                  '<option value="all">全部</option><option value="idle">空闲</option><option value="message">消息</option><option value="schedule">定时</option></select>') +
              '</div>' +
              '<div class="think-actions">' +
                '<button class="btn btn-primary" id="think-run">' + ui.icon('play') + '<span>运行一次思考</span></button>' +
                '<button class="btn btn-ghost sm" id="think-export">' + ui.icon('download') + '<span>导出记录</span></button>' +
                '<button class="btn btn-ghost sm" id="think-clear">' + ui.icon('trash') + '<span>清空记录</span></button>' +
              '</div>' +
            '</aside>' +
            '<div class="stack">' +
              '<div class="card think-header">' +
                '<div><h3>思考链路</h3><p class="small muted">' +
                  (rec ? '记录于 ' + util.fmtDateTime(rec.created_at) + ' · 触发：' + esc(TRIGGER_NAME[rec.trigger] || rec.trigger || '—') : '暂无思考记录') + '</p></div>' +
                '<div class="row">' +
                  (list.length > 1 ? '<select class="select select-sm" id="think-record" style="width:190px">' +
                    list.map(function (r) {
                      return '<option value="' + esc(r.id) + '"' + (rec && r.id === rec.id ? ' selected' : '') + '>' +
                        util.fmtDateTime(r.created_at) + ' · ' + esc(TRIGGER_NAME[r.trigger] || r.trigger) + '</option>';
                    }).join('') + '</select>' : '') +
                  (rec ? '<span class="tag">' + esc(rec.duration_ms != null ? rec.duration_ms + ' ms' : '—') + '</span>' : '') +
                '</div>' +
              '</div>' +
              '<div id="think-body">' +
                (rec ? renderChain(rec) : '<div class="card">' + ui.empty('还没有思考记录', '点击左侧「运行一次思考」生成一条') + '</div>') +
              '</div>' +
            '</div>' +
          '</div>';

        root.querySelector('#think-depth').addEventListener('input', function (e) {
          var out = root.querySelector('#think-depth-out');
          out.textContent = e.target.value;
          settings.depth = Number(e.target.value);
          scheduleSave();
        });
        root.querySelector('#think-sub').addEventListener('change', function (e) {
          settings.subconscious = e.target.checked;
          scheduleSave();
        });
        root.querySelector('#think-mode').addEventListener('change', function (e) {
          settings.mode = e.target.value;
          scheduleSave();
        });
        root.querySelector('#think-time').addEventListener('change', function (e) {
          timeFilter = e.target.value; render();
        });
        root.querySelector('#think-type').addEventListener('change', function (e) {
          typeFilter = e.target.value; render();
        });
        var recSel = root.querySelector('#think-record');
        if (recSel) recSel.addEventListener('change', function (e) {
          currentId = e.target.value; render();
        });
        root.querySelector('#think-run').addEventListener('click', runThink);
        root.querySelector('#think-export').addEventListener('click', exportRecords);
        root.querySelector('#think-clear').addEventListener('click', clearRecords);
        bindSteps();
      }

      function renderChain(rec) {
        var steps = rec.chain || [];
        var total = Number(rec.duration_ms) || 0;
        var n = steps.length || 1;
        var html = '<div class="think-chain">';
        steps.forEach(function (s, i) {
          var dur = Math.max(6, Math.round((total / n) * (0.55 + ((i * 37) % 11) / 12)));
          var isLast = i === steps.length - 1;
          html += '<div class="think-step">' +
            '<div class="node"></div>' +
            '<div class="step-card card" data-step="' + i + '">' +
              '<div class="step-head">' +
                '<span class="step-index">0' + (i + 1) + '</span>' +
                '<span class="step-name">' + esc(s.step || ('步骤 ' + (i + 1))) + '</span>' +
                '<span class="step-duration">' + dur + ' ms</span>' +
                '<button class="step-toggle" data-act="toggle-step" title="展开">' + ui.icon('chev') + '</button>' +
              '</div>' +
              '<p class="step-text">' + esc(s.text || '') + '</p>' +
              '<div class="step-extra">' +
                '<div class="step-extra-row"><b>耗时</b><span>' + dur + ' ms</span></div>' +
                '<div class="step-extra-row"><b>决策依据</b><span>' +
                  (isLast ? esc(rec.decision || '综合以上步骤得出') : '来自上一步的输出与当前状态评估') + '</span></div>' +
              '</div>' +
            '</div>' +
          '</div>';
        });
        html += '</div>' +
          '<div class="think-decision"><h4>FINAL DECISION</h4><p>' + esc(rec.decision || '暂无决定') + '</p></div>';
        return html;
      }

      function bindSteps() {
        root.querySelectorAll('[data-act="toggle-step"]').forEach(function (btn) {
          btn.addEventListener('click', function () {
            var card = btn.closest('.step-card');
            card.classList.toggle('open');
            btn.title = card.classList.contains('open') ? '收起' : '展开';
          });
        });
        // 点击步骤头部也可展开
        root.querySelectorAll('.step-card .step-head').forEach(function (head) {
          head.addEventListener('click', function (e) {
            if (e.target.closest('.step-toggle') || e.target.closest('button')) return;
            var card = head.closest('.step-card');
            card.classList.toggle('open');
          });
        });
      }

      function scheduleSave() {
        clearTimeout(saveTimer);
        saveTimer = setTimeout(function () {
          api.post('/api/think', { action: 'save_settings', settings: settings }).catch(function () { });
        }, 500);
      }

      function runThink() {
        var btn = root.querySelector('#think-run');
        btn.disabled = true;
        btn.classList.add('running');
        btn.innerHTML = ui.icon('refresh') + '<span>思考中…</span>';
        api.post('/api/think', { action: 'run', scenario: '空闲时的自主思考' }).then(function (res) {
          if (res.records) records = res.records;
          if (res.settings) settings = res.settings;
          if (records.length) currentId = records[0].id;
          ui.ok('完成一次思考');
          render();
        }).catch(function (e) {
          ui.fail(e, '思考运行失败');
          btn.disabled = false;
          btn.classList.remove('running');
          btn.innerHTML = ui.icon('play') + '<span>运行一次思考</span>';
        });
      }

      function exportRecords() {
        if (!records.length) { ui.info('暂无记录可导出'); return; }
        try {
          var blob = new Blob([JSON.stringify({ exported_at: new Date().toISOString(), records: records }, null, 2)], { type: 'application/json' });
          var a = document.createElement('a');
          a.href = URL.createObjectURL(blob);
          a.download = 'think_records.json';
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
          ui.ok('已导出 ' + records.length + ' 条记录');
        } catch (e) { ui.err('导出失败'); }
      }

      function clearRecords() {
        ui.confirm('清空思考记录', '所有思考链路将被删除，此操作不可恢复。', function () {
          return api.post('/api/think', { action: 'clear' }).then(function (res) {
            records = res.records || [];
            currentId = null;
            ui.ok('已清空思考记录');
            render();
          }).catch(function (e) { ui.fail(e, '清空失败'); return false; });
        }, true);
      }

      api.soft('/api/think', thinkFallback()).then(function (res) {
        data = res;
        records = data.records || [];
        settings = data.settings || settings;
        currentId = records.length ? records[0].id : null;
        render();
      }).catch(function (e) { ui.fail(e, '思考记录加载失败'); });

      return function () { clearTimeout(saveTimer); };
    }
  });

})();
