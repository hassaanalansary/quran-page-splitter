import { createFileRoute } from "@tanstack/react-router";

import { TutorialPage } from "@/components/tutorial/TutorialPage";
import { loadSession } from "@/lib/auth/guard";

/** The tutorial, public. The session is loaded only so the top bar shows the right
 * way in from the start. */
export const Route = createFileRoute("/tutorial")({
  component: TutorialPage,
  beforeLoad: async ({ context }) => {
    await loadSession(context.queryClient);
  },
});
