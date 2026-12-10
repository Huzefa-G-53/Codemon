"use client";

import { useEffect, useRef, useState } from "react";
import type * as ThreeTypes from "three";

export interface CodeStreamSpec {
  id: string;
  label: string;
  file: string;
  lines: string[];
  stdout: string;
}

export interface ScrollStateRef {
  progress: number;
  slideX: number;
  rotY: number;
  hingeDeltaRad: number;
}

interface LaptopCanvas3DProps {
  stream: CodeStreamSpec;
  lidShieldOn: boolean;
  hingeOpen: boolean;
  spinNonce: number;
  prefersReducedMotion: boolean;
  isTouchDevice: boolean;
  scrollStateRef: React.MutableRefObject<ScrollStateRef>;
  onToggleShield: () => void;
}

interface KeycapEntry {
  mesh: ThreeTypes.Mesh;
  baseY: number;
  press: number;
  isAccentCap: boolean;
}

function createRoundedRectShape(
  w: number,
  h: number,
  r: number,
  THREE: typeof ThreeTypes,
): ThreeTypes.Shape {
  const s = new THREE.Shape();
  const x = -w / 2;
  const y = -h / 2;
  const rad = Math.min(r, w / 2, h / 2);
  s.moveTo(x + rad, y);
  s.lineTo(x + w - rad, y);
  s.quadraticCurveTo(x + w, y, x + w, y + rad);
  s.lineTo(x + w, y + h - rad);
  s.quadraticCurveTo(x + w, y + h, x + w - rad, y + h);
  s.lineTo(x + rad, y + h);
  s.quadraticCurveTo(x, y + h, x, y + h - rad);
  s.lineTo(x, y + rad);
  s.quadraticCurveTo(x, y, x + rad, y);
  return s;
}

function createStudioEnvironment(
  renderer: ThreeTypes.WebGLRenderer,
  isDark: boolean,
  THREE: typeof ThreeTypes,
): ThreeTypes.Texture {
  const pmrem = new THREE.PMREMGenerator(renderer);
  pmrem.compileEquirectangularShader();

  const envScene = new THREE.Scene();
  envScene.background = new THREE.Color(isDark ? 0x0b0b0c : 0xe9e7df);

  // Soft overhead studio softbox strip
  const topPanel = new THREE.Mesh(
    new THREE.PlaneGeometry(14, 6),
    new THREE.MeshBasicMaterial({
      color: isDark ? 0xffffff : 0xffffff,
      side: THREE.DoubleSide,
    }),
  );
  topPanel.position.set(0, 7, 1);
  topPanel.rotation.x = Math.PI / 2;
  envScene.add(topPanel);

  // Cool left rim light panel
  const leftPanel = new THREE.Mesh(
    new THREE.PlaneGeometry(7, 8),
    new THREE.MeshBasicMaterial({
      color: isDark ? 0xeef0f6 : 0xf7f6f1,
      side: THREE.DoubleSide,
    }),
  );
  leftPanel.position.set(-7, 2.5, 2.5);
  leftPanel.rotation.y = Math.PI / 2.2;
  envScene.add(leftPanel);

  // Subtle Signal Vermilion warm right accent kicker
  const rightPanel = new THREE.Mesh(
    new THREE.PlaneGeometry(6, 7),
    new THREE.MeshBasicMaterial({
      color: isDark ? 0xff9470 : 0xf4c4b4,
      side: THREE.DoubleSide,
    }),
  );
  rightPanel.position.set(7.5, 1.8, -1.5);
  rightPanel.rotation.y = -Math.PI / 2.1;
  envScene.add(rightPanel);

  // Crisp front low fill strip for bezel/keycap specular edges
  const frontPanel = new THREE.Mesh(
    new THREE.PlaneGeometry(10, 3),
    new THREE.MeshBasicMaterial({
      color: isDark ? 0x9ea0a8 : 0xe5e3dc,
      side: THREE.DoubleSide,
    }),
  );
  frontPanel.position.set(0, 1.5, 8);
  envScene.add(frontPanel);

  const renderTarget = pmrem.fromScene(envScene, 0.035);
  pmrem.dispose();
  return renderTarget.texture;
}

function drawBackShellTexture(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  isDark: boolean,
) {
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = isDark ? "#171719" : "#d8d6ce";
  ctx.fillRect(0, 0, w, h);

  // Micro anodized grain lines
  ctx.strokeStyle = isDark ? "rgba(255,255,255,0.024)" : "rgba(17,17,16,0.03)";
  ctx.lineWidth = 1;
  for (let y = 0; y < h; y += 6) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
    ctx.stroke();
  }

  // Outer perimeter calibration hairline
  ctx.strokeStyle = isDark ? "rgba(255,255,255,0.08)" : "rgba(17,17,16,0.10)";
  ctx.lineWidth = 2;
  ctx.strokeRect(48, 48, w - 96, h - 96);

  // Signal Vermilion precision indicator bar
  const accent = isDark ? "#E24D28" : "#C93E1B";
  ctx.fillStyle = accent;
  ctx.fillRect(w / 2 - 42, h * 0.43 - 34, 84, 5);

  // Inlaid CODEMON wordmark
  ctx.fillStyle = isDark ? "#f4f3ee" : "#141413";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = '600 68px "Schibsted Grotesk", -apple-system, BlinkMacSystemFont, sans-serif';
  ctx.fillText("CODEMON", w / 2, h * 0.485);

  ctx.fillStyle = isDark ? "rgba(244,243,238,0.68)" : "rgba(20,20,19,0.68)";
  ctx.font = '500 26px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.fillText("COGNITIVE INSTRUMENT  //  REV 04", w / 2, h * 0.585);
}

function drawShieldTexture(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  isDark: boolean,
) {
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = isDark ? "#1a1a1d" : "#dedcd4";
  ctx.fillRect(0, 0, w, h);

  // Subtle horizontal CNC milling slats
  ctx.strokeStyle = isDark ? "rgba(255,255,255,0.035)" : "rgba(17,17,16,0.045)";
  ctx.lineWidth = 1;
  for (let y = 24; y < h; y += 16) {
    ctx.beginPath();
    ctx.moveTo(40, y);
    ctx.lineTo(w - 40, y);
    ctx.stroke();
  }

  // Side rail hairline guides
  ctx.strokeStyle = isDark ? "rgba(255,255,255,0.1)" : "rgba(17,17,16,0.12)";
  ctx.lineWidth = 2;
  ctx.strokeRect(24, 24, w - 48, h - 48);

  const accent = isDark ? "#E24D28" : "#C93E1B";

  // Top telemetry bar
  ctx.fillStyle = isDark ? "rgba(244,243,238,0.68)" : "rgba(20,20,19,0.68)";
  ctx.font = '500 23px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.textAlign = "left";
  ctx.fillText("CODEMON // PRIVACY SHUTTER", 56, 68);

  ctx.fillStyle = accent;
  ctx.fillRect(w - 136, 56, 80, 6);

  // Center etched prompt
  ctx.textAlign = "center";
  ctx.fillStyle = isDark ? "#f5f4ef" : "#141413";
  ctx.font = '500 48px "Schibsted Grotesk", -apple-system, BlinkMacSystemFont, sans-serif';
  ctx.fillText("Slide Lid Off to Resume", w / 2, h / 2 - 10);

  ctx.fillStyle = isDark ? "rgba(244,243,238,0.66)" : "rgba(20,20,19,0.64)";
  ctx.font = '500 24px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.fillText("SANDBOX EXECUTION PAUSED · CLICK TO OPEN", w / 2, h / 2 + 44);

  // Bottom handle grip bar
  ctx.fillStyle = accent;
  ctx.fillRect(w / 2 - 72, h - 48, 144, 5);
}

function drawCodeSegment(
  ctx: CanvasRenderingContext2D,
  line: string,
  xStart: number,
  y: number,
  accentColor: string,
) {
  const tokenRegex =
    /(\b(?:int|const|vector|for|if|return|def|len|while|else|true|false)\b|\/\/.*$|"[^"]*"|\b\d+\b|[{}()[\].,:;<>+\-=&*?]+|\s+|[^\s{}()[\].,:;<>+\-=&*?"]+)/g;
  const tokens = line.match(tokenRegex) ?? [line];
  let x = xStart;

  for (const tok of tokens) {
    if (/^\s+$/.test(tok)) {
      x += ctx.measureText(tok).width;
      continue;
    }
    if (/^(int|const|vector|for|if|return|def|while|else|true|false)$/.test(tok)) {
      ctx.fillStyle = accentColor;
    } else if (/^(".*"|\d+)$/.test(tok)) {
      ctx.fillStyle = "#e6b89c";
    } else if (/^[{}()[\].,:;<>+\-=&*?]+$/.test(tok)) {
      ctx.fillStyle = "#98968f";
    } else {
      ctx.fillStyle = "#f4f3ee";
    }
    ctx.fillText(tok, x, y);
    x += ctx.measureText(tok).width;
  }
  return x;
}

function drawScreenTexture(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  stream: CodeStreamSpec,
  charCount: number,
  cursorOn: boolean,
  isDark: boolean,
  hingeOpen: boolean,
) {
  const accent = isDark ? "#E24D28" : "#E24D28";
  ctx.clearRect(0, 0, w, h);

  // Deep obsidian OLED screen backing (consistent sharp contrast in both themes)
  ctx.fillStyle = "#0b0b0d";
  ctx.fillRect(0, 0, w, h);

  // Top Header Strip
  ctx.fillStyle = "#121215";
  ctx.fillRect(0, 0, w, 74);
  ctx.fillStyle = "rgba(255,255,255,0.10)";
  ctx.fillRect(0, 73, w, 1.5);

  // Accent live status dot
  ctx.fillStyle = accent;
  ctx.beginPath();
  ctx.arc(42, 37, 6.5, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = "#f4f3ee";
  ctx.font = '500 27px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.textBaseline = "middle";
  ctx.textAlign = "left";
  ctx.fillText(`${stream.file}  ·  ${stream.label}`, 66, 42);

  ctx.textAlign = "right";
  ctx.fillStyle = "rgba(244,243,238,0.72)";
  ctx.font = '500 23px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.fillText(hingeOpen ? "SANDBOX · LIVE" : "STANDBY", w - 36, 42);

  // Compute typed slice
  const fullProgram = stream.lines.join("\n");
  const clamped = Math.min(charCount, fullProgram.length);
  const executionReady = clamped >= fullProgram.length;
  const typedLines = fullProgram.slice(0, clamped).split("\n");

  const startY = 142;
  const rowH = 62;
  ctx.font = '500 32px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.textAlign = "left";

  for (let i = 0; i < typedLines.length; i++) {
    const rowY = startY + i * rowH;
    const isCurrent = i === typedLines.length - 1;

    if (isCurrent && !executionReady) {
      ctx.fillStyle = "rgba(255,255,255,0.055)";
      ctx.fillRect(22, rowY - rowH / 2 + 3, w - 44, rowH - 4);
      ctx.fillStyle = accent;
      ctx.fillRect(22, rowY - rowH / 2 + 3, 5, rowH - 4);
    }

    // Line number
    ctx.fillStyle = "rgba(244,243,238,0.44)";
    ctx.textAlign = "right";
    ctx.fillText(String(i + 1), 68, rowY);

    // Syntax colored text
    ctx.textAlign = "left";
    const endX = drawCodeSegment(ctx, typedLines[i] ?? "", 94, rowY, accent);

    if (isCurrent && cursorOn) {
      ctx.fillStyle = accent;
      ctx.fillRect(endX + 4, rowY - 17, 15, 34);
    }
  }

  // Bottom Execution Bar
  ctx.fillStyle = "#101012";
  ctx.fillRect(0, h - 102, w, 102);
  ctx.fillStyle = "rgba(255,255,255,0.12)";
  ctx.fillRect(0, h - 102, w, 1.5);

  // Thin progress bar along bottom divider
  const progressRatio = fullProgram.length > 0 ? clamped / fullProgram.length : 1;
  ctx.fillStyle = accent;
  ctx.fillRect(0, h - 102, w * progressRatio, 3);

  ctx.font = '500 26px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.textAlign = "left";
  ctx.fillStyle = executionReady ? accent : "rgba(244,243,238,0.78)";
  ctx.fillText(
    executionReady ? `> ${stream.stdout}` : "> typing execution buffer...",
    36,
    h - 51,
  );

  ctx.textAlign = "right";
  ctx.fillStyle = "rgba(244,243,238,0.56)";
  ctx.fillText("DRAG TO ORBIT", w - 36, h - 51);
}

export function LaptopCanvas3D({
  stream,
  lidShieldOn,
  hingeOpen,
  spinNonce,
  prefersReducedMotion,
  isTouchDevice,
  scrollStateRef,
  onToggleShield,
}: LaptopCanvas3DProps) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const [webglReady, setWebglReady] = useState(false);
  const [webglFailed, setWebglFailed] = useState(false);
  const [dragging, setDragging] = useState(false);

  // Sync latest React props into mutable refs so WebGL RAF loop runs with 0 React re-renders
  const propsRef = useRef({
    stream,
    lidShieldOn,
    hingeOpen,
    prefersReducedMotion,
    isTouchDevice,
    onToggleShield,
  });

  useEffect(() => {
    propsRef.current = {
      stream,
      lidShieldOn,
      hingeOpen,
      prefersReducedMotion,
      isTouchDevice,
      onToggleShield,
    };
  }, [stream, lidShieldOn, hingeOpen, prefersReducedMotion, isTouchDevice, onToggleShield]);

  // Dynamic spin target offset updated smoothly whenever Spin 360° is clicked
  const spinOffsetRef = useRef(0);
  const prevSpinNonceRef = useRef(spinNonce);
  useEffect(() => {
    if (spinNonce !== prevSpinNonceRef.current) {
      prevSpinNonceRef.current = spinNonce;
      spinOffsetRef.current += Math.PI * 2;
    }
  }, [spinNonce]);

  // Reset typing cursor smoothly when active code stream changes
  const streamResetFlagRef = useRef(false);
  useEffect(() => {
    streamResetFlagRef.current = true;
  }, [stream.id]);

  useEffect(() => {
    const container = hostRef.current;
    if (!container) return;

    let cancelled = false;
    let rafId = 0;
    let resizeObserver: ResizeObserver | null = null;
    let visibilityObserver: IntersectionObserver | null = null;
    let themeObserver: MutationObserver | null = null;
    let cleanupEvents: (() => void) | null = null;
    let cleanupThree: (() => void) | null = null;

    async function init() {
      let THREE: typeof ThreeTypes;
      try {
        THREE = await import("three");
      } catch {
        if (!cancelled) setWebglFailed(true);
        return;
      }
      if (cancelled || !container) return;

      let renderer: ThreeTypes.WebGLRenderer;
      try {
        renderer = new THREE.WebGLRenderer({
          antialias: true,
          alpha: true,
          powerPreference: "high-performance",
        });
      } catch {
        if (!cancelled) setWebglFailed(true);
        return;
      }

      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.08;
      renderer.localClippingEnabled = true;
      renderer.outputColorSpace = THREE.SRGBColorSpace;

      const canvas = renderer.domElement;
      canvas.style.width = "100%";
      canvas.style.height = "100%";
      canvas.style.display = "block";
      canvas.style.touchAction = "pan-y";
      container.innerHTML = "";
      container.appendChild(canvas);

      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(31, 1, 0.1, 100);
      camera.position.set(0, 1.38, 6.2);
      camera.lookAt(0, 0.42, 0);

      const getIsDark = () =>
        document.documentElement.getAttribute("data-theme") !== "light";

      let isDark = getIsDark();
      let envTexture = createStudioEnvironment(renderer, isDark, THREE);
      scene.environment = envTexture;

      // Studio directional + fill lights
      const keyLight = new THREE.DirectionalLight(0xffffff, 2.2);
      keyLight.position.set(3.8, 6.2, 5.2);
      scene.add(keyLight);

      const rimLight = new THREE.DirectionalLight(0xf6d5c9, 1.25);
      rimLight.position.set(-4.5, 3.6, -4.0);
      scene.add(rimLight);

      const hemiLight = new THREE.HemisphereLight(0xf5f4ef, 0x161618, 0.72);
      scene.add(hemiLight);

      // Materials keyed by theme (Gunmetal Titanium in dark mode, Bead-Blasted Silver in light mode)
      const aluminumMat = new THREE.MeshStandardMaterial({
        color: isDark ? 0x34353a : 0xd5d3cb,
        metalness: isDark ? 0.84 : 0.76,
        roughness: isDark ? 0.24 : 0.3,
      });

      const darkTrimMat = new THREE.MeshStandardMaterial({
        color: isDark ? 0x161619 : 0x262624,
        metalness: 0.65,
        roughness: 0.38,
      });

      const keycapMat = new THREE.MeshStandardMaterial({
        color: isDark ? 0x1a1b1f : 0x242422,
        metalness: 0.25,
        roughness: 0.56,
      });

      const accentMat = new THREE.MeshStandardMaterial({
        color: isDark ? 0xe24d28 : 0xc93e1b,
        emissive: new THREE.Color(isDark ? 0xe24d28 : 0xc93e1b),
        emissiveIntensity: 0.28,
        metalness: 0.3,
        roughness: 0.35,
      });

      const bezelGlassMat = new THREE.MeshPhysicalMaterial({
        color: 0x09090b,
        metalness: 0.1,
        roughness: 0.12,
        clearcoat: 0.9,
        clearcoatRoughness: 0.08,
      });

      const trackpadMat = new THREE.MeshPhysicalMaterial({
        color: isDark ? 0x26272b : 0xcbc9c0,
        metalness: 0.35,
        roughness: 0.2,
        clearcoat: 0.5,
      });

      // Dynamic Canvas Textures
      const screenCanvas = document.createElement("canvas");
      screenCanvas.width = 1280;
      screenCanvas.height = 800;
      const screenCtx = screenCanvas.getContext("2d")!;
      const screenTexture = new THREE.CanvasTexture(screenCanvas);
      screenTexture.colorSpace = THREE.SRGBColorSpace;
      screenTexture.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());

      const screenMat = new THREE.MeshBasicMaterial({
        map: screenTexture,
      });

      const backCanvas = document.createElement("canvas");
      backCanvas.width = 1024;
      backCanvas.height = 660;
      const backCtx = backCanvas.getContext("2d")!;
      drawBackShellTexture(backCtx, backCanvas.width, backCanvas.height, isDark);
      const backTexture = new THREE.CanvasTexture(backCanvas);
      backTexture.colorSpace = THREE.SRGBColorSpace;
      backTexture.anisotropy = 4;

      const backPlateMat = new THREE.MeshStandardMaterial({
        map: backTexture,
        metalness: isDark ? 0.72 : 0.6,
        roughness: isDark ? 0.34 : 0.36,
      });

      const shieldCanvas = document.createElement("canvas");
      shieldCanvas.width = 1200;
      shieldCanvas.height = 750;
      const shieldCtx = shieldCanvas.getContext("2d")!;
      drawShieldTexture(shieldCtx, shieldCanvas.width, shieldCanvas.height, isDark);
      const shieldTexture = new THREE.CanvasTexture(shieldCanvas);
      shieldTexture.colorSpace = THREE.SRGBColorSpace;
      shieldTexture.anisotropy = 4;

      // World-space clipping planes keeping the sliding shield bounded strictly to the screen aperture
      const topClipPlane = new THREE.Plane(new THREE.Vector3(0, -1, 0), 10);
      const bottomClipPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 10);

      const shieldMat = new THREE.MeshStandardMaterial({
        map: shieldTexture,
        metalness: isDark ? 0.64 : 0.48,
        roughness: 0.34,
        clippingPlanes: [topClipPlane, bottomClipPlane],
        clipShadows: true,
      });

      // Soft contact shadow under the laptop
      const shadowCanvas = document.createElement("canvas");
      shadowCanvas.width = 512;
      shadowCanvas.height = 512;
      const sCtx = shadowCanvas.getContext("2d")!;
      const grad = sCtx.createRadialGradient(256, 256, 32, 256, 256, 240);
      grad.addColorStop(0, "rgba(0,0,0,0.42)");
      grad.addColorStop(0.55, "rgba(0,0,0,0.18)");
      grad.addColorStop(1, "rgba(0,0,0,0)");
      sCtx.fillStyle = grad;
      sCtx.fillRect(0, 0, 512, 512);
      const shadowTex = new THREE.CanvasTexture(shadowCanvas);
      const shadowPlane = new THREE.Mesh(
        new THREE.PlaneGeometry(4.6, 3.3),
        new THREE.MeshBasicMaterial({
          map: shadowTex,
          transparent: true,
          opacity: isDark ? 0.7 : 0.35,
          depthWrite: false,
        }),
      );
      shadowPlane.rotation.x = -Math.PI / 2;
      shadowPlane.position.set(0, -0.78, 0);
      scene.add(shadowPlane);

      // Laptop Master Root Group (receives orbit, float, scroll shift)
      const laptopRoot = new THREE.Group();
      laptopRoot.position.set(0, -0.18, 0.08);
      scene.add(laptopRoot);

      // Dimensions
      const W = 3.16;
      const D = 2.12;
      const baseThickness = 0.072;

      // 1. Machined Unibody Base Chassis
      const baseGroup = new THREE.Group();
      laptopRoot.add(baseGroup);

      const baseShape = createRoundedRectShape(W, D, 0.11, THREE);
      const baseGeo = new THREE.ExtrudeGeometry(baseShape, {
        depth: baseThickness,
        bevelEnabled: true,
        bevelSegments: 4,
        steps: 1,
        bevelSize: 0.016,
        bevelThickness: 0.015,
      });
      baseGeo.center();
      const baseMesh = new THREE.Mesh(baseGeo, aluminumMat);
      baseMesh.rotation.x = -Math.PI / 2;
      baseGroup.add(baseMesh);

      // Base top deck surface height: (baseThickness + 2 * bevelThickness) / 2 ≈ 0.051
      const deckY = 0.051;

      // Subtle machined thumb-opening scoop on front lip
      const scoopMesh = new THREE.Mesh(
        new THREE.BoxGeometry(0.54, 0.016, 0.05),
        darkTrimMat,
      );
      scoopMesh.position.set(0, deckY - 0.008, D / 2 - 0.01);
      baseGroup.add(scoopMesh);

      // Side CNC Port Slots (Left: 2x Thunderbolt/USB-C, Right: HDMI + USB-C)
      const portGeo = new THREE.BoxGeometry(0.014, 0.022, 0.11);
      const portPositions: Array<[number, number, number]> = [
        [-W / 2 - 0.008, 0, -0.44],
        [-W / 2 - 0.008, 0, -0.26],
        [W / 2 + 0.008, 0, -0.36],
        [W / 2 + 0.008, 0, -0.16],
      ];
      for (const [px, py, pz] of portPositions) {
        const port = new THREE.Mesh(portGeo, darkTrimMat);
        port.position.set(px, py, pz);
        baseGroup.add(port);
      }

      // Recessed Keyboard Well
      const wellMesh = new THREE.Mesh(
        new THREE.BoxGeometry(2.68, 0.012, 0.98),
        darkTrimMat,
      );
      wellMesh.position.set(0, deckY - 0.001, -0.32);
      baseGroup.add(wellMesh);

      // Sculpted Individual Keycaps (5 ANSI-like rows)
      const keycaps: KeycapEntry[] = [];
      const rowUnitCounts: Array<number[]> = [
        [1.3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1.5], // Fn / Num bar
        [1.4, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1.4], // QWERTY
        [1.7, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2.1],     // ASDF + Enter
        [2.1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2.7],        // ZXCV + Shifts
        [1.2, 1.2, 1.4, 6.2, 1.4, 1.2, 2.2],             // Modifiers + Spacebar
      ];

      const totalKeySpanX = 2.54;
      const keyGap = 0.024;
      const rowDepth = 0.156;
      const rowStepZ = 0.184;
      const firstRowZ = -0.69;

      rowUnitCounts.forEach((units, rIdx) => {
        const totalUnits = units.reduce((a, b) => a + b, 0);
        const totalGaps = (units.length - 1) * keyGap;
        const unitWidth = (totalKeySpanX - totalGaps) / totalUnits;
        let cursorX = -totalKeySpanX / 2;

        units.forEach((u, cIdx) => {
          const kw = u * unitWidth;
          const isAccentCap =
            (rIdx === 0 && cIdx === 0) || (rIdx === 2 && cIdx === units.length - 1);
          const capMat = keycapMat.clone();
          const capGeo = new THREE.BoxGeometry(kw, 0.022, rowDepth);
          const mesh = new THREE.Mesh(capGeo, capMat);
          const baseY = deckY + 0.009;
          mesh.position.set(cursorX + kw / 2, baseY, firstRowZ + rIdx * rowStepZ);
          baseGroup.add(mesh);

          if (isAccentCap) {
            const led = new THREE.Mesh(
              new THREE.BoxGeometry(kw * 0.42, 0.004, 0.016),
              accentMat,
            );
            led.position.set(0, 0.0115, 0);
            mesh.add(led);
          }

          keycaps.push({ mesh, baseY, press: 0, isAccentCap });
          cursorX += kw + keyGap;
        });
      });

      // Flush Glass Trackpad + micro Signal Vermilion force-touch indicator
      const trackpadBorder = new THREE.Mesh(
        new THREE.BoxGeometry(1.16, 0.004, 0.72),
        darkTrimMat,
      );
      trackpadBorder.position.set(0, deckY + 0.001, 0.56);
      baseGroup.add(trackpadBorder);

      const trackpadGlass = new THREE.Mesh(
        new THREE.BoxGeometry(1.13, 0.006, 0.69),
        trackpadMat,
      );
      trackpadGlass.position.set(0, deckY + 0.002, 0.56);
      baseGroup.add(trackpadGlass);

      const trackpadTick = new THREE.Mesh(
        new THREE.BoxGeometry(0.14, 0.002, 0.012),
        accentMat,
      );
      trackpadTick.position.set(0, deckY + 0.006, 0.875);
      baseGroup.add(trackpadTick);

      // Precision Barrel Hinge linking base and lid
      const hingeBar = new THREE.Mesh(
        new THREE.CylinderGeometry(0.036, 0.036, 2.26, 24),
        darkTrimMat,
      );
      hingeBar.rotation.z = Math.PI / 2;
      hingeBar.position.set(0, deckY + 0.012, -D / 2 + 0.04);
      baseGroup.add(hingeBar);

      // 2. Articulated Display Lid Clamshell
      const hingeGroup = new THREE.Group();
      hingeGroup.position.set(0, deckY + 0.012, -D / 2 + 0.04);
      laptopRoot.add(hingeGroup);

      const lidH = 2.02;
      const lidDepth = 0.036;
      const lidShape = createRoundedRectShape(W, lidH, 0.11, THREE);
      const lidGeo = new THREE.ExtrudeGeometry(lidShape, {
        depth: lidDepth,
        bevelEnabled: true,
        bevelSegments: 4,
        steps: 1,
        bevelSize: 0.014,
        bevelThickness: 0.012,
      });
      lidGeo.center();
      const lidCenterY = lidH / 2 + 0.015;

      const lidShell = new THREE.Mesh(lidGeo, aluminumMat);
      lidShell.position.set(0, lidCenterY, 0);
      hingeGroup.add(lidShell);

      // Rear engraved nameplate panel (visible when closed or rotated 360°)
      const backPlate = new THREE.Mesh(
        new THREE.PlaneGeometry(W - 0.14, lidH - 0.14),
        backPlateMat,
      );
      backPlate.rotation.y = Math.PI;
      backPlate.position.set(0, lidCenterY, -lidDepth / 2 - 0.014);
      hingeGroup.add(backPlate);

      // Dark Glass Front Bezel
      const bezelW = W - 0.08;
      const bezelH = lidH - 0.08;
      const bezelMesh = new THREE.Mesh(
        new THREE.PlaneGeometry(bezelW, bezelH),
        bezelGlassMat,
      );
      bezelMesh.position.set(0, lidCenterY, lidDepth / 2 + 0.014);
      hingeGroup.add(bezelMesh);

      // Camera Lens Dot + Recording Indicator LED
      const camDot = new THREE.Mesh(
        new THREE.CylinderGeometry(0.016, 0.016, 0.004, 16),
        darkTrimMat,
      );
      camDot.rotation.x = Math.PI / 2;
      camDot.position.set(0, lidCenterY + bezelH / 2 - 0.045, lidDepth / 2 + 0.016);
      hingeGroup.add(camDot);

      // OLED Active Code Display Surface
      const screenW = W - 0.22;
      const screenH = lidH - 0.22;
      const screenMesh = new THREE.Mesh(
        new THREE.PlaneGeometry(screenW, screenH),
        screenMat,
      );
      screenMesh.position.set(0, lidCenterY - 0.008, lidDepth / 2 + 0.017);
      hingeGroup.add(screenMesh);

      // Machined Left & Right Guide Rails for the Sliding Lid Shield
      const railGeo = new THREE.BoxGeometry(0.022, screenH + 0.02, 0.018);
      const leftRail = new THREE.Mesh(railGeo, darkTrimMat);
      leftRail.position.set(-screenW / 2 - 0.012, lidCenterY - 0.008, lidDepth / 2 + 0.024);
      hingeGroup.add(leftRail);

      const rightRail = new THREE.Mesh(railGeo, darkTrimMat);
      rightRail.position.set(screenW / 2 + 0.012, lidCenterY - 0.008, lidDepth / 2 + 0.024);
      hingeGroup.add(rightRail);

      // Physical Sliding Aluminum Lid Shield (clipped neatly to screen aperture bounds!)
      const shieldMesh = new THREE.Mesh(
        new THREE.BoxGeometry(screenW, screenH, 0.012),
        shieldMat,
      );
      const screenCenterY = lidCenterY - 0.008;
      shieldMesh.position.set(0, screenCenterY + screenH, lidDepth / 2 + 0.026);
      hingeGroup.add(shieldMesh);

      // Accented lower grip rail on the sliding shield
      const shieldGrip = new THREE.Mesh(
        new THREE.BoxGeometry(0.66, 0.022, 0.016),
        accentMat,
      );
      shieldGrip.position.set(0, -screenH / 2 + 0.028, 0.004);
      shieldMesh.add(shieldGrip);

      // Clipping planes defined in hingeGroup local coordinates
      const localTopPlane = new THREE.Plane(
        new THREE.Vector3(0, -1, 0),
        screenCenterY + screenH / 2 + 0.002,
      );
      const localBottomPlane = new THREE.Plane(
        new THREE.Vector3(0, 1, 0),
        -(screenCenterY - screenH / 2 - 0.002),
      );

      // Initial screen paint
      const initialProgram = propsRef.current.stream.lines.join("\n");
      drawScreenTexture(
        screenCtx,
        screenCanvas.width,
        screenCanvas.height,
        propsRef.current.stream,
        propsRef.current.prefersReducedMotion ? initialProgram.length : 0,
        true,
        isDark,
        propsRef.current.hingeOpen,
      );
      screenTexture.needsUpdate = true;

      // Resize Handling
      const updateSize = () => {
        if (!container) return;
        const rect = container.getBoundingClientRect();
        const w = Math.max(200, Math.round(rect.width));
        const h = Math.max(200, Math.round(rect.height));
        renderer.setSize(w, h, false);
        camera.aspect = w / h;
        // Pull camera back gently on narrow viewports so chassis stays framed cleanly
        camera.position.z = w < 380 ? 6.85 : 5.95;
        camera.updateProjectionMatrix();
      };
      updateSize();
      resizeObserver = new ResizeObserver(updateSize);
      resizeObserver.observe(container);

      // Theme Change Listener (dark Space-Black ↔ light Bead-Blasted Silver)
      themeObserver = new MutationObserver(() => {
        const nextDark = getIsDark();
        if (nextDark === isDark) return;
        isDark = nextDark;

        const nextEnv = createStudioEnvironment(renderer, isDark, THREE);
        envTexture.dispose();
        envTexture = nextEnv;
        scene.environment = envTexture;

        aluminumMat.color.setHex(isDark ? 0x34353a : 0xd5d3cb);
        aluminumMat.metalness = isDark ? 0.84 : 0.76;
        aluminumMat.roughness = isDark ? 0.24 : 0.3;

        darkTrimMat.color.setHex(isDark ? 0x161619 : 0x262624);
        trackpadMat.color.setHex(isDark ? 0x26272b : 0xcbc9c0);

        const accHex = isDark ? 0xe24d28 : 0xc93e1b;
        accentMat.color.setHex(accHex);
        accentMat.emissive.setHex(accHex);
        (shadowPlane.material as ThreeTypes.MeshBasicMaterial).opacity = isDark
          ? 0.7
          : 0.34;

        for (const k of keycaps) {
          (k.mesh.material as ThreeTypes.MeshStandardMaterial).color.setHex(
            isDark ? 0x1a1b1f : 0x242422,
          );
        }

        drawBackShellTexture(backCtx, backCanvas.width, backCanvas.height, isDark);
        backTexture.needsUpdate = true;

        drawShieldTexture(shieldCtx, shieldCanvas.width, shieldCanvas.height, isDark);
        shieldTexture.needsUpdate = true;
      });
      themeObserver.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ["data-theme"],
      });

      // Drag-to-Orbit + Inertial Momentum + Click Screen to Slide Lid
      let manualRx = 0;
      let manualRy = 0;
      let velRx = 0;
      let velRy = 0;
      let pointerParallaxX = 0;
      let pointerParallaxY = 0;
      let dragState: {
        active: boolean;
        startX: number;
        startY: number;
        lastX: number;
        lastY: number;
        moved: number;
      } | null = null;

      const onPointerDown = (e: PointerEvent) => {
        if (e.button !== 0 && e.pointerType === "mouse") return;
        dragState = {
          active: true,
          startX: e.clientX,
          startY: e.clientY,
          lastX: e.clientX,
          lastY: e.clientY,
          moved: 0,
        };
        velRx = 0;
        velRy = 0;
        setDragging(true);
        try {
          canvas.setPointerCapture(e.pointerId);
        } catch {
          // ignore if synthetic
        }
      };

      const onPointerMove = (e: PointerEvent) => {
        if (dragState?.active) {
          const dx = e.clientX - dragState.lastX;
          const dy = e.clientY - dragState.lastY;
          dragState.lastX = e.clientX;
          dragState.lastY = e.clientY;
          dragState.moved += Math.hypot(dx, dy);

          const dYaw = dx * 0.0085;
          const dPitch = dy * 0.0055;
          manualRy += dYaw;
          manualRx = Math.max(-0.46, Math.min(0.46, manualRx + dPitch));

          velRy = dYaw * 52;
          velRx = dPitch * 52;
          return;
        }

        if (!propsRef.current.isTouchDevice && !propsRef.current.prefersReducedMotion) {
          const rect = canvas.getBoundingClientRect();
          if (rect.width > 0 && rect.height > 0) {
            pointerParallaxX = ((e.clientX - rect.left) / rect.width - 0.5) * 2;
            pointerParallaxY = ((e.clientY - rect.top) / rect.height - 0.5) * 2;
          }
        }
      };

      const onPointerUp = (e: PointerEvent) => {
        if (!dragState) return;
        const wasClick = dragState.moved < 5;
        dragState = null;
        setDragging(false);
        try {
          if (canvas.hasPointerCapture(e.pointerId)) {
            canvas.releasePointerCapture(e.pointerId);
          }
        } catch {
          // ignore
        }
        if (wasClick) {
          propsRef.current.onToggleShield();
        }
      };

      const onPointerLeave = () => {
        pointerParallaxX = 0;
        pointerParallaxY = 0;
      };

      canvas.addEventListener("pointerdown", onPointerDown);
      window.addEventListener("pointermove", onPointerMove, { passive: true });
      window.addEventListener("pointerup", onPointerUp, { passive: true });
      canvas.addEventListener("pointerleave", onPointerLeave, { passive: true });

      cleanupEvents = () => {
        canvas.removeEventListener("pointerdown", onPointerDown);
        window.removeEventListener("pointermove", onPointerMove);
        window.removeEventListener("pointerup", onPointerUp);
        canvas.removeEventListener("pointerleave", onPointerLeave);
      };

      // Pause GPU loop cleanly when scrolled offscreen
      let isInViewport = true;
      visibilityObserver = new IntersectionObserver(
        (entries) => {
          isInViewport = entries[0]?.isIntersecting ?? true;
        },
        { threshold: 0.02 },
      );
      visibilityObserver.observe(container);

      // Smooth RAF Simulation State
      let prevTime = performance.now();
      let charFloat = 0;
      let lastDrawnCount = -1;
      let lastCursorOn = true;
      let lastStreamId = propsRef.current.stream.id;
      let lastHingeOpen = propsRef.current.hingeOpen;
      let lastThemeDark = isDark;

      const cur = {
        rx: 0.17,
        ry: -0.36,
        x: 0,
        y: -0.18,
        hinge: propsRef.current.hingeOpen ? -0.18 : 1.5,
        shield: propsRef.current.lidShieldOn ? 1 : 0,
      };

      const normalKeyColor = new THREE.Color(isDark ? 0x151518 : 0x242422);
      const accentKeyColor = new THREE.Color(isDark ? 0xe24d28 : 0xc93e1b);

      const renderFrame = (now: number) => {
        if (cancelled) return;
        rafId = window.requestAnimationFrame(renderFrame);

        if (!isInViewport || document.visibilityState === "hidden") {
          prevTime = now;
          return;
        }

        const dt = Math.min(0.05, Math.max(0.001, (now - prevTime) / 1000));
        prevTime = now;

        const {
          stream: activeStream,
          lidShieldOn: activeShield,
          hingeOpen: activeHinge,
          prefersReducedMotion: reduced,
        } = propsRef.current;

        const fullProgram = activeStream.lines.join("\n");

        if (streamResetFlagRef.current || activeStream.id !== lastStreamId) {
          streamResetFlagRef.current = false;
          lastStreamId = activeStream.id;
          charFloat = 0;
        }

        // 1. Typing Engine + Physical Keycap Press Triggers (zero React re-renders!)
        if (reduced) {
          charFloat = fullProgram.length;
        } else if (activeHinge && !activeShield) {
          const prevChar = Math.floor(charFloat);
          charFloat += dt * 31;
          if (charFloat > fullProgram.length + 46) {
            charFloat = 0;
          }
          const nextChar = Math.floor(charFloat);
          if (nextChar !== prevChar && nextChar <= fullProgram.length) {
            const idx = (nextChar * 13 + 5) % keycaps.length;
            keycaps[idx].press = 1;
          }
        }

        const effectiveCount = Math.min(Math.floor(charFloat), fullProgram.length);
        const cursorOn = reduced ? false : Math.floor(now / 520) % 2 === 0;

        if (
          effectiveCount !== lastDrawnCount ||
          cursorOn !== lastCursorOn ||
          activeHinge !== lastHingeOpen ||
          isDark !== lastThemeDark
        ) {
          lastDrawnCount = effectiveCount;
          lastCursorOn = cursorOn;
          lastHingeOpen = activeHinge;
          lastThemeDark = isDark;
          drawScreenTexture(
            screenCtx,
            screenCanvas.width,
            screenCanvas.height,
            activeStream,
            effectiveCount,
            cursorOn,
            isDark,
            activeHinge,
          );
          screenTexture.needsUpdate = true;
        }

        // Update animated keycap travel + vermilion glow decay
        normalKeyColor.setHex(isDark ? 0x1a1b1f : 0x242422);
        accentKeyColor.setHex(isDark ? 0xe24d28 : 0xc93e1b);
        const keyDecay = Math.exp(-16 * dt);
        for (const k of keycaps) {
          if (k.press > 0.002) {
            k.press *= keyDecay;
            k.mesh.position.y = k.baseY - k.press * 0.015;
            const mat = k.mesh.material as ThreeTypes.MeshStandardMaterial;
            mat.color.copy(normalKeyColor).lerp(accentKeyColor, k.press * 0.85);
            mat.emissive.copy(accentKeyColor);
            mat.emissiveIntensity = k.press * 0.45;
          } else if (k.press !== 0) {
            k.press = 0;
            k.mesh.position.y = k.baseY;
            const mat = k.mesh.material as ThreeTypes.MeshStandardMaterial;
            mat.color.copy(normalKeyColor);
            mat.emissiveIntensity = 0;
          }
        }

        // 2. Inertial Orbit Velocity Decay when released
        if (!dragState?.active && !reduced) {
          const dragDecay = Math.exp(-3.8 * dt);
          manualRy += velRy * dt;
          manualRx = Math.max(-0.46, Math.min(0.46, manualRx + velRx * dt));
          velRy *= dragDecay;
          velRx *= dragDecay;
        }

        // 3. Smooth dt-normalized exponential interpolation for pose, hinge & sliding shield
        const tSec = now * 0.001;
        const sc = scrollStateRef.current;

        const idleY = reduced ? 0 : Math.sin(tSec * 1.15) * 0.048;
        const idleYaw = reduced ? 0 : Math.sin(tSec * 0.52) * 0.075;

        const targetRx =
          0.17 +
          manualRx -
          (reduced ? 0 : pointerParallaxY * 0.065) -
          sc.progress * 0.08;
        const targetRy =
          -0.36 +
          manualRy +
          spinOffsetRef.current +
          idleYaw +
          (reduced ? 0 : pointerParallaxX * 0.14) +
          sc.rotY;
        const targetX = (reduced ? 0 : pointerParallaxX * 0.05) + sc.slideX;
        const targetY = -0.18 + idleY;

        const targetHinge = activeHinge
          ? -0.18 + Math.min(0.75, sc.hingeDeltaRad)
          : 1.5;
        const targetShield = activeShield ? 1 : 0;

        const kPose = reduced ? 1 : 1 - Math.exp(-9.5 * dt);
        const kHinge = reduced ? 1 : 1 - Math.exp(-8.2 * dt);
        const kShield = reduced ? 1 : 1 - Math.exp(-10.5 * dt);

        cur.rx += (targetRx - cur.rx) * kPose;
        cur.ry += (targetRy - cur.ry) * kPose;
        cur.x += (targetX - cur.x) * kPose;
        cur.y += (targetY - cur.y) * kPose;
        cur.hinge += (targetHinge - cur.hinge) * kHinge;
        cur.shield += (targetShield - cur.shield) * kShield;

        laptopRoot.rotation.x = cur.rx;
        laptopRoot.rotation.y = cur.ry;
        laptopRoot.position.x = cur.x;
        laptopRoot.position.y = cur.y;

        hingeGroup.rotation.x = cur.hinge;

        // Glide physical aluminum shield cleanly into screen aperture
        shieldMesh.position.y = screenCenterY + screenH * (1 - cur.shield);
        shieldMesh.visible = cur.shield > 0.004;

        // Ground shadow breathes gently with float height
        const floatFactor = 1 - Math.max(-0.5, Math.min(0.5, idleY * 4));
        shadowPlane.position.x = cur.x;
        shadowPlane.scale.setScalar(0.96 + floatFactor * 0.04);

        // Update world matrices & sync world clipping planes for the sliding shield
        laptopRoot.updateMatrixWorld(true);
        topClipPlane.copy(localTopPlane).applyMatrix4(hingeGroup.matrixWorld);
        bottomClipPlane.copy(localBottomPlane).applyMatrix4(hingeGroup.matrixWorld);

        renderer.render(scene, camera);
      };

      if (!cancelled) setWebglReady(true);
      rafId = window.requestAnimationFrame(renderFrame);

      cleanupThree = () => {
        window.cancelAnimationFrame(rafId);
        resizeObserver?.disconnect();
        visibilityObserver?.disconnect();
        themeObserver?.disconnect();
        cleanupEvents?.();
        envTexture.dispose();
        screenTexture.dispose();
        backTexture.dispose();
        shieldTexture.dispose();
        shadowTex.dispose();
        scene.traverse((obj) => {
          const m = obj as ThreeTypes.Mesh;
          if (m.geometry) m.geometry.dispose();
          if (m.material) {
            if (Array.isArray(m.material)) {
              m.material.forEach((mat) => mat.dispose());
            } else {
              m.material.dispose();
            }
          }
        });
        renderer.dispose();
      };
    }

    init();

    return () => {
      cancelled = true;
      cleanupThree?.();
    };
  }, [scrollStateRef]);

  if (webglFailed) {
    return (
      <div className="flex h-[320px] w-full flex-col justify-between border border-[var(--border-strong)] bg-[var(--bg-code)] p-5 font-mono text-xs text-[#f4f3ee] sm:h-[360px]">
        <div className="flex items-center justify-between border-b border-white/10 pb-2">
          <span className="text-[var(--accent)]">● {stream.file} · {stream.label}</span>
          <span className="text-white/50">{hingeOpen ? "ACTIVE" : "STANDBY"}</span>
        </div>
        <pre className="overflow-hidden leading-6 text-white/90">
          {stream.lines.join("\n")}
        </pre>
        <div className="border-t border-white/10 pt-2 text-[var(--accent)]">
          &gt; {stream.stdout}
        </div>
      </div>
    );
  }

  return (
    <div
      role="region"
      aria-label="Interactive 3D coding laptop — drag to orbit, click screen to slide lid shield"
      className={`relative h-[320px] w-full select-none sm:h-[368px] ${
        dragging ? "cursor-grabbing" : "cursor-grab"
      }`}
    >
      <div
        ref={hostRef}
        className={`h-full w-full transition-opacity duration-500 ${
          webglReady ? "opacity-100" : "opacity-0"
        }`}
      />
      {!webglReady && (
        <div
          aria-hidden="true"
          className="absolute inset-6 border border-[var(--border)] bg-[var(--bg-surface)]/40"
        />
      )}
    </div>
  );
}
