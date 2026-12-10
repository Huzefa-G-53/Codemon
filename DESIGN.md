# Codemon Design System — Dual-Atmosphere Computational Atelier

<!-- impeccable:design-schema 2 -->

## Visual Philosophy

Codemon pairs an **editorial developer studio** with a **high-craft collectible card arena** through a **Dual-Atmosphere Contrast**:

1. **Study & Studio Surfaces (`/`, `/skill-tree`, `/workspace/[slug]`):** Warm architectural studio paper (`#F7F6F2`), crisp elevated card stock (`#FFFFFF`), high-contrast Carbon Ink (`#141518`), oversized tight-tracked display headings paired with sharp `JetBrains Mono` telemetry labels, generous negative space, and `#16181D` dark syntax islands strictly reserved for code editors, execution consoles, and code blocks.
2. **Dark Obsidian Duel Arena (`/arena`):** Dramatic Dark Obsidian Duel Table (`#0C0E14` deep arena backdrop, `#141822` elevated obsidian altars, subtle radial spotlight glow, warm gold `#F59E0B` & compiler vermilion `#E04F33` accents) so entering the Arena feels like stepping onto a real TCG duel table rather than another form page.

---

## Color Tokens

### Studio & Study Atmosphere (Light)
- **Canvas:** `#F7F6F2` (Warm Studio Paper)
- **Elevated Card Stock:** `#FFFFFF`
- **Subtle Surface:** `#F1EFEA`
- **Primary Ink:** `#141518` (Carbon Ink)
- **Muted Ink (WCAG AA):** `#52555E` / `#5F626B`
- **Structural Border:** `#E2DFD7`
- **Tactile Keycap Lip:** `#D4CFC4`

### Semantic & Brand Accents
- **Compiler Vermilion (Primary CTA / Active):** `#E04F33` (Lip: `#A8321B`, Hover: `#C94126`)
- **Blueprint Cobalt (AI Mentor / PvP / Focus):** `#1D4ED8` (Lip: `#1E40AF`, Soft: `#EEF3FE`)
- **Forest Green (Mastery / Victory / Practice):** `#15803D` (Lip: `#0E5A2B`, Soft: `#ECFDF3`)
- **Amber Gold (Gold Rarity / Elo / Boss):** `#F59E0B` / `#B45309` (Soft: `#FEF7EC`)
- **Crimson Rose (Error / Boss Damage):** `#BE123C` / `#EF4444` (Soft: `#FFF1F2`)

### Dark Obsidian Arena Atmosphere (`/arena`)
- **Arena Backdrop:** `#0C0E14`
- **Obsidian Altar / Panel:** `#141822`
- **Elevated Obsidian Surface:** `#1B2130`
- **Obsidian Border:** `#272E42`
- **Arena Primary Ink:** `#F8FAFC`
- **Arena Muted Ink:** `#94A3B8`

### Carbon Syntax Islands (Code Only)
- **Code Surface:** `#16181D`
- **Code Border:** `#2A2D36`
- **Code Chrome:** `#272A34`

---

## Typography (Offline-Safe Local Stacks)

Defined in `frontend/src/app/globals.css` (`:root` + `@theme inline`) without `next/font/google`:
- `--font-inter`: `system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif` (`font-sans`)
- `--font-jetbrains-mono`: `ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace` (`font-mono`)

### Scale
- **Display Hero:** `text-4xl sm:text-5xl lg:text-6xl font-extrabold tracking-tight leading-[1.04]`
- **Section Heading:** `text-2xl sm:text-3xl font-extrabold tracking-tight`
- **Telemetry / Stamps:** `font-mono text-[11px] uppercase tracking-wider tabular-nums`

---

## Kinetic Choreography (`motion/react`)

- Wrapped globally in `<MotionConfig reducedMotion="user">` in `layout.tsx`.
- **Scroll Entrances:** `InViewReveal` (`viewport={{ once: true, amount: 0.15 }}`).
- **Shared-Element Transitions:** `layoutId` spring pills (`stiffness: 420, damping: 32`) in `AppNavbar`, `SlidingTabs`, and `LectureProblemPane`.
- **Odometers:** `NumberTicker` spring counters for Elo, Mastery %, and HP.
- **Collectible Cards:** 3D cursor-tilt (`TiltCard`) + diagonal specular glare (`GlareCard`) on `<FifaConceptCard />`.
- **Arena Combat:** Animated HP bar drains, horizontal recoil impact shake, and floating `-56 CRIT!` damage popups.

---

## Accessibility & Hardening Commitments

- Minimum `4.5:1` contrast on all body and muted text (`#52555E` / `#5F626B` on `#F7F6F2`/`#FFFFFF`; `#94A3B8` / `#CBD5E1` on `#0C0E14`/`#141822`).
- Keyboard-activatable Skill Tree nodes (`Enter` / `Space`) and slide-over Concept Dossier Drawer (`Esc` to close).
- Arena `role="dialog" aria-modal="true"` challenge modals with `Esc`/Cancel exit and `1–4` / `A–D` hotkeys that ignore `Ctrl`/`Cmd`/`Alt` modifiers.
- Clean `animate-pulse` loading skeletons with zero hardcoded `@huzefa` or `1000` Elo flashes.
