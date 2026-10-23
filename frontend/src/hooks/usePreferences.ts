"use client";

import { useEffect, useState } from "react";

/** 显示偏好:与设置页共用同一组 localStorage 键;设置页保存后派发 bread:prefs 事件,全站即时生效。 */
export type DisplayPreferences = { currency: string; density: "compact" | "comfortable"; show_change: boolean };

export const PREF_KEYS = { currency: "terminal.prefs.currency", density: "terminal.prefs.density", showChange: "terminal.prefs.showChange" } as const;
export const DEFAULT_PREFERENCES: DisplayPreferences = { currency: "USD", density: "compact", show_change: true };
export const PREFS_EVENT = "bread:prefs";

export function readPreferences(): DisplayPreferences {
  if (typeof window === "undefined") return DEFAULT_PREFERENCES;
  try {
    const density = localStorage.getItem(PREF_KEYS.density);
    return {
      currency: localStorage.getItem(PREF_KEYS.currency) || DEFAULT_PREFERENCES.currency,
      density: density === "comfortable" ? "comfortable" : "compact",
      show_change: localStorage.getItem(PREF_KEYS.showChange) !== "false",
    };
  } catch {
    return DEFAULT_PREFERENCES;
  }
}

export function writePreferences(prefs: DisplayPreferences) {
  try {
    localStorage.setItem(PREF_KEYS.currency, prefs.currency);
    localStorage.setItem(PREF_KEYS.density, prefs.density);
    localStorage.setItem(PREF_KEYS.showChange, String(prefs.show_change));
  } catch { /* 无存储权限时仅在本次会话生效 */ }
  applyDensity(prefs.density);
  window.dispatchEvent(new Event(PREFS_EVENT));
}

export function applyDensity(density: DisplayPreferences["density"]) {
  if (typeof document !== "undefined") document.documentElement.dataset.density = density;
}

export function usePreferences(): DisplayPreferences {
  const [prefs, setPrefs] = useState<DisplayPreferences>(DEFAULT_PREFERENCES);
  useEffect(() => {
    const sync = () => setPrefs(readPreferences());
    sync();
    window.addEventListener(PREFS_EVENT, sync);
    window.addEventListener("storage", sync);
    return () => { window.removeEventListener(PREFS_EVENT, sync); window.removeEventListener("storage", sync); };
  }, []);
  return prefs;
}
