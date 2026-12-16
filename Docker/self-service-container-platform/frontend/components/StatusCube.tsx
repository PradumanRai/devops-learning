"use client";
import { useEffect, useRef } from "react";
import * as THREE from "three";

const COLORS: Record<string, number> = { running: 0xff6a2b, deploying: 0xffc247, stopped: 0x7d7468, failed: 0xff3b5c };

/** A small rotating 3D container whose glow reflects the deployment status. */
export default function StatusCube({ status, size = 150 }: { status: string; size?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const colorRef = useRef(COLORS[status] ?? COLORS.stopped);
  const activeRef = useRef(status === "running" || status === "deploying");
  colorRef.current = COLORS[status] ?? COLORS.stopped;
  activeRef.current = status === "running" || status === "deploying";

  useEffect(() => {
    const el = ref.current!;
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); } catch { return; }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(size, size);
    el.appendChild(renderer.domElement);
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 50); camera.position.set(0, 0, 6.2);
    const g = new THREE.Group(); g.rotation.set(0.5, 0.6, 0); scene.add(g);

    const outer = new THREE.BoxGeometry(2.2, 1.5, 1.5);
    const edges = new THREE.LineSegments(new THREE.EdgesGeometry(outer), new THREE.LineBasicMaterial({ color: 0xffffff }));
    const shell = new THREE.Mesh(outer, new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.16 }));
    const core = new THREE.Mesh(new THREE.BoxGeometry(1.2, 0.7, 0.7), new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.9 }));
    // ribbed "container" lines
    const ribs = new THREE.Group();
    for (let i = -4; i <= 4; i++) {
      const p = [new THREE.Vector3(i * 0.25, -0.75, 0.751), new THREE.Vector3(i * 0.25, 0.75, 0.751)];
      ribs.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(p), new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.25 })));
    }
    g.add(shell, edges, core, ribs);

    const clock = new THREE.Clock(); let raf = 0;
    const loop = () => {
      const t = clock.getElapsedTime();
      const c = new THREE.Color(colorRef.current);
      (shell.material as THREE.MeshBasicMaterial).color.copy(c);
      (core.material as THREE.MeshBasicMaterial).color.copy(c);
      (edges.material as THREE.LineBasicMaterial).color.copy(c).lerp(new THREE.Color(0xffffff), 0.35);
      const pulse = activeRef.current ? 0.75 + Math.sin(t * 2.4) * 0.25 : 0.35;
      (core.material as THREE.MeshBasicMaterial).opacity = pulse;
      if (!reduce) { g.rotation.y = 0.6 + t * (activeRef.current ? 0.55 : 0.12); g.position.y = Math.sin(t * 1.3) * 0.08; }
      renderer.render(scene, camera);
      raf = requestAnimationFrame(loop);
    };
    loop();
    return () => {
      cancelAnimationFrame(raf);
      scene.traverse((o: any) => { o.geometry?.dispose?.(); o.material?.dispose?.(); });
      renderer.dispose(); renderer.domElement.remove();
    };
  }, [size]);

  return <div ref={ref} className={`status-cube is-${status}`} style={{ width: size, height: size }} aria-hidden="true" />;
}
