import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

/** A panel's small capital heading, with Clear when something is picked. */
export function DetailHeading({ title, onClear }: { title: string; onClear?: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="flex items-center justify-between gap-3">
      <h2 className="m-0 text-[12.5px] font-bold uppercase tracking-[0.08em] text-ink-2">
        {title}
      </h2>
      {onClear && (
        <button
          type="button"
          onClick={onClear}
          className="cursor-pointer border-0 bg-transparent p-1.5 text-[13px] font-semibold text-lapis-text hover:underline"
        >
          {t("viewer.inspector.clear")}
        </button>
      )}
    </div>
  );
}

export function DetailGrid({ children }: { children: ReactNode }) {
  return <dl className="m-0 grid grid-cols-2 gap-x-3.5 gap-y-2.5 text-[13.5px]">{children}</dl>;
}

export function DetailItem({
  label,
  value,
  mono = false,
  wide = false,
}: {
  label: string;
  value: ReactNode;
  mono?: boolean;
  /** Across both columns: a rectangle's four numbers need the room. */
  wide?: boolean;
}) {
  return (
    <div className={wide ? "col-span-2" : undefined}>
      <dt className="text-[12px] text-ink-2">{label}</dt>
      <dd className={`m-0 mt-0.5 text-ink ${mono ? "font-mono" : ""}`}>
        {/* Numbers and references read left to right, but sit at the cell's start in
            either direction. */}
        {mono ? (
          <span dir="ltr" className="inline-block">
            {value}
          </span>
        ) : (
          value
        )}
      </dd>
    </div>
  );
}
