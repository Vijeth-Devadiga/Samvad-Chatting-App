"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/stores/authStore";
import { updateMyProfile } from "@/lib/api/users";
import { toast } from "@/components/ui/Toast";

export default function OnboardingPage() {
  const router = useRouter();
  const { user, updateUser } = useAuthStore();
  const [name, setName] = useState(user?.full_name ?? "");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = name.trim();
    if (trimmed.length < 2) {
      setError("Name must be at least 2 characters.");
      return;
    }
    if (trimmed.length > 100) {
      setError("Name must be 100 characters or less.");
      return;
    }
    setIsLoading(true);
    setError(null);
    try {
      const updated = await updateMyProfile({ full_name: trimmed });
      updateUser(updated);
      router.replace("/");
    } catch {
      toast.error("Failed to save your name. Please try again.");
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate>
      <h2 className="mb-2 text-xl font-semibold text-text-primary">
        What&apos;s your name?
      </h2>
      <p className="mb-6 text-sm text-text-secondary">
        This is how you&apos;ll appear to other Samvad users.
      </p>
      <div className="space-y-4">
        <div>
          <label htmlFor="full-name" className="sr-only">
            Full name
          </label>
          <input
            id="full-name"
            type="text"
            autoComplete="name"
            placeholder="Your full name"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              setError(null);
            }}
            maxLength={100}
            disabled={isLoading}
            aria-describedby={error ? "name-error" : undefined}
            aria-invalid={!!error}
            className="w-full rounded-panel border border-border bg-bg-app px-3 py-2.5 text-base text-text-primary placeholder:text-text-secondary focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary disabled:opacity-60"
          />
          {error && (
            <p
              id="name-error"
              role="alert"
              className="mt-1 text-sm text-danger"
            >
              {error}
            </p>
          )}
        </div>
        <button
          type="submit"
          disabled={isLoading || name.trim().length < 2}
          className="w-full rounded-panel bg-primary py-2.5 font-semibold text-text-on-primary hover:bg-primary-hover disabled:opacity-50"
        >
          {isLoading ? "Saving…" : "Get started"}
        </button>
      </div>
    </form>
  );
}
