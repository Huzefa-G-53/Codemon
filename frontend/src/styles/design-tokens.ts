/**
 * Codemon UI Design Tokens
 * ------------------------
 * Single source of truth for the calm, uncongested dark-first interface:
 * - Neutral dark gray surface shifts (surface1 / surface2) instead of nested borders
 * - Off-white primary text with two levels of muted text
 * - Orange accent reserved strictly for the single primary action & positive progress
 * - Muted green for "passed" and red for damage/errors
 * - 8px spacing grid & 12 / 14 / 16 / 20 / 32 type scale
 */

export const designTokens = {
  colors: {
    dark: {
      canvas: "#0E0E10",
      surface1: "#161618",
      surface2: "#1E1E21",
      surfaceHover: "#26262A",
      code: "#0A0A0C",
      textPrimary: "#F2F2EE",
      textMuted1: "#A8A8A2",
      textMuted2: "#70706B",
      borderSubtle: "rgba(242, 242, 238, 0.08)",
      borderInteractive: "rgba(242, 242, 238, 0.18)",
      borderFocus: "#E25822",
      accent: "#E25822",
      accentHover: "#C94A18",
      accentForeground: "#F8F7F4",
      accentSoft: "rgba(226, 88, 34, 0.12)",
      passed: "#4E9F6E",
      passedSoft: "rgba(78, 159, 110, 0.14)",
      danger: "#D9534F",
      dangerSoft: "rgba(217, 83, 79, 0.14)",
      warning: "#C99A49",
      warningSoft: "rgba(201, 154, 73, 0.14)",
    },
    light: {
      canvas: "#F7F6F2",
      surface1: "#EEECE6",
      surface2: "#E4E1D8",
      surfaceHover: "#DAD6CC",
      code: "#121214",
      textPrimary: "#141413",
      textMuted1: "#4D4C48",
      textMuted2: "#787670",
      borderSubtle: "rgba(20, 20, 19, 0.08)",
      borderInteractive: "rgba(20, 20, 19, 0.22)",
      borderFocus: "#CC4716",
      accent: "#CC4716",
      accentHover: "#B33C10",
      accentForeground: "#F7F6F2",
      accentSoft: "rgba(204, 71, 22, 0.10)",
      passed: "#1F7A4C",
      passedSoft: "rgba(31, 122, 76, 0.10)",
      danger: "#C53030",
      dangerSoft: "rgba(197, 48, 48, 0.10)",
      warning: "#A16207",
      warningSoft: "rgba(161, 98, 7, 0.10)",
    },
  },
  spacing: {
    unit: 8,
    cardPadding: "24px",
    cardGap: "24px",
    sectionGap: "48px",
    scale: {
      1: "8px",
      2: "16px",
      3: "24px",
      4: "32px",
      6: "48px",
    },
  },
  radius: {
    none: "0px",
    sm: "4px",
    md: "6px",
    lg: "8px",
    full: "9999px",
  },
  typography: {
    fontSans: 'var(--font-inter), -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
    fontMono: 'var(--font-jetbrains-mono), ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace',
    scale: {
      12: "0.75rem",
      14: "0.875rem",
      16: "1rem",
      20: "1.25rem",
      32: "2rem",
    },
  },
} as const;

export type DesignTokens = typeof designTokens;
