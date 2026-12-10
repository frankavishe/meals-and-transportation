"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { ErrorText, Field, L, Section, buttonClass, inputClass, subtleButtonClass } from "@/app/admin/ui";
import { guardianApi } from "@/lib/api";
import { both } from "@/lib/i18n";
import { errorMessage } from "@/lib/idempotency";
import { saveSession } from "@/lib/session";

export default function LoginPage() {
  const router = useRouter();
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<"phone" | "code">("phone");
  const [devCode, setDevCode] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function requestCode(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await guardianApi.requestCode(phone);
      setDevCode(res.dev_code);
      setCode("");
      setStep("code");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function verify(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      saveSession(await guardianApi.verifyCode(phone, code));
      router.push("/guardian");
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto flex max-w-sm flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight">
        <L k="guardianPortal" />
      </h1>
      <Section title="signIn">
        {step === "phone" ? (
          <form onSubmit={requestCode} className="flex flex-col gap-3">
            <Field label="phone">
              <input
                className={inputClass}
                inputMode="tel"
                autoComplete="tel"
                placeholder="0712 345 678"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                required
              />
            </Field>
            <button className={buttonClass} disabled={busy || !phone.trim()}>
              {both("sendCode")}
            </button>
          </form>
        ) : (
          <form onSubmit={verify} className="flex flex-col gap-3">
            <p className="text-sm text-zinc-600">
              <L k="codeSent" />
            </p>
            {devCode && (
              <p className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800">
                {both("devCode")}: <strong className="font-mono tracking-widest">{devCode}</strong>
              </p>
            )}
            <Field label="code">
              <input
                className={`${inputClass} font-mono tracking-widest`}
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="\d{6}"
                maxLength={6}
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                required
                autoFocus
              />
            </Field>
            <button className={buttonClass} disabled={busy || code.length !== 6}>
              {both("signIn")}
            </button>
            <button type="button" className={subtleButtonClass} onClick={() => setStep("phone")}>
              {both("changePhone")}
            </button>
          </form>
        )}
        <ErrorText error={error} />
      </Section>
    </div>
  );
}
