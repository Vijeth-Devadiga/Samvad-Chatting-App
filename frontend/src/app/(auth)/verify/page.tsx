"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { verifyOtp } from "@/lib/api/auth";
import { useAuthStore } from "@/stores/authStore";
import { ApiError } from "@/lib/api/errors";
import { toast } from "@/components/ui/Toast";

/**
 * OTP entry screen (Route `/verify`).
 * Expects `otp_request_id`, `otp_phone`, `otp_is_new_user` in sessionStorage
 * from the login page. Guards against direct navigation without those values.
 */
export default function VerifyPage() {
  const router = useRouter();
  const { setSession } = useAuthStore();

  const [otp, setOtp] = useState(["", "", "", "", "", ""]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [phone, setPhone] = useState("");
  const inputRefs = useRef<(HTMLInputElement | null)[]>([]);

  useEffect(() => {
    const requestId = sessionStorage.getItem("otp_request_id");
    const storedPhone = sessionStorage.getItem("otp_phone");
    if (!requestId || !storedPhone) {
      // No active OTP session — redirect back to login
      router.replace("/login");
      return;
    }
    setPhone(storedPhone);
    inputRefs.current[0]?.focus();
  }, [router]);

  function handleDigitChange(index: number, value: string) {
    if (!/^\d?$/.test(value)) return; // Only single digit or empty
    const next = [...otp];
    next[index] = value;
    setOtp(next);
    setError(null);

    if (value && index < 5) {
      inputRefs.current[index + 1]?.focus();
    }

    // Auto-submit when all 6 digits are entered
    if (value && next.every(Boolean)) {
      void submitOtp(next.join(""));
    }
  }

  function handleKeyDown(index: number, e: React.KeyboardEvent) {
    if (e.key === "Backspace" && !otp[index] && index > 0) {
      inputRefs.current[index - 1]?.focus();
    }
  }

  function handlePaste(e: React.ClipboardEvent) {
    e.preventDefault();
    const pasted = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 6);
    if (!pasted) return;
    const next = [...otp];
    for (let i = 0; i < pasted.length; i++) next[i] = pasted[i];
    setOtp(next);
    inputRefs.current[Math.min(pasted.length, 5)]?.focus();
    if (next.every(Boolean)) void submitOtp(next.join(""));
  }

  async function submitOtp(code: string) {
    const requestId = sessionStorage.getItem("otp_request_id");
    const isNewUser = sessionStorage.getItem("otp_is_new_user") === "true";
    if (!requestId) return;

    setIsLoading(true);
    setError(null);

    try {
      const result = await verifyOtp({
        request_id: requestId,
        otp: code,
        device_info: {
          device_name: navigator.userAgent.slice(0, 100),
          device_type: "web",
        },
      });

      // Clear OTP session data — single-use
      sessionStorage.removeItem("otp_request_id");
      sessionStorage.removeItem("otp_phone");
      sessionStorage.removeItem("otp_is_new_user");

      // Access token stored in memory only (Frontend Spec §6.1)
      setSession(result.access_token, result.user);

      // 201 = new registration → go through onboarding
      if (isNewUser) {
        router.replace("/onboarding");
      } else {
        router.replace("/");
      }
    } catch (err) {
      setOtp(["", "", "", "", "", ""]);
      inputRefs.current[0]?.focus();

      if (err instanceof ApiError) {
        if (err.status === 423) {
          setError("Too many failed attempts. Your account is temporarily locked.");
        } else if (err.code === "ERR-AUTH-003") {
          setError("This OTP has expired. Please go back and request a new one.");
        } else {
          const attemptsMatch = err.message.match(/(\d+) attempt/);
          const remaining = attemptsMatch ? attemptsMatch[1] : null;
          setError(
            remaining
              ? `Incorrect OTP. ${remaining} attempt${Number(remaining) === 1 ? "" : "s"} remaining.`
              : "Incorrect OTP. Please try again.",
          );
        }
      } else {
        toast.error("Something went wrong. Please try again.");
      }
    } finally {
      setIsLoading(false);
    }
  }

  const maskedPhone = phone
    ? phone.slice(0, -4).replace(/\d/g, "*") + phone.slice(-4)
    : "your number";

  return (
    <div>
      <h2 className="mb-2 text-xl font-semibold text-text-primary">
        Verify your number
      </h2>
      <p className="mb-6 text-sm text-text-secondary">
        Enter the 6-digit code sent to {maskedPhone}.
      </p>

      <fieldset disabled={isLoading}>
        <legend className="sr-only">One-time password</legend>
        {/* 6-digit OTP input */}
        <div
          className="flex gap-2"
          onPaste={handlePaste}
          aria-label="OTP input"
        >
          {otp.map((digit, i) => (
            <input
              key={i}
              ref={(el) => { inputRefs.current[i] = el; }}
              type="text"
              inputMode="numeric"
              pattern="\d"
              maxLength={1}
              value={digit}
              onChange={(e) => handleDigitChange(i, e.target.value)}
              onKeyDown={(e) => handleKeyDown(i, e)}
              aria-label={`OTP digit ${i + 1}`}
              aria-invalid={!!error}
              className="h-12 w-10 rounded-panel border border-border bg-bg-app text-center text-lg font-semibold text-text-primary focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary disabled:opacity-60"
            />
          ))}
        </div>
      </fieldset>

      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}

      {isLoading && (
        <p className="mt-3 text-sm text-text-secondary" aria-live="polite">
          Verifying…
        </p>
      )}

      <div className="mt-6 flex flex-col gap-3">
        <button
          type="button"
          disabled={isLoading}
          onClick={() => {
            const code = otp.join("");
            if (code.length === 6) void submitOtp(code);
            else setError("Please enter the full 6-digit code.");
          }}
          className="w-full rounded-panel bg-primary py-2.5 font-semibold text-text-on-primary hover:bg-primary-hover disabled:opacity-50"
        >
          Verify
        </button>
        <button
          type="button"
          onClick={() => router.back()}
          className="text-sm text-text-secondary underline"
        >
          Use a different number
        </button>
      </div>
    </div>
  );
}
