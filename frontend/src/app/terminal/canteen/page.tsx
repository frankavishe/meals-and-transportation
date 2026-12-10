import type { Metadata } from "next";
import { Suspense } from "react";
import { both } from "@/lib/i18n";
import Terminal from "./terminal";

export const metadata: Metadata = {
  title: "Kadi Moja · Canteen terminal",
};

// The terminal reads its device and the network state on the client only.
export default function CanteenTerminalPage() {
  return (
    <div className="flex min-h-full flex-1 flex-col bg-zinc-50">
      <Suspense fallback={<p className="p-6 text-sm text-zinc-500">{both("loading")}</p>}>
        <Terminal />
      </Suspense>
    </div>
  );
}
