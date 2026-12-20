/* ============================================================
   charts.js — 轻量原生图表（SVG 环形 + Canvas 柱状）
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var charts = CDL.charts = {};

  var GOLD = '#ffd479';
  var VIOLET = '#b79bff';
  var BLUE = '#8fb8ff';

  /* ---------- 环形进度（SVG） ---------- */
  charts.ring = function (percent, color, centerTop, centerBottom, size) {
    var p = Math.max(0, Math.min(100, Number(percent) || 0));
    size = size || 84;
    var r = size / 2 - 6;
    var c = 2 * Math.PI * r;
    var dash = (p / 100) * c;
    color = color || GOLD;
    var gid = 'ringg_' + Math.random().toString(36).slice(2, 8);
    return '<div class="ring-wrap" style="width:' + size + 'px;height:' + size + 'px">' +
      '<svg viewBox="0 0 ' + size + ' ' + size + '" width="' + size + '" height="' + size + '">' +
        '<defs><linearGradient id="' + gid + '" x1="0" y1="0" x2="1" y2="1">' +
          '<stop offset="0" stop-color="' + color + '" stop-opacity="0.95"/>' +
          '<stop offset="1" stop-color="' + color + '" stop-opacity="0.45"/>' +
        '</linearGradient></defs>' +
        '<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" ' +
          'stroke="rgba(154,172,214,0.12)" stroke-width="6"/>' +
        '<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" ' +
          'stroke="url(#' + gid + ')" stroke-width="6" stroke-linecap="round" ' +
          'stroke-dasharray="' + dash.toFixed(2) + ' ' + (c - dash).toFixed(2) + '" ' +
          'transform="rotate(-90 ' + size / 2 + ' ' + size / 2 + ')" ' +
          'style="filter:drop-shadow(0 0 6px ' + color + '55)"/>' +
      '</svg>' +
      '<div class="ring-center"><strong style="color:' + color + '">' + (centerTop != null ? centerTop : p.toFixed(1) + '%') + '</strong>' +
        (centerBottom ? '<span>' + centerBottom + '</span>' : '') + '</div>' +
    '</div>';
  };

  /* ---------- Canvas 柱状图 ---------- */
  function niceMax(v) {
    if (!v || v <= 0) return 10;
    var exp = Math.pow(10, Math.floor(Math.log10(v)));
    var f = v / exp;
    var nf = f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10;
    return nf * exp;
  }

  function fmtAxis(v) {
    if (v >= 1e8) return (v / 1e8).toFixed(v % 1e8 === 0 ? 0 : 1) + '亿';
    if (v >= 1e4) return (v / 1e4).toFixed(v % 1e4 === 0 ? 0 : 1) + '万';
    if (v >= 1000) return (v / 1000).toFixed(0) + 'k';
    return String(Math.round(v));
  }

  function roundRect(ctx, x, y, w, h, r) {
    r = Math.min(r, w / 2, Math.abs(h) / 2);
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r);
    ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.closePath();
  }

  function chartPalette() {
    var light = document.documentElement.getAttribute('data-theme') === 'astr-light';
    if (light) {
      return {
        empty: 'rgba(17,24,39,0.48)',
        axis: 'rgba(17,24,39,0.56)',
        grid: 'rgba(17,24,39,0.09)',
        value: 'rgba(17,24,39,0.64)',
        hover: 'rgba(17,24,39,0.05)',
        glow: 'rgba(37,99,235,0.30)',
        color1: 'rgba(37,99,235,0.92)',
        color2: 'rgba(124,58,237,0.64)',
        color3: 'rgba(37,99,235,0.08)'
      };
    }
    return {
      empty: 'rgba(154,172,214,0.55)',
      axis: 'rgba(154,172,214,0.45)',
      grid: 'rgba(154,172,214,0.075)',
      value: 'rgba(232,238,255,0.52)',
      hover: 'rgba(154,172,214,0.06)',
      glow: 'rgba(255,212,121,0.45)',
      color1: 'rgba(255,212,121,0.92)',
      color2: 'rgba(183,155,255,0.62)',
      color3: 'rgba(143,184,255,0.1)'
    };
  }

  /**
   * 创建柱状图
   * @param canvas HTMLCanvasElement
   * @param data   [{label, value}]
   * @param opts   {color1, color2, unit, showValues}
   */
  charts.bar = function (canvas, data, opts) {
    opts = opts || {};
    var ctx = canvas.getContext('2d');
    var points = Array.isArray(data) ? data.slice() : [];
    var hover = -1;
    var destroyed = false;
    var raf = 0;
    var W = 0, H = 0;

    function resize() {
      var box = canvas.parentElement;
      if (!box) return;
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = box.clientWidth;
      H = box.clientHeight;
      if (!W || !H) return;
      canvas.width = Math.floor(W * dpr);
      canvas.height = Math.floor(H * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      draw();
    }

    function draw() {
      if (destroyed || !W || !H) return;
      ctx.clearRect(0, 0, W, H);
      var padL = 40, padR = 16, padT = 24, padB = 28;
      var plotW = Math.max(20, W - padL - padR);
      var plotH = Math.max(20, H - padT - padB);
      var n = points.length;
      var pal = chartPalette();
      if (!n) {
        ctx.fillStyle = pal.empty;
        ctx.font = '12px system-ui, "Microsoft YaHei", sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('暂无调用数据', W / 2, H / 2);
        return;
      }
      var maxV = niceMax(Math.max.apply(null, points.map(function (p) { return Number(p.value) || 0; })) * 1.15);
      var ticks = 4;
      ctx.font = '10px ui-monospace, Consolas, monospace';
      ctx.textAlign = 'right';
      ctx.textBaseline = 'middle';
      for (var i = 0; i <= ticks; i++) {
        var y = padT + (plotH * i) / ticks;
        var val = maxV * (1 - i / ticks);
        ctx.strokeStyle = pal.grid;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(padL, Math.round(y) + 0.5);
        ctx.lineTo(W - padR, Math.round(y) + 0.5);
        ctx.stroke();
        ctx.fillStyle = pal.axis;
        ctx.fillText(fmtAxis(val), padL - 8, y);
      }

      var slot = plotW / n;
      var bw = Math.max(3, Math.min(30, slot * 0.5));
      var baseY = padT + plotH;

      // 渐变
      var g = ctx.createLinearGradient(0, padT, 0, baseY);
      g.addColorStop(0, opts.color1 || pal.color1);
      g.addColorStop(0.55, opts.color2 || pal.color2);
      g.addColorStop(1, pal.color3);

      for (var j = 0; j < n; j++) {
        var p = points[j];
        var v = Number(p.value) || 0;
        var h = maxV ? (v / maxV) * plotH : 0;
        h = Math.max(v > 0 ? 2 : 0, h);
        var x = padL + slot * j + (slot - bw) / 2;
        var y = baseY - h;
        if (j === hover) {
          ctx.fillStyle = pal.hover;
          ctx.fillRect(padL + slot * j, padT, slot, plotH);
        }
        ctx.fillStyle = g;
        if (j === hover) {
          ctx.shadowColor = pal.glow;
          ctx.shadowBlur = 12;
        }
        roundRect(ctx, x, y, bw, h, 3);
        ctx.fill();
        ctx.shadowBlur = 0;
        ctx.shadowColor = 'transparent';

        // 数值标签（空间足够时）
        if (opts.showValues !== false && slot >= 34) {
          ctx.fillStyle = pal.value;
          ctx.font = '9px ui-monospace, Consolas, monospace';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'bottom';
          ctx.fillText(fmtAxis(v), x + bw / 2, y - 4);
        }
      }

      // x 轴标签
      ctx.fillStyle = pal.axis;
      ctx.font = '10px ui-monospace, Consolas, monospace';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'top';
      var step = Math.ceil(n / Math.max(4, Math.floor(plotW / 62)));
      points.forEach(function (p, idx) {
        if (idx % step !== 0 && idx !== n - 1) return;
        ctx.fillText(p.label, padL + slot * idx + slot / 2, baseY + 9);
      });
    }

    function onMove(e) {
      var rect = canvas.getBoundingClientRect();
      if (!rect.width) return;
      var x = e.clientX - rect.left;
      var padL = 40, padR = 16;
      var plotW = Math.max(20, rect.width - padL - padR);
      if (x < padL || x > rect.width - padR || !points.length) {
        if (hover !== -1) { hover = -1; draw(); }
        return;
      }
      var slot = plotW / points.length;
      var idx = Math.floor((x - padL) / slot);
      idx = Math.max(0, Math.min(points.length - 1, idx));
      if (idx !== hover) { hover = idx; draw(); }
    }
    function onLeave() {
      if (hover !== -1) { hover = -1; draw(); }
    }

    canvas.addEventListener('mousemove', onMove);
    canvas.addEventListener('mouseleave', onLeave);

    var ro = null;
    if (window.ResizeObserver) {
      ro = new ResizeObserver(function () {
        cancelAnimationFrame(raf);
        raf = requestAnimationFrame(resize);
      });
      ro.observe(canvas.parentElement || canvas);
    } else {
      window.addEventListener('resize', resize);
    }
    function onThemeChange() { draw(); }
    document.addEventListener('cdl:themechange', onThemeChange);
    resize();

    return {
      setData: function (next) {
        points = Array.isArray(next) ? next.slice() : [];
        draw();
      },
      destroy: function () {
        destroyed = true;
        cancelAnimationFrame(raf);
        if (ro) ro.disconnect();
        else window.removeEventListener('resize', resize);
        canvas.removeEventListener('mousemove', onMove);
        canvas.removeEventListener('mouseleave', onLeave);
        document.removeEventListener('cdl:themechange', onThemeChange);
      }
    };
  };

  /* ---------- 迷你柱（HTML） ---------- */
  charts.miniBars = function (values, count) {
    count = count || 18;
    var vals = (values || []).slice(-count);
    while (vals.length < count) vals.unshift(0);
    var max = Math.max.apply(null, vals.concat([1]));
    return '<div class="stat-bars">' + vals.map(function (v) {
      var h = Math.max(8, Math.round((Number(v) / max) * 100));
      return '<i style="height:' + h + '%"></i>';
    }).join('') + '</div>';
  };

})();
