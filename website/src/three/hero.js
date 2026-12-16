import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

/**
 * Hero backdrop: "Redline in the dark".
 * A lacquer-red shard cut from the Inserted R floats behind the demo player,
 * framed by drifting paper slips, dust and a warm glow. The 3D layer stays
 * ambient on purpose: the product screen carries the message, this gives it
 * depth, warmth and a little parallax as the pointer moves.
 */
export function initHero(canvas) {
  const hero = canvas.closest('.hero');
  const reduceQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
  let reduced = reduceQuery.matches;

  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: true,
      powerPreference: 'high-performance',
    });
  } catch (err) {
    hero.classList.add('no-webgl');
    return { start() {} };
  }

  renderer.setClearColor(0x000000, 0);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.0;

  const CAM_Z = 9;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 60);
  camera.position.set(0, 0, CAM_Z);

  // Studio environment for soft reflections on the lacquer shard.
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new RoomEnvironment();
  const envRT = pmrem.fromScene(envScene, 0.04);
  scene.environment = envRT.texture;
  scene.environmentIntensity = 0.5;
  envScene.dispose?.();
  pmrem.dispose();

  const key = new THREE.DirectionalLight(0xfff1dd, 3.0);
  key.position.set(4, 5, 6);
  const rim = new THREE.DirectionalLight(0xff9d84, 2.2);
  rim.position.set(-5, 1.5, -3);
  const front = new THREE.DirectionalLight(0xffffff, 0.5);
  front.position.set(-1, 0.5, 7);
  scene.add(key, rim, front);

  const stage = new THREE.Group();
  scene.add(stage);

  // ------------------------------------------------------------ red shard
  // The Inserted R leg in the 256 master grid, centred and extruded.
  const k = 0.0174;
  const X = (x) => (x - 127) * k;
  const Y = (y) => -(y - 127) * k;
  const legShape = new THREE.Shape();
  legShape.moveTo(X(110), Y(166));
  legShape.lineTo(X(158), Y(166));
  legShape.lineTo(X(218), Y(226));
  legShape.lineTo(X(170), Y(226));
  legShape.closePath();

  const legGeo = new THREE.ExtrudeGeometry(legShape, {
    depth: 0.36,
    bevelEnabled: true,
    bevelSize: 0.05,
    bevelThickness: 0.05,
    bevelSegments: 5,
    curveSegments: 4,
    steps: 1,
  });
  legGeo.translate(-(X(110) + X(218)) / 2, -(Y(166) + Y(226)) / 2, -0.18);
  legGeo.computeVertexNormals();

  const shardMat = new THREE.MeshPhysicalMaterial({
    color: 0xe8432b,
    roughness: 0.2,
    metalness: 0.0,
    clearcoat: 0.95,
    clearcoatRoughness: 0.12,
    envMapIntensity: 1.2,
    emissive: new THREE.Color(0xe8432b),
    emissiveIntensity: 0.06,
  });
  const shard = new THREE.Mesh(legGeo, shardMat);
  const shardRig = new THREE.Group();
  shardRig.add(shard);
  stage.add(shardRig);

  const SHARD_REST = { rx: 0.34, ry: -0.5, rz: -0.24 };

  // ------------------------------------------------------------ warm glow
  const glowCanvas = document.createElement('canvas');
  glowCanvas.width = 512;
  glowCanvas.height = 512;
  const gctx = glowCanvas.getContext('2d');
  const grad = gctx.createRadialGradient(256, 256, 10, 256, 256, 256);
  grad.addColorStop(0, 'rgba(232, 67, 43, 0.55)');
  grad.addColorStop(0.35, 'rgba(232, 67, 43, 0.2)');
  grad.addColorStop(0.7, 'rgba(232, 67, 43, 0.045)');
  grad.addColorStop(1, 'rgba(232, 67, 43, 0)');
  gctx.fillStyle = grad;
  gctx.fillRect(0, 0, 512, 512);
  const glowTex = new THREE.CanvasTexture(glowCanvas);
  glowTex.colorSpace = THREE.SRGBColorSpace;

  const glowBase = 0.52;
  const glow = new THREE.Mesh(
    new THREE.PlaneGeometry(1, 1),
    new THREE.MeshBasicMaterial({
      map: glowTex,
      transparent: true,
      opacity: glowBase,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    })
  );
  glow.position.z = -2.6;
  stage.add(glow);

  // ------------------------------------------------------------ paper slips
  const roundedRect = (w, h, r) => {
    const s = new THREE.Shape();
    const x = -w / 2;
    const y = -h / 2;
    s.moveTo(x + r, y);
    s.lineTo(x + w - r, y);
    s.quadraticCurveTo(x + w, y, x + w, y + r);
    s.lineTo(x + w, y + h - r);
    s.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    s.lineTo(x + r, y + h);
    s.quadraticCurveTo(x, y + h, x, y + h - r);
    s.lineTo(x, y + r);
    s.quadraticCurveTo(x, y, x + r, y);
    return s;
  };

  const slipConfigs = [
    { fx: 0.035, fy: 0.22, z: -1.5, w: 0.55, h: 2.3, rz: 0.3, ry: -0.3, o: 0.055 },
    { fx: 0.055, fy: 0.78, z: -1.9, w: 0.8, h: 2.1, rz: -0.24, ry: 0.25, o: 0.042 },
    { fx: 0.5, fy: 0.05, z: -2.0, w: 0.6, h: 2.2, rz: -0.1, ry: 0.2, o: 0.045 },
    { fx: 0.965, fy: 0.87, z: -1.7, w: 0.55, h: 1.9, rz: 0.26, ry: -0.25, o: 0.048 },
    { fx: 0.72, fy: 0.95, z: -1.8, w: 0.42, h: 1.6, rz: 0.08, ry: 0.12, o: 0.04 },
  ];
  const slips = slipConfigs.map((cfg, i) => {
    const shape = roundedRect(cfg.w, cfg.h, 0.05);
    const geo = new THREE.ShapeGeometry(shape, 8);
    const mat = new THREE.MeshBasicMaterial({
      color: 0xf5f0e6,
      transparent: true,
      opacity: cfg.o,
      depthWrite: false,
      side: THREE.DoubleSide,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.rotation.set(0.04 * (i - 2), cfg.ry, cfg.rz);

    const pts = shape.getPoints(16).map((p) => new THREE.Vector3(p.x, p.y, 0.001));
    const outlineMat = new THREE.LineBasicMaterial({
      color: 0xf5f0e6,
      transparent: true,
      opacity: cfg.o * 1.6,
      depthWrite: false,
    });
    const outline = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), outlineMat);
    mesh.add(outline);

    mesh.userData = {
      fx: cfg.fx,
      fy: cfg.fy,
      z: cfg.z,
      baseX: 0,
      baseY: 0,
      baseRz: cfg.rz,
      baseOp: cfg.o,
      outlineMat,
      outlineOp: cfg.o * 1.6,
      phase: i * 1.37,
      speed: 0.2 + i * 0.035,
    };
    stage.add(mesh);
    return mesh;
  });

  // ------------------------------------------------------------ dust
  const makeDust = (count, color, size, opacity) => {
    const positions = new Float32Array(count * 3);
    const seeds = new Float32Array(count);
    for (let i = 0; i < count; i++) {
      positions[i * 3] = (Math.random() - 0.5) * 1.05;
      positions[i * 3 + 1] = (Math.random() - 0.5) * 1.05;
      positions[i * 3 + 2] = -0.5 - Math.random() * 2.2;
      seeds[i] = Math.random() * Math.PI * 2;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    const mat = new THREE.PointsMaterial({
      color,
      size,
      transparent: true,
      opacity,
      depthWrite: false,
      sizeAttenuation: true,
    });
    const points = new THREE.Points(geo, mat);
    points.userData = { seeds, base: positions.slice(), baseOp: opacity };
    stage.add(points);
    return points;
  };
  const dustPaper = makeDust(64, 0xf5f0e6, 0.032, 0.34);
  const dustRed = makeDust(20, 0xe8432b, 0.05, 0.62);

  // ------------------------------------------------------------ layout
  const shardBase = new THREE.Vector3();
  const glowBasePos = new THREE.Vector3();
  const slipBase = new THREE.Vector3();
  let aspect = 1.6;
  let visH = 5.5;
  let visW = 8.8;
  let slipFade = 1;

  const placeFraction = (vec, fx, fy, z) => {
    vec.set((fx - 0.5) * visW, (0.5 - fy) * visH, z);
  };

  function layout() {
    const w = hero.clientWidth || window.innerWidth;
    const h = hero.clientHeight || window.innerHeight;
    aspect = w / h;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, aspect < 0.8 ? 1.5 : 2));
    renderer.setSize(w, h, false);
    camera.aspect = aspect;
    camera.updateProjectionMatrix();
    visH = 2 * CAM_Z * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    visW = visH * aspect;

    const compact = aspect < 1;
    const phone = aspect < 0.62;
    slipFade = phone ? 0.55 : compact ? 0.8 : 1;
    if (compact) {
      if (phone) {
        // On phones the copy holds the top of the page; the shard only
        // grazes the lower right edge of the player card.
        placeFraction(shardBase, 1.02, 0.8, -1.2);
        shardRig.scale.setScalar(0.72);
      } else {
        placeFraction(shardBase, 0.9, 0.47, -1.2);
        shardRig.scale.setScalar(0.98);
      }
      placeFraction(glowBasePos, 0.5, phone ? 0.68 : 0.6, -2.6);
      glow.scale.set(visW * 1.25, visH * 0.6, 1);
    } else {
      // Shard peeks over the top-right shoulder of the player card, below the nav.
      const wide = aspect >= 1.45;
      placeFraction(shardBase, wide ? 0.84 : 0.83, wide ? 0.235 : 0.27, -1.2);
      shardRig.scale.setScalar(wide ? 1.4 : 1.24);
      placeFraction(glowBasePos, 0.64, 0.5, -2.6);
      glow.scale.set(visW * 0.8, visH * 0.95, 1);
    }

    for (const slip of slips) {
      const d = slip.userData;
      let fx = d.fx;
      let fy = d.fy;
      if (compact) {
        if (d.fx < 0.2) {
          fx = 0.05;
          fy = d.fy < 0.5 ? 0.13 : 0.87;
        } else if (d.fy > 0.9) {
          fx = 0.9;
          fy = 0.94;
        } else {
          fx = 0.5;
          fy = 0.03;
        }
      }
      placeFraction(slipBase, fx, fy, d.z);
      d.baseX = slipBase.x;
      d.baseY = slipBase.y;
    }

    for (const dust of [dustPaper, dustRed]) {
      dust.scale.set(visW * 1.05, visH * 1.05, 1);
    }

    if (reduced) renderStatic();
  }

  // ------------------------------------------------------------ interaction
  const pointer = { x: 0, y: 0, tx: 0, ty: 0 };
  window.addEventListener(
    'pointermove',
    (e) => {
      pointer.tx = (e.clientX / window.innerWidth) * 2 - 1;
      pointer.ty = (e.clientY / window.innerHeight) * 2 - 1;
    },
    { passive: true }
  );

  const INTRO_MS = 1500;
  let introStart = null;
  let started = false;
  let rafId = null;
  let visible = true;

  const easeOutExpo = (t) => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t));
  const easeOutCubic = (t) => 1 - Math.pow(1 - t, 3);

  function applyState(t, intro, scrollP, px, py) {
    const e = easeOutCubic(intro);

    stage.position.set(
      px * 0.24 + (1 - e) * 0.35,
      -py * 0.14 + scrollP * 0.45 + (1 - e) * -0.1,
      0
    );

    // Shard enters along its own diagonal, then breathes in place.
    const slide = (1 - easeOutExpo(intro)) * 3.4 + Math.sin(t * 0.5 + 0.4) * 0.05;
    shardRig.position.set(
      shardBase.x + slide * 0.85 + Math.sin(t * 0.36) * 0.05,
      shardBase.y + slide * 0.55 + Math.sin(t * 0.62 + 1.2) * 0.07,
      shardBase.z
    );
    shardRig.rotation.set(
      SHARD_REST.rx + py * 0.22 + (1 - e) * 0.5,
      SHARD_REST.ry + px * 0.4 + (1 - e) * -0.8,
      SHARD_REST.rz + Math.sin(t * 0.32) * 0.04 + (1 - e) * 0.4
    );

    glow.material.opacity = glowBase * (0.78 + 0.22 * Math.sin(t * 0.72)) * (0.35 + 0.65 * e);
    glow.position.set(glowBasePos.x + px * 0.1, glowBasePos.y - py * 0.06, glowBasePos.z);

    for (const slip of slips) {
      const d = slip.userData;
      slip.position.set(
        d.baseX + Math.cos(t * d.speed * 0.8 + d.phase) * 0.045,
        d.baseY + Math.sin(t * d.speed + d.phase) * 0.1,
        d.z
      );
      slip.rotation.z = d.baseRz + Math.sin(t * d.speed * 0.9 + d.phase) * 0.04;
      const fade = (0.25 + 0.75 * e) * slipFade;
      slip.material.opacity = d.baseOp * fade;
      d.outlineMat.opacity = d.outlineOp * fade;
    }

    for (const dust of [dustPaper, dustRed]) {
      const attr = dust.geometry.getAttribute('position');
      const arr = attr.array;
      const { base, seeds, baseOp } = dust.userData;
      for (let i = 0; i < seeds.length; i++) {
        arr[i * 3] = base[i * 3] + Math.sin(t * 0.18 + seeds[i]) * 0.012;
        arr[i * 3 + 1] = base[i * 3 + 1] + Math.sin(t * 0.14 + seeds[i] * 1.7) * 0.016;
        arr[i * 3 + 2] = base[i * 3 + 2];
      }
      attr.needsUpdate = true;
      dust.material.opacity = baseOp * (0.2 + 0.8 * e);
      dust.rotation.z = Math.sin(t * 0.05) * 0.02;
    }
  }

  function scrollProgress() {
    const rect = hero.getBoundingClientRect();
    const h = rect.height || 1;
    return THREE.MathUtils.clamp(-rect.top / h, 0, 1);
  }

  function renderStatic() {
    pointer.x = pointer.tx = 0;
    pointer.y = pointer.ty = 0;
    applyState(0, 1, 0, 0, 0);
    renderer.render(scene, camera);
  }

  function frame(now) {
    rafId = null;
    if (!visible || !started) return;
    if (!introStart) introStart = now;
    const t = (now - introStart) / 1000;
    const intro = reduced ? 1 : Math.min((now - introStart) / INTRO_MS, 1);

    pointer.x += (pointer.tx - pointer.x) * 0.05;
    pointer.y += (pointer.ty - pointer.y) * 0.05;

    applyState(t, intro, scrollProgress(), pointer.x, pointer.y);
    renderer.render(scene, camera);
    rafId = requestAnimationFrame(frame);
  }

  function ensureLoop() {
    if (reduced || rafId !== null || !started || !visible) return;
    rafId = requestAnimationFrame(frame);
  }

  const io = new IntersectionObserver(
    ([entry]) => {
      visible = entry.isIntersecting;
      if (visible) {
        if (reduced) renderStatic();
        else ensureLoop();
      } else if (rafId !== null) {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
    },
    { threshold: 0.01 }
  );
  io.observe(hero);

  window.addEventListener('resize', layout, { passive: true });
  hero.addEventListener('webglcontextlost', (event) => {
    event.preventDefault();
    hero.classList.add('no-webgl');
  });

  reduceQuery.addEventListener?.('change', (event) => {
    reduced = event.matches;
    if (reduced) {
      if (rafId !== null) cancelAnimationFrame(rafId);
      rafId = null;
      renderStatic();
    } else {
      introStart = null;
      ensureLoop();
    }
  });

  layout();
  if (reduced) renderStatic();
  else {
    // First frame sits behind the loader; the shard is ready to slide in.
    applyState(0, 0, 0, 0, 0);
    renderer.render(scene, camera);
  }

  return {
    start() {
      started = true;
      introStart = null;
      if (reduced) {
        renderStatic();
        return;
      }
      ensureLoop();
    },
  };
}
