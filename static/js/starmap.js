/* ============================================================
   starmap.js — 记忆星图（2D Canvas：拖拽平移 / 滚轮缩放 / 星点详情 / 漫游）
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var starmap = CDL.starmap = {};

  var CAT_COLORS = {
    core: '#ffd479',
    event: '#8fb8ff',
    emotion: '#b79bff',
    fact: '#7fe0b0',
    relation: '#ff9fbf',
    preference: '#ffd479',
    skill: '#7fe0b0'
  };

  function catColor(cat, fallback) {
    if (!cat) return fallback || '#8fb8ff';
    var key = String(cat).toLowerCase();
    for (var k in CAT_COLORS) {
      if (key.indexOf(k) >= 0) return CAT_COLORS[k];
    }
    return fallback || '#b79bff';
  }

  function easeOutCubic(t) { return 1 - Math.pow(1 - t, 3); }

  starmap.create = function (canvas, opts) {
    opts = opts || {};
    var ctx = canvas.getContext('2d');
    var W = 0, H = 0, dpr = 1;
    var points = [];
    var links = [];
    var byId = {};
    var dust = [];
    var cam = { x: 0, y: 0, zoom: 1 };
    var target = null;         // 相机目标 {x,y,zoom}
    var selectedId = null;
    var hoverId = null;
    var search = '';
    var roam = false;
    var roamTimer = 0;
    var roamQueue = [];
    var roamIndex = 0;
    var raf = 0;
    var destroyed = false;
    var startTime = performance.now();
    var pointer = { down: false, x: 0, y: 0, moved: 0, camX: 0, camY: 0 };
    var ro = null;

    function resize() {
      var rect = canvas.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = rect.width;
      H = rect.height;
      if (!W || !H) return;
      canvas.width = Math.floor(W * dpr);
      canvas.height = Math.floor(H * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function fit() {
      if (!points.length) { cam = { x: 0, y: 0, zoom: 1 }; return; }
      var xs = points.map(function (p) { return p.wx; });
      var ys = points.map(function (p) { return p.wy; });
      var minX = Math.min.apply(null, xs), maxX = Math.max.apply(null, xs);
      var minY = Math.min.apply(null, ys), maxY = Math.max.apply(null, ys);
      var spanX = Math.max(120, maxX - minX);
      var spanY = Math.max(120, maxY - minY);
      var z = Math.min((W - 160) / spanX, (H - 150) / spanY);
      z = Math.max(0.35, Math.min(2.4, z));
      cam.zoom = z;
      cam.x = -((minX + maxX) / 2) * z;
      cam.y = -((minY + maxY) / 2) * z;
      target = null;
    }

    function buildDust() {
      dust = [];
      var seed = 12345;
      function rnd() {
        seed = (seed * 16807) % 2147483647;
        return seed / 2147483647;
      }
      for (var i = 0; i < 150; i++) {
        dust.push({
          x: (rnd() - 0.5) * 2200,
          y: (rnd() - 0.5) * 1500,
          r: 0.4 + rnd() * 1.1,
          a: 0.08 + rnd() * 0.24,
          ph: rnd() * Math.PI * 2,
          sp: 0.4 + rnd() * 0.8
        });
      }
    }

    function setData(nextPoints, nextLinks) {
      points = (nextPoints || []).map(function (raw) {
        var p = {
          id: String(raw.id != null ? raw.id : CDL.util.uid('m')),
          label: raw.label || raw.text || raw.category || '记忆',
          x: Number(raw.x) || 0,
          y: Number(raw.y) || 0,
          weight: Number(raw.weight != null ? raw.weight : 0.5),
          size: Number(raw.size) || 0,
          valence: raw.valence == null ? 0 : Number(raw.valence),
          color: raw.color || catColor(raw.category),
          category: raw.category || 'event',
          created_at: raw.created_at || 0,
          recall_count: raw.recall_count != null ? raw.recall_count : 0,
          isolation: raw.isolation != null ? raw.isolation : '',
          raw: raw
        };
        return p;
      });
      // 归一化到 1100 x 740 的“世界坐标”
      if (points.length) {
        var xs = points.map(function (p) { return p.x; });
        var ys = points.map(function (p) { return p.y; });
        var minX = Math.min.apply(null, xs), maxX = Math.max.apply(null, xs);
        var minY = Math.min.apply(null, ys), maxY = Math.max.apply(null, ys);
        var rx = maxX - minX, ry = maxY - minY;
        var useX = rx > 1e-6, useY = ry > 1e-6;
        points.forEach(function (p, i) {
          var nx = useX ? (p.x - minX) / rx : (i % 7) / 6;
          var ny = useY ? (p.y - minY) / ry : ((i * 3) % 7) / 6;
          p.wx = (nx - 0.5) * 1100;
          p.wy = (ny - 0.5) * 740;
          if (points.length === 1) { p.wx = 0; p.wy = 0; }
        });
      }
      byId = {};
      points.forEach(function (p) { byId[p.id] = p; });
      links = (nextLinks || []).filter(function (l) {
        var a = byId[String(l.a)], b = byId[String(l.b)];
        return a && b && a !== b;
      }).map(function (l) {
        return { a: byId[String(l.a)], b: byId[String(l.b)], sim: Number(l.sim != null ? l.sim : 0.5) };
      });
      // 若后端未给连线，按邻近关系补少量语义线，保证星图有结构感
      if (!links.length && points.length > 1) {
        var sorted = points.slice().sort(function (a, b) { return a.created_at - b.created_at; });
        for (var i = 1; i < sorted.length; i++) {
          links.push({ a: sorted[i - 1], b: sorted[i], sim: 0.4 });
        }
      }
      if (!dust.length) buildDust();
      fit();
    }

    function worldToScreen(p) {
      return {
        x: W / 2 + cam.x + p.wx * cam.zoom,
        y: H / 2 + cam.y + p.wy * cam.zoom
      };
    }

    function visible(p) {
      var s = worldToScreen(p);
      return s.x > -80 && s.x < W + 80 && s.y > -80 && s.y < H + 80;
    }

    function matches(p) {
      if (!search) return true;
      var q = search.toLowerCase();
      return String(p.label).toLowerCase().indexOf(q) >= 0 ||
        String(p.category).toLowerCase().indexOf(q) >= 0;
    }

    function pickAt(sx, sy) {
      var best = null, bestDist = 22;
      points.forEach(function (p) {
        var s = worldToScreen(p);
        var d = Math.hypot(s.x - sx, s.y - sy);
        var hit = Math.max(10, (2 + Math.min(p.weight, 12) * 2.4) * Math.max(0.7, cam.zoom)) + 5;
        if (d < hit && d < bestDist + 10) {
          if (d < bestDist + (hit - 22)) { best = p; bestDist = Math.min(bestDist, d); }
        }
      });
      // 二次精确：取屏幕距离最近的命中者
      var cand = null, cd = 28;
      points.forEach(function (p) {
        var s = worldToScreen(p);
        var d = Math.hypot(s.x - sx, s.y - sy);
        if (d < cd) { cd = d; cand = p; }
      });
      return cand || best;
    }

    function focusOn(p, zoomTo) {
      if (!p) return;
      var z = zoomTo || Math.max(cam.zoom, 0.95);
      target = { x: -p.wx * z, y: -p.wy * z, zoom: Math.min(3.2, z), t: 0 };
    }

    function drawDust(t) {
      ctx.save();
      ctx.translate(W / 2 + cam.x, H / 2 + cam.y);
      ctx.scale(cam.zoom, cam.zoom);
      dust.forEach(function (d) {
        var a = d.a * (0.65 + 0.35 * Math.sin(t * 0.0006 * d.sp + d.ph));
        ctx.fillStyle = 'rgba(200,215,255,' + a.toFixed(3) + ')';
        ctx.beginPath();
        ctx.arc(d.x, d.y, d.r / Math.max(0.6, cam.zoom * 0.75), 0, Math.PI * 2);
        ctx.fill();
      });
      ctx.restore();
    }

    function drawLinks(t) {
      var sel = selectedId;
      links.forEach(function (l) {
        var aVis = matches(l.a), bVis = matches(l.b);
        var dim = (search && !(aVis || bVis)) ? 0.15 : 1;
        var hi = (sel && (l.a.id === sel || l.b.id === sel));
        var sa = worldToScreen(l.a), sb = worldToScreen(l.b);
        var grad = ctx.createLinearGradient(sa.x, sa.y, sb.x, sb.y);
        var alpha = Math.min(0.5, 0.1 + l.sim * 0.3) * dim * (hi ? 1.7 : 1);
        grad.addColorStop(0, 'rgba(183,155,255,' + (alpha * 0.9).toFixed(3) + ')');
        grad.addColorStop(1, 'rgba(143,184,255,' + (alpha * 0.55).toFixed(3) + ')');
        ctx.strokeStyle = grad;
        ctx.lineWidth = (hi ? 1.1 : 0.7) / Math.max(0.7, cam.zoom * 0.8);
        ctx.beginPath();
        ctx.moveTo(sa.x, sa.y);
        ctx.lineTo(sb.x, sb.y);
        ctx.stroke();
      });
    }

    function drawStar(p, t) {
      var s = worldToScreen(p);
      if (s.x < -90 || s.x > W + 90 || s.y < -90 || s.y > H + 90) return;
      var base = p.size > 0 ? Math.min(p.size, 9) : 1.9 + Math.min(p.weight, 12) * 2.0;
      var r = Math.max(1.3, base * Math.max(0.75, Math.min(cam.zoom, 2.4)));
      var isSel = p.id === selectedId;
      var isHover = p.id === hoverId;
      var dim = search && !matches(p) ? 0.16 : 1;
      var twinkle = 0.82 + 0.18 * Math.sin(t * 0.0011 + (p.wx + p.wy) * 0.01);
      var color = p.color || '#8fb8ff';

      // 光晕
      var glowR = r * (isSel ? 5.6 : isHover ? 4.6 : 3.4);
      var g = ctx.createRadialGradient(s.x, s.y, 0, s.x, s.y, glowR);
      g.addColorStop(0, hexA(color, 0.5 * dim * twinkle));
      g.addColorStop(0.35, hexA(color, 0.16 * dim * twinkle));
      g.addColorStop(1, hexA(color, 0));
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(s.x, s.y, glowR, 0, Math.PI * 2);
      ctx.fill();

      // 星核
      ctx.fillStyle = hexA(color, 0.95 * Math.max(dim, 0.22));
      ctx.beginPath();
      ctx.arc(s.x, s.y, r, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = 'rgba(255,255,255,' + (0.55 * dim).toFixed(3) + ')';
      ctx.beginPath();
      ctx.arc(s.x - r * 0.22, s.y - r * 0.22, Math.max(0.5, r * 0.36), 0, Math.PI * 2);
      ctx.fill();

      // 选中 / 悬停 / 搜索高亮
      if (isSel || isHover || (search && matches(p))) {
        ctx.strokeStyle = isSel ? hexA('#ffd479', 0.85) : hexA(color, 0.5);
        ctx.lineWidth = isSel ? 1.4 : 0.9;
        ctx.beginPath();
        ctx.arc(s.x, s.y, r + 5 + (isSel ? 2 * Math.sin(t * 0.004) : 0), 0, Math.PI * 2);
        ctx.stroke();
      }

      // 标签
      if (isSel || isHover || (search && matches(p)) || (cam.zoom > 0.72 && p.weight >= 0.62)) {
        var label = p.label || '';
        if (label.length > 16) label = label.slice(0, 15) + '…';
        ctx.font = '11px system-ui, "Microsoft YaHei", sans-serif';
        ctx.textAlign = 'left';
        ctx.textBaseline = 'middle';
        var lx = s.x + r + 7;
        var ly = s.y + 0.5;
        var tw = ctx.measureText(label).width;
        ctx.fillStyle = 'rgba(8,12,21,' + (0.5 * dim).toFixed(2) + ')';
        ctx.fillRect(lx - 3, ly - 8, tw + 6, 16);
        ctx.fillStyle = isSel ? '#ffd479' : 'rgba(224,232,255,' + (0.85 * Math.max(dim, 0.25)).toFixed(2) + ')';
        ctx.fillText(label, lx, ly);
      }
    }

    function draw() {
      if (destroyed || !W) return;
      var t = performance.now() - startTime;
      ctx.clearRect(0, 0, W, H);

      // 相机缓动
      if (target) {
        var k = 0.085;
        var dz = target.zoom - cam.zoom;
        cam.zoom += dz * k;
        cam.x += (target.x - cam.x) * k;
        cam.y += (target.y - cam.y) * k;
        if (Math.abs(dz) < 0.002 &&
            Math.abs(target.x - cam.x) < 0.4 &&
            Math.abs(target.y - cam.y) < 0.4) {
          cam.zoom = target.zoom;
          cam.x = target.x;
          cam.y = target.y;
          target = null;
        }
      }

      drawDust(t);
      drawLinks(t);
      // 大星先画，小星后画，选中最后画
      var sorted = points.slice().sort(function (a, b) {
        var wa = a.id === selectedId ? 99 : a.weight;
        var wb = b.id === selectedId ? 99 : b.weight;
        return wa - wb;
      });
      sorted.forEach(function (p) { drawStar(p, t); });

      raf = requestAnimationFrame(draw);
    }

    /* ---------- 交互 ---------- */
    function localPos(e) {
      var rect = canvas.getBoundingClientRect();
      return { x: e.clientX - rect.left, y: e.clientY - rect.top };
    }

    function onPointerDown(e) {
      if (e.button != null && e.button !== 0) return;
      var p = localPos(e);
      pointer.down = true;
      pointer.x = p.x;
      pointer.y = p.y;
      pointer.camX = cam.x;
      pointer.camY = cam.y;
      pointer.moved = 0;
      target = null;
      canvas.classList.add('dragging');
      try { canvas.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    }

    function onPointerMove(e) {
      var p = localPos(e);
      if (pointer.down) {
        var dx = p.x - pointer.x;
        var dy = p.y - pointer.y;
        pointer.moved = Math.max(pointer.moved, Math.abs(dx) + Math.abs(dy));
        if (pointer.moved > 3) {
          cam.x = pointer.camX + dx;
          cam.y = pointer.camY + dy;
        }
      } else {
        var hit = pickAt(p.x, p.y);
        var id = hit ? hit.id : null;
        if (id !== hoverId) {
          hoverId = id;
          canvas.style.cursor = id ? 'pointer' : 'grab';
        }
      }
    }

    function onPointerUp(e) {
      if (!pointer.down) return;
      pointer.down = false;
      canvas.classList.remove('dragging');
      if (pointer.moved <= 3) {
        var p = localPos(e);
        var hit = pickAt(p.x, p.y);
        if (hit) {
          selectedId = hit.id;
          if (roam) stopRoam();
          if (opts.onSelect) opts.onSelect(hit.raw, worldToScreen(hit));
        } else if (opts.onBackground) {
          opts.onBackground();
        }
      }
    }

    function onWheel(e) {
      e.preventDefault();
      var p = localPos(e);
      var oldZoom = cam.zoom;
      var factor = Math.pow(1.0016, -e.deltaY);
      var z = Math.max(0.3, Math.min(4.2, oldZoom * factor));
      if (z === oldZoom) return;
      // 以鼠标位置为中心缩放
      var wx = (p.x - W / 2 - cam.x) / oldZoom;
      var wy = (p.y - H / 2 - cam.y) / oldZoom;
      cam.zoom = z;
      cam.x = p.x - W / 2 - wx * z;
      cam.y = p.y - H / 2 - wy * z;
      target = null;
    }

    /* ---------- 漫游 ---------- */
    function roamTick() {
      if (!roam || !roamQueue.length) return;
      var p = roamQueue[roamIndex % roamQueue.length];
      roamIndex += 1;
      selectedId = p.id;
      focusOn(p, Math.max(1.05, Math.min(2.2, cam.zoom)));
      if (opts.onSelect) opts.onSelect(p.raw, worldToScreen(p), { roam: true });
      roamTimer = setTimeout(roamTick, 2500);
    }

    function startRoam() {
      if (!points.length) return false;
      roamQueue = points.slice().sort(function (a, b) {
        return (Number(a.created_at) || 0) - (Number(b.created_at) || 0);
      });
      roamIndex = 0;
      roam = true;
      roamTick();
      return true;
    }

    function stopRoam() {
      roam = false;
      clearTimeout(roamTimer);
      roamTimer = 0;
    }

    canvas.addEventListener('pointerdown', onPointerDown);
    canvas.addEventListener('pointermove', onPointerMove);
    window.addEventListener('pointerup', onPointerUp);
    canvas.addEventListener('wheel', onWheel, { passive: false });
    canvas.addEventListener('mouseleave', function () { hoverId = null; });

    if (window.ResizeObserver) {
      ro = new ResizeObserver(function () { resize(); });
      ro.observe(canvas.parentElement || canvas);
    } else {
      window.addEventListener('resize', resize);
    }
    resize();
    raf = requestAnimationFrame(draw);

    return {
      setData: setData,
      setSearch: function (q) { search = (q || '').trim(); },
      focus: function (id) {
        var p = byId[String(id)];
        if (p) { selectedId = p.id; focusOn(p); }
      },
      select: function (id) {
        var p = byId[String(id)];
        if (!p) return null;
        selectedId = p.id;
        return p.raw;
      },
      clearSelect: function () { selectedId = null; },
      startRoam: startRoam,
      stopRoam: stopRoam,
      isRoaming: function () { return roam; },
      resetView: function () { fit(); },
      focusCount: function () { return points.length; },
      destroy: function () {
        destroyed = true;
        roam = false;
        clearTimeout(roamTimer);
        cancelAnimationFrame(raf);
        if (ro) ro.disconnect();
        else window.removeEventListener('resize', resize);
        window.removeEventListener('pointerup', onPointerUp);
        canvas.removeEventListener('pointerdown', onPointerDown);
        canvas.removeEventListener('pointermove', onPointerMove);
        canvas.removeEventListener('wheel', onWheel);
      }
    };
  };

  function hexA(hex, a) {
    var h = String(hex || '#8fb8ff').replace('#', '');
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    var n = parseInt(h, 16);
    if (isNaN(n)) return 'rgba(143,184,255,' + a + ')';
    return 'rgba(' + ((n >> 16) & 255) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + a + ')';
  }
})();
