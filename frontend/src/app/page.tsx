"use client";

import { useAuthStore } from "@/store/useAuthStore";
import { PublicLandingPage } from "@/components/landing/PublicLandingPage";
import { StudioHome } from "@/components/studio/StudioHome";

export default function HomePage() {
  const { activeUser, hydrated } = useAuthStore();

  if (hydrated && activeUser) {
    return <StudioHome />;
  }

  return <PublicLandingPage />;
}
