"use client";

import { useRef } from "react";
import { ApiError, idempotencyKey } from "@/lib/api";

/**
 * One idempotency key per logical money action. The key is kept when the request never
 * reached the server (so a retry can't double-post) and renewed once the server answered.
 */
export function useIdempotencyKey() {
  const ref = useRef<string | null>(null);
  return {
    current: () => (ref.current ??= idempotencyKey()),
    settle: (error?: unknown) => {
      if (!(error instanceof ApiError && error.code === "NETWORK")) ref.current = null;
    },
  };
}

export function errorMessage(e: unknown): string {
  return e instanceof ApiError ? e.message : String(e);
}
