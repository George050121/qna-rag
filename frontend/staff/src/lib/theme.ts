// Light/dark theme. index.html sets <html data-theme> before first paint (so
// there is no flash); this module reads and changes it afterwards.
//
// The key is shared by all three apps: in production they live on one origin,
// so switching the theme in one app switches it in the others too.

export type Theme = 'light' | 'dark';

const STORAGE_KEY = 'qna-theme';

export function getTheme(): Theme {
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
}

export function hasStoredTheme(): boolean {
  try {
    const t = localStorage.getItem(STORAGE_KEY);
    return t === 'light' || t === 'dark';
  } catch {
    return false;
  }
}

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
}

export function saveTheme(theme: Theme) {
  applyTheme(theme);
  try {
    localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // Storage blocked (private mode etc.): the choice lasts for this page only.
  }
}
