import type { StepSlug } from "@/components/app/details/helpers";

/** Each step's anchor on the tutorial page. The Lines step's route is /finalize,
 * but it is called Lines, so its anchor is too. */
export const STEP_SECTION_IDS: Record<StepSlug, string> = {
  setup: "setup",
  templates: "templates",
  process: "process",
  review: "review",
  finalize: "lines",
  ink: "ink",
};

/** The anchor the viewer's "How to read this" links to. Keep it in step with
 * ViewerHeader. */
export const VIEWER_SECTION_ID = "viewer";
