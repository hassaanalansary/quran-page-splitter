const CODE_PATTERN = /`([^`]+)`/;

/** Inline code in running text: a field name, a value, a file. Left to right in either
 * language, and isolated from the sentence around it by its own `dir`. */
export const INLINE_CODE =
  "rounded-[4px] bg-sunk px-1 py-px font-mono text-[0.88em] text-ink [overflow-wrap:anywhere]";

/** A translated sentence with its `backticked` spans shown as code. The backticks are
 * the catalog's way of marking a field name, so both languages carry the same ones. */
export function TextWithCode({ text }: { text: string }) {
  const parts = text.split(CODE_PATTERN);
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? (
          <code key={index} dir="ltr" className={INLINE_CODE}>
            {part}
          </code>
        ) : (
          part
        ),
      )}
    </>
  );
}
