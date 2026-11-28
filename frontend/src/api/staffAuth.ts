// Credentials for the staff-only API (HTTP Basic, enforced server-side in app/security.py).
// Kept in sessionStorage only - cleared when the tab closes, never persisted or sent anywhere
// except as the Authorization header on /api/staff/* requests (see client.ts).
const KEY = "udyam_staff_auth";

export function getStaffAuthHeader(): string | null {
  try {
    return sessionStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function setStaffAuth(username: string, password: string) {
  const header = `Basic ${btoa(`${username}:${password}`)}`;
  try {
    sessionStorage.setItem(KEY, header);
  } catch {
    /* ignore - worst case, re-prompts every request */
  }
}

export function clearStaffAuth() {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    /* ignore */
  }
}
