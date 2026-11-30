export const THEME_STORAGE_KEY = "tapsey-theme";

export const THEME_PREFERENCES = ["light", "dark", "system"] as const;

export type ThemePreference = (typeof THEME_PREFERENCES)[number];

export const themeInitScript = `(function(){try{var k=${JSON.stringify(THEME_STORAGE_KEY)};var v=localStorage.getItem(k);if(v!=="light"&&v!=="dark"){document.documentElement.removeAttribute("data-theme");return;}document.documentElement.setAttribute("data-theme",v);}catch(e){}})();`;

export function isThemePreference(value: string | null): value is ThemePreference {
  return value === "light" || value === "dark" || value === "system";
}

export function readThemePreference(): ThemePreference {
  try {
    const stored = localStorage.getItem(THEME_STORAGE_KEY);
    if (isThemePreference(stored)) return stored;
  } catch {
    /* Storage can be blocked. The data-theme attribute is the fallback. */
  }
  const current = document.documentElement.getAttribute("data-theme");
  return isThemePreference(current) ? current : "system";
}

export function applyThemePreference(value: ThemePreference) {
  if (value === "light" || value === "dark") {
    document.documentElement.setAttribute("data-theme", value);
  } else {
    document.documentElement.removeAttribute("data-theme");
  }
  try {
    localStorage.setItem(THEME_STORAGE_KEY, value);
  } catch {
    /* The attribute still applies for this visit. */
  }
}
