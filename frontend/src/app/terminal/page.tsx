import type { Metadata } from "next";
import { Suspense } from "react";
import { both } from "@/lib/i18n";
import Launcher from "./launcher";

export const metadata: Metadata = {
  title: "Kadi Moja · Terminal",
};

// The installed app starts here (manifest start_url) and opens the chosen terminal.
export default function TerminalLauncherPage() {
  return (
    <div className="flex min-h-full flex-1 flex-col bg-zinc-50">
      <Suspense fallback={<p className="p-6 text-sm text-zinc-500">{both("loading")}</p>}>
        <Launcher />
      </Suspense>
    </div>
  );
}
