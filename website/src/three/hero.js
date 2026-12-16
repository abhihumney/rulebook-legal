import * as THREE from 'three';

/**
 * Hero backdrop: subtle ink.
 * A single full-screen shader: slow dark charcoal ink with a low ember glow
 * gathering behind the demo player. The copy column stays almost black, the
 * motion is barely perceptible, and the layer renders at a capped pixel ratio
 * because soft gradients do not need full retina density.
 */
export function initHero(canvas) {
  const hero = canvas.closest('.hero');
  const reduceQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
  let reduced = reduceQuery.matches;

  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: false,
      alpha: false,
      depth: false,
      stencil: false,
      powerPreference: 'high-performance',
    });
  } catch (err) {
    hero.classList.add('no-webgl');
    return { start() {} };
  }

  renderer.setClearColor(0x0b0a09, 1);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NoToneMapping;

  const scene = new THREE.Scene();
  const camera = new THREE.Camera();

  const uniforms = {
    uTime: { value: 0 },
    uIntro: { value: 0 },
    uAspect: { value: 1.6 },
    uPointer: { value: new THREE.Vector2() },
    uFocusA: { value: new THREE.Vector2(0.8, 0.74) },
    uFocusB: { value: new THREE.Vector2(0.81, 0.14) },
    uScroll: { value: 0 },
  };

  const material = new THREE.ShaderMaterial({
    depthTest: false,
    depthWrite: false,
    toneMapped: false,
    uniforms,
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = vec4(position.xy, 0.0, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      precision highp float;
      varying vec2 vUv;
      uniform float uTime;
      uniform float uIntro;
      uniform float uAspect;
      uniform vec2 uPointer;
      uniform vec2 uFocusA;
      uniform vec2 uFocusB;
      uniform float uScroll;

      vec3 mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
      vec2 mod289(vec2 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
      vec3 permute(vec3 x) { return mod289(((x * 34.0) + 1.0) * x); }
      // 2D simplex noise (Ian McEwan, Ashima Arts; MIT)
      float snoise(vec2 v) {
        const vec4 C = vec4(0.211324865405187, 0.366025403784439, -0.577350269189626, 0.024390243902439);
        vec2 i = floor(v + dot(v, C.yy));
        vec2 x0 = v - i + dot(i, C.xx);
        vec2 i1 = (x0.x > x0.y) ? vec2(1.0, 0.0) : vec2(0.0, 1.0);
        vec4 x12 = x0.xyxy + C.xxzz;
        x12.xy -= i1;
        i = mod289(i);
        vec3 p = permute(permute(i.y + vec3(0.0, i1.y, 1.0)) + i.x + vec3(0.0, i1.x, 1.0));
        vec3 m = max(0.5 - vec3(dot(x0, x0), dot(x12.xy, x12.xy), dot(x12.zw, x12.zw)), 0.0);
        m = m * m; m = m * m;
        vec3 x = 2.0 * fract(p * C.www) - 1.0;
        vec3 h = abs(x) - 0.5;
        vec3 ox = floor(x + 0.5);
        vec3 a0 = x - ox;
        m *= 1.79284291400159 - 0.85373472095314 * (a0 * a0 + h * h);
        vec3 g;
        g.x = a0.x * x0.x + h.x * x0.y;
        g.yz = a0.yz * x12.xz + h.yz * x12.yw;
        return 130.0 * dot(m, g);
      }
      float fbm(vec2 p) {
        float a = 0.5;
        float f = 1.0;
        float s = 0.0;
        for (int i = 0; i < 3; i++) {
          s += a * snoise(p * f);
          f *= 1.95;
          a *= 0.46;
        }
        return s;
      }
      float hash(vec2 p) {
        return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
      }

      void main() {
        vec2 uv = vUv;
        vec2 p = (uv - 0.5) * vec2(uAspect, 1.0) * 1.1;
        p.y += uScroll * 0.24;
        float t = uTime * 0.035;
        vec2 ptr = uPointer * 0.085;

        // Ember light gathers behind the player; the copy column stays dark.
        vec2 fA = uFocusA + vec2(uPointer.x * 0.02, uPointer.y * 0.015);
        vec2 fB = uFocusB + vec2(uPointer.x * 0.014, uPointer.y * 0.01);
        float focusA = smoothstep(0.88, 0.0, distance(uv * vec2(1.0, 1.22), fA * vec2(1.0, 1.22)));
        float focusB = smoothstep(0.72, 0.0, distance(uv * vec2(1.0, 1.5), fB * vec2(1.0, 1.5)));
        float copyDim = mix(0.09, 1.0, smoothstep(0.3, 0.64, uv.x + (uv.y - 0.5) * 0.07));

        vec2 q = vec2(
          fbm(p * 0.85 + vec2(0.0, t) + ptr),
          fbm(p * 0.85 + vec2(5.2, 1.3) - t * 0.7 + ptr)
        );
        vec2 r = vec2(
          fbm(p * 0.92 + 1.55 * q + vec2(1.7, 9.2) + t * 0.8),
          fbm(p * 0.92 + 1.55 * q + vec2(8.3, 2.8) - t * 0.6)
        );
        float f = fbm(p * 1.02 + 1.8 * r + t * 0.25);
        float warp = smoothstep(0.3, 0.86, f * 0.5 + 0.5);

        float silk = 1.0 - abs(snoise(p * 0.78 + 1.3 * r + vec2(t * 0.5, -t * 0.32)));
        silk = smoothstep(0.45, 1.0, silk);

        vec3 col = vec3(0.042, 0.038, 0.035);
        vec3 smoke = vec3(0.108, 0.078, 0.061);
        vec3 ember = vec3(0.58, 0.18, 0.095);
        vec3 hot = vec3(1.0, 0.5, 0.3);

        col = mix(col, smoke, warp * 0.48);
        float emberMask = smoothstep(0.42, 0.96, warp * 0.46 + (q.x * 0.5 + 0.5) * 0.34 + focusA * 0.44);
        col = mix(col, ember, emberMask * (0.025 + 0.46 * focusA + 0.26 * focusB));
        col += hot * silk * (0.012 + 0.17 * focusA * emberMask + 0.09 * focusB * emberMask);

        col *= copyDim * 0.94;
        vec2 vv = uv - 0.5;
        col *= 1.0 - dot(vv, vv) * 0.45;

        float g = hash(gl_FragCoord.xy + fract(uTime * 0.3) * 171.3) - 0.5;
        col += g * 0.011;
        col *= 0.45 + 0.55 * uIntro;
        gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
      }
    `,
  });

  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material);
  quad.frustumCulled = false;
  scene.add(quad);

  const pointer = { x: 0, y: 0, tx: 0, ty: 0 };
  window.addEventListener(
    'pointermove',
    (e) => {
      pointer.tx = (e.clientX / window.innerWidth) * 2 - 1;
      pointer.ty = 1 - (e.clientY / window.innerHeight) * 2;
    },
    { passive: true }
  );

  const STATIC_T = 14;
  const INTRO_MS = 1800;
  let introStart = null;
  let started = false;
  let rafId = null;
  let visible = true;
  const easeOutCubic = (t) => 1 - Math.pow(1 - t, 3);

  function scrollProgress() {
    const rect = hero.getBoundingClientRect();
    const h = rect.height || 1;
    return THREE.MathUtils.clamp(-rect.top / h, 0, 1);
  }

  function layout() {
    const w = hero.clientWidth || window.innerWidth;
    const h = hero.clientHeight || window.innerHeight;
    const aspect = w / h;
    // Soft gradients stay smooth at a capped pixel ratio and cost a fraction
    // of full-retina shading on large displays.
    const dpr = Math.min(window.devicePixelRatio || 1, aspect < 0.8 ? 1 : 1.5);
    renderer.setPixelRatio(dpr);
    renderer.setSize(w, h, false);
    uniforms.uAspect.value = aspect;
    const compact = w < 900 || aspect < 1;
    if (compact) {
      uniforms.uFocusA.value.set(0.56, 0.43);
      uniforms.uFocusB.value.set(0.58, 0.16);
    } else {
      uniforms.uFocusA.value.set(0.8, 0.74);
      uniforms.uFocusB.value.set(0.81, 0.14);
    }
    if (reduced) renderStatic();
  }

  function renderStatic() {
    pointer.x = pointer.tx = 0;
    pointer.y = pointer.ty = 0;
    uniforms.uTime.value = STATIC_T;
    uniforms.uIntro.value = 1;
    uniforms.uPointer.value.set(0, 0);
    uniforms.uScroll.value = 0;
    renderer.render(scene, camera);
  }

  function frame(now) {
    rafId = null;
    if (!visible || !started) return;
    if (introStart === null) introStart = now;
    const elapsed = (now - introStart) / 1000;
    const intro = reduced ? 1 : easeOutCubic(Math.min((now - introStart) / INTRO_MS, 1));

    pointer.x += (pointer.tx - pointer.x) * 0.045;
    pointer.y += (pointer.ty - pointer.y) * 0.045;
    uniforms.uTime.value = elapsed + STATIC_T;
    uniforms.uIntro.value = intro;
    uniforms.uPointer.value.set(pointer.x, pointer.y);
    uniforms.uScroll.value = scrollProgress();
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
    uniforms.uTime.value = STATIC_T;
    uniforms.uIntro.value = 0;
    uniforms.uPointer.value.set(0, 0);
    uniforms.uScroll.value = 0;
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
