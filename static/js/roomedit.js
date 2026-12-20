/* ============================================================
   roomedit.js — 等距 2.5D 微缩房间（柔和马卡龙色 / 14×10）
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var roomedit = CDL.roomedit = {};

  function colorToRgb(hex) {
    var h = String(hex || '#cccccc').replace('#', '');
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    var n = parseInt(h, 16);
    if (isNaN(n)) return [204, 204, 204];
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  function shade(hex, f) {
    var c = colorToRgb(hex).map(function (v) { return Math.max(0, Math.min(255, Math.round(v * f))); });
    return 'rgb(' + c[0] + ',' + c[1] + ',' + c[2] + ')';
  }
  function rgba(hex, a) {
    var c = colorToRgb(hex);
    return 'rgba(' + c[0] + ',' + c[1] + ',' + c[2] + ',' + a + ')';
  }
  function lighten(hex, f) {
    var c = colorToRgb(hex).map(function (v) { return Math.round(v + (255 - v) * f); });
    return 'rgb(' + c[0] + ',' + c[1] + ',' + c[2] + ')';
  }

  var FLOOR_PALETTES = {
    home: { bg0: '#fbf6ee', bg1: '#f3ead9', floor: '#eddfc9', floor2: '#e6d5bc', wall: '#f7f0e6', wall2: '#ebdfd1', beam: '#dfd0bd', accent: '#c9a67a', grid: 'rgba(150,120,85,0.13)', label: '#7a6550' },
    school: { bg0: '#f7faf9', bg1: '#eaf1ef', floor: '#e8edee', floor2: '#dfe7e8', wall: '#f4f8f6', wall2: '#e6efec', beam: '#cfdeda', accent: '#6aa79b', grid: 'rgba(90,130,120,0.14)', label: '#5a756e' },
    mall: { bg0: '#faf9f7', bg1: '#f1eee9', floor: '#efedea', floor2: '#e6e2dc', wall: '#f7f7f8', wall2: '#eae9ec', beam: '#d9d6d1', accent: '#93a9bf', grid: 'rgba(120,130,145,0.13)', label: '#6e6a66' },
    cafe: { bg0: '#fdf8f0', bg1: '#f5ebdc', floor: '#ead9c1', floor2: '#e2cfb4', wall: '#f8f1e4', wall2: '#eee0cd', beam: '#dfc9ad', accent: '#b98f62', grid: 'rgba(160,120,75,0.13)', label: '#7b664d' },
    park: { bg0: '#f7fbf2', bg1: '#eaf3e0', floor: '#dfeacf', floor2: '#d5e2c3', wall: '#f3f9ec', wall2: '#e6f0da', beam: '#cbdbbb', accent: '#7fa46a', grid: 'rgba(100,140,85,0.13)', label: '#5f7550' },
    night_street: { bg0: '#f6f7fb', bg1: '#eceef5', floor: '#e4e6ed', floor2: '#dcdfe8', wall: '#f2f4f9', wall2: '#e5e8f0', beam: '#d2d6e2', accent: '#8493b0', grid: 'rgba(110,120,145,0.13)', label: '#626b80' }
  };

  roomedit.create = function (canvas, opts) {
    opts = opts || {};
    var ctx = canvas.getContext('2d');
    var W = 0, H = 0, dpr = 1;
    var scene = null;
    var catalog = { furniture: [], room: { cols: 14, rows: 10 } };
    var furniture = {};
    var layout = [];
    var pal = FLOOR_PALETTES.home;
    var selected = -1;
    var paintType = null;
    var hover = null;
    var dragging = false;
    var dragIndex = -1;
    var dragOffset = { x: 0, y: 0 };
    var dragMoved = false;
    var mode = 'preview';
    var ambient = { light: 0.7, temperature: 0.5 };
    var destroyed = false;
    var ro = null;

    function buildFurniture() {
      furniture = {};
      (catalog.furniture || []).forEach(function (f) { furniture[f.type] = f; });
    }
    function cols() { return (catalog.room && catalog.room.cols) || 14; }
    function rows() { return (catalog.room && catalog.room.rows) || 10; }

    function setScene(sc, cat, items) {
      scene = sc || null;
      if (cat) { catalog = cat; buildFurniture(); }
      var id = (scene && scene.id) || 'home';
      pal = FLOOR_PALETTES[id] || FLOOR_PALETTES.home;
      layout = (items || []).map(function (it) {
        return { type: it.type, x: Number(it.x) || 0, y: Number(it.y) || 0, rot: (Number(it.rot) || 0) % 4 };
      });
      selected = -1;
      paintType = null;
      resize();
      draw();
    }

    function setLayout(items) {
      layout = (items || []).map(function (it) {
        return { type: it.type, x: Number(it.x) || 0, y: Number(it.y) || 0, rot: (Number(it.rot) || 0) % 4 };
      });
      selected = -1;
      draw();
    }

    function setMode(m) { mode = m === 'edit' ? 'edit' : 'preview'; if (mode === 'preview') { selected = -1; hover = null; paintType = null; } draw(); }
    function setAmbient(a) { ambient = Object.assign({}, ambient, a || {}); if (mode === 'preview') draw(); }

    function metrics() {
      var tileW = 58, tileH = 29;
      var c = cols(), r = rows();
      var spanW = (c + r) * tileW / 2;
      var spanH = (c + r) * tileH / 2;
      var scale = Math.min((W - 130) / spanW, (H - 210) / (spanH + 120), 1.6);
      scale = Math.max(0.3, scale);
      return {
        tileW: tileW, tileH: tileH, scale: scale,
        ox: W / 2 - ((c - r) * tileW / 4) * scale,
        oy: H * 0.24,
        cols: c, rows: r,
        wallH: 128 * scale
      };
    }
    function iso(m, cx, cy) {
      return { x: m.ox + (cx - cy) * m.tileW / 2 * m.scale, y: m.oy + (cx + cy) * m.tileH / 2 * m.scale };
    }
    function cellAt(px, py) {
      var m = metrics();
      var dx = (px - m.ox) / m.scale, dy = (py - m.oy) / m.scale;
      var a = dx / (m.tileW / 2), b = dy / (m.tileH / 2);
      return { x: Math.floor((a + b) / 2), y: Math.floor((b - a) / 2) };
    }
    function fdef(item) { return furniture[item.type] || { w: 1, h: 1, color: '#cccccc', style: 'generic' }; }
    function footprint(item) {
      var f = fdef(item);
      var w = Math.max(1, Number(f.w) || 1), h = Math.max(1, Number(f.h) || 1);
      if (item.rot % 2 === 1) { var t = w; w = h; h = t; }
      return { w: w, h: h };
    }

    function resize() {
      var rect = canvas.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = rect.width || 900;
      H = rect.height || 560;
      canvas.width = Math.floor(W * dpr);
      canvas.height = Math.floor(H * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      draw();
    }

    /* ---------- 基础图元 ---------- */
    function poly(pts, fill, stroke, lw) {
      ctx.beginPath();
      ctx.moveTo(pts[0].x, pts[0].y);
      for (var i = 1; i < pts.length; i++) ctx.lineTo(pts[i].x, pts[i].y);
      ctx.closePath();
      if (fill) { ctx.fillStyle = fill; ctx.fill(); }
      if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lw || 1; ctx.stroke(); }
    }

    // 以格坐标画一个立体块，返回各面
    function block(m, gx, gy, gw, gh, elev, hgt, color, outline) {
      var p0 = iso(m, gx, gy), p1 = iso(m, gx + gw, gy), p2 = iso(m, gx + gw, gy + gh), p3 = iso(m, gx, gy + gh);
      var z = (elev || 0) * m.scale;
      var H2 = (hgt || 18) * m.scale;
      var t0 = { x: p0.x, y: p0.y - z - H2 }, t1 = { x: p1.x, y: p1.y - z - H2 },
        t2 = { x: p2.x, y: p2.y - z - H2 }, t3 = { x: p3.x, y: p3.y - z - H2 };
      // 阴影
      var scx = (p0.x + p2.x) / 2 + 3 * m.scale, scy = (p0.y + p2.y) / 2 + 4 * m.scale;
      var srx = (Math.abs(p1.x - p3.x) / 2) * 0.95, sry = (Math.abs(p1.y - p3.y) / 2) * 0.95;
      var sg = ctx.createRadialGradient(scx, scy, 0, scx, scy, Math.max(srx, 2));
      sg.addColorStop(0, 'rgba(120,100,80,0.2)');
      sg.addColorStop(1, 'rgba(120,100,80,0)');
      ctx.save(); ctx.translate(scx, scy); ctx.scale(1, sry / Math.max(srx, 1)); ctx.translate(-scx, -scy);
      ctx.fillStyle = sg;
      ctx.beginPath(); ctx.arc(scx, scy, srx, 0, Math.PI * 2); ctx.fill();
      ctx.restore();

      // 右侧面 / 左侧面
      poly([p1, p2, t2, t1], shade(color, 0.82), outline || 'rgba(110,95,80,0.16)');
      poly([p2, p3, t3, t2], shade(color, 0.7), outline || 'rgba(110,95,80,0.16)');
      // 顶面（柔和高光）
      var tg = ctx.createLinearGradient(t0.x, t0.y, t2.x, t2.y);
      tg.addColorStop(0, lighten(color, 0.22));
      tg.addColorStop(1, lighten(color, 0.04));
      poly([t0, t1, t2, t3], tg, 'rgba(255,255,255,0.35)');
      return { base: [p0, p1, p2, p3], top: [t0, t1, t2, t3], left: [p2, p3, t3, t2], right: [p1, p2, t2, t1], H: H2 };
    }
    function frontPoint(m, gx, gy, elev) {
      var p = iso(m, gx, gy);
      return { x: p.x, y: p.y - (elev || 0) * m.scale };
    }

    function drawFurniture(m, item) {
      var fp = footprint(item);
      var f = fdef(item);
      var color = f.color || '#cccccc';
      var x = item.x, y = item.y, w = fp.w, h = fp.h;
      var cx = x + w / 2, cy = y + h / 2;
      function facesBase(elev, hgt) { return block(m, x, y, w, h, elev, hgt, color, 'rgba(110,95,80,0.14)'); }

      switch (item.type) {
        case 'rug': {
          var p0 = iso(m, x, y), p1 = iso(m, x + w, y), p2 = iso(m, x + w, y + h), p3 = iso(m, x, y + h);
          poly([p0, p1, p2, p3], lighten(color, 0.12), rgba('#8a7966', 0.25));
          // 内边框
          var q0 = iso(m, x + 0.22, y + 0.22), q1 = iso(m, x + w - 0.22, y + 0.22),
            q2 = iso(m, x + w - 0.22, y + h - 0.22), q3 = iso(m, x + 0.22, y + h - 0.22);
          poly([q0, q1, q2, q3], rgba('#ffffff', 0.22), rgba('#8a7966', 0.22));
          break;
        }
        case 'track': {
          var t0 = iso(m, x, y), t1 = iso(m, x + w, y), t2 = iso(m, x + w, y + h), t3 = iso(m, x, y + h);
          poly([t0, t1, t2, t3], color, rgba('#8a5a48', 0.3));
          var g0 = iso(m, x + 0.5, y + 0.5), g1 = iso(m, x + w - 0.5, y + 0.5),
            g2 = iso(m, x + w - 0.5, y + h - 0.5), g3 = iso(m, x + 0.5, y + h - 0.5);
          poly([g0, g1, g2, g3], '#b9dca4', rgba('#7d9e6a', 0.35));
          ctx.strokeStyle = 'rgba(255,255,255,0.55)';
          ctx.lineWidth = 1.2;
          for (var li = 1; li <= 2; li++) {
            var l0 = iso(m, x + li * 0.32, y), l1 = iso(m, x + li * 0.32, y + h);
            ctx.beginPath(); ctx.moveTo(l0.x, l0.y); ctx.lineTo(l1.x, l1.y); ctx.stroke();
          }
          break;
        }
        case 'bed': {
          facesBase(0, 12);
          block(m, x + 0.08, y + 0.08, w - 0.16, h - 0.16, 12, 9, lighten(color, 0.3));
          var pg = block(m, x + 0.2, y + 0.18, w * 0.32, h * 0.55, 21, 4, '#ffffff');
          break;
        }
        case 'sofa': {
          facesBase(0, 10);
          block(m, x, y + h * 0.34, w, h * 0.66, 10, 9, lighten(color, 0.24)); // 坐垫
          block(m, x, y, w, h * 0.34, 0, 22, shade(color, 0.95)); // 靠背
          block(m, x, y, 0.22, h, 0, 16, shade(color, 0.9)); // 左扶手
          block(m, x + w - 0.22, y, 0.22, h, 0, 16, shade(color, 0.9)); // 右扶手
          break;
        }
        case 'table': {
          block(m, x + 0.1, y + 0.1, w - 0.2, h - 0.2, 20, 4, color);
          block(m, x + 0.12, y + 0.12, 0.14, 0.14, 0, 20, shade(color, 0.9));
          block(m, x + w - 0.26, y + 0.12, 0.14, 0.14, 0, 20, shade(color, 0.9));
          block(m, x + 0.12, y + h - 0.26, 0.14, 0.14, 0, 20, shade(color, 0.9));
          block(m, x + w - 0.26, y + h - 0.26, 0.14, 0.14, 0, 20, shade(color, 0.9));
          break;
        }
        case 'desk': {
          block(m, x, y, w, h * 0.85, 19, 4, color);
          block(m, x + 0.1, y + 0.12, 0.12, 0.12, 0, 19, shade(color, 0.86));
          block(m, x + w - 0.22, y + 0.12, 0.12, 0.12, 0, 19, shade(color, 0.86));
          block(m, x + 0.1, y + h * 0.7, 0.12, 0.12, 0, 19, shade(color, 0.86));
          block(m, x + w - 0.22, y + h * 0.7, 0.12, 0.12, 0, 19, shade(color, 0.86));
          block(m, x + w * 0.55, y + 0.1, w * 0.34, h * 0.3, 23, 8, lighten(color, 0.35));
          break;
        }
        case 'chair': {
          block(m, x + 0.12, y + 0.12, w - 0.24, h - 0.24, 13, 4, color);
          block(m, x + 0.12, y + 0.12, w - 0.24, 0.12, 13, 20, shade(color, 0.92));
          break;
        }
        case 'shelf':
        case 'bookshelf': {
          var st = facesBase(0, item.type === 'shelf' ? 66 : 54);
          // 分格
          ctx.strokeStyle = rgba('#6b5a48', 0.28);
          ctx.lineWidth = Math.max(1, m.scale);
          var levels = item.type === 'shelf' ? 3 : 2;
          for (var s = 1; s <= levels; s++) {
            var lp = frontPoint(m, x + 0.05, y + h - 0.02, st.H * (s / (levels + 1)));
            var lp2 = frontPoint(m, x + w - 0.05, y + h - 0.02, st.H * (s / (levels + 1)));
            ctx.beginPath(); ctx.moveTo(lp.x, lp.y); ctx.lineTo(lp2.x, lp2.y); ctx.stroke();
          }
          // 书脊
          var books = ['#e29b9b', '#9bc4e2', '#e2cf9b', '#a8d8b0'];
          for (var b = 0; b < 8; b++) {
            var bx = x + 0.12 + (b % 4) * (w - 0.3) / 4;
            var by = y + h - 0.2 - Math.floor(b / 4) * 0.18;
            var bp = frontPoint(m, bx, by, st.H * 0.32);
            ctx.fillStyle = books[b % 4];
            ctx.fillRect(bp.x - 3 * m.scale, bp.y - 8 * m.scale, 5 * m.scale, 12 * m.scale);
          }
          break;
        }
        case 'counter': {
          block(m, x, y, w, h, 0, 22, color);
          block(m, x, y, w, h, 22, 3, lighten(color, 0.4));
          break;
        }
        case 'fridge': {
          var fr = facesBase(0, 86);
          var dp = frontPoint(m, x + 0.06, y + h - 0.05, fr.H * 0.55);
          var dp2 = frontPoint(m, x + w - 0.06, y + h - 0.05, fr.H * 0.55);
          ctx.strokeStyle = 'rgba(110,120,120,0.4)';
          ctx.lineWidth = 1.2;
          ctx.beginPath(); ctx.moveTo(dp.x, dp.y); ctx.lineTo(dp2.x, dp2.y); ctx.stroke();
          var hp = frontPoint(m, x + w - 0.16, y + h - 0.05, fr.H * 0.62);
          ctx.fillStyle = 'rgba(90,105,105,0.5)';
          ctx.fillRect(hp.x - 2 * m.scale, hp.y - 10 * m.scale, 3 * m.scale, 14 * m.scale);
          break;
        }
        case 'stove': {
          facesBase(0, 22);
          block(m, x, y, w, h, 22, 2, lighten(color, 0.3));
          // 双灶
          var c1 = iso(m, x + w * 0.3, y + h * 0.5), c2 = iso(m, x + w * 0.7, y + h * 0.5);
          [c1, c2].forEach(function (c) {
            ctx.fillStyle = 'rgba(70,80,90,0.55)';
            ctx.beginPath(); ctx.arc(c.x, c.y - 24 * m.scale, 4.5 * m.scale, 0, Math.PI * 2); ctx.fill();
          });
          break;
        }
        case 'sink': {
          facesBase(0, 24);
          block(m, x + 0.06, y + 0.06, w - 0.12, h - 0.12, 24, 2, lighten(color, 0.25));
          var sp = iso(m, x + w * 0.5, y + h * 0.5);
          ctx.fillStyle = 'rgba(120,140,160,0.45)';
          ctx.beginPath(); ctx.ellipse(sp.x, sp.y - 25 * m.scale, 8 * m.scale, 3.6 * m.scale, 0, 0, Math.PI * 2); ctx.fill();
          ctx.strokeStyle = 'rgba(140,155,170,0.8)';
          ctx.lineWidth = 1.4;
          ctx.beginPath();
          ctx.moveTo(sp.x + 6 * m.scale, sp.y - 27 * m.scale);
          ctx.quadraticCurveTo(sp.x + 10 * m.scale, sp.y - 38 * m.scale, sp.x + 2 * m.scale, sp.y - 38 * m.scale);
          ctx.stroke();
          break;
        }
        case 'machine': {
          facesBase(0, 30);
          block(m, x + 0.14, y + 0.14, w - 0.28, h - 0.28, 30, 3, lighten(color, 0.3));
          break;
        }
        case 'blackboard': {
          block(m, x, y, w, 0.28, 0, 58, '#4e7a63');
          poly([frontPoint(m, x + 0.1, y + 0.26, 58), frontPoint(m, x + w - 0.1, y + 0.26, 58),
            frontPoint(m, x + w - 0.1, y + 0.26, 10), frontPoint(m, x + 0.1, y + 0.26, 10)], '#3f6b57');
          ctx.strokeStyle = 'rgba(255,255,255,0.22)';
          ctx.strokeRect(iso(m, x + 0.2, y + 0.18).x, iso(m, x + 0.2, y + 0.18).y - 52 * m.scale,
            Math.abs(iso(m, x + 1, y + 0.18).x - iso(m, x + 0.2, y + 0.18).x) * (w - 0.4) * 0.92, 40 * m.scale);
          break;
        }
        case 'board': {
          block(m, x + 0.1, y + 0.1, w - 0.2, 0.12, 0, 46, '#b8d8c8');
          poly([frontPoint(m, x + 0.16, y + 0.2, 46), frontPoint(m, x + w - 0.16, y + 0.2, 46),
            frontPoint(m, x + w - 0.16, y + 0.2, 8), frontPoint(m, x + 0.16, y + 0.2, 8)], '#eef7f1');
          ctx.strokeStyle = 'rgba(110,130,115,0.5)';
          ctx.strokeRect(iso(m, x + 0.3, y + 0.2).x, iso(m, x + 0.3, y + 0.2).y - 42 * m.scale,
            Math.abs(iso(m, x + 1.2, y + 0.2).x - iso(m, x + 0.3, y + 0.2).x), 32 * m.scale);
          break;
        }
        case 'window': {
          block(m, x, y, w, 0.16, 0, 52, '#eaf4fa');
          poly([frontPoint(m, x + 0.08, y + 0.18, 52), frontPoint(m, x + w - 0.08, y + 0.18, 52),
            frontPoint(m, x + w - 0.08, y + 0.18, 6), frontPoint(m, x + 0.08, y + 0.18, 6)], 'rgba(169,216,240,0.72)');
          ctx.strokeStyle = 'rgba(255,255,255,0.85)';
          ctx.lineWidth = 2;
          var w0 = frontPoint(m, x + 0.08, y + 0.18, 52), w1 = frontPoint(m, x + w - 0.08, y + 0.18, 52),
            w2 = frontPoint(m, x + w - 0.08, y + 0.18, 6), w3 = frontPoint(m, x + 0.08, y + 0.18, 6);
          poly([w0, w1, w2, w3], null, 'rgba(255,255,255,0.9)', 2);
          ctx.beginPath(); ctx.moveTo((w0.x + w1.x) / 2, w0.y); ctx.lineTo((w3.x + w2.x) / 2, w3.y); ctx.stroke();
          break;
        }
        case 'plant': {
          block(m, x + 0.28, y + 0.28, 0.44, 0.44, 0, 12, '#c98f6e');
          var pc = iso(m, x + 0.5, y + 0.5);
          var greens = ['#8fce8f', '#a8d8a0', '#7fbf7f'];
          for (var gi = 0; gi < 5; gi++) {
            var ang = gi * 1.3;
            ctx.fillStyle = greens[gi % 3];
            ctx.beginPath();
            ctx.ellipse(pc.x + Math.cos(ang) * 7 * m.scale, pc.y - 20 * m.scale + Math.sin(ang) * 5 * m.scale,
              5 * m.scale, 8 * m.scale, ang, 0, Math.PI * 2);
            ctx.fill();
          }
          break;
        }
        case 'lamp': {
          block(m, x + 0.36, y + 0.36, 0.28, 0.28, 0, 4, '#c9b79a');
          var lc = iso(m, x + 0.5, y + 0.5);
          ctx.strokeStyle = '#b39b78'; ctx.lineWidth = 1.6;
          ctx.beginPath(); ctx.moveTo(lc.x, lc.y - 4 * m.scale); ctx.lineTo(lc.x, lc.y - 34 * m.scale); ctx.stroke();
          var lg = ctx.createRadialGradient(lc.x, lc.y - 38 * m.scale, 0, lc.x, lc.y - 38 * m.scale, 26 * m.scale);
          lg.addColorStop(0, 'rgba(255,214,130,0.7)');
          lg.addColorStop(1, 'rgba(255,214,130,0)');
          ctx.fillStyle = lg;
          ctx.beginPath(); ctx.arc(lc.x, lc.y - 38 * m.scale, 26 * m.scale, 0, Math.PI * 2); ctx.fill();
          poly([{ x: lc.x - 7 * m.scale, y: lc.y - 40 * m.scale }, { x: lc.x + 7 * m.scale, y: lc.y - 40 * m.scale },
            { x: lc.x + 4 * m.scale, y: lc.y - 48 * m.scale }, { x: lc.x - 4 * m.scale, y: lc.y - 48 * m.scale }], '#ffe0a3');
          break;
        }
        case 'tv': {
          block(m, x + 0.1, y + 0.1, w - 0.2, 0.16, 0, 30, '#6b7788');
          poly([frontPoint(m, x + 0.16, y + 0.2, 30), frontPoint(m, x + w - 0.16, y + 0.2, 30),
            frontPoint(m, x + w - 0.16, y + 0.2, 8), frontPoint(m, x + 0.16, y + 0.2, 8)], '#3f4a5c');
          break;
        }
        case 'escalator': {
          for (var e = 0; e < 4; e++) {
            block(m, x, y + e * 0.7, w, 0.8, e * 10, 8, e % 2 ? lighten(color, 0.2) : color);
          }
          ctx.strokeStyle = 'rgba(110,120,135,0.5)';
          ctx.beginPath();
          var ea = frontPoint(m, x + 0.1, y + 0.2, 8), eb = frontPoint(m, x + w - 0.1, y + 2.8, 38);
          ctx.moveTo(ea.x, ea.y); ctx.lineTo(eb.x, eb.y); ctx.stroke();
          break;
        }
        case 'sign': {
          block(m, x + 0.44, y + 0.44, 0.12, 0.12, 0, 34, '#b9a99a');
          var sg = block(m, x + 0.1, y + 0.34, 0.8, 0.14, 34, 22, color);
          var tp = frontPoint(m, x + 0.2, y + 0.34, 44);
          ctx.fillStyle = 'rgba(255,255,255,0.75)';
          ctx.fillRect(tp.x - 6 * m.scale, tp.y - 6 * m.scale, 12 * m.scale, 3 * m.scale);
          break;
        }
        case 'books': {
          block(m, x + 0.2, y + 0.24, w * 0.6, h * 0.5, 0, 8, '#d9c27a');
          block(m, x + 0.26, y + 0.3, w * 0.5, h * 0.4, 8, 6, '#e2a86e');
          block(m, x + 0.32, y + 0.36, w * 0.4, h * 0.3, 14, 5, '#9bc4e2');
          break;
        }
        default: {
          facesBase(0, 24);
          break;
        }
      }
    }

    /* ---------- 场景绘制 ---------- */
    function drawBackground() {
      var g = ctx.createLinearGradient(0, 0, 0, H);
      g.addColorStop(0, lighten(pal.bg0, 0.1));
      g.addColorStop(1, pal.bg1);
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, W, H);
      // 柔和光斑
      var lg = ctx.createRadialGradient(W * 0.24, H * 0.16, 0, W * 0.24, H * 0.16, Math.max(W, H) * 0.5);
      lg.addColorStop(0, 'rgba(255,255,255,0.5)');
      lg.addColorStop(1, 'rgba(255,255,255,0)');
      ctx.fillStyle = lg;
      ctx.fillRect(0, 0, W, H);
    }

    function drawWalls(m) {
      var wallH = m.wallH;
      var a = iso(m, 0, 0), b = iso(m, cols(), 0), c = iso(m, 0, rows());
      // 墙体厚度外轮廓
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(a.x, a.y + 6); ctx.lineTo(b.x, b.y + 6);
      ctx.lineTo(b.x, b.y - wallH + 6); ctx.lineTo(a.x, a.y - wallH + 6);
      ctx.closePath();
      ctx.fillStyle = pal.wall2;
      ctx.fill();
      // 主墙（后墙）
      var wg = ctx.createLinearGradient(a.x, a.y - wallH, b.x, b.y);
      wg.addColorStop(0, pal.wall);
      wg.addColorStop(1, lighten(pal.wall2, 0.2));
      ctx.beginPath();
      ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y);
      ctx.lineTo(b.x, b.y - wallH); ctx.lineTo(a.x, a.y - wallH);
      ctx.closePath();
      ctx.fillStyle = wg;
      ctx.fill();
      // 侧墙
      var wg2 = ctx.createLinearGradient(a.x, a.y, c.x, c.y);
      wg2.addColorStop(0, lighten(pal.wall, 0.1));
      wg2.addColorStop(1, pal.wall2);
      ctx.beginPath();
      ctx.moveTo(a.x, a.y); ctx.lineTo(c.x, c.y);
      ctx.lineTo(c.x, c.y - wallH); ctx.lineTo(a.x, a.y - wallH);
      ctx.closePath();
      ctx.fillStyle = wg2;
      ctx.fill();
      // 墙面柔和竖纹
      ctx.strokeStyle = 'rgba(255,255,255,0.35)';
      ctx.lineWidth = 1;
      for (var i = 1; i < cols(); i++) {
        var p = iso(m, i, 0);
        ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(p.x, p.y - wallH); ctx.stroke();
      }
      for (var j = 1; j < rows(); j++) {
        var q = iso(m, 0, j);
        ctx.beginPath(); ctx.moveTo(q.x, q.y); ctx.lineTo(q.x, q.y - wallH); ctx.stroke();
      }
      // 圆角横梁（顶部）
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.strokeStyle = pal.beam;
      ctx.lineWidth = Math.max(5, 9 * m.scale);
      ctx.beginPath(); ctx.moveTo(a.x, a.y - wallH); ctx.lineTo(b.x, b.y - wallH); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(a.x, a.y - wallH); ctx.lineTo(c.x, c.y - wallH); ctx.stroke();
      ctx.strokeStyle = 'rgba(255,255,255,0.45)';
      ctx.lineWidth = Math.max(1.5, 2 * m.scale);
      ctx.beginPath(); ctx.moveTo(a.x, a.y - wallH - 3); ctx.lineTo(b.x, b.y - wallH - 3); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(a.x, a.y - wallH - 3); ctx.lineTo(c.x, c.y - wallH - 3); ctx.stroke();
      // 踢脚线
      ctx.strokeStyle = rgba(pal.accent, 0.5);
      ctx.lineWidth = Math.max(2, 3 * m.scale);
      ctx.beginPath(); ctx.moveTo(b.x, b.y); ctx.lineTo(a.x, a.y); ctx.lineTo(c.x, c.y); ctx.stroke();
      // 墙脚阴影
      var shg = ctx.createLinearGradient(a.x, a.y - 26, a.x, a.y);
      shg.addColorStop(0, 'rgba(120,100,80,0)');
      shg.addColorStop(1, 'rgba(120,100,80,0.12)');
      ctx.fillStyle = shg;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.lineTo(b.x, b.y - 24); ctx.lineTo(a.x, a.y - 24);
      ctx.closePath(); ctx.fill();
      ctx.restore();
    }

    function drawFloor(m) {
      // 地板厚度（微缩模型底座）
      var a = iso(m, 0, 0), b = iso(m, cols(), 0), c = iso(m, cols(), rows()), d = iso(m, 0, rows());
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(d.x, d.y); ctx.lineTo(c.x, c.y); ctx.lineTo(b.x, b.y); ctx.lineTo(b.x, b.y + 14); ctx.lineTo(c.x, c.y + 14);
      ctx.lineTo(d.x, d.y + 14); ctx.closePath();
      ctx.fillStyle = shade(pal.floor2, 0.86);
      ctx.fill();
      ctx.restore();
      for (var y = 0; y < rows(); y++) {
        for (var x = 0; x < cols(); x++) {
          var p0 = iso(m, x, y), p1 = iso(m, x + 1, y), p2 = iso(m, x + 1, y + 1), p3 = iso(m, x, y + 1);
          var dark = (x + y) % 2 === 0;
          poly([p0, p1, p2, p3], dark ? pal.floor : pal.floor2, 'rgba(255,255,255,0.28)', 0.8);
        }
      }
      // 编辑网格
      if (mode === 'edit') {
        ctx.strokeStyle = pal.grid;
        ctx.lineWidth = 1;
        for (var gx = 0; gx <= cols(); gx++) {
          var s = iso(m, gx, 0), e = iso(m, gx, rows());
          ctx.beginPath(); ctx.moveTo(s.x, s.y); ctx.lineTo(e.x, e.y); ctx.stroke();
        }
        for (var gy = 0; gy <= rows(); gy++) {
          var s2 = iso(m, 0, gy), e2 = iso(m, cols(), gy);
          ctx.beginPath(); ctx.moveTo(s2.x, s2.y); ctx.lineTo(e2.x, e2.y); ctx.stroke();
        }
      }
      // 悬停格
      if (mode === 'edit' && hover && hover.x >= 0 && hover.y >= 0 && hover.x < cols() && hover.y < rows()) {
        var h0 = iso(m, hover.x, hover.y), h1 = iso(m, hover.x + 1, hover.y),
          h2 = iso(m, hover.x + 1, hover.y + 1), h3 = iso(m, hover.x, hover.y + 1);
        poly([h0, h1, h2, h3], 'rgba(255,255,255,0.45)', rgba(pal.accent, 0.9), 1.6);
      }
    }

    function drawGhost(m) {
      if (mode !== 'edit' || !paintType || !hover || hover.x < 0 || hover.y < 0) return;
      var fp = footprint({ type: paintType, rot: 0 });
      var p0 = iso(m, hover.x, hover.y), p1 = iso(m, hover.x + fp.w, hover.y),
        p2 = iso(m, hover.x + fp.w, hover.y + fp.h), p3 = iso(m, hover.x, hover.y + fp.h);
      poly([p0, p1, p2, p3], rgba(pal.accent, 0.22), rgba(pal.accent, 0.75), 1.6);
    }

    function drawSelection(m, item) {
      var fp = footprint(item);
      var p0 = iso(m, item.x, item.y), p1 = iso(m, item.x + fp.w, item.y),
        p2 = iso(m, item.x + fp.w, item.y + fp.h), p3 = iso(m, item.x, item.y + fp.h);
      ctx.save();
      ctx.strokeStyle = 'rgba(255,170,120,0.95)';
      ctx.lineWidth = 2.2;
      ctx.shadowColor = 'rgba(255,170,120,0.6)';
      ctx.shadowBlur = 10;
      ctx.beginPath();
      ctx.moveTo(p0.x, p0.y - 36 * m.scale); ctx.lineTo(p1.x, p1.y - 36 * m.scale);
      ctx.lineTo(p2.x, p2.y - 36 * m.scale); ctx.lineTo(p3.x, p3.y - 36 * m.scale);
      ctx.closePath(); ctx.stroke();
      ctx.restore();
    }

    function drawPreviewLight(m) {
      var bright = 0.9 + (Number(ambient.light) || 0.7) * 0.14;
      var warm = (Number(ambient.temperature) || 0.5) - 0.5; // -0.5 .. 0.5
      ctx.save();
      ctx.globalCompositeOperation = 'soft-light';
      ctx.fillStyle = warm >= 0
        ? 'rgba(255,205,150,' + (0.1 + warm * 0.16).toFixed(3) + ')'
        : 'rgba(150,190,255,' + (0.05 - warm * 0.1).toFixed(3) + ')';
      ctx.fillRect(0, 0, W, H);
      ctx.restore();
      if (bright > 1.02) {
        ctx.save();
        ctx.fillStyle = 'rgba(255,255,255,' + Math.min(0.12, (bright - 1) * 0.6).toFixed(3) + ')';
        ctx.fillRect(0, 0, W, H);
        ctx.restore();
      }
      // 左上柔光
      var lg = ctx.createRadialGradient(W * 0.3, H * 0.18, 0, W * 0.3, H * 0.18, Math.max(W, H) * 0.6);
      lg.addColorStop(0, 'rgba(255,250,240,0.2)');
      lg.addColorStop(1, 'rgba(255,250,240,0)');
      ctx.fillStyle = lg;
      ctx.fillRect(0, 0, W, H);
      // 暗角
      var vg = ctx.createRadialGradient(W / 2, H * 0.45, Math.min(W, H) * 0.34, W / 2, H * 0.5, Math.max(W, H) * 0.8);
      vg.addColorStop(0, 'rgba(120,100,80,0)');
      vg.addColorStop(1, 'rgba(120,100,80,0.14)');
      ctx.fillStyle = vg;
      ctx.fillRect(0, 0, W, H);
    }

    function drawHint() {
      ctx.fillStyle = pal.label;
      ctx.font = '11px system-ui, "Microsoft YaHei", sans-serif';
      ctx.textAlign = 'center';
      var text = mode === 'edit'
        ? (paintType ? '点击网格放置家具 · 再点一次家具取消画笔' : '拖拽移动 · R 旋转 · Delete 删除 · 点击家具选中')
        : '预览模式 · 点击右上角「布置」开始装修';
      ctx.globalAlpha = 0.55;
      ctx.fillText(text, W / 2, H - 14);
      ctx.globalAlpha = 1;
    }

    function draw() {
      if (destroyed) return;
      var m = metrics();
      ctx.clearRect(0, 0, W, H);
      drawBackground();
      drawWalls(m);
      drawFloor(m);
      drawGhost(m);
      var order = layout.map(function (it, i) { return { it: it, i: i }; }).sort(function (a, b) {
        var af = fdef(a.it).style === 'flat' ? 0 : 1;
        var bf = fdef(b.it).style === 'flat' ? 0 : 1;
        return af - bf || (a.it.x + a.it.y) - (b.it.x + b.it.y) || a.i - b.i;
      });
      order.forEach(function (o) { drawFurniture(m, o.it); });
      if (mode === 'edit' && selected >= 0 && layout[selected]) drawSelection(m, layout[selected]);
      if (mode === 'preview') drawPreviewLight(m);
      drawHint();
      if (mode === 'edit' && hover && paintType) {
        // ghost 已绘制
      }
    }

    /* ---------- 命中与交互 ---------- */
    function itemBBox(m, item) {
      var fp = footprint(item);
      var p0 = iso(m, item.x, item.y), p1 = iso(m, item.x + fp.w, item.y),
        p2 = iso(m, item.x + fp.w, item.y + fp.h), p3 = iso(m, item.x, item.y + fp.h);
      return {
        minX: Math.min(p0.x, p1.x, p2.x, p3.x), maxX: Math.max(p0.x, p1.x, p2.x, p3.x),
        minY: Math.min(p0.y, p1.y, p2.y, p3.y) - 72 * m.scale, maxY: Math.max(p0.y, p1.y, p2.y, p3.y)
      };
    }
    function hitTest(px, py) {
      var m = metrics();
      var best = -1;
      var order = layout.map(function (it, i) { return { it: it, i: i }; })
        .sort(function (a, b) { return (a.it.x + a.it.y) - (b.it.x + b.it.y) || a.i - b.i; });
      order.forEach(function (o) {
        var bb = itemBBox(m, o.it);
        if (px >= bb.minX && px <= bb.maxX && py >= bb.minY && py <= bb.maxY) best = o.i;
      });
      return best;
    }
    function pointerPos(e) {
      var rect = canvas.getBoundingClientRect();
      return { x: e.clientX - rect.left, y: e.clientY - rect.top };
    }
    function onDown(e) {
      if (mode !== 'edit') return;
      var p = pointerPos(e);
      var hit = hitTest(p.x, p.y);
      if (hit >= 0) {
        selected = hit;
        dragging = true;
        dragIndex = hit;
        dragMoved = false;
        var c = cellAt(p.x, p.y);
        dragOffset = { x: c.x - layout[hit].x, y: c.y - layout[hit].y };
        canvas.setPointerCapture && canvas.setPointerCapture(e.pointerId);
        draw();
        return;
      }
      if (paintType) {
        var cell = cellAt(p.x, p.y);
        var fp = footprint({ type: paintType, rot: 0 });
        if (cell.x >= 0 && cell.y >= 0 && cell.x + fp.w <= cols() && cell.y + fp.h <= rows()) {
          layout.push({ type: paintType, x: cell.x, y: cell.y, rot: 0 });
          selected = layout.length - 1;
          if (opts.onChange) opts.onChange(getLayout());
          draw();
        }
      } else {
        selected = -1;
        draw();
      }
    }
    function onMove(e) {
      if (mode !== 'edit') return;
      var p = pointerPos(e);
      if (dragging && dragIndex >= 0 && layout[dragIndex]) {
        var cell = cellAt(p.x, p.y);
        var it = layout[dragIndex];
        var fp = footprint(it);
        var nx = Math.max(0, Math.min(cols() - fp.w, cell.x - dragOffset.x));
        var ny = Math.max(0, Math.min(rows() - fp.h, cell.y - dragOffset.y));
        if (nx !== it.x || ny !== it.y) {
          it.x = nx; it.y = ny; dragMoved = true; draw();
        }
        return;
      }
      var c = cellAt(p.x, p.y);
      if (!hover || hover.x !== c.x || hover.y !== c.y) hover = c;
      canvas.style.cursor = paintType ? 'crosshair' : (hitTest(p.x, p.y) >= 0 ? 'move' : 'default');
      draw();
    }
    function onUp() {
      if (dragging) {
        dragging = false;
        dragIndex = -1;
        if (dragMoved && opts.onChange) opts.onChange(getLayout());
      }
    }
    function onLeave() { hover = null; if (mode === 'edit') draw(); }
    function onKey(e) {
      if (mode !== 'edit' || !canvas.isConnected) return;
      var tag = (e.target && e.target.tagName) || '';
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (e.key === 'r' || e.key === 'R') {
        if (selected >= 0 && layout[selected]) {
          layout[selected].rot = (layout[selected].rot + 1) % 4;
          if (opts.onChange) opts.onChange(getLayout());
          draw();
        }
      } else if (e.key === 'Delete' || e.key === 'Backspace') {
        if (selected >= 0 && layout[selected]) {
          layout.splice(selected, 1);
          selected = -1;
          if (opts.onChange) opts.onChange(getLayout());
          draw();
        }
      } else if (e.key === 'Escape') {
        paintType = null; selected = -1;
        if (opts.onPaintChange) opts.onPaintChange(null);
        draw();
      }
    }

    canvas.addEventListener('pointerdown', onDown);
    canvas.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    canvas.addEventListener('pointerleave', onLeave);
    window.addEventListener('keydown', onKey);
    if (window.ResizeObserver) {
      ro = new ResizeObserver(function () { resize(); });
      ro.observe(canvas.parentElement || canvas);
    } else {
      window.addEventListener('resize', resize);
    }
    resize();

    function getLayout() {
      return layout.map(function (it) { return { type: it.type, x: it.x, y: it.y, rot: it.rot }; });
    }

    return {
      setScene: setScene,
      setLayout: setLayout,
      setMode: setMode,
      setAmbient: setAmbient,
      setPaint: function (type) { paintType = type || null; draw(); },
      getLayout: getLayout,
      resize: resize,
      draw: draw,
      destroy: function () {
        destroyed = true;
        if (ro) ro.disconnect();
        else window.removeEventListener('resize', resize);
        window.removeEventListener('pointerup', onUp);
        window.removeEventListener('keydown', onKey);
        canvas.removeEventListener('pointerdown', onDown);
        canvas.removeEventListener('pointermove', onMove);
        canvas.removeEventListener('pointerleave', onLeave);
      }
    };
  };
})();
