import type { Metadata } from "next";
import { AuthGuard } from "@/components/auth/AuthGuard";
import { ThemeProvider } from "@/components/ui/ThemeProvider";
import { ToastViewport } from "@/components/ui/Toast";
import { OfflineBanner } from "@/components/ui/OfflineBanner";
import { MotionProvider } from "@/components/motion/MotionProvider";
import { RouteTransition } from "@/components/motion/RouteTransition";
import "./globals.css";

export const metadata: Metadata = {
  title: "Codemon",
  description:
    "Adaptive computer science training powered by Bayesian Knowledge Tracing and ephemeral execution sandboxes.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      data-theme="dark"
      suppressHydrationWarning
    >
      <body className="antialiased">
        <ThemeProvider>
          <MotionProvider>
            <OfflineBanner />
            <AuthGuard>
              <RouteTransition>{children}</RouteTransition>
            </AuthGuard>
            <ToastViewport />
          </MotionProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
