// Class lists the landing page's sections share, so they read as one page.

/** The page's width and side padding, for every section's inner box. */
export const SECTION_BOX = "mx-auto w-full max-w-[1240px] px-7";

/** A small gold label over a heading. No letter-spacing in Arabic: it breaks the joins. */
export const EYEBROW =
  "m-0 text-[12.5px] font-semibold uppercase tracking-[0.1em] text-gold-text rtl:tracking-normal";

export const SECTION_HEADING =
  "m-0 font-display text-[28px] font-semibold leading-[1.2] sm:text-[34px]";

export const SECTION_INTRO = "m-0 text-[16px] leading-[1.6] text-ink-2";

/** A white card on the paper. */
export const LANDING_CARD = "rounded-card border border-rule bg-card p-[22px]";

// Cards as many to a row as fit at their least width, never wider than the screen.
// Written out in full: Tailwind only finds class names it can read in the source.
export const GRID_OF_220 = "grid gap-4 grid-cols-[repeat(auto-fit,minmax(min(220px,100%),1fr))]";
export const GRID_OF_260 = "grid gap-5 grid-cols-[repeat(auto-fit,minmax(min(260px,100%),1fr))]";
export const GRID_OF_280 = "grid gap-5 grid-cols-[repeat(auto-fit,minmax(min(280px,100%),1fr))]";
export const GRID_OF_300 = "grid gap-5 grid-cols-[repeat(auto-fit,minmax(min(300px,100%),1fr))]";

/** A plain text link in the app's link colour. */
export const TEXT_LINK = "font-semibold text-lapis-text no-underline hover:underline";

/** Where the full export's format is written up: the repository's own document. */
export const EXPORT_FORMAT_URL =
  "https://github.com/hassaanalansary/quran-page-splitter/blob/main/docs/EXPORT_FORMAT.md";
