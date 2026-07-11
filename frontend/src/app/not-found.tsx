import Link from "next/link";

export default function NotFound() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-bg-app text-center">
      <p className="text-6xl font-bold text-primary">404</p>
      <p className="text-xl font-semibold text-text-primary">Page not found</p>
      <p className="text-sm text-text-secondary">
        The page you&apos;re looking for doesn&apos;t exist.
      </p>
      <Link
        href="/"
        className="mt-2 rounded-panel bg-primary px-5 py-2.5 text-sm font-semibold text-white hover:bg-primary-hover"
      >
        Back to Samvad
      </Link>
    </div>
  );
}
