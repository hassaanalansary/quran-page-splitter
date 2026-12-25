import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { LINE_PNG_DPIS, LINE_PNG_SIZES, type LinePngDpi, type LinePngSize } from "@/lib/api";

type Props = {
  size: LinePngSize;
  dpi: LinePngDpi;
  onSizeChange: (size: LinePngSize) => void;
  onDpiChange: (dpi: LinePngDpi) => void;
  disabled?: boolean;
  /** An owner reads about the box they cut in Lines; a visitor, what the PNG is. */
  audience: "owner" | "visitor";
  /** Shown under both choices. */
  note?: string;
  /** Shown under the resolution, before `note`. */
  dpiNote?: string;
};

/** The two choices that make one export copy differ from another: how tall each line
 * image is, and its resolution. */
export function LinePngSettingsPicker({
  size,
  dpi,
  onSizeChange,
  onDpiChange,
  disabled = false,
  audience,
  note,
  dpiNote,
}: Props) {
  const { t } = useTranslation();
  return (
    <>
      <ChoiceGroup name="line-png-size" title={t("details.ex_sizeLabel")} note={note}>
        {LINE_PNG_SIZES.map((option) => (
          <Choice
            key={option}
            name="line-png-size"
            label={t(`details.ex_size_${option}`)}
            help={
              audience === "owner"
                ? t(`details.ex_size_${option}Help`)
                : t(`exportFormat.lines.size.${option}`)
            }
            checked={size === option}
            disabled={disabled}
            onChoose={() => onSizeChange(option)}
          />
        ))}
      </ChoiceGroup>
      {/* The page is worked on at 300 DPI whichever is chosen; only the finished line
          is scaled down. */}
      <ChoiceGroup
        name="line-png-dpi"
        title={t("details.ex_dpiLabel")}
        note={[dpiNote, note].filter(Boolean).join(" ") || undefined}
      >
        {LINE_PNG_DPIS.map((option) => (
          <Choice
            key={option}
            name="line-png-dpi"
            label={t(`details.ex_dpi_${option}`)}
            help={t(`details.ex_dpi_${option}Help`)}
            checked={dpi === option}
            disabled={disabled}
            onChoose={() => onDpiChange(option)}
          />
        ))}
      </ChoiceGroup>
    </>
  );
}

function ChoiceGroup({
  name,
  title,
  note,
  children,
}: {
  name: string;
  title: string;
  note?: string;
  children: ReactNode;
}) {
  return (
    <fieldset
      name={name}
      className="m-0 flex flex-col gap-2 rounded-card border border-rule bg-sheet p-3.5"
    >
      <legend className="float-left mb-1.5 w-full text-[14px] font-semibold">{title}</legend>
      <div role="radiogroup" className="flex flex-col gap-1.5">
        {children}
      </div>
      {note && <span className="text-[12.5px] leading-snug text-ink-3">{note}</span>}
    </fieldset>
  );
}

function Choice({
  name,
  label,
  help,
  checked,
  disabled,
  onChoose,
}: {
  name: string;
  label: string;
  help: string;
  checked: boolean;
  disabled: boolean;
  onChoose: () => void;
}) {
  return (
    <label
      className={`flex cursor-pointer items-start gap-2.5 rounded-control border px-3 py-2.5 ${
        checked ? "border-lapis bg-lapis-wash" : "border-rule-2 bg-card"
      }`}
    >
      <input
        type="radio"
        name={name}
        checked={checked}
        disabled={disabled}
        onChange={onChoose}
        className="mt-0.5 h-4 w-4 flex-none cursor-pointer accent-lapis"
      />
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="text-[13.5px] font-semibold">{label}</span>
        <span className="text-[12.5px] leading-snug text-ink-3">{help}</span>
      </span>
    </label>
  );
}
