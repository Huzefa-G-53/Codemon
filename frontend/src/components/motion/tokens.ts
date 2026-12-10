/**
 * Centralized motion tokens for Codemon.
 * Every GSAP, Motion, and CSS transition references these constants.
 */

export const MOTION_DURATIONS_MS = {
  micro: 120,
  fast: 200,
  base: 320,
  slow: 600,
  dramatic: 900,
  cinematic: 1400,
} as const;

export const MOTION_DURATIONS = {
  micro: 0.12,
  fast: 0.2,
  base: 0.32,
  slow: 0.6,
  dramatic: 0.9,
  cinematic: 1.4,
} as const;

export const MOTION_EASINGS = {
  expoOut: [0.16, 1, 0.3, 1] as const,
  expoOutCss: "cubic-bezier(0.16, 1, 0.3, 1)",
  scrubInOut: [0.45, 0, 0.55, 1] as const,
  scrubInOutCss: "cubic-bezier(0.45, 0, 0.55, 1)",
  gsapExpoOut: "expo.out",
  gsapInOut: "power2.inOut",
} as const;

export const MOTION_SPRINGS = {
  interactive: {
    type: "spring" as const,
    stiffness: 420,
    damping: 34,
    mass: 0.8,
  },
  palette: {
    type: "spring" as const,
    stiffness: 380,
    damping: 32,
    mass: 0.75,
  },
  magnetic: {
    type: "spring" as const,
    stiffness: 260,
    damping: 22,
    mass: 0.6,
  },
} as const;

export const MOTION_STAGGERS = {
  char: 0.018,
  word: 0.035,
  line: 0.085,
  row: 0.045,
  bar: 0.022,
} as const;

export const MOTION_VIEWPORT = {
  triggerStart: "top 85%",
  revealThreshold: 0.15,
  riseDistancePx: 24,
} as const;
