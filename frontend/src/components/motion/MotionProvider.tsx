"use client";

import {
  createContext,
  Suspense,
  useContext,
  useEffect,
  useState,
} from "react";
import { usePathname } from "next/navigation";
import Lenis from "lenis";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { MotionConfig } from "motion/react";

gsap.registerPlugin(ScrollTrigger);

interface MotionContextValue {
  prefersReducedMotion: boolean;
  isTouchDevice: boolean;
}

const MotionContext = createContext<MotionContextValue>({
  prefersReducedMotion: false,
  isTouchDevice: false,
});

export function useMotionPreferences(): MotionContextValue {
  return useContext(MotionContext);
}

function LenisGsapBridge({
  prefersReducedMotion,
}: {
  prefersReducedMotion: boolean;
}) {
  const pathname = usePathname();

  useEffect(() => {
    if (typeof window === "undefined") return;

    // Disable smooth scroll on full-viewport interactive canvases & reduced-motion
    const isCanvasRoute =
      pathname?.startsWith("/workspace") || pathname?.startsWith("/skill-tree");

    if (prefersReducedMotion || isCanvasRoute) {
      ScrollTrigger.refresh();
      return;
    }

    const lenis = new Lenis({
      lerp: 0.082,
      wheelMultiplier: 0.94,
      smoothWheel: true,
      touchMultiplier: 1.05,
    });

    const handleScroll = (e: { velocity?: number }) => {
      ScrollTrigger.update();
      const v = Math.max(-16, Math.min(16, e.velocity ?? 0));
      document.documentElement.style.setProperty(
        "--scroll-velocity",
        v.toFixed(2),
      );
    };

    lenis.on("scroll", handleScroll);

    const onTick = (time: number) => {
      lenis.raf(time * 1000);
    };
    gsap.ticker.add(onTick);
    gsap.ticker.lagSmoothing(0);

    // Refresh ScrollTrigger once layout settles
    const refreshId = window.setTimeout(() => {
      ScrollTrigger.refresh();
    }, 80);

    return () => {
      window.clearTimeout(refreshId);
      gsap.ticker.remove(onTick);
      lenis.off("scroll", handleScroll);
      lenis.destroy();
      document.documentElement.style.setProperty("--scroll-velocity", "0");
    };
  }, [pathname, prefersReducedMotion]);

  return null;
}

export function MotionProvider({ children }: { children: React.ReactNode }) {
  const [prefersReducedMotion, setPrefersReducedMotion] = useState(false);
  const [isTouchDevice, setIsTouchDevice] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined") return;

    // Progressive enhancement flag: animations only hide pre-reveal nodes when JS is active
    document.documentElement.classList.add("js-motion");

    const motionMq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const pointerMq = window.matchMedia("(hover: none), (pointer: coarse)");

    const sync = () => {
      setPrefersReducedMotion(motionMq.matches);
      setIsTouchDevice(pointerMq.matches);
    };
    sync();

    motionMq.addEventListener("change", sync);
    pointerMq.addEventListener("change", sync);
    return () => {
      motionMq.removeEventListener("change", sync);
      pointerMq.removeEventListener("change", sync);
    };
  }, []);

  return (
    <MotionContext.Provider value={{ prefersReducedMotion, isTouchDevice }}>
      <MotionConfig reducedMotion="user">
        <Suspense fallback={null}>
          <LenisGsapBridge prefersReducedMotion={prefersReducedMotion} />
        </Suspense>
        {children}
      </MotionConfig>
    </MotionContext.Provider>
  );
}
