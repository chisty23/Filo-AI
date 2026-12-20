const SUPABASE_URL = (import.meta.env.VITE_SUPABASE_URL ?? "").trim().replace(/\/+$/, "");
const SUPABASE_KEY = (import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY ?? "").trim();
const SESSION_KEY = "filo.supabase.session.v1";

interface SupabaseSession { access_token: string; refresh_token?: string; expires_at?: number; expires_in?: number; user?: { id?: string }; }

function readSession(): SupabaseSession | null {
  try {
    const value = localStorage.getItem(SESSION_KEY);
    if (!value) return null;
    const parsed = JSON.parse(value) as SupabaseSession;
    return typeof parsed.access_token === "string" ? parsed : null;
  } catch { return null; }
}

function saveSession(session: SupabaseSession): void {
  if (!session.expires_at && typeof session.expires_in === 'number') {
    session.expires_at = Math.floor(Date.now() / 1000) + session.expires_in;
  }
  localStorage.setItem(SESSION_KEY, JSON.stringify(session));
}

/** Creates or restores a free Supabase anonymous session. No service-role key is used. */
export async function getAccessToken(): Promise<string | null> {
  if (!SUPABASE_URL || !SUPABASE_KEY) return null;
  let session = readSession();
  if (session?.access_token && (!session.expires_at || session.expires_at * 1000 > Date.now() + 60_000)) {
    return session.access_token;
  }
  if (session?.refresh_token) {
    const refreshed = await fetch(`${SUPABASE_URL}/auth/v1/token?grant_type=refresh_token`, {
      method: "POST",
      headers: { "Content-Type": "application/json", apikey: SUPABASE_KEY },
      body: JSON.stringify({ refresh_token: session.refresh_token }),
    });
    if (refreshed.ok) {
      session = await refreshed.json() as SupabaseSession;
      saveSession(session);
      return session.access_token;
    }
  }
  const response = await fetch(`${SUPABASE_URL}/auth/v1/signup`, {
    method: "POST",
    headers: { "Content-Type": "application/json", apikey: SUPABASE_KEY },
    body: JSON.stringify({ data: {} }),
  });
  if (!response.ok) throw new Error("Filo could not start a secure session. Please refresh and try again.");
  session = await response.json() as SupabaseSession;
  if (!session.access_token) throw new Error("Supabase did not return an access token.");
  saveSession(session);
  return session.access_token;
}


export async function getSupabaseSession(): Promise<{ accessToken: string; userId: string } | null> {
  const accessToken = await getAccessToken();
  const session = readSession();
  const userId = session?.user?.id;
  return accessToken && userId ? { accessToken, userId } : null;
}
