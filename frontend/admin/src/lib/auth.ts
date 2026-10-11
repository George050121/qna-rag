// Reads the global role ("USER" | "ADMIN") from an access token's payload.
// The signature is not checked here: the backend's require_admin dependency
// is the real authorization check. This only keeps non-admin accounts out of
// an admin UI whose every request would fail with 403.
export function tokenRole(token: string | null): string | null {
  if (!token) return null;
  try {
    const payload = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
    return (JSON.parse(atob(payload)) as { role?: string }).role ?? null;
  } catch {
    return null;
  }
}

export function isAdminToken(token: string | null): boolean {
  return tokenRole(token) === 'ADMIN';
}
