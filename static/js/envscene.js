/* ============================================================
   envscene.js — 虚拟环境场景（2D Canvas 伪 3D：透视网格 / 剪影 / 粒子 / 光晕）
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var envscene = CDL.envscene = {};

  var KEYS = [
    { h: 0, top: '#050914', hor: '#0d1830', star: 1, sun: 0 },
    { h: 5, top: '#0a1024', hor: '#1a2440', star: 0.8, sun: 0 },
    { h: 6.5, top: '#1b2742', hor: '#7a5f70', star: 0.25, sun: 0.8 },
    { h: 8, top: '#23405e', hor: '#8aa8c2', star: 0, sun: 1 },
    { h: 16.5, top: '#2a4560', hor: '#93a9bd', star: 0, sun: 0.9 },
    { h: 18, top: '#292441', hor: '#a26f5f', star: 0.25, sun: 0.6 },
    { h: 19.5, top: '#0d1428', hor: '#1c2440', star: 0.8, sun: 0 },
    { h: 24, top: '#050914', hor: '#0d1830', star: 1, sun: 0 }
  ];

  function hexRgb(hex) {
    var h = String(hex || '#000000').replace('#', '');
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    var n = parseInt(h, 16);
    if (isNaN(n)) return [0, 0, 0];
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  function mix(a, b, t) {
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
  }
  function rgb(c, a) {
    return 'rgba(' + Math.round(c[0]) + ',' + Math.round(c[1]) + ',' + Math.round(c[2]) + ',' + a + ')';
  }
  function scale(c, f) { return [c[0] * f, c[1] * f, c[2] * f]; }
  function clamp2(v, a, b) { return Math.max(a, Math.min(b, v)); }

  function paletteAt(hour) {
    for (var i = 0; i < KEYS.length - 1; i++) {
      var a = KEYS[i], b = KEYS[i + 1];
      if (hour >= a.h && hour <= b.h) {
        var t = (hour - a.h) / (b.h - a.h || 1);
        t = t * t * (3 - 2 * t);
        return {
          top: mix(hexRgb(a.top), hexRgb(b.top), t),
          hor: mix(hexRgb(a.hor), hexRgb(b.hor), t),
          star: a.star + (b.star - a.star) * t,
          sun: a.sun + (b.sun - a.sun) * t
        };
      }
    }
    return { top: hexRgb('#050914'), hor: hexRgb('#0d1830'), star: 1, sun: 0 };
  }

  function sceneKind(id) {
    var s = String(id || '').toLowerCase();
    if (/home|room|indoor|house/.test(s)) return 'room';
    if (/city|urban|build|town|street/.test(s)) return 'city';
    if (/forest|wood|wild|garden|nature/.test(s)) return 'forest';
    if (/sea|beach|ocean|shore|water/.test(s)) return 'beach';
    if (/space|star|galaxy|cosmos/.test(s)) return 'space';
    return 'mountain';
  }

  envscene.create = function (canvas, opts) {
    opts = opts || {};
    var ctx = canvas.getContext('2d');
    var W = 0, H = 0, dpr = 1;
    var destroyed = false;
    var raf = 0;
    var start = performance.now();
    var last = start;
    var ro = null;
    var stars = [];
    var mountains = [];
    var buildings = [];
    var trees = [];
    var particles = [];
    var fogBlobs = [];
    var flash = 0;

    var cfg = {
      scene: 'home',
      weather: 'clear',
      light: 0.7,
      temperature: 0.5,
      particles: 0.4,
      hour: 22,
      tint: '#2a3350',
      emotionColor: '#8fb8ff',
      energy: 70
    };

    function setConfig(partial) {
      if (!partial) return;
      Object.keys(partial).forEach(function (k) {
        if (partial[k] !== undefined && partial[k] !== null) cfg[k] = partial[k];
      });
      if (cfg.hour == null) cfg.hour = 22;
      rebuild();
    }

    function resize() {
      var rect = canvas.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = Math.max(1, rect.width);
      H = Math.max(1, rect.height);
      canvas.width = Math.floor(W * dpr);
      canvas.height = Math.floor(H * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      buildScenery();
      buildParticles();
    }

    /* ---------- 静态元素（确定性伪随机） ---------- */
    function rng(seed) {
      var s = seed;
      return function () {
        s = (s * 16807) % 2147483647;
        return s / 2147483647;
      };
    }

    function buildScenery() {
      var rnd = rng(97);
      stars = [];
      for (var i = 0; i < 70; i++) {
        stars.push({
          x: rnd() * W,
          y: rnd() * H * 0.58,
          r: 0.4 + rnd() * 1.1,
          ph: rnd() * Math.PI * 2,
          sp: 0.5 + rnd()
        });
      }
      // 远山 3 层
      mountains = [];
      var layers = [
        { base: 0.5, amp: 0.1, color: 'rgba(16,24,42,0.95)', alpha: 1, seed: 31 },
        { base: 0.565, amp: 0.085, color: 'rgba(12,19,35,0.95)', alpha: 1, seed: 73 },
        { base: 0.625, amp: 0.07, color: 'rgba(7,12,23,0.98)', alpha: 1, seed: 121 }
      ];
      layers.forEach(function (L, li) {
        var pts = [];
        var r2 = rng(L.seed);
        var n = 9 + li * 3;
        for (var i = 0; i <= n; i++) {
          var x = (W * i) / n;
          var h = L.base - L.amp * (0.35 + r2() * 0.9) * (0.6 + 0.4 * Math.sin(i * 2.2 + li));
          pts.push([x, H * h]);
        }
        mountains.push({ pts: pts, color: L.color });
      });
      // 城市建筑
      buildings = [];
      var rb = rng(211);
      for (var b = 0; b < 22; b++) {
        var bw = 18 + rb() * 46;
        var bh = 40 + rb() * 130;
        buildings.push({
          x: (b / 22) * W * 1.05 - W * 0.02,
          w: bw,
          h: bh,
          win: Math.floor(rb() * 8) + 3,
          seed: Math.floor(rb() * 1000),
          lit: rb() > 0.25
        });
      }
      // 树
      trees = [];
      var rt = rng(311);
      for (var t = 0; t < 26; t++) {
        trees.push({
          x: rt() * W,
          h: 34 + rt() * 80,
          w: 14 + rt() * 26,
          layer: rt() > 0.5 ? 0.62 : 0.67
        });
      }
      // 雾
      fogBlobs = [];
      var rf = rng(401);
      for (var f = 0; f < 6; f++) {
        fogBlobs.push({
          x: rf() * W,
          y: H * (0.52 + rf() * 0.2),
          rx: W * (0.18 + rf() * 0.22),
          ry: H * (0.04 + rf() * 0.05),
          sp: 4 + rf() * 8,
          a: 0.05 + rf() * 0.07
        });
      }
    }

    function particleCount(kind) {
      var base = kind === 'rain' || kind === 'storm' ? 150 : kind === 'snow' ? 110 : 30;
      return Math.round(base * (0.25 + cfg.particles * 1.15));
    }

    function buildParticles() {
      var kind = cfg.weather;
      var n = particleCount(kind);
      var old = particles;
      particles = [];
      for (var i = 0; i < n; i++) {
        var src = old[i];
        if (src) { particles.push(src); continue; }
        var np = newParticle(kind, true);
        np.__kind = kind;
        particles.push(np);
      }
    }

    function newParticle(kind, anywhere) {
      if (kind === 'rain' || kind === 'storm') {
        return {
          x: Math.random() * (W + 200) - 100,
          y: anywhere ? Math.random() * H : -20 - Math.random() * H * 0.4,
          len: 8 + Math.random() * 16,
          sp: 420 + Math.random() * 420,
          a: 0.12 + Math.random() * 0.3
        };
      }
      if (kind === 'snow') {
        return {
          x: Math.random() * W,
          y: anywhere ? Math.random() * H : -10 - Math.random() * 60,
          r: 0.7 + Math.random() * 1.8,
          sp: 18 + Math.random() * 34,
          drift: Math.random() * Math.PI * 2,
          a: 0.25 + Math.random() * 0.5
        };
      }
      // clear：萤火 / 星尘
      return {
        x: Math.random() * W,
        y: H * (0.3 + Math.random() * 0.6),
        r: 0.6 + Math.random() * 1.5,
        ph: Math.random() * Math.PI * 2,
        sp: 0.3 + Math.random() * 0.7,
        a: 0.2 + Math.random() * 0.5
      };
    }

    function ensureWeatherParticles() {
      var kind = cfg.weather;
      var want = particleCount(kind);
      if (particles.length > want) particles.length = want;
      for (var i = particles.length; i < want; i++) particles.push(newParticle(kind, false));
      // 类型切换时整体重建，避免雨滴变雪花时字段错位
      if (particles.length && particles[0].__kind !== kind) {
        particles = [];
        for (var j = 0; j < want; j++) {
          var p = newParticle(kind, true);
          p.__kind = kind;
          particles.push(p);
        }
      }
    }

    /* ---------- 绘制 ---------- */
    function drawSky(pal, bright, tintRGB) {
      var horizon = H * 0.62;
      var g = ctx.createLinearGradient(0, 0, 0, horizon);
      g.addColorStop(0, rgb(scale(pal.top, bright), 1));
      g.addColorStop(0.7, rgb(scale(mix(pal.top, pal.hor, 0.55), bright), 1));
      g.addColorStop(1, rgb(scale(pal.hor, bright), 1));
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, W, horizon + 2);

      // 冷暖色调
      var warm = clamp2(cfg.temperature, 0, 1);
      var tintMix = mix(tintRGB, [255, 190, 130], warm * 0.35);
      ctx.globalCompositeOperation = 'soft-light';
      ctx.fillStyle = rgb(tintMix, 0.16);
      ctx.fillRect(0, 0, W, H);
      ctx.globalCompositeOperation = 'source-over';

      // 星
      if (pal.star > 0.02) {
        var t = performance.now() - start;
        stars.forEach(function (s) {
          var a = pal.star * (0.35 + 0.65 * Math.abs(Math.sin(t * 0.0006 * s.sp + s.ph))) * 0.8;
          ctx.fillStyle = 'rgba(230,238,255,' + a.toFixed(3) + ')';
          ctx.beginPath();
          ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
          ctx.fill();
        });
      }
      // 日 / 月 + 光晕
      var isDay = cfg.hour >= 6 && cfg.hour < 18;
      var tt = isDay ? (cfg.hour - 6) / 12 : ((cfg.hour >= 18 ? cfg.hour - 18 : cfg.hour + 6) / 12);
      var ox = W * (0.1 + 0.8 * tt);
      var oy = horizon - Math.sin(Math.PI * clamp2(tt, 0, 1)) * H * 0.36 - H * 0.02;
      var orbColor = isDay ? [255, 214, 140] : [200, 216, 255];
      var orbA = isDay ? 0.9 : 0.55;
      var gr = ctx.createRadialGradient(ox, oy, 0, ox, oy, H * 0.3);
      gr.addColorStop(0, rgb(orbColor, 0.5 * orbA));
      gr.addColorStop(0.25, rgb(orbColor, 0.16 * orbA));
      gr.addColorStop(1, rgb(orbColor, 0));
      ctx.fillStyle = gr;
      ctx.fillRect(ox - H * 0.3, oy - H * 0.3, H * 0.6, H * 0.6);
      ctx.fillStyle = rgb(orbColor, 0.85 * orbA);
      ctx.beginPath();
      ctx.arc(ox, oy, isDay ? 16 : 12, 0, Math.PI * 2);
      ctx.fill();
    }

    function drawMountains(bright) {
      mountains.forEach(function (m) {
        ctx.beginPath();
        ctx.moveTo(m.pts[0][0], H);
        m.pts.forEach(function (p) { ctx.lineTo(p[0], p[1]); });
        ctx.lineTo(W, H);
        ctx.closePath();
        ctx.fillStyle = m.color;
        ctx.fill();
      });
    }

    function drawBuildings(bright, pal) {
      var base = H * 0.665;
      buildings.forEach(function (b) {
        var top = base - b.h;
        ctx.fillStyle = 'rgba(6,10,20,0.92)';
        ctx.fillRect(b.x, top, b.w, b.h + 4);
        if (b.lit && pal.star > 0.1) {
          var rnd = rng(b.seed);
          ctx.fillStyle = 'rgba(255,212,121,' + (0.22 + pal.star * 0.4).toFixed(2) + ')';
          for (var i = 0; i < b.win; i++) {
            var wx = b.x + 4 + (i % 3) * (b.w / 3.4);
            var wy = top + 7 + Math.floor(i / 3) * 10;
            if (wy < base - 4 && rnd() > 0.25) ctx.fillRect(wx, wy, 2.4, 3.4);
          }
        }
      });
    }

    function drawTrees() {
      trees.forEach(function (tr) {
        var base = H * tr.layer;
        var w = tr.w, h = tr.h;
        ctx.fillStyle = 'rgba(4,9,17,0.94)';
        ctx.beginPath();
        ctx.moveTo(tr.x, base - h);
        ctx.lineTo(tr.x + w / 2, base);
        ctx.lineTo(tr.x - w / 2, base);
        ctx.closePath();
        ctx.fill();
        // 第二层树冠
        ctx.beginPath();
        ctx.moveTo(tr.x, base - h - h * 0.3);
        ctx.lineTo(tr.x + w * 0.34, base - h * 0.38);
        ctx.lineTo(tr.x - w * 0.34, base - h * 0.38);
        ctx.closePath();
        ctx.fill();
      });
    }

    function drawBeach(pal, bright) {
      var horizon = H * 0.62;
      var g = ctx.createLinearGradient(0, horizon, 0, H * 0.78);
      g.addColorStop(0, rgb(mix(pal.hor, [30, 60, 90], 0.4), 0.55));
      g.addColorStop(1, 'rgba(8,14,26,0.9)');
      ctx.fillStyle = g;
      ctx.fillRect(0, horizon, W, H * 0.16);
      // 海面微光
      for (var i = 0; i < 14; i++) {
        var y = horizon + (i / 14) * H * 0.15;
        ctx.strokeStyle = 'rgba(200,220,255,' + (0.05 + (i / 14) * 0.06).toFixed(3) + ')';
        ctx.beginPath();
        ctx.moveTo(W * 0.12 + (i % 3) * 12, y);
        ctx.lineTo(W * 0.5 + (i % 5) * 20, y + 1);
        ctx.stroke();
      }
    }

    function drawRoom(pal, bright) {
      var horizon = H * 0.62;
      // 窗外景色已经画好，覆盖墙板并开窗
      ctx.save();
      var winX = W * 0.6, winY = H * 0.2, winW = W * 0.26, winH = H * 0.34;
      var rr = Math.min(10, winW / 5);
      ctx.beginPath();
      ctx.rect(0, 0, W, H);
      ctx.moveTo(winX + rr, winY);
      ctx.arcTo(winX + winW, winY, winX + winW, winY + winH, rr);
      ctx.arcTo(winX + winW, winY + winH, winX, winY + winH, rr);
      ctx.arcTo(winX, winY + winH, winX, winY, rr);
      ctx.arcTo(winX, winY, winX + winW, winY, rr);
      ctx.closePath();
      ctx.fillStyle = '#0a0e1a';
      ctx.fill('evenodd');
      ctx.restore();

      // 墙面渐变
      var wall = ctx.createLinearGradient(0, 0, 0, H);
      wall.addColorStop(0, 'rgba(20,27,46,0.55)');
      wall.addColorStop(0.55, 'rgba(12,17,30,0.15)');
      wall.addColorStop(1, 'rgba(5,8,15,0.55)');
      ctx.fillStyle = wall;
      ctx.fillRect(0, 0, W, H);

      // 窗框
      ctx.strokeStyle = 'rgba(180,196,230,0.22)';
      ctx.lineWidth = 2;
      ctx.strokeRect(winX, winY, winW, winH);
      ctx.beginPath();
      ctx.moveTo(winX + winW / 2, winY);
      ctx.lineTo(winX + winW / 2, winY + winH);
      ctx.moveTo(winX, winY + winH / 2);
      ctx.lineTo(winX + winW, winY + winH / 2);
      ctx.stroke();
      ctx.fillStyle = 'rgba(20,27,48,0.9)';
      ctx.fillRect(winX - 8, winY + winH, winW + 16, 7);

      // 室内暖光
      var lg = ctx.createRadialGradient(W * 0.22, H * 0.34, 0, W * 0.22, H * 0.34, H * 0.42);
      lg.addColorStop(0, 'rgba(255,196,120,0.14)');
      lg.addColorStop(1, 'rgba(255,196,120,0)');
      ctx.fillStyle = lg;
      ctx.fillRect(0, 0, W, H);
      // 桌面剪影
      ctx.fillStyle = 'rgba(5,8,16,0.9)';
      ctx.fillRect(0, H * 0.82, W, H * 0.18);
      ctx.fillStyle = 'rgba(12,18,32,0.95)';
      ctx.fillRect(W * 0.08, H * 0.74, W * 0.2, 6);
      // 地板线
      ctx.strokeStyle = 'rgba(160,180,220,0.06)';
      for (var i = 0; i < 8; i++) {
        var y = H * 0.83 + Math.pow(i / 8, 1.7) * H * 0.17;
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(W, y);
        ctx.stroke();
      }
      return true;
    }

    function drawGrid(bright, pal) {
      var horizon = H * 0.66;
      var vx = W / 2;
      var glow = ctx.createLinearGradient(0, horizon - 40, 0, H);
      glow.addColorStop(0, 'rgba(120,150,210,0.05)');
      glow.addColorStop(1, 'rgba(40,60,100,0.12)');
      ctx.fillStyle = glow;
      ctx.fillRect(0, horizon, W, H - horizon);

      // 地平线光带
      var hg = ctx.createLinearGradient(0, horizon - 2, 0, horizon + 26);
      hg.addColorStop(0, 'rgba(200,220,255,0.14)');
      hg.addColorStop(1, 'rgba(200,220,255,0)');
      ctx.fillStyle = hg;
      ctx.fillRect(0, horizon - 2, W, 30);

      var lineColor = 'rgba(150,180,235,0.13)';
      ctx.strokeStyle = lineColor;
      ctx.lineWidth = 1;
      // 纵线（透视）
      var cols = 22;
      for (var i = 0; i <= cols; i++) {
        var xBottom = (i / cols) * (W * 1.6) - W * 0.3;
        ctx.beginPath();
        ctx.moveTo(vx + (xBottom - vx) * 0.08, horizon);
        ctx.lineTo(xBottom, H);
        ctx.stroke();
      }
      // 横线（指数间距）
      var rows = 12;
      for (var r = 1; r <= rows; r++) {
        var t = r / rows;
        var y = horizon + Math.pow(t, 2.15) * (H - horizon);
        ctx.globalAlpha = 0.25 + t * 0.75;
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(W, y);
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
    }

    function drawParticles(dt, pal) {
      var kind = cfg.weather;
      ensureWeatherParticles();
      var t = performance.now() - start;
      if (kind === 'rain' || kind === 'storm') {
        ctx.strokeStyle = 'rgba(170,200,255,0.5)';
        ctx.lineWidth = 1;
        particles.forEach(function (p) {
          p.y += p.sp * dt;
          p.x += p.sp * 0.16 * dt;
          if (p.y > H + 20) {
            p.y = -20 - Math.random() * 80;
            p.x = Math.random() * (W + 160) - 80;
          }
          ctx.strokeStyle = 'rgba(170,200,255,' + p.a.toFixed(2) + ')';
          ctx.beginPath();
          ctx.moveTo(p.x, p.y);
          ctx.lineTo(p.x - p.len * 0.16, p.y + p.len);
          ctx.stroke();
        });
        if (kind === 'storm' && Math.random() < 0.004) flash = 1;
      } else if (kind === 'snow') {
        particles.forEach(function (p) {
          p.y += p.sp * dt;
          p.drift += dt * 1.1;
          p.x += Math.sin(p.drift) * 8 * dt;
          if (p.y > H + 10) {
            p.y = -10 - Math.random() * 40;
            p.x = Math.random() * W;
          }
          ctx.fillStyle = 'rgba(235,242,255,' + p.a.toFixed(2) + ')';
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
          ctx.fill();
        });
      } else {
        particles.forEach(function (p) {
          p.ph += dt * p.sp;
          var a = p.a * (0.4 + 0.6 * Math.abs(Math.sin(p.ph + t * 0.0004)));
          var g = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.r * 4);
          g.addColorStop(0, 'rgba(255,225,160,' + (a * 0.7).toFixed(3) + ')');
          g.addColorStop(1, 'rgba(255,225,160,0)');
          ctx.fillStyle = g;
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.r * 4, 0, Math.PI * 2);
          ctx.fill();
        });
      }

      if (cfg.weather === 'fog' || cfg.weather === 'storm') {
        var density = 0.5 + cfg.particles;
        fogBlobs.forEach(function (f) {
          f.x += f.sp * dt;
          if (f.x - f.rx > W) f.x = -f.rx;
          var g2 = ctx.createRadialGradient(f.x, f.y, 0, f.x, f.y, f.rx);
          g2.addColorStop(0, 'rgba(185,200,225,' + (f.a * density).toFixed(3) + ')');
          g2.addColorStop(1, 'rgba(185,200,225,0)');
          ctx.save();
          ctx.translate(f.x, f.y);
          ctx.scale(1, f.ry / f.rx);
          ctx.translate(-f.x, -f.y);
          ctx.fillStyle = g2;
          ctx.beginPath();
          ctx.arc(f.x, f.y, f.rx, 0, Math.PI * 2);
          ctx.fill();
          ctx.restore();
        });
      }
      if (flash > 0) {
        ctx.fillStyle = 'rgba(200,220,255,' + (flash * 0.22).toFixed(3) + ')';
        ctx.fillRect(0, 0, W, H);
        flash = Math.max(0, flash - dt * 2.2);
      }
    }

    function drawVignette() {
      var g = ctx.createRadialGradient(W / 2, H * 0.45, Math.min(W, H) * 0.32, W / 2, H * 0.5, Math.max(W, H) * 0.78);
      g.addColorStop(0, 'rgba(0,0,0,0)');
      g.addColorStop(1, 'rgba(2,5,12,0.55)');
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, W, H);
    }

    function draw() {
      if (destroyed) { return; }
      var now = performance.now();
      var dt = Math.min(0.05, (now - last) / 1000);
      last = now;

      var bright = (0.72 + clamp2(cfg.light, 0, 1) * 0.5) * (0.86 + clamp2(cfg.energy / 100, 0, 1) * 0.24);
      var tintRGB = hexRgb(cfg.tint);
      var pal = paletteAt(clamp2(Number(cfg.hour) || 0, 0, 24));
      var kind = sceneKind(cfg.scene);

      ctx.clearRect(0, 0, W, H);
      drawSky(pal, bright, tintRGB);

      if (kind === 'room') {
        drawMountains(bright);
        drawRoom(pal, bright);
        drawParticles(dt, pal);
        drawVignette();
      } else {
        if (kind === 'city') {
          drawMountains(bright);
          drawBuildings(bright, pal);
          drawGrid(bright, pal);
          drawParticles(dt, pal);
        } else if (kind === 'forest') {
          drawMountains(bright);
          drawTrees();
          drawGrid(bright, pal);
          drawParticles(dt, pal);
        } else if (kind === 'beach') {
          drawMountains(bright);
          drawBeach(pal, bright);
          drawGrid(bright, pal);
          drawParticles(dt, pal);
        } else if (kind === 'space') {
          drawMountains(bright);
          drawGrid(bright, pal);
          drawParticles(dt, pal);
        } else {
          drawMountains(bright);
          drawGrid(bright, pal);
          drawParticles(dt, pal);
        }
        drawVignette();
      }

      raf = requestAnimationFrame(draw);
    }

    function rebuild() {
      ensureWeatherParticles();
    }

    if (window.ResizeObserver) {
      ro = new ResizeObserver(function () { resize(); });
      ro.observe(canvas.parentElement || canvas);
    } else {
      window.addEventListener('resize', resize);
    }
    resize();
    raf = requestAnimationFrame(draw);

    return {
      setConfig: setConfig,
      getConfig: function () { return CDL.util.clone(cfg); },
      flash: function () { flash = 1; },
      inject: function (kind) {
        cfg.weather = kind || 'rain';
        buildParticles();
        flash = 0.7;
      },
      resize: resize,
      destroy: function () {
        destroyed = true;
        cancelAnimationFrame(raf);
        if (ro) ro.disconnect();
        else window.removeEventListener('resize', resize);
      }
    };
  };

  envscene.kindOf = sceneKind;
})();
