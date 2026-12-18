import { Fragment } from "react";
import { useTranslation } from "react-i18next";

/** A row of a keys table: the keys that do it, each a combination joined with "+"
 * ("Ctrl+Shift+Z"; "wheel" is the mouse wheel), and what they do. */
export interface KeyRow {
  keys: readonly string[];
  label: string;
}

const KEYCAP =
  "rounded-[4px] border border-b-2 border-rule-2 bg-card px-1.5 py-px font-mono text-[12px] font-medium text-ink";

/** One combination as keycaps. Kept left to right, as it is typed. */
function KeyCombo({ combo }: { combo: string }) {
  const { t } = useTranslation();

  return (
    <span dir="ltr" className="inline-flex items-center gap-0.5">
      {combo.split("+").map((part, index) => (
        <Fragment key={index}>
          {index > 0 && <span className="text-[12px] text-ink-4">+</span>}
          <kbd className={KEYCAP}>{part === "wheel" ? t("tutorial.keys.wheel") : part}</kbd>
        </Fragment>
      ))}
    </span>
  );
}

/** A step's keyboard shortcuts, each checked against the key handler it describes. */
export function KeyTable({ rows, note }: { rows: KeyRow[]; note?: string }) {
  const { t } = useTranslation();

  return (
    <div className="flex flex-col gap-2.5 rounded-lg border border-rule-soft bg-sheet px-4 py-3.5">
      <h3 className="m-0 text-[12px] font-semibold uppercase tracking-[0.08em] text-ink-3 rtl:tracking-normal">
        {t("tutorial.keys.title")}
      </h3>
      <dl className="m-0 grid grid-cols-[auto_1fr] items-baseline gap-x-4 gap-y-2 text-[14px]">
        {rows.map((row) => (
          <Fragment key={row.label}>
            <dt className="flex flex-wrap gap-1.5">
              {row.keys.map((combo) => (
                <KeyCombo key={combo} combo={combo} />
              ))}
            </dt>
            <dd className="m-0 leading-normal text-ink-2">{row.label}</dd>
          </Fragment>
        ))}
      </dl>
      {note && <p className="m-0 text-[13px] text-ink-3">{note}</p>}
    </div>
  );
}
