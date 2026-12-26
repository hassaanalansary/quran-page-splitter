import { X } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { ROLE_RGB, UNSETTLED_RGB } from "./colors";

/** What the colours and outlines on the page's ink mean: the four roles of a blob, how a
 * word and its count are drawn, and the signs that ask for a look. Closed, it gives its
 * rows back to the page; the toolbar opens it again. */
export function InkLegend({ showTypes, onClose }: { showTypes: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-shrink-0 items-start gap-2 pe-3 ps-[18px] pt-2.5 text-[12.5px] text-ink-2">
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-2">
        {(["body", "mark", "ornament", "symbol"] as const).map((role) => (
          <LegendItem key={role} label={t(`calibration.role.${role}`)}>
            <span
              className="h-2.5 w-2.5 rounded-full"
              style={{
                background: `rgb(${ROLE_RGB[role].join(",")})`,
                boxShadow: role === "body" ? "0 0 0 1px var(--rule-2)" : undefined,
              }}
            />
          </LegendItem>
        ))}
        <LegendDivider />
        <LegendItem label={t("calibration.legendWord")}>
          <span
            className="h-3 w-[18px] rounded-[2px] border border-dashed"
            style={{ borderColor: "var(--ov-word)" }}
            aria-hidden="true"
          />
        </LegendItem>
        <LegendItem label={t("calibration.countHelp")}>
          <span className="font-mono text-[11px] font-semibold text-ink-3">2/2</span>
        </LegendItem>
        <LegendDivider />
        <LegendItem label={t("calibration.legendShort")}>
          <span
            className="h-3 w-[18px] rounded-[2px] border-2"
            style={{ borderColor: "var(--ov-warn)", background: "rgba(154, 91, 0, 0.12)" }}
            aria-hidden="true"
          />
        </LegendItem>
        <LegendItem label={t("calibration.legendUnfit")}>
          <span
            className="h-3 w-[18px] rounded-[2px] border-[1.5px] border-dashed"
            style={{ borderColor: "var(--ov-warn)" }}
            aria-hidden="true"
          />
        </LegendItem>
        <LegendItem label={t("calibration.legendFlagged")}>
          <span
            className="rounded-[3px] px-1 text-[9.5px] font-bold leading-[13px] text-white"
            style={{ background: "var(--ov-warn)" }}
            aria-hidden="true"
          >
            ⚑
          </span>
        </LegendItem>
        {showTypes && (
          <LegendItem label={t("calibration.legendUnsettled")}>
            <span
              className="h-3 w-3 rounded-full border-2"
              style={{
                borderColor: `rgb(${UNSETTLED_RGB.join(",")})`,
                background: `rgb(${UNSETTLED_RGB.join(",")} / 0.35)`,
              }}
              aria-hidden="true"
            />
          </LegendItem>
        )}
      </div>
      <button
        type="button"
        title={t("calibration.legendHide")}
        aria-label={t("calibration.legendHide")}
        onClick={onClose}
        className="-mt-0.5 flex h-6 w-6 flex-none cursor-pointer items-center justify-center rounded-[6px] text-ink-3 transition-colors hover:bg-sunk hover:text-ink"
      >
        <X size={14} aria-hidden="true" />
      </button>
    </div>
  );
}

/** One sign, drawn as it is on the page, and its meaning. */
function LegendItem({ label, children }: { label: string; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      {children}
      {label}
    </span>
  );
}

function LegendDivider() {
  return <span className="h-4 w-px bg-rule-2" aria-hidden="true" />;
}
