import { createFileRoute } from "@tanstack/react-router";

import { LandingPage } from "@/components/landing/LandingPage";
import { loadSession } from "@/lib/auth/guard";

/** The landing page for everyone. `/` shows it only to visitors who are signed out,
 * so this is where a signed-in user reads it, and the link to share. Public: the
 * session is loaded only so the top bar shows the right way in from the start. */
export const Route = createFileRoute("/about")({
  component: AboutPage,
  beforeLoad: async ({ context }) => {
    await loadSession(context.queryClient);
  },
});

function AboutPage() {
  return <LandingPage path="/about" />;
}
