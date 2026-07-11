import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";

export const metadata: Metadata = { title: "Settings" };

const SETTINGS_LINKS = [
  { href: "/settings/profile", label: "Profile" },
  { href: "/settings/privacy", label: "Privacy" },
  { href: "/settings/notifications", label: "Notifications" },
  { href: "/settings/appearance", label: "Appearance" },
  { href: "/settings/sessions", label: "Linked Devices" },
  { href: "/settings/account", label: "Account" },
];

export default function SettingsLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className="flex h-full">
      {/* Settings nav */}
      <nav
        className="w-72 shrink-0 border-r border-border bg-bg-panel"
        aria-label="Settings navigation"
      >
        <div className="flex items-center gap-3 border-b border-border px-4 py-3">
          <Link
            href="/"
            aria-label="Back to chats"
            className="text-text-secondary hover:text-text-primary"
          >
            <ArrowLeft className="h-5 w-5" />
          </Link>
          <h1 className="text-lg font-semibold text-text-primary">Settings</h1>
        </div>
        <ul>
          {SETTINGS_LINKS.map((link) => (
            <li key={link.href}>
              <Link
                href={link.href}
                className="block px-4 py-3 text-sm text-text-primary hover:bg-bg-app"
              >
                {link.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>

      {/* Settings content */}
      <div className="flex-1 overflow-y-auto bg-bg-app p-6">{children}</div>
    </div>
  );
}
