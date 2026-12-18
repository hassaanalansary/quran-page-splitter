import type { ReactNode } from "react";

import { TUTORIAL_HEADING, TutorialCard } from "@/components/tutorial/TutorialCard";

import { TextWithCode } from "./TextWithCode";

/** Running text on the page. */
export const FORMAT_TEXT = "m-0 text-[15px] leading-[1.65] text-ink-2";

const SUBHEADING = "m-0 pt-1.5 text-[17px] font-semibold leading-snug text-ink";
const CELL = "border-b border-rule-soft px-2.5 py-2.5 align-top";
const HEAD_CELL = "border-b border-rule px-2.5 py-2 text-start font-semibold";

/** One section of the page: a card with an anchor and its heading. */
export function FormatSection({
  id,
  title,
  children,
}: {
  id: string;
  title: string;
  children: ReactNode;
}) {
  return (
    <TutorialCard id={id}>
      <h2 id={`${id}-heading`} className={TUTORIAL_HEADING}>
        <TextWithCode text={title} />
      </h2>
      {children}
    </TutorialCard>
  );
}

/** A heading inside a section. */
export function FormatSubheading({ children }: { children: ReactNode }) {
  return <h3 className={SUBHEADING}>{children}</h3>;
}

/** A paragraph that may name fields in `backticks`. */
export function FormatParagraph({ text }: { text: string }) {
  return (
    <p className={FORMAT_TEXT}>
      <TextWithCode text={text} />
    </p>
  );
}

/** A list of sentences, each of which may name fields in `backticks`. */
export function FormatList({ items }: { items: string[] }) {
  return (
    <ul className={`${FORMAT_TEXT} flex list-disc flex-col gap-1.5 ps-5`}>
      {items.map((item) => (
        <li key={item}>
          <TextWithCode text={item} />
        </li>
      ))}
    </ul>
  );
}

/** Code, JSON or a file listing: always left to right, as it is written. */
export function CodeBlock({ code, label }: { code: string; label?: string }) {
  return (
    <figure className="m-0 min-w-0">
      {label && <figcaption className="sr-only">{label}</figcaption>}
      <pre
        dir="ltr"
        className="m-0 overflow-x-auto rounded-card bg-term px-5 py-4 font-mono text-[12.5px] leading-[1.65] text-on-term"
      >
        {code}
      </pre>
    </figure>
  );
}

/** A table of named things. The first cell of each row heads it; cells may name
 * fields in `backticks`. */
export function FormatTable({
  caption,
  headers,
  rows,
  minWidth = 520,
}: {
  caption: string;
  headers: string[];
  rows: string[][];
  minWidth?: number;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-[14px]" style={{ minWidth }}>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="text-[12.5px] text-ink-3">
            {headers.map((header) => (
              <th key={header} scope="col" className={HEAD_CELL}>
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([first, ...rest]) => (
            <tr key={first} className="last:*:border-b-0">
              <th scope="row" className={`${CELL} text-start font-semibold`}>
                <TextWithCode text={first} />
              </th>
              {rest.map((cell, index) => (
                <td key={index} className={`${CELL} text-ink-2`}>
                  <TextWithCode text={cell} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
