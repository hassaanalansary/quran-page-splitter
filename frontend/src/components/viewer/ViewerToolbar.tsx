import { useTranslation } from "react-i18next";

import { PagePill } from "@/components/canvas/PagePill";
import { ZoomControl, type Zoom } from "@/components/canvas/ZoomControl";
import { baseLanguage } from "@/i18n/config";
import { LAYER_KEYS, type LayerKey, type Layers, type SuraStart } from "@/lib/viewer/model";

export type ViewMode = "page" | "lines";

type Props = {
  page: number;
  pageCount: number;
  onPageChange: (page: number) => void;
  suraStarts: SuraStart[];
  /** The first sura on this page, if it has one. */
  currentSura: number | null;
  mode: ViewMode;
  onModeChange: (mode: ViewMode) => void;
  /** The page has exported line images to show. */
  canShowLines: boolean;
  layers: Layers;
  /** Layers this page has something for: no words, no Words; no marks, no Harakat. */
  available: Layers;
  onToggleLayer: (layer: LayerKey) => void;
  /** Why an unavailable layer is off, for its tooltip. */
  unavailableReason: (layer: LayerKey) => string | undefined;
  zoom: Zoom;
  onZoomChange: (zoom: Zoom) => void;
};

/** Each layer's swatch: the colour it is drawn in on the page. */
const SWATCH: Record<LayerKey, string> = {
  lines: "var(--ov-line)",
  cuts: "var(--ov-aya-cut)",
  ayat: "color-mix(in srgb, var(--ov-line-selected) 30%, transparent)",
  words: "var(--ov-word)",
  harakat: "var(--ov-mark)",
};

/** Page turning, go to sura, page or line images, and the layer switches. */
export function ViewerToolbar({
  page,
  pageCount,
  onPageChange,
  suraStarts,
  currentSura,
  mode,
  onModeChange,
  canShowLines,
  layers,
  available,
  onToggleLayer,
  unavailableReason,
  zoom,
  onZoomChange,
}: Props) {
  const { t, i18n } = useTranslation();
  const arabic = baseLanguage(i18n.language) === "ar";
  const segment = (on: boolean) =>
    `h-8 cursor-pointer rounded-[4px] px-3 text-[13.5px] font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
      on ? "bg-card text-ink shadow-[0_1px_2px_rgba(0,0,0,0.08)]" : "text-ink-2 hover:text-ink"
    }`;

  return (
    <div className="flex flex-wrap items-center gap-x-[18px] gap-y-2.5 border-b border-rule bg-card px-6 py-2.5">
      <PagePill page={page} pageCount={pageCount} onPageChange={onPageChange} />

      {suraStarts.length > 0 && (
        <label className="flex items-center gap-2 text-[13.5px] text-ink-2">
          {t("viewer.goToSura")}
          <select
            value={currentSura != null ? String(currentSura) : ""}
            onChange={(event) => {
              const start = suraStarts.find((sura) => String(sura.number) === event.target.value);
              if (start) onPageChange(start.page);
            }}
            className="h-[38px] max-w-[220px] cursor-pointer rounded-control border border-rule-2 bg-card px-2.5 text-[14px] text-ink"
          >
            {currentSura == null && <option value="">—</option>}
            {suraStarts.map((sura) => (
              <option key={sura.number} value={String(sura.number)}>
                {t("viewer.suraOption", {
                  number: sura.number,
                  name: arabic ? sura.name_arabic : sura.transliteration,
                })}
              </option>
            ))}
          </select>
        </label>
      )}

      <div
        role="group"
        aria-label={t("viewer.view")}
        className="flex rounded-control bg-sunk p-[3px]"
      >
        <button
          type="button"
          aria-pressed={mode === "page"}
          onClick={() => onModeChange("page")}
          className={segment(mode === "page")}
        >
          {t("viewer.mode.page")}
        </button>
        <button
          type="button"
          aria-pressed={mode === "lines"}
          onClick={() => onModeChange("lines")}
          disabled={!canShowLines}
          title={canShowLines ? undefined : t("viewer.linesUnavailable")}
          className={segment(mode === "lines")}
        >
          {t("viewer.mode.lines")}
        </button>
      </div>

      {mode === "page" && <ZoomControl value={zoom} onChange={onZoomChange} />}

      {mode === "page" && (
        <div
          role="group"
          aria-label={t("viewer.layersLabel")}
          className="ms-auto flex flex-wrap items-center gap-1.5"
        >
          <span className="me-1 text-[12px] font-semibold uppercase tracking-[0.06em] text-ink-2">
            {t("viewer.show")}
          </span>
          {LAYER_KEYS.map((key) => {
            const on = layers[key] && available[key];
            return (
              <button
                key={key}
                type="button"
                aria-pressed={on}
                disabled={!available[key]}
                title={available[key] ? undefined : unavailableReason(key)}
                onClick={() => onToggleLayer(key)}
                className={`inline-flex h-[34px] cursor-pointer items-center gap-[7px] rounded-pill border px-[11px] text-[13px] font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
                  on
                    ? "border-lapis bg-lapis-wash text-lapis-text"
                    : "border-rule-2 bg-card text-ink-2 hover:text-ink"
                }`}
              >
                <span
                  aria-hidden="true"
                  className="h-2.5 w-2.5 rounded-[3px]"
                  style={{ background: SWATCH[key] }}
                />
                {t(`viewer.layer.${key}`)}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
