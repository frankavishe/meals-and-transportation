"use client";

import { useRouter } from "next/navigation";
import { subtleButtonClass } from "@/app/admin/ui";
import { both } from "@/lib/i18n";
import { clearSession, useSession } from "@/lib/session";

export default function SignOut() {
  const session = useSession();
  const router = useRouter();
  if (!session) return null;
  return (
    <div className="flex items-center gap-3 text-sm">
      <span className="text-zinc-600">{session.guardian.name}</span>
      <button
        type="button"
        className={subtleButtonClass}
        onClick={() => {
          clearSession();
          router.push("/guardian/login");
        }}
      >
        {both("signOut")}
      </button>
    </div>
  );
}
