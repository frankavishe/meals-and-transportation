"use client";

import { useSyncExternalStore } from "react";
import type { GuardianSession, Me } from "@/lib/api";

/**
 * Guardian session in localStorage (research R7). The API lives on another origin, so a
 * bearer token is simpler than cross-site cookies for now; revisit in the Phase 7 review.
 */
const KEY = "kadi.guardian.session";
const listeners = new Set<() => void>();

type Stored = { token: string; expires_at: string; guardian: Me };

let cachedRaw: string | null = null;
let cachedValue: Stored | null = null;

function read(): Stored | null {
  const raw = window.localStorage.getItem(KEY);
  if (raw === cachedRaw) return cachedValue;
  cachedRaw = raw;
  try {
    const parsed = raw ? (JSON.parse(raw) as Stored) : null;
    cachedValue = parsed && new Date(parsed.expires_at) > new Date() ? parsed : null;
  } catch {
    cachedValue = null;
  }
  return cachedValue;
}

function emit() {
  for (const listener of listeners) listener();
}

export function saveSession(session: GuardianSession) {
  window.localStorage.setItem(KEY, JSON.stringify(session));
  emit();
}

export function clearSession() {
  window.localStorage.removeItem(KEY);
  emit();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  const onStorage = (e: StorageEvent) => e.key === KEY && listener();
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

/** `undefined` while rendering on the server, `null` when signed out. */
export function useSession(): Stored | null | undefined {
  return useSyncExternalStore(subscribe, read, () => undefined);
}
