"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Phone, User } from "lucide-react";
import { registerDirect, login } from "@/lib/api/auth";
import { ApiError } from "@/lib/api/errors";
import { toast } from "@/components/ui/Toast";
import { useAuthStore } from "@/stores/authStore";
import { socket } from "@/lib/socket";

/**
 * Phone entry screen (Route `/login`).
 *
 * FIX #14 — The register call previously sent `full_name: "New User"` as a
 * hardcoded placeholder. This name was visible to other users from the moment
 * the account was created until the onboarding screen saved the real name —
 * a window that could be minutes long if the network was slow or the user
 * navigated away.
 *
 * Fix: for new registrations, collect the full name on this page before
 * sending the register request. The field is only shown after a 409 confirms
 * the number is not already registered, so returning users are not bothered.
 *
 * Flow:
 *   1. User enters phone → we try POST /auth/login first.
 *      - 200 → existing user, proceed to /verify.
 *      - 404 → new user, show the name field.
 *   2. New user enters name → we POST /auth/register with the real name.
 *   3. Both paths store request_id in sessionStorage and navigate to /verify.
 */
type Step = "phone" | "name";

export default function LoginPage() {
  const router = useRouter();
  const [step, setStep] = useState<Step>("phone");
  const [phone, setPhone] = useState("");
  const [fullName, setFullName] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  /** Step 1: try login; if 404 (new user) advance to name collection. */
  async function handlePhoneSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);

    const trimmed = phone.trim();
    if (!trimmed) {
      setError("Please enter your phone number.");
      return;
    }
    // Basic E.164 sanity check — full validation is on the server.
    if (!/^\+[1-9]\d{6,14}$/.test(trimmed)) {
      setError(
        "Please enter a valid international phone number starting with + and your country code.",
      );
      return;
    }

    setIsLoading(true);
    try {
      // Attempt login first — this tells us if the number is already registered.
      const result = await login({ phone_number: trimmed });
      sessionStorage.setItem("otp_request_id", result.request_id);
      sessionStorage.setItem("otp_phone", trimmed);
      sessionStorage.setItem("otp_is_new_user", "false");
      router.push("/verify");
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        // Number not found → new user; collect their name before registering.
        setStep("name");
      } else if (err instanceof ApiError) {
        handleApiError(err);
      } else {
        toast.error("Something went wrong. Please try again.");
      }
    } finally {
      setIsLoading(false);
    }
  }

  /** Step 2 (new users only): collect name, then register directly (TEMP: no OTP). */
  async function handleNameSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);

    const trimmedName = fullName.trim();
    if (trimmedName.length < 2) {
      setError("Name must be at least 2 characters.");
      return;
    }
    if (trimmedName.length > 100) {
      setError("Name must be 100 characters or less.");
      return;
    }

    setIsLoading(true);
    try {
      // TEMP DEV: register directly without OTP verification.
      const result = await registerDirect({
        phone_number: phone.trim(),
        full_name: trimmedName,
      });

      // Set session and connect socket, same as /verify does after OTP.
      const { setSession } = useAuthStore.getState();
      setSession(result.access_token, result.user);
      socket.connect(result.access_token);

      router.replace("/onboarding");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // Already registered — fall back to normal login OTP flow.
        try {
          const loginResult = await login({ phone_number: phone.trim() });
          sessionStorage.setItem("otp_request_id", loginResult.request_id);
          sessionStorage.setItem("otp_phone", phone.trim());
          sessionStorage.setItem("otp_is_new_user", "false");
          router.push("/verify");
        } catch (loginErr) {
          if (loginErr instanceof ApiError) handleApiError(loginErr);
          else toast.error("Something went wrong. Please try again.");
        }
      } else if (err instanceof ApiError) {
        handleApiError(err);
      } else {
        toast.error("Something went wrong. Please try again.");
      }
    } finally {
      setIsLoading(false);
    }
  }

  function handleApiError(err: ApiError) {
    if (err.status === 429) {
      setError("Too many attempts. Please wait a few minutes and try again.");
    } else if (err.status === 403) {
      setError("This account has been suspended. Please contact support.");
    } else {
      setError(err.message);
    }
  }

  if (step === "phone") {
    return (
      <form onSubmit={handlePhoneSubmit} noValidate>
        <h2 className="mb-6 text-xl font-semibold text-text-primary">
          Enter your phone number
        </h2>

        <div className="space-y-4">
          <div>
            <label htmlFor="phone" className="sr-only">
              Phone number (international format)
            </label>
            <div className="relative">
              <Phone
                aria-hidden="true"
                className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-text-secondary"
              />
              <input
                id="phone"
                type="tel"
                name="phone"
                autoComplete="tel"
                placeholder="+91 98765 43210"
                value={phone}
                onChange={(e) => {
                  setPhone(e.target.value);
                  setError(null);
                }}
                disabled={isLoading}
                aria-describedby={error ? "phone-error" : "phone-hint"}
                aria-invalid={!!error}
                className="w-full rounded-panel border border-border bg-bg-app py-2.5 pl-10 pr-3 text-base text-text-primary placeholder:text-text-secondary focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary disabled:opacity-60"
              />
            </div>
            {error ? (
              <p
                id="phone-error"
                role="alert"
                className="mt-2 text-sm text-danger"
              >
                {error}
              </p>
            ) : (
              <p id="phone-hint" className="mt-2 text-xs text-text-secondary">
                Include country code, e.g. +91 for India.
              </p>
            )}
          </div>

          <button
            type="submit"
            disabled={isLoading || !phone.trim()}
            className="w-full rounded-panel bg-primary py-2.5 text-base font-semibold text-text-on-primary hover:bg-primary-hover disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isLoading ? "Checking…" : "Continue"}
          </button>
        </div>

        <p className="mt-6 text-center text-xs text-text-secondary">
          By continuing, you agree to our{" "}
          <a href="#" className="text-primary underline">
            Terms of Service
          </a>{" "}
          and{" "}
          <a href="#" className="text-primary underline">
            Privacy Policy
          </a>
          .
        </p>
      </form>
    );
  }

  // Step "name" — only reached by new users.
  return (
    <form onSubmit={handleNameSubmit} noValidate>
      <h2 className="mb-2 text-xl font-semibold text-text-primary">
        What&apos;s your name?
      </h2>
      <p className="mb-6 text-sm text-text-secondary">
        We&apos;ll create your account for{" "}
        <span className="font-medium text-text-primary">{phone}</span>.
      </p>

      <div className="space-y-4">
        <div>
          <label htmlFor="full-name" className="sr-only">
            Full name
          </label>
          <div className="relative">
            <User
              aria-hidden="true"
              className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-text-secondary"
            />
            <input
              id="full-name"
              type="text"
              name="full_name"
              autoComplete="name"
              placeholder="Your full name"
              value={fullName}
              onChange={(e) => {
                setFullName(e.target.value);
                setError(null);
              }}
              autoFocus
              maxLength={100}
              disabled={isLoading}
              aria-describedby={error ? "name-error" : undefined}
              aria-invalid={!!error}
              className="w-full rounded-panel border border-border bg-bg-app py-2.5 pl-10 pr-3 text-base text-text-primary placeholder:text-text-secondary focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary disabled:opacity-60"
            />
          </div>
          {error && (
            <p
              id="name-error"
              role="alert"
              className="mt-2 text-sm text-danger"
            >
              {error}
            </p>
          )}
        </div>

        <button
          type="submit"
          disabled={isLoading || fullName.trim().length < 2}
          className="w-full rounded-panel bg-primary py-2.5 text-base font-semibold text-text-on-primary hover:bg-primary-hover disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isLoading ? "Creating account…" : "Create account"}
        </button>

        <button
          type="button"
          onClick={() => {
            setStep("phone");
            setError(null);
          }}
          className="w-full text-sm text-text-secondary underline"
        >
          Use a different number
        </button>
      </div>
    </form>
  );
}
