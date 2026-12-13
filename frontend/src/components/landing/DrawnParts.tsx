// Pieces of the drawn pages the landing page and the tutorial share. They stand in
// for scans, so they keep the overlay colours and stay light in both themes.

import { WORD_BOX } from "./drawnStyles";

/** An aya-end ornament with its number, then the aya cut. The ornament closes its
 * aya, so the cut comes after it: to its left, inside right-to-left text. Sized in
 * em, so it follows the line's text. */
export function DrawnOrnament({ number, cutLit = false }: { number: string; cutLit?: boolean }) {
  return (
    <span className="inline-flex flex-none items-center gap-1">
      <span className="inline-flex h-[1.05em] w-[1.05em] items-center justify-center rounded-full border-2 border-ov-ornament text-[0.6em] leading-none">
        {number}
      </span>
      <span
        className={`h-[1.35em] w-0.5 bg-ov-aya-cut ${
          cutLit ? "shadow-[0_0_0_3px_color-mix(in_srgb,var(--ov-aya-cut)_25%,transparent)]" : ""
        }`}
      />
    </span>
  );
}

/** A word in its box, its marks in the mark colour: the word is set whole in that
 * colour, then its letters alone on top in ink, so only the marks keep it. */
export function DrawnMarkedWord({ marked, bare }: { marked: string; bare: string }) {
  return (
    <span className={`relative text-ov-mark ${WORD_BOX}`}>
      {marked}
      <span className="absolute inset-0 text-ov-body">{bare}</span>
    </span>
  );
}
