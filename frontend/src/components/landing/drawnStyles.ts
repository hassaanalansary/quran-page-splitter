// Styles of the drawn pages the landing page and the tutorial share (see DrawnParts).

/** A word's box, as the viewer draws it over a scan. */
export const WORD_BOX = "rounded-[2px] outline outline-[1.5px] outline-offset-1 outline-ov-word";

/** A transparent line image over a light checkerboard. Light in both themes: the
 * ink is dark, as it is in a real line PNG. */
export const LIGHT_CHECKERBOARD = {
  backgroundColor: "var(--page)",
  backgroundImage:
    "linear-gradient(45deg, var(--band) 25%, transparent 25%, transparent 75%, var(--band) 75%), linear-gradient(45deg, var(--band) 25%, transparent 25%, transparent 75%, var(--band) 75%)",
  backgroundSize: "14px 14px",
  backgroundPosition: "0 0, 7px 7px",
};
