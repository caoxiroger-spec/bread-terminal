"use client";

import { useEffect } from "react";
import api from "@/services/api";
import { applyDensity, readPreferences, writePreferences, type DisplayPreferences } from "@/hooks/usePreferences";

/** 启动时先用本地偏好设置密度,再以服务端保存的偏好为准同步一次。 */
export default function PreferencesBoot() {
  useEffect(() => {
    applyDensity(readPreferences().density);
    let active = true;
    api.get<Partial<DisplayPreferences>>("/user/preferences").then((remote) => {
      if (!active || !remote) return;
      const local = readPreferences();
      writePreferences({
        currency: remote.currency || local.currency,
        density: remote.density === "comfortable" ? "comfortable" : remote.density === "compact" ? "compact" : local.density,
        show_change: typeof remote.show_change === "boolean" ? remote.show_change : local.show_change,
      });
    }).catch(() => { /* 后端不可用时保留本地偏好 */ });
    return () => { active = false; };
  }, []);
  return null;
}
