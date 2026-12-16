"use client";
import { useEffect, useRef } from "react";
import * as THREE from "three";

/* ---- tiny 3D value-noise, used to carve "continents" out of a dotted sphere ---- */
function hash(x: number, y: number, z: number) {
  const s = Math.sin(x * 127.1 + y * 311.7 + z * 74.7) * 43758.5453;
  return s - Math.floor(s);
}
function noise(x: number, y: number, z: number) {
  const xi = Math.floor(x), yi = Math.floor(y), zi = Math.floor(z);
  const xf = x - xi, yf = y - yi, zf = z - zi;
  const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf), w = zf * zf * (3 - 2 * zf);
  const l = (a: number, b: number, t: number) => a + (b - a) * t;
  const c = (dx: number, dy: number, dz: number) => hash(xi + dx, yi + dy, zi + dz);
  return l(
    l(l(c(0, 0, 0), c(1, 0, 0), u), l(c(0, 1, 0), c(1, 1, 0), u), v),
    l(l(c(0, 0, 1), c(1, 0, 1), u), l(c(0, 1, 1), c(1, 1, 1), u), v), w);
}
const fbm = (x: number, y: number, z: number) => noise(x, y, z) * 0.6 + noise(x * 2.1, y * 2.1, z * 2.1) * 0.3 + noise(x * 4.3, y * 4.3, z * 4.3) * 0.1;

function dotTexture() {
  const c = document.createElement("canvas"); c.width = c.height = 64;
  const g = c.getContext("2d")!;
  const grad = g.createRadialGradient(32, 32, 0, 32, 32, 30);
  grad.addColorStop(0, "#fff"); grad.addColorStop(0.45, "#fff"); grad.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grad; g.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(c);
}

/** Dotted globe with orange atmosphere and an orbiting ring of container cubes. */
export default function Scene3D({ className = "", cubes = 8 }: { className?: string; cubes?: number }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current!;
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" }); }
    catch { return; } // no WebGL: CSS glow fallback stays visible
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    el.appendChild(renderer.domElement);

    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 100);
    camera.position.set(0, 0.2, 7.2);
    const root = new THREE.Group(); scene.add(root);
    const globe = new THREE.Group(); root.add(globe);
    const R = 2;

    // occluder + atmosphere
    globe.add(new THREE.Mesh(new THREE.SphereGeometry(R * 0.985, 48, 48), new THREE.MeshBasicMaterial({ color: 0x0a0604 })));
    const atmosphere = new THREE.Mesh(new THREE.SphereGeometry(R * 1.16, 64, 64), new THREE.ShaderMaterial({
      transparent: true, side: THREE.BackSide, blending: THREE.AdditiveBlending, depthWrite: false,
      vertexShader: "varying vec3 n; void main(){ n = normalize(normalMatrix*normal); gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }",
      fragmentShader: "varying vec3 n; void main(){ float i = pow(0.72 - dot(n, vec3(0.,0.,1.)), 3.2); gl_FragColor = vec4(1.0,0.36,0.1,1.)*i*1.9; }",
    }));
    root.add(atmosphere);
    const rim = new THREE.Mesh(new THREE.SphereGeometry(R * 1.003, 64, 64), new THREE.ShaderMaterial({
      transparent: true, blending: THREE.AdditiveBlending, depthWrite: false,
      vertexShader: "varying vec3 n; void main(){ n = normalize(normalMatrix*normal); gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }",
      fragmentShader: "varying vec3 n; void main(){ float i = pow(1.0 - abs(dot(n, vec3(0.,0.,1.))), 2.6); gl_FragColor = vec4(1.0,0.45,0.15,1.)*i*0.9; }",
    }));
    globe.add(rim);

    // dotted continents (fibonacci sphere)
    const N = 14000, land: number[] = [], sea: number[] = [];
    const ga = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < N; i++) {
      const y = 1 - (i / (N - 1)) * 2, r = Math.sqrt(1 - y * y), th = ga * i;
      const x = Math.cos(th) * r, z = Math.sin(th) * r;
      const f = fbm(x * 1.7 + 3, y * 1.7 + 3, z * 1.7 + 3);
      (f > 0.485 ? land : i % 9 === 0 ? sea : null)?.push(x * R, y * R, z * R);
    }
    const tex = dotTexture();
    const mk = (pos: number[], size: number, color: number, opacity: number) => {
      const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      return new THREE.Points(g, new THREE.PointsMaterial({ size, color, map: tex, transparent: true, opacity, depthWrite: false, alphaTest: 0.05, sizeAttenuation: true }));
    };
    globe.add(mk(land, 0.046, 0xffb27a, 1), mk(sea, 0.02, 0x7a5040, 0.55));

    // orbit ring + container cubes
    const ring = new THREE.Group(); ring.rotation.set(1.15, 0.2, -0.35); root.add(ring);
    const pts = Array.from({ length: 129 }, (_, i) => new THREE.Vector3(Math.cos((i / 128) * Math.PI * 2) * 3.1, Math.sin((i / 128) * Math.PI * 2) * 3.1, 0));
    ring.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: 0xff6a2b, transparent: true, opacity: 0.35 })));
    const boxGeo = new THREE.BoxGeometry(0.34, 0.24, 0.24);
    const edgeGeo = new THREE.EdgesGeometry(boxGeo);
    const orbiters: THREE.Group[] = [];
    for (let i = 0; i < cubes; i++) {
      const g = new THREE.Group();
      g.add(new THREE.LineSegments(edgeGeo, new THREE.LineBasicMaterial({ color: 0xffa060 })));
      g.add(new THREE.Mesh(boxGeo, new THREE.MeshBasicMaterial({ color: 0xff5a1f, transparent: true, opacity: 0.22 })));
      g.userData.phase = (i / cubes) * Math.PI * 2;
      ring.add(g); orbiters.push(g);
    }

    // background sparks
    const sparks: number[] = [];
    for (let i = 0; i < 260; i++) {
      const rr = 5 + Math.random() * 6, a = Math.random() * 6.283, b = Math.acos(2 * Math.random() - 1);
      sparks.push(rr * Math.sin(b) * Math.cos(a), rr * Math.cos(b) * 0.7, rr * Math.sin(b) * Math.sin(a) - 2);
    }
    scene.add(mk(sparks, 0.035, 0xffffff, 0.35));

    const resize = () => {
      const w = el.clientWidth, h = el.clientHeight || 1;
      renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
      camera.position.z = w / h < 0.9 ? 9.4 : 7.2;
    };
    const ro = new ResizeObserver(resize); ro.observe(el); resize();

    const mouse = { x: 0, y: 0 };
    const onMove = (e: PointerEvent) => { const b = el.getBoundingClientRect(); mouse.x = ((e.clientX - b.left) / b.width - 0.5) * 2; mouse.y = ((e.clientY - b.top) / b.height - 0.5) * 2; };
    window.addEventListener("pointermove", onMove);

    const clock = new THREE.Clock(); let raf = 0;
    const loop = () => {
      const dt = clock.getDelta(), t = clock.elapsedTime;
      if (!reduce) {
        globe.rotation.y += dt * 0.11;
        orbiters.forEach((o, i) => {
          const a = o.userData.phase + t * 0.22;
          o.position.set(Math.cos(a) * 3.1, Math.sin(a) * 3.1, 0);
          o.rotation.set(t * 0.6 + i, t * 0.4, 0);
        });
        root.rotation.x += (mouse.y * 0.18 - root.rotation.x) * 0.04;
        root.rotation.y += (mouse.x * 0.25 - root.rotation.y) * 0.04;
      }
      renderer.render(scene, camera);
      raf = requestAnimationFrame(loop);
    };
    loop();

    return () => {
      cancelAnimationFrame(raf); ro.disconnect(); window.removeEventListener("pointermove", onMove);
      scene.traverse((o: any) => { o.geometry?.dispose?.(); const m = o.material; (Array.isArray(m) ? m : m ? [m] : []).forEach((x: any) => x.dispose?.()); });
      tex.dispose(); renderer.dispose(); renderer.domElement.remove();
    };
  }, [cubes]);

  return <div ref={ref} className={`scene3d ${className}`} aria-hidden="true" />;
}
