"use client";

/**
 * A small promise wrapper over IndexedDB (spec 005 research R7). No package: two stores and a
 * transaction helper are all the terminal needs.
 *
 *   meta     key–value: "seq:<kind>" (last sequence number used), "snapshot:<kind>"
 *   journal  keyPath client_id; indexes by_kind_seq [kind, seq] and by_state
 */

const DB_NAME = "kadi-terminal";
const VERSION = 1;

export type StoreName = "meta" | "journal";

let opening: Promise<IDBDatabase> | null = null;

export function idbSupported(): boolean {
  return typeof indexedDB !== "undefined";
}

export function openDb(): Promise<IDBDatabase> {
  opening ??= new Promise<IDBDatabase>((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains("meta")) db.createObjectStore("meta");
      if (!db.objectStoreNames.contains("journal")) {
        const journal = db.createObjectStore("journal", { keyPath: "client_id" });
        journal.createIndex("by_kind_seq", ["kind", "seq"]);
        journal.createIndex("by_state", "state");
      }
    };
    req.onsuccess = () => {
      const db = req.result;
      // Another tab upgrading the schema: let it, and reopen next time.
      db.onversionchange = () => {
        db.close();
        opening = null;
      };
      resolve(db);
    };
    req.onerror = () => {
      opening = null;
      reject(req.error);
    };
  });
  return opening;
}

/** Wrap a request in a promise. */
export function done<T>(req: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

/**
 * Run `fn` in one transaction and resolve with its result once the transaction has
 * committed, so a caller never sees a write that might still roll back.
 */
export async function tx<T>(
  stores: StoreName[],
  mode: IDBTransactionMode,
  fn: (t: IDBTransaction) => Promise<T> | T,
): Promise<T> {
  const db = await openDb();
  const t = db.transaction(stores, mode);
  const committed = new Promise<void>((resolve, reject) => {
    t.oncomplete = () => resolve();
    t.onerror = () => reject(t.error);
    t.onabort = () => reject(t.error ?? new Error("IndexedDB transaction aborted"));
  });
  let result: T;
  try {
    result = await fn(t);
  } catch (e) {
    try {
      t.abort();
    } catch {
      // already finished
    }
    throw e;
  }
  await committed;
  return result;
}
