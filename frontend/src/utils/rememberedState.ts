import { useEffect, useState } from "react";

// Memory only: searches can hold client names, so they never reach browser storage or the address bar.
const remembered = new Map<string, unknown>();

/** Called on sign-out, so the next person on this computer starts clean. */
export function forgetRememberedState() {
  remembered.clear();
}

/** Like useState, but the value survives leaving the page, until sign-out or reload. */
export function useRememberedState<T>(key: string, initial: T) {
  const [value, setValue] = useState<T>(() =>
    remembered.has(key) ? (remembered.get(key) as T) : initial,
  );
  useEffect(() => {
    remembered.set(key, value);
  }, [key, value]);
  return [value, setValue] as const;
}
