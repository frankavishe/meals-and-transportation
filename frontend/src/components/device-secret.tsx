"use client";

import { useState } from "react";
import { buttonClass, subtleButtonClass } from "@/app/admin/ui";
import { both } from "@/lib/i18n";

export function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      className={subtleButtonClass}
      onClick={async () => {
        await navigator.clipboard.writeText(text);
        setCopied(true);
      }}
    >
      {both(copied ? "copied" : "copy")}
    </button>
  );
}

/** The device id and secret of a terminal just registered. The secret is shown this once only. */
export function DeviceSecretPanel({ id, secret, onDone }: { id: string; secret: string; onDone: () => void }) {
  return (
    <div role="dialog" aria-modal="false" className="mb-4 rounded-md border-2 border-amber-400 bg-amber-50 p-4">
      <p className="mb-3 text-sm font-semibold text-amber-900">{both("secretOnce")}</p>
      <dl className="flex flex-col gap-2 text-sm">
        <div>
          <dt className="text-xs text-zinc-600">{both("deviceId")}</dt>
          <dd className="flex items-center gap-2">
            <code className="break-all rounded bg-white px-2 py-1">{id}</code>
            <CopyButton text={id} />
          </dd>
        </div>
        <div>
          <dt className="text-xs text-zinc-600">{both("deviceSecret")}</dt>
          <dd className="flex items-center gap-2">
            <code className="break-all rounded bg-white px-2 py-1">{secret}</code>
            <CopyButton text={secret} />
          </dd>
        </div>
      </dl>
      <button type="button" className={`${buttonClass} mt-3`} onClick={onDone}>
        {both("done")}
      </button>
    </div>
  );
}
