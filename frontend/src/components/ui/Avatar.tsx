"use client";

import * as RadixAvatar from "@radix-ui/react-avatar";
import { cn } from "@/lib/utils";

/** 8 brand-neutral hues for the initials fallback (hashed from user_id). */
const FALLBACK_COLORS = [
  "bg-emerald-500",
  "bg-teal-500",
  "bg-cyan-500",
  "bg-sky-500",
  "bg-violet-500",
  "bg-pink-500",
  "bg-orange-500",
  "bg-lime-500",
] as const;

/** Deterministic color from any string (e.g., user_id). */
function hashColor(input: string): (typeof FALLBACK_COLORS)[number] {
  let hash = 0;
  for (let i = 0; i < input.length; i++) {
    hash = (hash * 31 + input.charCodeAt(i)) >>> 0;
  }
  return FALLBACK_COLORS[hash % FALLBACK_COLORS.length];
}

/** Extract initials: first char of each word, max 2. */
function initials(name: string): string {
  return name
    .trim()
    .split(/\s+/)
    .map((w) => w[0])
    .join("")
    .toUpperCase()
    .slice(0, 2);
}

type AvatarSize = "xs" | "sm" | "md" | "lg" | "xl";

const SIZE_MAP: Record<AvatarSize, string> = {
  xs: "h-6 w-6 text-[10px]",
  sm: "h-8 w-8 text-xs",
  md: "h-10 w-10 text-sm",
  lg: "h-12 w-12 text-base",
  xl: "h-16 w-16 text-lg",
};

interface AvatarProps {
  /** URL for the avatar image (can be null/undefined to use fallback). */
  src?: string | null;
  /** Display name — used for initials fallback. */
  name: string;
  /** User or group ID — used to deterministically pick the fallback color. */
  id?: string;
  size?: AvatarSize;
  className?: string;
  /** Whether to overlay a green "online" dot (Frontend Spec §4.2). */
  showOnlineDot?: boolean;
}

export function Avatar({
  src,
  name,
  id,
  size = "md",
  className,
  showOnlineDot = false,
}: AvatarProps) {
  const colorClass = hashColor(id ?? name);

  return (
    <div className={cn("relative shrink-0", SIZE_MAP[size], className)}>
      <RadixAvatar.Root
        className={cn(
          "flex h-full w-full items-center justify-center overflow-hidden rounded-full",
        )}
      >
        {src && (
          <RadixAvatar.Image
            src={src}
            alt={name}
            className="h-full w-full object-cover"
          />
        )}
        <RadixAvatar.Fallback
          className={cn(
            "flex h-full w-full items-center justify-center rounded-full font-semibold text-white",
            colorClass,
          )}
          delayMs={src ? 300 : 0}
        >
          {initials(name)}
        </RadixAvatar.Fallback>
      </RadixAvatar.Root>

      {showOnlineDot && (
        <span
          aria-hidden="true"
          className="absolute bottom-0 right-0 h-2.5 w-2.5 rounded-full border-2 border-bg-panel bg-success"
        />
      )}
    </div>
  );
}
