import type { Metadata } from "next";

export const metadata: Metadata = { title: "Samvad" };

export default function AuthLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-bg-app px-4">
      {/* Brand mark */}
      <div className="mb-8 text-center">
        <h1 className="text-3xl font-bold tracking-tight text-primary">
          Samvad
        </h1>
        <p className="mt-1 text-sm text-text-secondary">
          Real-time messaging, end-to-end encrypted.
        </p>
      </div>

      {/* Card */}
      <div className="w-full max-w-sm rounded-modal bg-bg-panel p-8 shadow-lg">
        {children}
      </div>
    </div>
  );
}
