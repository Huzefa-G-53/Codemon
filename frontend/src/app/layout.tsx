import type { Metadata } from "next";
import { MotionConfig } from "motion/react";
import { AuthGuard } from "@/components/auth/AuthGuard";
import "./globals.css";

export const metadata: Metadata = {
  title: "Codemon — Computational Atelier",
  description: "Decoupled cognitive orchestration platform for programming mastery",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full">
      <body className="min-h-full flex flex-col bg-[#F7F6F2] text-[#141518] font-sans antialiased selection:bg-[#FDF1EE] selection:text-[#E04F33]">
        <MotionConfig reducedMotion="user">
          <AuthGuard>{children}</AuthGuard>
        </MotionConfig>
      </body>
    </html>
  );
}
