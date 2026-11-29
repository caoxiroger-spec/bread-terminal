"use client";

import { useEffect, useState } from "react";
import { Check, RotateCcw, Save, Settings } from "lucide-react";
import { api } from "@/services/api";
import { getDefaultTicker, setDefaultTicker } from "@/utils/ticker";
import { PREF_KEYS, writePreferences } from "@/hooks/usePreferences";

type Preferences = {
  default_ticker: string;
  currency: string;
  density: "compact" | "comfortable";
  show_change: boolean;
};

const LOCAL_KEYS = PREF_KEYS;

const FALLBACK: Preferences = {
  default_ticker: "NVDA",
  currency: "USD",
  density: "compact",
  show_change: true,
};

function readLocalPreferences(): Preferences {
  if (typeof window === "undefined") return FALLBACK;
  try {
    return {
      default_ticker: getDefaultTicker(),
      currency: localStorage.getItem(LOCAL_KEYS.currency) || "USD",
      density: (localStorage.getItem(LOCAL_KEYS.density) as Preferences["density"]) || "compact",
      show_change: localStorage.getItem(LOCAL_KEYS.showChange) !== "false",
    };
  } catch {
    return FALLBACK;
  }
}

function writeLocalPreferences(prefs: Preferences) {
  try {
    setDefaultTicker(prefs.default_ticker);
    writePreferences({ currency: prefs.currency, density: prefs.density, show_change: prefs.show_change });
  } catch {
    // ignore
  }
}

function clearLocalPreferences() {
  try {
    setDefaultTicker(FALLBACK.default_ticker);
    for (const key of Object.values(LOCAL_KEYS)) {
      localStorage.removeItem(key);
    }
  } catch {
    // ignore
  }
}

export default function PreferencesPage() {
  const [ticker, setTicker] = useState(FALLBACK.default_ticker);
  const [currency, setCurrency] = useState(FALLBACK.currency);
  const [density, setDensity] = useState<Preferences["density"]>(FALLBACK.density);
  const [showChange, setShowChange] = useState(FALLBACK.show_change);
  const [saved, setSaved] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let mounted = true;

    async function loadPreferences() {
      const local = readLocalPreferences();
      try {
        const remote = await api.get<Preferences>("/user/preferences");
        if (!mounted) return;
        setTicker(remote.default_ticker);
        setCurrency(remote.currency);
        setDensity(remote.density);
        setShowChange(remote.show_change);
        writeLocalPreferences(remote);
      } catch {
        if (!mounted) return;
        setTicker(local.default_ticker);
        setCurrency(local.currency);
        setDensity(local.density);
        setShowChange(local.show_change);
      } finally {
        if (mounted) setLoading(false);
      }
    }

    loadPreferences();
    return () => {
      mounted = false;
    };
  }, []);

  const saveAll = async () => {
    const next: Preferences = {
      default_ticker: ticker.toUpperCase().trim() || FALLBACK.default_ticker,
      currency,
      density,
      show_change: showChange,
    };
    try {
      const savedPrefs = await api.put<Preferences>("/user/preferences", next);
      setTicker(savedPrefs.default_ticker);
      setCurrency(savedPrefs.currency);
      setDensity(savedPrefs.density);
      setShowChange(savedPrefs.show_change);
      writeLocalPreferences(savedPrefs);
    } catch {
      writeLocalPreferences(next);
    }
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  const resetAll = async () => {
    setTicker(FALLBACK.default_ticker);
    setCurrency(FALLBACK.currency);
    setDensity(FALLBACK.density);
    setShowChange(FALLBACK.show_change);
    clearLocalPreferences();
    try {
      await api.put<Preferences>("/user/preferences", FALLBACK);
    } catch {
      // ignore
    }
  };

  return (
    <div className="phone-page phone-preferences max-w-2xl space-y-6 pr-4">
      <div>
        <h1 className="text-2xl font-bold">Preferences</h1>
        <p className="mt-1 text-sm text-terminal-muted">
          Manage the default ticker and display settings used across the terminal.
          {loading ? " Loading saved preferences..." : ""}
        </p>
      </div>

      <div className="panel">
        <div className="panel-header flex items-center gap-2">
          <Settings className="h-4 w-4" /> Preferences
        </div>

        <div className="divide-y divide-terminal-border/50">
          <div className="flex flex-wrap items-center justify-between gap-3 p-4">
            <div>
              <div className="text-sm font-medium">Default ticker</div>
              <div className="text-xs text-terminal-muted">
                Used as the starting company for sidebar and research views.
              </div>
            </div>
            <input
              aria-label="Default ticker"
              value={ticker}
              onChange={(e) => setTicker(e.target.value.toUpperCase())}
              className="input w-32"
              placeholder="NVDA"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 p-4">
            <div>
              <div className="text-sm font-medium">Display currency</div>
              <div className="text-xs text-amber-300">仅保存设置。全站折算需要汇率源,目前行情与模型仍按各自币种显示。</div>
              <div className="text-xs text-terminal-muted">Currency used for formatted values.</div>
            </div>
            <select aria-label="Display currency" value={currency} onChange={(e) => setCurrency(e.target.value)} className="input w-32">
              <option value="USD">USD ($)</option>
              <option value="CNY">CNY (¥)</option>
              <option value="EUR">EUR (€)</option>
            </select>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 p-4">
            <div>
              <div className="text-sm font-medium">List density</div>
              <div className="text-xs text-terminal-muted">Controls spacing in tables and lists.</div>
            </div>
            <div className="flex gap-1">
              {(["compact", "comfortable"] as const).map((item) => (
                <button
                  key={item}
                  onClick={() => setDensity(item)}
                  aria-pressed={density === item}
                  className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    density === item
                      ? "bg-terminal-accent text-white"
                      : "border border-terminal-border text-terminal-muted hover:text-terminal-text"
                  }`}
                >
                  {item === "compact" ? "Compact" : "Comfortable"}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 p-4">
            <div>
              <div className="text-sm font-medium">Show change columns</div>
              <div className="text-xs text-terminal-muted">Displays up/down indicators in market tables.</div>
            </div>
            <label className="flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                aria-label="Show change columns"
                checked={showChange}
                onChange={(e) => setShowChange(e.target.checked)}
                className="accent-terminal-accent"
              />
              <span className="text-sm">{showChange ? "On" : "Off"}</span>
            </label>
          </div>
        </div>

        <div className="flex items-center gap-2 border-t border-terminal-border p-4">
          <button onClick={saveAll} className="btn btn-primary inline-flex items-center gap-1.5">
            {saved ? <Check className="h-4 w-4" /> : <Save className="h-4 w-4" />}
            {saved ? "Saved" : "Save"}
          </button>
          <button onClick={resetAll} className="btn btn-outline inline-flex items-center gap-1.5">
            <RotateCcw className="h-4 w-4" /> Reset
          </button>
        </div>
      </div>

      <div className="panel p-4 text-xs leading-relaxed text-terminal-muted">
        <div className="mb-1 text-xs font-semibold text-terminal-text">Storage</div>
        Preferences are saved to the backend user profile when available, with a local fallback so the
        terminal still remembers your choices offline.
      </div>
    </div>
  );
}
