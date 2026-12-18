import { createFileRoute } from "@tanstack/react-router";

import { ExportFormatPage } from "@/components/exportFormat/ExportFormatPage";
import { loadSession } from "@/lib/auth/guard";

/** The export format, public. The session is loaded only so the top bar shows the
 * right way in from the start. */
export const Route = createFileRoute("/export-format")({
  component: ExportFormatPage,
  beforeLoad: async ({ context }) => {
    await loadSession(context.queryClient);
  },
});
