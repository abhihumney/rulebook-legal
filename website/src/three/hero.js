import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

/**
 * Hero scene: "The Inserted R" as a physical sculpture.
 * A paper ceramic R floats in warm ink space while its redline leg
 * slides in along a 45 degree axis. Pointer and scroll add parallax.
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
  renderer.toneMappingExposure = 1.02;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 60);
  camera.position.set(0, 0, 7.6);

  // Studio environment for soft physical reflections.
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new RoomEnvironment();
  const envRT = pmrem.fromScene(envScene, 0.04);
  scene.environment = envRT.texture;
  scene.environmentIntensity = 0.62;
  envScene.dispose?.();
  pmrem.dispose();

  // Lighting: warm key, redline rim, cool fill.
  const key = new THREE.DirectionalLight(0xfff1dd, 3.3);
  key.position.set(4.2, 5.4, 6);
  const rim = new THREE.DirectionalLight(0xff8f73, 2.4);
  rim.position.set(-5.5, 1.5, -3.2);
  const cool = new THREE.DirectionalLight(0xa9bdd4, 0.9);
  cool.position.set(3, -4, 4);
  const front = new THREE.DirectionalLight(0xffffff, 0.55);
  front.position.set(-1, 0.5, 7);
  scene.add(key, rim, cool, front);

  const stage = new THREE.Group();
  scene.add(stage);

  const rGroup = new THREE.Group();
  stage.add(rGroup);

  // ------------------------------------------------------------------ geometry
  // Master coordinates are the 256-unit logo grid. k maps them to world units.
  const k = 0.0174;
  const X = (x) => (x - 127) * k;
  const Y = (y) => -(y - 127) * k;

  const stemShape = new THREE.Shape();
  stemShape.moveTo(X(36), Y(28));
  stemShape.lineTo(X(134), Y(28));
  stemShape.absarc(X(134), Y(90), 62 * k, Math.PI / 2, -Math.PI / 2, true);
  stemShape.lineTo(X(84), Y(152));
  stemShape.lineTo(X(84), Y(220));
  stemShape.lineTo(X(36), Y(220));
  stemShape.closePath();

  const counter = new THREE.Path();
  counter.moveTo(X(84), Y(68));
  counter.lineTo(X(134), Y(68));
  counter.absarc(X(134), Y(91), 23 * k, Math.PI / 2, -Math.PI / 2, true);
  counter.lineTo(X(84), Y(114));
  counter.closePath();
  stemShape.holes.push(counter);

  const DEPTH = 0.56;
  const BEVEL = 0.05;
  const stemGeo = new THREE.ExtrudeGeometry(stemShape, {
    depth: DEPTH,
    bevelEnabled: true,
    bevelSize: BEVEL,
    bevelThickness: BEVEL,
    bevelSegments: 5,
    curveSegments: 32,
    steps: 1,
  });
  stemGeo.translate(0, 0, -DEPTH / 2);
  stemGeo.computeVertexNormals();

  const legShape = new THREE.Shape();
  legShape.moveTo(X(110), Y(166));
  legShape.lineTo(X(158), Y(166));
  legShape.lineTo(X(218), Y(226));
  legShape.lineTo(X(170), Y(226));
  legShape.closePath();

  const legGeo = new THREE.ExtrudeGeometry(legShape, {
    depth: DEPTH,
    bevelEnabled: true,
    bevelSize: BEVEL,
    bevelThickness: BEVEL,
    bevelSegments: 5,
    curveSegments: 8,
    steps: 1,
  });
  legGeo.translate(0, 0, -DEPTH / 2);
  legGeo.computeVertexNormals();

  // Materials: matte paper ceramic for the body, lacquer for the inserted leg.
  const stemMat = new THREE.MeshPhysicalMaterial({
    color: 0xefe7d8,
    roughness: 0.46,
    metalness: 0.0,
    clearcoat: 0.34,
    clearcoatRoughness: 0.42,
    sheen: 0.5,
    sheenColor: new THREE.Color(0xfff3de),
    sheenRoughness: 0.6,
    envMapIntensity: 0.9,
  });
  const legMat = new THREE.MeshPhysicalMaterial({
    color: 0xe8432b,
    roughness: 0.2,
    metalness: 0.0,
    clearcoat: 0.95,
    clearcoatRoughness: 0.12,
    envMapIntensity: 1.25,
    emissive: new THREE.Color(0xe8432b),
    emissiveIntensity: 0.055,
  });

  const stem = new THREE.Mesh(stemGeo, stemMat);
  stem.position.z = 0.0;
  rGroup.add(stem);

  const legGroup = new THREE.Group();
  const leg = new THREE.Mesh(legGeo, legMat);
  leg.position.z = 0.045;
  legGroup.add(leg);
  rGroup.add(legGroup);

  // ------------------------------------------------------------------ backdrop glow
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
  const glowBase = 0.6;
  const glow = new THREE.Mesh(
    new THREE.PlaneGeometry(7.6, 7.6),
    new THREE.MeshBasicMaterial({
      map: glowTex,
      transparent: true,
      opacity: glowBase,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    })
  );
  glow.position.set(0.25, 0.05, -1.7);
  stage.add(glow);

  // ------------------------------------------------------------------ floating paper slips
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
    { x: -1.55, y: 0.55, z: -1.0, w: 0.62, h: 2.5, rz: 0.34, ry: -0.35, o: 0.08 },
    { x: 1.58, y: 0.25, z: -1.25, w: 0.78, h: 2.9, rz: -0.22, ry: 0.4, o: 0.06 },
    { x: -0.72, y: -0.5, z: -1.75, w: 0.9, h: 2.2, rz: -0.14, ry: 0.2, o: 0.04 },
    { x: 0.95, y: 0.72, z: -1.55, w: 0.5, h: 2.6, rz: 0.2, ry: -0.5, o: 0.055 },
    { x: 0.12, y: -0.1, z: -0.82, w: 0.34, h: 1.9, rz: 0.08, ry: 0.12, o: 0.075 },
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
    mesh.position.set(cfg.x, cfg.y, cfg.z);
    mesh.rotation.set(0.04 * (i - 2), cfg.ry, cfg.rz);

    const pts = shape.getPoints(16).map((p) => new THREE.Vector3(p.x, p.y, 0.001));
    const outline = new THREE.LineLoop(
      new THREE.BufferGeometry().setFromPoints(pts),
      new THREE.LineBasicMaterial({ color: 0xf5f0e6, transparent: true, opacity: cfg.o * 1.6, depthWrite: false })
    );
    mesh.add(outline);

    mesh.userData = {
      baseX: cfg.x,
      baseY: cfg.y,
      baseRz: cfg.rz,
      phase: i * 1.37,
      speed: 0.22 + i * 0.04,
    };
    stage.add(mesh);
    return mesh;
  });

  // ------------------------------------------------------------------ dust
  const makeDust = (count, color, size, opacity) => {
    const positions = new Float32Array(count * 3);
    const seeds = new Float32Array(count);
    for (let i = 0; i < count; i++) {
      positions[i * 3] = (Math.random() - 0.5) * 6.4;
      positions[i * 3 + 1] = (Math.random() - 0.5) * 4.2;
      positions[i * 3 + 2] = -0.4 - Math.random() * 2.6;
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
    points.userData = { seeds, base: positions.slice() };
    stage.add(points);
    return points;
  };
  const dustPaper = makeDust(70, 0xf5f0e6, 0.028, 0.4);
  const dustRed = makeDust(22, 0xe8432b, 0.04, 0.7);

  // ------------------------------------------------------------------ layout
  const basePos = new THREE.Vector3(1.5, 0, 0);
  let aspect = 1;
  const REST_Y = -0.22;
  const REST_X = 0.055;

  function layout() {
    const w = hero.clientWidth || window.innerWidth;
    const h = hero.clientHeight || window.innerHeight;
    aspect = w / h;
    const dprCap = aspect < 0.8 ? 1.6 : 2;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, dprCap));
    renderer.setSize(w, h, false);
    camera.aspect = aspect;
    camera.updateProjectionMatrix();

    if (aspect < 0.72) {
      // Phones: sculpture sits below the copy stack like a poster mark.
      stage.scale.setScalar(0.43);
      basePos.set(0.22, -1.04, 0);
      camera.position.z = 8.4;
      glow.scale.setScalar(1.25);
    } else if (aspect < 1.15) {
      // Tablets and split windows: sculpture tucks into the lower right.
      stage.scale.setScalar(0.58);
      camera.position.z = 7.9;
      const halfW =
        Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * camera.position.z * aspect;
      basePos.set(Math.max(0.4, halfW - 1.08), -0.95, 0);
      glow.scale.setScalar(1);
    } else if (aspect < 1.45) {
      stage.scale.setScalar(0.72);
      const extra = THREE.MathUtils.clamp((aspect - 1.3) * 1.8, 0, 0.3);
      basePos.set(1.2 + extra, 0.02, 0);
      camera.position.z = 7.6;
      glow.scale.setScalar(1);
    } else {
      stage.scale.setScalar(0.78);
      const extra = THREE.MathUtils.clamp((aspect - 1.3) * 1.8, 0, 1.15);
      basePos.set(1.2 + extra, 0.02, 0);
      camera.position.z = 7.6;
      glow.scale.setScalar(1);
    }
    if (reduced) renderStatic();
  }

  // ------------------------------------------------------------------ interaction state
  const pointer = { x: 0, y: 0, tx: 0, ty: 0 };
  window.addEventListener(
    'pointermove',
    (e) => {
      pointer.tx = (e.clientX / window.innerWidth) * 2 - 1;
      pointer.ty = (e.clientY / window.innerHeight) * 2 - 1;
    },
    { passive: true }
  );

  const AXIS = { x: Math.SQRT1_2, y: -Math.SQRT1_2 };
  const easeOutExpo = (t) => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t));
  const easeOutCubic = (t) => 1 - Math.pow(1 - t, 3);

  const INTRO_MS = 1650;
  let introStart = null;
  let started = false;
  let rafId = null;
  let visible = true;

  function applyState(t, intro, scrollP, px, py) {
    const e = easeOutCubic(intro);
    const restRotY = REST_Y;
    rGroup.rotation.y = restRotY + (1 - e) * -1.15 + px * 0.38 + scrollP * 0.55;
    rGroup.rotation.x = REST_X + (1 - e) * 0.4 + py * 0.22 - scrollP * 0.12;
    rGroup.rotation.z = Math.sin(t * 0.32) * 0.018 * e;
    rGroup.position.y = Math.sin(t * 0.62) * 0.045 * e;

    stage.position.set(
      basePos.x + px * 0.1 + (1 - e) * 0.5,
      basePos.y - py * 0.05,
      basePos.z - scrollP * 1.25
    );

    const slide = (1 - easeOutExpo(intro)) * 3.1 + scrollP * 1.65 + Math.sin(t * 0.78 + 0.6) * 0.032 * e;
    legGroup.position.set(AXIS.x * slide, AXIS.y * slide, 0.0);
    legGroup.rotation.z = (1 - e) * -0.42;

    glow.material.opacity = glowBase * (0.85 + 0.15 * Math.sin(t * 0.85));
    glow.rotation.z = t * 0.04;

    for (const slip of slips) {
      const d = slip.userData;
      slip.position.y = d.baseY + Math.sin(t * d.speed + d.phase) * 0.12;
      slip.position.x = d.baseX + Math.cos(t * d.speed * 0.8 + d.phase) * 0.05;
      slip.rotation.z = d.baseRz + Math.sin(t * d.speed * 0.9 + d.phase) * 0.04;
      slip.rotation.y += 0.0;
    }

    for (const dust of [dustPaper, dustRed]) {
      const attr = dust.geometry.getAttribute('position');
      const arr = attr.array;
      const { base, seeds } = dust.userData;
      for (let i = 0; i < seeds.length; i++) {
        arr[i * 3] = base[i * 3] + Math.sin(t * 0.16 + seeds[i]) * 0.16;
        arr[i * 3 + 1] = base[i * 3 + 1] + Math.sin(t * 0.12 + seeds[i] * 1.7) * 0.22 + ((t * 0.03 + seeds[i]) % 1) * 0.1;
        arr[i * 3 + 2] = base[i * 3 + 2];
      }
      attr.needsUpdate = true;
      dust.rotation.z = Math.sin(t * 0.05) * 0.03;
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

    pointer.x += (pointer.tx - pointer.x) * 0.055;
    pointer.y += (pointer.ty - pointer.y) * 0.055;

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
    // first frame hidden behind the loader, leg ready to slide in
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
