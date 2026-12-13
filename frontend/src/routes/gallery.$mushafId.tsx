import { createFileRoute, Outlet } from "@tanstack/react-router";

/** A published mushaf: its read-only detail page (`gallery.$mushafId.index.tsx`)
 * and its read-only viewer (`gallery.$mushafId.view.tsx`).
 *
 * Only an outlet, and not optional: with children present the route generator
 * makes this file their parent, and a parent that renders no `<Outlet/>` shows
 * neither child. The page chrome is the `/gallery` layout's.
 */
export const Route = createFileRoute("/gallery/$mushafId")({ component: Outlet });
