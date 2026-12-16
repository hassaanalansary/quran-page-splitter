import { cn } from "@/lib/utils";

/** The app's name as the catalogs spell it: سَطْر with its vowel marks, or SATR. The
 * word for a line of writing is written bare (سطر), so the spelling alone tells the
 * two apart. The capture group keeps each name in the split, at the odd indices. */
const APP_NAME_PATTERN = /(سَطْر|SATR)/;

/**
 * A translated text with the app's name in it marked out in gold, so that سَطْر the
 * name is never read as سطر, a line. On the deep band the gold is the lighter one
 * made for it.
 */
export function TextWithAppName({ text, onDeep = false }: { text: string; onDeep?: boolean }) {
  const parts = text.split(APP_NAME_PATTERN);
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? (
          <span
            key={index}
            className={cn("font-semibold", onDeep ? "text-gold-on-deep" : "text-gold-text")}
          >
            {part}
          </span>
        ) : (
          part
        ),
      )}
    </>
  );
}
