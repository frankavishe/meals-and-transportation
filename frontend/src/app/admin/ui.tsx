"use client";

import type { ReactNode } from "react";
import { type Key, en, sw } from "@/lib/i18n";

/** Bilingual label: English with the Swahili translation beneath. */
export function L({ k }: { k: Key }) {
  return (
    <span className="inline-flex flex-col leading-tight">
      <span>{en(k)}</span>
      <span className="text-xs font-normal text-zinc-500">{sw(k)}</span>
    </span>
  );
}

export function Section({ title, children, aside }: { title: Key; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="rounded-lg border border-zinc-200 bg-white p-5">
      <div className="mb-4 flex items-start justify-between gap-4">
        <h2 className="text-base font-semibold">
          <L k={title} />
        </h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

export function Field({ label, children }: { label: Key; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-sm font-medium text-zinc-700">
      <L k={label} />
      {children}
    </label>
  );
}

export const inputClass =
  "rounded-md border border-zinc-300 bg-white px-3 py-2 text-sm text-zinc-900 focus:border-emerald-600 focus:outline-none focus:ring-2 focus:ring-emerald-600/20";

export const buttonClass =
  "rounded-md bg-emerald-700 px-3 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-50";

export const subtleButtonClass =
  "rounded-md border border-zinc-300 px-2.5 py-1 text-xs font-medium text-zinc-700 hover:bg-zinc-50 disabled:opacity-50";

export function ErrorText({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <p role="alert" className="mt-2 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
      {error}
    </p>
  );
}
