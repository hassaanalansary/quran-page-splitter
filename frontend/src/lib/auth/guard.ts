import type { QueryClient } from "@tanstack/react-query";
import { redirect } from "@tanstack/react-router";

import { getSession, queryKeys } from "@/lib/api";

/** Route guard: resolve the session before the route loads, bouncing anonymous
 * visitors to sign-in with a `next` so they land back where they were headed.
 *
 * Uses `ensureQueryData` rather than a plain fetch so the guard and the
 * `useSession` hook share one cache entry — navigating between guarded routes
 * costs no extra requests.
 */
export async function requireSession(queryClient: QueryClient, next: string) {
  const user = await queryClient.ensureQueryData({
    queryKey: queryKeys.session,
    queryFn: () => getSession(),
    // Without this, a stale cached value is returned as-is and the guard can
    // act on a session state that has since changed — the classic symptom
    // being a successful sign-in that appears to do nothing.
    revalidateIfStale: true,
  });
  if (!user) {
    throw redirect({ to: "/auth/login", search: { next } });
  }
  return user;
}

/** Resolve the session without requiring one: the user, or `null` signed out.
 *
 * For pages that show a visitor something else rather than sending them away:
 * `/` is the landing page signed out and the library signed in, and `/about`
 * changes its top bar. Resolving it before the route renders means neither
 * flashes the signed-out version at someone who is signed in.
 */
export async function loadSession(queryClient: QueryClient) {
  return queryClient.ensureQueryData({
    queryKey: queryKeys.session,
    queryFn: () => getSession(),
    revalidateIfStale: true,
  });
}

/** Inverse guard for the /auth/* pages: someone who already has a session has
 * no business on the sign-in form. allauth answers 409 Conflict if they post
 * one anyway (headless/account/views.py: LoginView returns ConflictResponse
 * when request.user.is_authenticated) — which is exactly what you hit after
 * signing in to the Django admin, since the session cookie is shared. */
export async function redirectIfAuthenticated(queryClient: QueryClient, next?: string) {
  const user = await queryClient.ensureQueryData({
    queryKey: queryKeys.session,
    queryFn: () => getSession(),
  });
  if (user) {
    throw redirect({ to: next ?? "/" });
  }
}
