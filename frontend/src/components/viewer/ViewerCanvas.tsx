import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { Zoom } from "@/components/canvas/ZoomControl";
import { useCtrlWheelZoom } from "@/hooks/use-ctrl-wheel-zoom";
import { useZoomToPointer } from "@/hooks/use-zoom-to-pointer";
import type { ExportPage, ViewerAya } from "@/lib/api";
import type { Layers, Selection } from "@/lib/viewer/model";

import { ViewerOverlay } from "./ViewerOverlay";

type Props = {
  imageUrl: string;
  pageNumber: number;
  /** Null while the page's data loads, or when the page has none (not processed). */
  page: ExportPage | null;
  ayat: ViewerAya[];
  layers: Layers;
  selection: Selection;
  onSelect: (selection: Selection) => void;
  zoom: Zoom;
  onZoomChange: (zoom: Zoom) => void;
  /** A line over the scan: why nothing is drawn on it, or that it is still coming. */
  notice?: ReactNode;
};

/** Room round the page, so it does not touch the well's edges. */
const PAD = 24;
const MIN_ZOOM = 0.1;
const MAX_ZOOM = 4;

/**
 * The page scan with the overlay on top, in a scroll box. Opens fitted to the
 * width; the toolbar's zoom or Ctrl + wheel scale it, keeping the point under the
 * pointer still. A click on the empty well clears the selection.
 */
export function ViewerCanvas({
  imageUrl,
  pageNumber,
  page,
  ayat,
  layers,
  selection,
  onSelect,
  zoom,
  onZoomChange,
  notice,
}: Props) {
  const { t, i18n } = useTranslation();
  const scrollRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  // The size of the image last loaded, and which URL it came from: until the new
  // page's scan arrives, the old one stays up without the new page's boxes on it.
  const [loaded, setLoaded] = useState<{ url: string; w: number; h: number } | null>(null);
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const [fit, setFit] = useState(0.3);

  const natural = loaded ? { w: loaded.w, h: loaded.h } : null;
  const ready = loaded?.url === imageUrl;
  const failed = failedUrl === imageUrl;

  const naturalWidth = loaded?.w;
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !naturalWidth) return;
    const measure = () => setFit(Math.max(MIN_ZOOM, (el.clientWidth - 2 * PAD) / naturalWidth));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [naturalWidth]);

  const scale = zoom === -1 ? fit : zoom;
  useCtrlWheelZoom({ ref: scrollRef, zoom: scale, onZoomChange, min: MIN_ZOOM, max: MAX_ZOOM });
  useZoomToPointer({ scrollRef, imgRef: stageRef, scale, enabled: zoom !== -1 });

  const width = natural ? natural.w * scale : undefined;
  const height = natural ? natural.h * scale : undefined;
  // The overlay's space is the page image the export measured; it is the scan's own
  // size unless the PDF could not be read for it.
  const size: [number, number] | null = page?.size ?? (natural ? [natural.w, natural.h] : null);
  const unit = size && width ? size[0] / width : 1;

  return (
    // Laid out left to right whatever the UI's direction: a scan has none, and an
    // RTL scroll box counts its scroll position backwards.
    <div
      ref={scrollRef}
      dir="ltr"
      className="canvas-well relative min-h-[320px] flex-1 overflow-x-auto lg:overflow-auto"
      onClick={() => onSelect(null)}
    >
      {notice && (
        <div className="sticky left-0 top-0 z-10 flex justify-center px-4 pt-3">
          <p
            dir={i18n.dir()}
            className="m-0 rounded-pill border border-rule bg-card/95 px-3.5 py-1.5 text-[13px] text-ink-2 shadow-[var(--shadow-card)]"
          >
            {notice}
          </p>
        </div>
      )}
      {failed ? (
        <div
          dir={i18n.dir()}
          className="flex h-full min-h-[320px] items-center justify-center px-6 text-center text-[14px] text-ink-2"
        >
          {t("viewer.canvas.imageFailed")}
        </div>
      ) : (
        <div style={{ padding: PAD, minWidth: "100%", width: "max-content" }}>
          <div
            ref={stageRef}
            className="relative mx-auto bg-page shadow-[var(--shadow-card)]"
            style={{ width: width ?? "min(600px, 80vw)", height: height ?? "70vh" }}
          >
            <img
              src={imageUrl}
              crossOrigin="anonymous"
              alt={t("canvas.pageAlt", { page: pageNumber })}
              draggable={false}
              onLoad={(event) =>
                setLoaded({
                  url: imageUrl,
                  w: event.currentTarget.naturalWidth,
                  h: event.currentTarget.naturalHeight,
                })
              }
              onError={() => setFailedUrl(imageUrl)}
              className={`block h-full w-full select-none transition-opacity ${ready ? "" : "opacity-60"}`}
            />
            {!natural && (
              <div className="absolute inset-0 flex items-center justify-center text-[13px] text-ink-3">
                {t("viewer.canvas.loading")}
              </div>
            )}
            {ready && page && size && (
              <ViewerOverlay
                page={page}
                ayat={ayat}
                layers={layers}
                selection={selection}
                onSelect={onSelect}
                size={size}
                unit={unit}
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
}
