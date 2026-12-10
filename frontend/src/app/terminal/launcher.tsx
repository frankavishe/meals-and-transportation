"use client";

import { useRouter } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";
import { type Key, both, en, sw } from "@/lib/i18n";
import { type TerminalKind, loadTerminalChoice, saveTerminalChoice } from "@/lib/terminal";

const OPTIONS: { kind: TerminalKind; label: Key }[] = [
  { kind: "canteen", label: "canteenTerminal" },
  { kind: "daladala", label: "daladalaTerminalShort" },
];

const noSubscribe = () => () => {};

export default function Launcher() {
  const router = useRouter();
  // undefined on the server, null when no terminal has been chosen on this device yet.
  const saved = useSyncExternalStore(noSubscribe, loadTerminalChoice, () => undefined);

  useEffect(() => {
    if (saved) router.replace(`/terminal/${saved}`);
  }, [router, saved]);

  function choose(kind: TerminalKind) {
    saveTerminalChoice(kind);
    router.push(`/terminal/${kind}`);
  }

  if (saved !== null) return <p className="p-6 text-sm text-zinc-500">{both("loading")}</p>;
  return (
    <main className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center gap-4 p-6">
      <h1 className="text-center text-xl font-semibold tracking-tight">
        <span className="block">{en("chooseTerminal")}</span>
        <span className="block text-base font-normal text-zinc-600">{sw("chooseTerminal")}</span>
      </h1>
      {OPTIONS.map(({ kind, label }) => (
        <button
          key={kind}
          type="button"
          onClick={() => choose(kind)}
          className="rounded-xl border border-zinc-200 bg-white px-6 py-8 text-2xl font-semibold hover:border-emerald-600"
        >
          {en(label)}
        </button>
      ))}
    </main>
  );
}
