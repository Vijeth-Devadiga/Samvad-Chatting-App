"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError } from "@/lib/api/errors";

/**
 * Creates a fresh QueryClient per-browser session.
 * Using `useState` (not a module-level singleton) prevents the same instance
 * from being shared across server requests when Next.js pre-renders.
 */
export function ReactQueryProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            // Don't refetch on window-focus by default — WS events drive updates.
            refetchOnWindowFocus: false,
            // Fresh for 60s; WS events keep cache current, so polling is unnecessary.
            staleTime: 60_000,
            retry: (count, error) => {
              // Don't retry auth errors — the 401 handler in the API client deals with those.
              if (error instanceof ApiError && error.isAuthExpired)
                return false;
              return count < 2;
            },
          },
          mutations: {
            // Mutations never retry automatically; optimistic updates handle UX.
            retry: false,
          },
        },
      }),
  );

  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
