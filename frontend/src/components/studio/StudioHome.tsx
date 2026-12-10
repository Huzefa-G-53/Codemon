"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import { AppNavbar } from "@/components/ui/AppNavbar";
import { EditorialFooter } from "@/components/ui/EditorialFooter";
import { AnimatedNumber } from "@/components/ui/AnimatedNumber";
import { Button } from "@/components/ui/Button";
import { Divider } from "@/components/ui/Divider";
import { Label } from "@/components/ui/Label";
import { Meter } from "@/components/ui/Meter";
import { Modal } from "@/components/ui/Modal";
import { ScrollFlow } from "@/components/motion/ScrollFlow";
import { ScrollProgressRail } from "@/components/motion/ScrollProgressRail";
import { KineticScrollMarquee } from "@/components/motion/KineticScrollMarquee";
import { ScrollMotionShowcase } from "@/components/motion/ScrollMotionShowcase";
import { ScrollTextSweep } from "@/components/motion/ScrollTextSweep";
import { Reveal } from "@/components/ui/Reveal";
import { SplitText } from "@/components/ui/SplitText";
import { Stat } from "@/components/ui/Stat";
import { ErrorState, Skeleton } from "@/components/ui/ds";
import {
  FlowingCodeBackdrop,
  InteractiveCodeLaptop,
} from "@/components/studio/InteractiveCodeLaptop";
import { DecisionProcess } from "@/components/studio/DecisionProcess";
import { MasteryStrip } from "@/components/studio/MasteryStrip";
import { DailyReviewDeck } from "@/components/review/DailyReviewDeck";
import { TeacherPrescriptionCard } from "@/components/cognitive/TeacherPrescriptionCard";
import { useAuthStore } from "@/store/useAuthStore";
import {
  fetchAnalyticsOverview,
  fetchCognitiveOverview,
  fetchDailyReview,
  fetchSkillTree,
  type DailyReviewResponse,
} from "@/lib/api";
import type { AnalyticsOverview } from "@/types/cognitive";
import type { SkillTreeResponse } from "@/types/skillTree";
import type { CognitiveOverviewResponse } from "@/types/workspace";

export function StudioHome() {
  const { activeUser } = useAuthStore();

  const [tree, setTree] = useState<SkillTreeResponse | null>(null);
  const [overview, setOverview] = useState<CognitiveOverviewResponse | null>(null);
  const [telemetry, setTelemetry] = useState<AnalyticsOverview | null>(null);
  const [reviews, setReviews] = useState<DailyReviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [drillsOpen, setDrillsOpen] = useState(false);
  const [planOpen, setPlanOpen] = useState(false);
  const [processOpen, setProcessOpen] = useState(false);
  const [pathOpen, setPathOpen] = useState(false);

  const loadStudio = useCallback(async () => {
    if (!activeUser?.id) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const [treeRes, cogRes, telemetryRes, reviewRes] = await Promise.all([
        fetchSkillTree(activeUser.id),
        fetchCognitiveOverview(activeUser.id).catch(() => null),
        fetchAnalyticsOverview().catch(() => null),
        fetchDailyReview().catch(() => null),
      ]);
      setTree(treeRes);
      setOverview(cogRes);
      setTelemetry(telemetryRes);
      setReviews(reviewRes);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Could not load Studio telemetry.",
      );
    } finally {
      setLoading(false);
    }
  }, [activeUser]);

  useEffect(() => {
    if (!activeUser?.id) return;
    let active = true;
    void Promise.all([
      fetchSkillTree(activeUser.id),
      fetchCognitiveOverview(activeUser.id).catch(() => null),
      fetchAnalyticsOverview().catch(() => null),
      fetchDailyReview().catch(() => null),
    ])
      .then(([treeRes, cogRes, telemetryRes, reviewRes]) => {
        if (!active) return;
        setTree(treeRes);
        setOverview(cogRes);
        setTelemetry(telemetryRes);
        setReviews(reviewRes);
      })
      .catch((err) => {
        if (active) {
          setErrorMsg(
            err instanceof Error
              ? err.message
              : "Could not load Studio telemetry.",
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [activeUser?.id]);

  const nodes = useMemo(() => tree?.nodes ?? [], [tree]);

  const recommended = useMemo(() => {
    if (nodes.length === 0) return null;
    if (overview?.recommended_concept_slug) {
      const matched = nodes.find((n) => n.slug === overview.recommended_concept_slug);
      if (matched) return matched;
    }
    return (
      nodes.find((n) => n.status === "UNLOCKED") ??
      nodes.find((n) => n.status !== "MASTERED") ??
      nodes[0]
    );
  }, [nodes, overview]);

  const pathTriplet = useMemo(() => {
    if (!recommended || nodes.length === 0) return { prev: null, next: null };
    const idx = nodes.findIndex((n) => n.slug === recommended.slug);
    return {
      prev: idx > 0 ? nodes[idx - 1] : null,
      next: idx >= 0 && idx < nodes.length - 1 ? nodes[idx + 1] : null,
    };
  }, [nodes, recommended]);

  const totalChapters =
    tree?.summary.total_nodes ?? overview?.total_concepts ?? (nodes.length || 22);
  const masteredCount =
    tree?.summary.mastered_count ??
    overview?.mastered_count ??
    nodes.filter((n) => n.status === "MASTERED").length;
  const avgMasteryPct = Math.round(
    (telemetry?.retention_health.average_effective_mastery ??
      overview?.average_mastery ??
      (nodes.length > 0
        ? nodes.reduce((acc, n) => acc + n.p_mastery, 0) / nodes.length
        : 0)) * 100,
  );
  const streakDays = overview?.streak_days ?? 0;
  const elo = overview?.elo_rating ?? activeUser?.elo_rating ?? 1000;

  const recMasteryPct = recommended ? Math.round(recommended.p_mastery * 100) : 0;
  const recSolved = recommended?.valid_attempts_count ?? 0;
  const readyToAdvance = recMasteryPct >= 80 && recSolved >= 4;

  const whyRecommended = useMemo(() => {
    if (!recommended) return "Selected from your active prerequisite frontier.";
    if (readyToAdvance) {
      return "Mastery gate cleared. Advance to the next chapter or run a quick retention check.";
    }
    if (recMasteryPct >= 50) {
      return `At ${recMasteryPct}% BKT with ${recSolved}/4 solved — clearing ${Math.max(1, 4 - recSolved)} more distinct problem(s) opens the gate.`;
    }
    return "Earliest unlocked chapter on your prerequisite graph with open BKT headroom.";
  }, [recommended, readyToAdvance, recMasteryPct, recSolved]);

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--fg-primary)]">
      <ScrollProgressRail />
      <AppNavbar active="studio" transparentOverHero eloRating={elo} />

      <main>
        {/* 00 — HERO WITH FLOWING CODE BACKDROP & INTERACTIVE 3D LAPTOP */}
        <section className="relative flex min-h-[calc(100svh-4rem)] flex-col justify-between overflow-hidden border-b border-[var(--border)] pt-28 pb-16 sm:pt-32 sm:pb-20">
          <FlowingCodeBackdrop activeLabel={recommended?.title} />

          <div className="editorial-shell relative z-10 flex flex-1 flex-col justify-between gap-10">
            {errorMsg && (
              <ErrorState
                className="mb-4"
                title="Studio telemetry unavailable"
                message={errorMsg}
                onRetry={loadStudio}
              />
            )}

            {loading ? (
              <div className="my-auto space-y-8 py-12">
                <Skeleton className="h-3 w-48" />
                <Skeleton className="h-28 w-4/5" />
                <Skeleton className="h-5 w-1/2" />
                <div className="grid grid-cols-1 gap-8 pt-6 lg:grid-cols-12">
                  <Skeleton className="h-12 w-52 lg:col-span-6" />
                  <Skeleton className="h-64 w-full lg:col-span-6" />
                </div>
              </div>
            ) : recommended ? (
              <>
                <div className="my-auto grid grid-cols-1 gap-14 lg:grid-cols-12 lg:items-center lg:gap-10">
                  {/* Left 6 cols: Flowing Editorial Title & Primary Actions */}
                  <ScrollFlow variant="column-up" intensity={0.8} className="relative lg:col-span-6">
                    <div className="flex flex-wrap items-center gap-3">
                      <Label index="Next">Recommended</Label>
                      <span className="text-sm font-medium text-[var(--fg-secondary)]">
                        {readyToAdvance
                          ? "Gate cleared"
                          : `${recMasteryPct}% mastery`}
                      </span>
                    </div>

                    <SplitText
                      as="h1"
                      text={recommended.title}
                      className="mt-5 max-w-[13ch] font-normal leading-[1.02] tracking-[-0.038em] text-[var(--fg-primary)]"
                      style={{ fontSize: "clamp(2.5rem, 5vw, 4.75rem)" }}
                    />

                    {recommended.description && (
                      <p className="mt-5 max-w-lg text-base leading-[1.65] text-[var(--fg-secondary)] sm:text-[17px]">
                        {recommended.description}
                      </p>
                    )}

                    {/* Primary CTA + clean links & modal triggers */}
                    <div className="mt-8 flex flex-wrap items-center gap-x-7 gap-y-4">
                      <Link href={`/workspace/${recommended.slug}`}>
                        <Button
                          variant="primary"
                          size="lg"
                          magnetic
                          iconRight={
                            <ArrowRight
                              className="arrow-nudge h-4 w-4"
                              strokeWidth={1.5}
                            />
                          }
                        >
                          {recMasteryPct > 0
                            ? "Resume Learn Mode"
                            : "Start Learn Mode"}
                        </Button>
                      </Link>

                      <div className="flex flex-wrap items-center gap-5 text-[15px] text-[var(--fg-secondary)]">
                        <Link
                          href={`/workspace/${recommended.slug}?stage=practice`}
                          className="editorial-link"
                        >
                          Practice Q1–Q4
                        </Link>
                        <Link
                          href="/skill-tree"
                          className="editorial-link"
                        >
                          Skill Tree
                        </Link>
                        <button
                          type="button"
                          onClick={() => setDrillsOpen(true)}
                          className="editorial-link cursor-pointer"
                        >
                          Daily Drills ({reviews?.items.length ?? 0})
                        </button>
                        <button
                          type="button"
                          onClick={() => setPathOpen(true)}
                          className="editorial-link cursor-pointer"
                        >
                          Path &amp; Details
                        </button>
                      </div>
                    </div>
                  </ScrollFlow>

                  {/* Right 6 cols: Interactive 3D Coding Laptop */}
                  <ScrollFlow variant="column-down" intensity={0.75} className="lg:col-span-6">
                    <InteractiveCodeLaptop chapterSlug={recommended.slug} />
                  </ScrollFlow>
                </div>

                {/* Bottom Horizontal Mastery Gate Strip */}
                <ScrollFlow variant="card" intensity={0.55} className="grid grid-cols-1 gap-6 border-t border-[var(--border)] bg-[var(--bg-canvas)]/75 pt-6 backdrop-blur-xs md:grid-cols-12 md:items-center">
                  <div className="flex items-baseline justify-between gap-4 md:col-span-3">
                    <div>
                      <span className="block text-sm font-medium text-[var(--fg-secondary)]">
                        Chapter Mastery
                      </span>
                      <span
                        className={
                          readyToAdvance
                            ? "text-sm font-medium text-[var(--accent)]"
                            : "text-sm font-medium text-[var(--fg-primary)]"
                        }
                      >
                        {readyToAdvance ? "Gate Open" : "Gate in progress"}
                      </span>
                    </div>
                    <span
                      className="font-normal leading-none tracking-[-0.04em] tabular-nums text-[var(--fg-primary)]"
                      style={{ fontSize: "clamp(2.1rem, 3.4vw, 3rem)" }}
                    >
                      <AnimatedNumber
                        value={recMasteryPct}
                        suffix="%"
                        triggerOnView={false}
                      />
                    </span>
                  </div>

                  <div className="md:col-span-5 md:border-l md:border-[var(--border)] md:pl-8">
                    <Meter
                      label="BKT Probability"
                      valueText={`${recMasteryPct}% / 80%`}
                      percent={recMasteryPct}
                      thresholdPercent={80}
                      tone="accent"
                    />
                  </div>

                  <div className="md:col-span-4 md:border-l md:border-[var(--border)] md:pl-8">
                    <div className="mb-2 flex items-baseline justify-between text-sm">
                      <span className="font-medium text-[var(--fg-secondary)]">
                        Distinct Problems
                      </span>
                      <span className="tabular-nums font-medium text-[var(--fg-primary)]">
                        {Math.min(recSolved, 4)} / 4
                      </span>
                    </div>
                    <div className="grid grid-cols-4 gap-1.5">
                      {Array.from({ length: 4 }).map((_, idx) => (
                        <div
                          key={idx}
                          className="h-[3px]"
                          style={{
                            backgroundColor:
                              idx < recSolved
                                ? recSolved >= 4
                                  ? "var(--accent)"
                                  : "var(--fg-primary)"
                                : "var(--border)",
                          }}
                        />
                      ))}
                    </div>
                  </div>
                </ScrollFlow>
              </>
            ) : null}
          </div>
        </section>

        {/* 00B — COUNTER-SCROLLING KINETIC TELEMETRY RIBBON */}
        <KineticScrollMarquee
          primaryTokens={[
            "TRACE",
            "COMPILE",
            "VERIFY",
            "MASTER",
            "CALIBRATE",
            "DUEL",
          ]}
        />

        {/* 01 — COGNITIVE TELEMETRY */}
        <section
          id="telemetry"
          className="border-b border-[var(--border)] bg-[var(--bg-surface)] py-[var(--section-space)]"
        >
          <div className="editorial-shell">
            <ScrollFlow variant="headline" intensity={0.8}>
              <Reveal>
                <div className="flex flex-wrap items-end justify-between gap-6">
                <div>
                  <Label index="01">Cognitive Telemetry</Label>
                  <h2
                    className="mt-4 max-w-3xl font-normal leading-[1.04] tracking-[-0.038em] text-[var(--fg-primary)]"
                    style={{ fontSize: "var(--text-h1)" }}
                  >
                    Measured mastery across {totalChapters} chapters.
                  </h2>
                </div>
                <div className="flex flex-wrap items-center gap-5 text-[15px]">
                  <button
                    type="button"
                    onClick={() => setPlanOpen(true)}
                    className="editorial-link cursor-pointer text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                  >
                    Study Plan
                  </button>
                  <button
                    type="button"
                    onClick={() => setProcessOpen(true)}
                    className="editorial-link cursor-pointer text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                  >
                    How Gate Works
                  </button>
                  <Link
                    href="/analytics"
                    className="editorial-link font-medium text-[var(--fg-primary)]"
                  >
                    Full telemetry
                    <ArrowUpRight
                      className="arrow-nudge h-3.5 w-3.5"
                      strokeWidth={1.5}
                    />
                  </Link>
                </div>
                </div>
              </Reveal>
            </ScrollFlow>

            {/* 4 hairline-divided stat columns */}
            <ScrollFlow variant="card" intensity={0.7} className="mt-16">
              <ScrollFlow variant="divider">
                <Divider />
              </ScrollFlow>
              <div className="grid grid-cols-2 divide-y divide-[var(--border)] border-b border-[var(--border)] lg:grid-cols-4 lg:divide-x lg:divide-y-0">
                <Stat
                  label="Average BKT"
                  value={avgMasteryPct}
                  suffix="%"
                  className="py-8 pr-4 lg:py-10 lg:pr-8"
                />
                <Stat
                  label="Mastered"
                  value={masteredCount}
                  meta={`/${totalChapters}`}
                  className="py-8 pl-4 lg:px-8 lg:py-10"
                />
                <Stat
                  label="Streak"
                  value={streakDays}
                  meta="d"
                  className="py-8 pr-4 lg:px-8 lg:py-10"
                />
                <Stat
                  label="Elo Rating"
                  value={elo}
                  className="py-8 pl-4 lg:py-10 lg:pl-8"
                />
              </div>
            </ScrollFlow>

            {/* 22-chapter sequential mastery strip */}
            {nodes.length > 0 && (
              <ScrollFlow variant="drift-right" intensity={0.65}>
                <MasteryStrip nodes={nodes} totalSlots={totalChapters} />
              </ScrollFlow>
            )}
          </div>
        </section>

        {/* 02 — PINNED SCROLL-SCRUBBED MOTION GRAPHICS STORYBOARD */}
        <ScrollMotionShowcase
          eyebrow="02 / Pipeline in Motion"
          title="How every chapter advances from prior to mastery."
        />

        {/* 03 — SCROLL-SCRUBBED RETENTION STATEMENT */}
        <ScrollTextSweep
          eyebrow="03 / Retention Loop"
          statement="Measure every run against Bayesian mastery and resurface weak invariants before retention decays."
          accentWords={["Bayesian", "weak", "decays."]}
          caption={`Currently tracking ${masteredCount}/${totalChapters} mastered chapters at ${avgMasteryPct}% average BKT.`}
        />

        {/* 04 — CLOSING ARENA CTA */}
        <section className="band-dark bg-[var(--bg-canvas)] py-24 text-[var(--fg-primary)] sm:py-28">
          <div className="editorial-shell flex flex-col items-start justify-between gap-8 lg:flex-row lg:items-end">
            <ScrollFlow variant="column-up" intensity={0.7}>
              <Label index="04">Boss Arena</Label>
              <h2
                className="mt-4 font-normal leading-[1.02] tracking-[-0.038em] text-[var(--fg-primary)]"
                style={{ fontSize: "clamp(2.2rem, 4.6vw, 4rem)" }}
              >
                Put your Elo on the clock.
              </h2>
              <p className="mt-3 max-w-lg text-base text-[var(--fg-secondary)]">
                Ranked duels, boss raids, and 250 DSA problems · Current rating {elo} Elo.
              </p>
            </ScrollFlow>
            <ScrollFlow variant="column-down" intensity={0.7}>
              <Link href="/arena">
                <Button
                  variant="primary"
                  size="lg"
                  magnetic
                  iconRight={
                    <ArrowRight
                      className="arrow-nudge h-4 w-4"
                      strokeWidth={1.5}
                    />
                  }
                >
                  Enter Boss Arena
                </Button>
              </Link>
            </ScrollFlow>
          </div>
        </section>
      </main>

      <Modal
        open={pathOpen && Boolean(recommended)}
        onClose={() => setPathOpen(false)}
        title={recommended?.title ?? "Chapter Details"}
        subtitle="Prerequisite path and selection reason."
        maxWidthClass="max-w-xl"
      >
        {recommended && (
          <div className="space-y-5 text-sm">
            <div>
              <p className="text-sm font-medium text-[var(--fg-secondary)]">
                Curriculum Path
              </p>
              <div className="mt-2 flex flex-wrap items-center gap-2 text-[15px] text-[var(--fg-secondary)]">
                {pathTriplet.prev && (
                  <>
                    <span>{pathTriplet.prev.title}</span>
                    <span>→</span>
                  </>
                )}
                <span className="font-medium text-[var(--fg-primary)]">
                  {recommended.title}
                </span>
                {pathTriplet.next && (
                  <>
                    <span>→</span>
                    <span>{pathTriplet.next.title}</span>
                  </>
                )}
              </div>
            </div>
            <div className="border-t border-[var(--border)] pt-4">
              <p className="text-sm font-medium text-[var(--fg-secondary)]">
                Why this chapter
              </p>
              <p className="mt-1.5 text-[15px] leading-relaxed text-[var(--fg-primary)]">
                {whyRecommended}
              </p>
            </div>
          </div>
        )}
      </Modal>

      <Modal
        open={drillsOpen}
        onClose={() => setDrillsOpen(false)}
        title="Daily Stdout Calibration"
        subtitle="Verify expected outputs without running the sandbox."
        maxWidthClass="max-w-4xl"
      >
        <DailyReviewDeck initialQueue={reviews} />
      </Modal>

      <Modal
        open={planOpen}
        onClose={() => setPlanOpen(false)}
        title="Recommended Study Prescription"
        subtitle="Generated from your lowest retrievability and mastery gate."
        maxWidthClass="max-w-2xl"
      >
        <TeacherPrescriptionCard />
      </Modal>

      <Modal
        open={processOpen}
        onClose={() => setProcessOpen(false)}
        title="How Codemon Decides"
        subtitle="Five deterministic steps from cold start to gated mastery."
        maxWidthClass="max-w-4xl"
      >
        <DecisionProcess />
      </Modal>

      <EditorialFooter />
    </div>
  );
}
