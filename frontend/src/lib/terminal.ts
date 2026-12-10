"use client";

/**
 * Canteen terminal client (spec 003, research R3, R7, R8).
 *
 * Every request is signed with the device secret:
 *   HMAC-SHA256(secret, METHOD \n PATH \n TIMESTAMP \n NONCE \n sha256hex(body))
 * The HMAC key is the secret's 64 hex characters as UTF-8 bytes, and the body string that
 * is hashed is exactly the one sent.
 */

import { useSyncExternalStore } from "react";
import { ApiError, BASE, apiError } from "@/lib/api";

export type TerminalDevice = { id: string; secret: string };

export type SessionBrief = { code: string; start_time: string; end_time: string };
export type TerminalItem = { id: string; name: string; price: number; is_meal: boolean };

export type TerminalMenu = {
  canteen: { id: string; name: string };
  device: { id: string; label: string };
  current_session: SessionBrief | null;
  sessions: SessionBrief[];
  items: TerminalItem[];
  server_time: string;
};

export type Lookup = {
  first_name: string;
  class_name: string;
  meals_balance: number;
  daily_limit: number | null;
  spent_today: number;
  remaining_today: number | null;
  current_session: string | null;
  meal_taken_this_session: boolean;
};

export type SaleItem = { menu_item_id: string; name: string; unit_price: number; is_meal: boolean; qty: number };

export type Sale = {
  id: string;
  client_sale_id: string;
  status: "POSTED" | "VOIDED";
  student_id: string;
  first_name: string;
  canteen_id: string;
  device_id: string;
  device_label: string;
  session_code: string | null;
  items: SaleItem[];
  total: number;
  meals_balance_after: number;
  journal_entry_id: string;
  void_entry_id: string | null;
  void_reason: string | null;
  created_at: string;
  voided_at: string | null;
  replayed: boolean;
};

const STORAGE_KEY = "kadi.terminal";

// ---------------------------------------------------------------- device storage

const listeners = new Set<() => void>();
let cachedRaw: string | null = null;
let cachedDevice: TerminalDevice | null = null;

export function loadDevice(): TerminalDevice | null {
  const raw = window.localStorage.getItem(STORAGE_KEY);
  if (raw === cachedRaw) return cachedDevice;
  cachedRaw = raw;
  try {
    const value = raw ? JSON.parse(raw) : null;
    cachedDevice = typeof value?.id === "string" && typeof value?.secret === "string" ? value : null;
  } catch {
    cachedDevice = null;
  }
  return cachedDevice;
}

function emit() {
  for (const listener of listeners) listener();
}

export function saveDevice(device: TerminalDevice): void {
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ id: device.id.trim(), secret: device.secret.trim() }));
  emit();
}

export function forgetDevice(): void {
  window.localStorage.removeItem(STORAGE_KEY);
  emit();
}

function subscribeDevice(listener: () => void) {
  listeners.add(listener);
  const onStorage = (e: StorageEvent) => e.key === STORAGE_KEY && listener();
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

/** The saved terminal device: `undefined` while rendering on the server, `null` when not set up. */
export function useDevice(): TerminalDevice | null | undefined {
  return useSyncExternalStore(subscribeDevice, loadDevice, () => undefined);
}

function subscribeOnline(listener: () => void) {
  window.addEventListener("online", listener);
  window.addEventListener("offline", listener);
  return () => {
    window.removeEventListener("online", listener);
    window.removeEventListener("offline", listener);
  };
}

/** `navigator.onLine`, assumed true on the server. */
export function useOnline(): boolean {
  return useSyncExternalStore(subscribeOnline, () => navigator.onLine, () => true);
}

// ---------------------------------------------------------------- signing

/** WebCrypto is only available in a secure context (HTTPS, or localhost). */
export function signingSupported(): boolean {
  return typeof crypto !== "undefined" && !!crypto.subtle;
}

const encoder = new TextEncoder();

function hex(buffer: ArrayBuffer): string {
  return Array.from(new Uint8Array(buffer), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function sha256Hex(text: string): Promise<string> {
  return hex(await crypto.subtle.digest("SHA-256", encoder.encode(text)));
}

async function hmacHex(secret: string, message: string): Promise<string> {
  const key = await crypto.subtle.importKey("raw", encoder.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, [
    "sign",
  ]);
  return hex(await crypto.subtle.sign("HMAC", key, encoder.encode(message)));
}

/** A UUID v4; falls back to getRandomValues where randomUUID is unavailable. */
export function newSaleId(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

/** Send a signed request as `device`. Throws ApiError (code "NETWORK" when unreachable). */
export async function signedFetch<T>(
  device: TerminalDevice,
  method: "GET" | "POST",
  path: string,
  body?: unknown,
  extraHeaders: Record<string, string> = {},
): Promise<T> {
  if (!signingSupported()) {
    throw new ApiError(0, "INSECURE_CONTEXT", "This terminal needs HTTPS (or localhost) to sign requests.");
  }
  const text = body === undefined ? "" : JSON.stringify(body);
  const ts = String(Math.floor(Date.now() / 1000));
  const nonce = newSaleId();
  const toSign = `${method}\n${path}\n${ts}\n${nonce}\n${await sha256Hex(text)}`;
  const headers: Record<string, string> = {
    "X-Device-Id": device.id,
    "X-Timestamp": ts,
    "X-Nonce": nonce,
    "X-Signature": await hmacHex(device.secret, toSign),
    ...extraHeaders,
  };
  if (body !== undefined) headers["Content-Type"] = "application/json";

  let res: Response;
  try {
    res = await fetch(new URL(path, BASE), {
      method,
      headers,
      body: body === undefined ? undefined : text,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "NETWORK", "Cannot reach the server.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) throw apiError(res.status, res.statusText, data);
  return data as T;
}

export const terminalApi = {
  menu: (device: TerminalDevice) => signedFetch<TerminalMenu>(device, "GET", "/terminal/canteen/menu"),
  lookup: (device: TerminalDevice, card_uid: string) =>
    signedFetch<Lookup>(device, "POST", "/terminal/canteen/lookup", { card_uid }),
  sell: (device: TerminalDevice, clientSaleId: string, card_uid: string, items: { menu_item_id: string; qty: number }[]) =>
    signedFetch<Sale>(device, "POST", "/terminal/canteen/sales", { card_uid, items }, { "Idempotency-Key": clientSaleId }),
};

// ---------------------------------------------------------------- Web NFC

type NDEFReadingEvent = Event & { serialNumber: string };

declare global {
  interface NDEFReader extends EventTarget {
    scan(options?: { signal?: AbortSignal }): Promise<void>;
    onreading: ((event: NDEFReadingEvent) => void) | null;
    onreadingerror: ((event: Event) => void) | null;
  }
  var NDEFReader: { prototype: NDEFReader; new (): NDEFReader } | undefined;
}

/** Web NFC: Chrome on Android, in a secure context. */
export function nfcSupported(): boolean {
  return typeof window !== "undefined" && "NDEFReader" in window && window.isSecureContext;
}

/** Wait for one card tap and resolve with its UID (e.g. "04:a2:3b:1c:55:80"). */
export async function scanCardOnce(signal: AbortSignal): Promise<string> {
  const Reader = globalThis.NDEFReader;
  if (!Reader || !nfcSupported()) throw new Error("NFC_UNSUPPORTED");
  const reader = new Reader();
  await reader.scan({ signal });
  return new Promise<string>((resolve, reject) => {
    reader.onreading = (event) => resolve(event.serialNumber);
    reader.onreadingerror = () => reject(new Error("NFC_READ_ERROR"));
    signal.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")), { once: true });
  });
}
