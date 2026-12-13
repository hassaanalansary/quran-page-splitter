import { PHASES } from "@/components/app/shell/context";
import type { StepSlug } from "@/components/app/details/helpers";

/** Each step's number in the whole pipeline, counted on across the workspace spine's
 * phases, so the public pages number a step as the app does. */
export const STEP_NUMBERS = new Map<StepSlug, number>(
  PHASES.flatMap(({ steps }) => steps).map((step, index) => [step, index + 1]),
);
