import type { Metadata, Viewport } from "next";
import "./globals.css";
import { ReactQueryProvider } from "@/components/ReactQueryProvider";
import { ThemeProvider } from "@/components/ThemeProvider";
import { AuthBootstrap } from "@/components/AuthBootstrap";
import { ToastProvider } from "@/components/ui/Toast";
import { OfflineBanner } from "@/components/ui/OfflineBanner";

export const metadata: Metadata = {
  title: { default: "Samvad", template: "%s | Samvad" },
  description: "Real-time messaging, end-to-end encrypted.",
  manifest: "/manifest.json",
  icons: { icon: "/favicon.ico", apple: "/apple-touch-icon.png" },
};

export const viewport: Viewport = {
  themeColor: "#00A884",
  width: "device-width",
  initialScale: 1,
};

/**
 * Root layout — Server Component.
 *
 * Provider order matters:
 *   ReactQueryProvider (must wrap AuthBootstrap since it uses useQueryClient)
 *   └── ThemeProvider
 *       └── AuthBootstrap (needs QueryClient; manages auth + WS lifecycle)
 *           └── ToastProvider + OfflineBanner + children
 */
export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        {/* Skip-to-content for screen readers (Frontend Spec §9) */}
        <a href="#main-content" className="skip-link">
          Skip to main content
        </a>
        <ReactQueryProvider>
          <ThemeProvider>
            <AuthBootstrap>
              <OfflineBanner />
              <ToastProvider />
              <main id="main-content">{children}</main>
            </AuthBootstrap>
          </ThemeProvider>
        </ReactQueryProvider>
      </body>
    </html>
  );
}
