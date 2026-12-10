"use client";

import { useEffect, useRef } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useMotionPreferences } from "@/components/motion/MotionProvider";

gsap.registerPlugin(ScrollTrigger);

export type ScrollFlowVariant =
  | "headline"
  | "card"
  | "column-up"
  | "column-down"
  | "drift-left"
  | "drift-right"
  | "divider";

interface ScrollFlowProps {
  children: React.ReactNode;
  variant?: ScrollFlowVariant;
  intensity?: number;
  className?: string;
}

/**
 * Bidirectional scroll-scrubbed flow wrapper powered by GSAP ScrollTrigger + Lenis.
 * Smoothly translates elements in both scroll directions (up and down) using GPU transforms only.
 * Automatically disables under `prefers-reduced-motion: reduce`.
 */
export function ScrollFlow({
  children,
  variant = "card",
  intensity = 1,
  className = "",
}: ScrollFlowProps) {
  const { prefersReducedMotion, isTouchDevice } = useMotionPreferences();
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (prefersReducedMotion || !ref.current) return;
    const el = ref.current;
    const isCompactViewport = window.innerWidth < 768;
    // Slightly gentler travel on touch/narrow viewports and disable horizontal drift on narrow screens
    const scale = (isTouchDevice || isCompactViewport ? 0.45 : 1) * intensity;
    const xScale = isCompactViewport ? 0 : scale;

    const ctx = gsap.context(() => {
      if (variant === "divider") {
        gsap.fromTo(
          el,
          { scaleX: 0.86, opacity: 0.55, transformOrigin: "left center" },
          {
            scaleX: 1,
            opacity: 1,
            ease: "none",
            force3D: true,
            scrollTrigger: {
              trigger: el,
              start: "top 92%",
              end: "top 42%",
              scrub: 0.55,
            },
          },
        );
        return;
      }

      let fromVars: gsap.TweenVars = { y: 24 * scale };
      let toVars: gsap.TweenVars = { y: -24 * scale };

      switch (variant) {
        case "headline":
          fromVars = { y: 18 * scale };
          toVars = { y: -18 * scale };
          break;
        case "card":
          fromVars = { y: 32 * scale };
          toVars = { y: -32 * scale };
          break;
        case "column-up":
          fromVars = { y: 26 * scale };
          toVars = { y: -28 * scale };
          break;
        case "column-down":
          fromVars = { y: -14 * scale };
          toVars = { y: 22 * scale };
          break;
        case "drift-left":
          fromVars = { x: 22 * xScale, y: 12 * scale };
          toVars = { x: -22 * xScale, y: -12 * scale };
          break;
        case "drift-right":
          fromVars = { x: -22 * xScale, y: 12 * scale };
          toVars = { x: 22 * xScale, y: -12 * scale };
          break;
      }

      gsap.fromTo(el, fromVars, {
        ...toVars,
        ease: "none",
        force3D: true,
        scrollTrigger: {
          trigger: el,
          start: "top bottom",
          end: "bottom top",
          scrub: 0.65,
        },
      });
    }, ref);

    return () => ctx.revert();
  }, [prefersReducedMotion, isTouchDevice, variant, intensity]);

  return (
    <div ref={ref} className={`will-change-transform ${className}`}>
      {children}
    </div>
  );
}
