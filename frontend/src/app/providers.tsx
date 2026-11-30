"use client";

import Link from "next/link";
import { createContext, useContext, useSyncExternalStore } from "react";
import { Theme } from "@astryxdesign/core/theme";
import { LinkProvider } from "@astryxdesign/core/Link";
import { neutralTheme } from "@astryxdesign/theme-neutral/built";
import { applyThemePreference, readThemePreference, subscribeThemePreference, type ThemePreference } from "@/lib/theme";

const ThemePreferenceContext = createContext<{
  mode: ThemePreference;
  setMode: (value: ThemePreference) => void;
}>({
  mode: "system",
  setMode: () => {},
});

export function useThemePreference() {
  return useContext(ThemePreferenceContext);
}

export function Providers({ children }: { children: React.ReactNode }) {
  const mode = useSyncExternalStore(
    subscribeThemePreference,
    readThemePreference,
    () => "system" as const,
  );

  function setMode(value: ThemePreference) {
    applyThemePreference(value);
  }

  return (
    <ThemePreferenceContext.Provider value={{ mode, setMode }}>
      <Theme theme={neutralTheme} mode={mode}>
        <LinkProvider component={Link}>{children}</LinkProvider>
      </Theme>
    </ThemePreferenceContext.Provider>
  );
}
