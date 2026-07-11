import { cn } from "@/lib/utils";

interface SkeletonProps {
  className?: string;
}

export function Skeleton({ className }: SkeletonProps) {
  return (
    <div
      className={cn(
        "animate-pulse rounded-md bg-text-secondary/20",
        className,
      )}
    />
  );
}

/** 8 skeleton rows mimicking the ConversationListItem layout. */
export function ConversationListSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading conversations">
      {Array.from({ length: 8 }).map((_, i) => (
        <div key={i} className="flex items-center gap-3 px-4 py-3">
          <Skeleton className="h-12 w-12 shrink-0 rounded-full" />
          <div className="flex-1 space-y-2">
            <div className="flex justify-between">
              <Skeleton className="h-4 w-32" />
              <Skeleton className="h-3 w-10" />
            </div>
            <Skeleton className="h-3 w-48" />
          </div>
        </div>
      ))}
    </div>
  );
}

/** Alternating bubble placeholders for the message list (3 left, 2 right pattern). */
export function MessageListSkeleton() {
  const pattern = ["left", "left", "left", "right", "right"] as const;
  return (
    <div aria-busy="true" aria-label="Loading messages" className="space-y-3 p-4">
      {pattern.map((side, i) => (
        <div
          key={i}
          className={cn(
            "flex gap-2",
            side === "right" && "flex-row-reverse",
          )}
        >
          {side === "left" && (
            <Skeleton className="h-8 w-8 shrink-0 rounded-full" />
          )}
          <Skeleton
            className={cn(
              "h-10 rounded-bubble",
              side === "left" ? "w-48" : "w-40",
            )}
          />
        </div>
      ))}
    </div>
  );
}
