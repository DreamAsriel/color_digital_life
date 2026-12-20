/* ============================================================
   viewer3d.js — 低多边形微缩场景 3D 查看器（three.js r128 + GLTFLoader）
   ============================================================ */
(function () {
  'use strict';
  var CDL = window.CDL;
  var viewer3d = CDL.viewer3d = {};

  var MODELS = { home: '/models/home.glb', school: '/models/classroom.glb', mall: '/models/mall.glb' };

  viewer3d.hasModel = function (sceneId) { return !!MODELS[sceneId]; };

  viewer3d.create = function (canvas, opts) {
    opts = opts || {};
    var onStatus = opts.onStatus || function () { };
    var renderer = null, scene = null, camera = null, controls = null;
    var loader = null, model = null;
    var active = false, destroyed = false, currentId = null;
    var raf = 0;
    var ro = null;

    function init() {
      if (renderer) return true;
      try {
        if (typeof THREE === 'undefined') throw new Error('three.js 未加载');
        renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true, alpha: false });
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
        renderer.outputEncoding = THREE.sRGBEncoding;
        renderer.setClearColor(0x0d1220, 1);
      } catch (e) {
        renderer = null;
        onStatus('error', 'WebGL 不可用：' + (e.message || '浏览器不支持'));
        return false;
      }
      scene = new THREE.Scene();
      scene.background = new THREE.Color(0x0d1220);
      scene.fog = new THREE.Fog(0x0d1220, 18, 46);
      camera = new THREE.PerspectiveCamera(45, 1, 0.1, 1000);
      camera.position.set(4, 5, 7);

      scene.add(new THREE.AmbientLight(0xffffff, 0.22));
      scene.add(new THREE.HemisphereLight(0xffffff, 0x8899aa, 0.38));
      var dir = new THREE.DirectionalLight(0xfff3e0, 0.55);
      dir.position.set(6, 10, 6);
      scene.add(dir);

      controls = new THREE.OrbitControls(camera, renderer.domElement);
      controls.enableDamping = true;
      controls.dampingFactor = 0.08;
      controls.enablePan = true;
      controls.minPolarAngle = 0.18;
      controls.maxPolarAngle = Math.PI / 2 - 0.02;
      controls.minDistance = 0.8;
      controls.maxDistance = 40;
      controls.target.set(0, 0, 0);

      loader = new THREE.GLTFLoader();
      resize();
      if (window.ResizeObserver) {
        ro = new ResizeObserver(resize);
        ro.observe(canvas.parentElement || canvas);
      } else {
        window.addEventListener('resize', resize);
      }
      animate();
      return true;
    }

    function resize() {
      if (!renderer) return;
      var box = canvas.parentElement ? canvas.parentElement.getBoundingClientRect() : canvas.getBoundingClientRect();
      var w = box.width || 800, h = box.height || 500;
      renderer.setSize(w, h, false);
      camera.aspect = w / Math.max(1, h);
      camera.updateProjectionMatrix();
    }

    function animate() {
      if (destroyed) return;
      raf = requestAnimationFrame(animate);
      if (!active || !renderer) return;
      if (controls) controls.update();
      renderer.render(scene, camera);
    }

    function disposeModel() {
      if (!model) return;
      scene.remove(model);
      model.traverse(function (obj) {
        if (obj.geometry) obj.geometry.dispose();
        if (obj.material) {
          if (Array.isArray(obj.material)) obj.material.forEach(function (m) { m.dispose && m.dispose(); });
          else obj.material.dispose && obj.material.dispose();
        }
      });
      model = null;
    }

    function fitModel(gltf) {
      model = gltf.scene || gltf.scenes[0];
      var box = new THREE.Box3().setFromObject(model);
      var center = box.getCenter(new THREE.Vector3());
      model.position.sub(center);
      var size = box.getSize(new THREE.Vector3());
      var maxDim = Math.max(size.x, size.y, size.z) || 1;
      var dist = maxDim * 1.8;
      camera.position.set(dist * 0.75, dist * 0.55, dist * 0.9);
      camera.near = Math.max(0.01, maxDim / 100);
      camera.far = maxDim * 20;
      camera.updateProjectionMatrix();
      controls.target.set(0, 0, 0);
      controls.minDistance = maxDim * 0.6;
      controls.maxDistance = maxDim * 4;
      controls.update();
      scene.add(model);
      onStatus('ready', { triangles: countTriangles(model), size: maxDim });
    }

    function countTriangles(root) {
      var n = 0;
      root.traverse(function (o) {
        if (o.isMesh && o.geometry && o.geometry.index) n += o.geometry.index.count / 3;
        else if (o.isMesh && o.geometry && o.geometry.attributes && o.geometry.attributes.position) {
          n += o.geometry.attributes.position.count / 3;
        }
      });
      return Math.round(n);
    }

    function load(sceneId) {
      if (!init()) return;
      currentId = sceneId;
      disposeModel();
      if (!MODELS[sceneId]) {
        onStatus('empty');
        return;
      }
      onStatus('loading');
      loader.load(MODELS[sceneId], function (gltf) {
        if (destroyed || currentId !== sceneId) {
          return;
        }
        fitModel(gltf);
      }, undefined, function (err) {
        if (destroyed || currentId !== sceneId) return;
        onStatus('error', '模型加载失败：' + ((err && err.message) || '无法读取 /models/' + sceneId + '.glb'));
      });
    }

    return {
      setScene: function (sceneId) { load(sceneId); },
      setActive: function (v) {
        active = !!v;
        if (active && renderer) {
          resize();
          if (controls) controls.update();
        }
      },
      resize: resize,
      destroy: function () {
        destroyed = true;
        active = false;
        cancelAnimationFrame(raf);
        if (ro) ro.disconnect();
        else window.removeEventListener('resize', resize);
        disposeModel();
        if (controls) controls.dispose();
        if (renderer) {
          renderer.dispose();
          try { renderer.forceContextLoss(); } catch (e) { /* ignore */ }
        }
        renderer = null;
      }
    };
  };
})();
