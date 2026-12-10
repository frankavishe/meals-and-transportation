"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect } from "react";
import { ApiError } from "@/lib/api";
import { clearSession, useSession } from "@/lib/session";

/**
 * The signed-in guardian's token for portal pages. Redirects to the login page when
 * there is no session, and `onAuthError` signs out when the API rejects the token.
 */
export function useGuardian() {
  const session = useSession();
  const router = useRouter();

  useEffect(() => {
    if (session === null) router.replace("/guardian/login");
  }, [session, router]);

  const onAuthError = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.code === "UNAUTHENTICATED") {
        clearSession();
        return true;
      }
      return false;
    },
    [],
  );

  return { token: session?.token ?? null, guardian: session?.guardian ?? null, onAuthError };
}
