"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Camera } from "lucide-react";
import { updateMyProfile } from "@/lib/api/users";
import { useAuthStore } from "@/stores/authStore";
import { Avatar } from "@/components/ui/Avatar";
import { toast } from "@/components/ui/Toast";
import { ApiError } from "@/lib/api/errors";

export default function ProfileSettingsPage() {
  const { user, updateUser } = useAuthStore();
  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [username, setUsername] = useState(user?.username ?? "");
  const [about, setAbout] = useState(user?.about ?? "");
  const [errors, setErrors] = useState<Record<string, string>>({});

  const updateMutation = useMutation({
    mutationFn: () =>
      updateMyProfile({
        full_name: fullName.trim() || undefined,
        username: username.trim() || null,
        about: about.trim() || undefined,
      }),
    onSuccess: (updated) => {
      updateUser(updated);
      toast.success("Profile updated");
      setErrors({});
    },
    onError: (err) => {
      if (err instanceof ApiError && err.details) {
        setErrors(err.details as Record<string, string>);
      } else {
        toast.error(
          err instanceof ApiError ? err.message : "Failed to update profile",
        );
      }
    },
  });

  function validate(): boolean {
    const next: Record<string, string> = {};
    if (fullName.trim().length < 2)
      next.full_name = "Name must be at least 2 characters.";
    if (fullName.trim().length > 100)
      next.full_name = "Name must be 100 characters or less.";
    if (username.trim() && !/^[a-zA-Z0-9_]{3,50}$/.test(username.trim())) {
      next.username =
        "Username must be 3–50 alphanumeric characters or underscores.";
    }
    if (about.length > 500)
      next.about = "About must be 500 characters or less.";
    setErrors(next);
    return Object.keys(next).length === 0;
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (validate()) updateMutation.mutate();
  }

  return (
    <div className="max-w-xl">
      <h2 className="mb-6 text-xl font-semibold text-text-primary">Profile</h2>
      <form onSubmit={handleSubmit} noValidate className="space-y-6">
        {/* Avatar */}
        <div className="flex flex-col items-center gap-4">
          <div className="relative">
            <Avatar
              src={user?.avatar_url}
              name={user?.full_name ?? ""}
              id={user?.id}
              size="xl"
            />
            <button
              type="button"
              aria-label="Change profile photo"
              className="absolute bottom-0 right-0 rounded-full bg-primary p-1.5 text-white shadow"
            >
              <Camera className="h-4 w-4" />
            </button>
          </div>
        </div>

        <Field label="Name" error={errors.full_name}>
          <input
            type="text"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            maxLength={100}
            aria-invalid={!!errors.full_name}
            className="w-full rounded-panel border border-border bg-bg-panel px-3 py-2.5 text-sm text-text-primary focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
          />
        </Field>

        <Field
          label="Username"
          hint="3–50 alphanumeric characters or underscores."
          error={errors.username}
        >
          <div className="relative">
            <span className="absolute left-3 top-1/2 -translate-y-1/2 text-sm text-text-secondary">
              @
            </span>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value.replace(/\s/g, ""))}
              maxLength={50}
              aria-invalid={!!errors.username}
              className="w-full rounded-panel border border-border bg-bg-panel py-2.5 pl-7 pr-3 text-sm text-text-primary focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
            />
          </div>
        </Field>

        <Field label="About" hint={`${about.length}/500`} error={errors.about}>
          <textarea
            value={about}
            onChange={(e) => setAbout(e.target.value)}
            maxLength={500}
            rows={3}
            aria-invalid={!!errors.about}
            className="w-full resize-none rounded-panel border border-border bg-bg-panel px-3 py-2.5 text-sm text-text-primary focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
          />
        </Field>

        <button
          type="submit"
          disabled={updateMutation.isPending}
          className="rounded-panel bg-primary px-6 py-2.5 text-sm font-semibold text-white hover:bg-primary-hover disabled:opacity-50"
        >
          {updateMutation.isPending ? "Saving…" : "Save changes"}
        </button>
      </form>
    </div>
  );
}

function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: string;
  error?: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <label className="mb-1.5 block text-sm font-medium text-text-primary">
        {label}
      </label>
      {children}
      {hint && !error && (
        <p className="mt-1 text-xs text-text-secondary">{hint}</p>
      )}
      {error && (
        <p role="alert" className="mt-1 text-xs text-danger">
          {error}
        </p>
      )}
    </div>
  );
}
