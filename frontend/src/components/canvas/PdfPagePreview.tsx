import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { SatrLoaderInline } from "@/components/app/SatrLoader";
import { drawPagePreview } from "@/lib/pdfPreview/drawPagePreview";

type Props = {
  mushafId: string;
  page: number;
  /** How long to wait for the page's own image before drawing it here. */
  waitMs: number;
  /** Shown instead when the page cannot be drawn here. */
  fallbackUrl: string;
  /** The page's width over its height, once it is known. */
  onAspect: (aspect: number) => void;
};

/** A page whose image is not ready yet, drawn in the browser from the PDF. It is only
 * looked at: its pixels differ slightly from the image that everything else works on. */
export function PdfPagePreview({ mushafId, page, waitMs, fallbackUrl, onAspect }: Props) {
  const { t } = useTranslation();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const onAspectRef = useRef(onAspect);
  onAspectRef.current = onAspect;
  const [state, setState] = useState<"waiting" | "drawn" | "failed">("waiting");

  useEffect(() => {
    const abort = new AbortController();
    const timer = window.setTimeout(() => {
      const canvas = canvasRef.current;
      if (!canvas) return;
      drawPagePreview(canvas, { mushafId, page, signal: abort.signal }).then(
        (aspect) => {
          if (abort.signal.aborted) return;
          onAspectRef.current(aspect);
          setState("drawn");
        },
        () => {
          if (!abort.signal.aborted) setState("failed");
        },
      );
    }, waitMs);
    return () => {
      window.clearTimeout(timer);
      abort.abort();
    };
  }, [mushafId, page, waitMs]);

  if (state === "failed") {
    return (
      <img
        src={fallbackUrl}
        crossOrigin="anonymous"
        alt={t("canvas.pageAlt", { page })}
        draggable={false}
        className="h-full w-full object-contain"
      />
    );
  }
  return (
    <div className="relative h-full w-full">
      <canvas
        ref={canvasRef}
        role="img"
        aria-label={t("canvas.pageAlt", { page })}
        className="h-full w-full object-contain"
      />
      {state === "waiting" && (
        <span className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-ink-3">
          <span className="font-display text-3xl font-bold opacity-60">{page}</span>
          <SatrLoaderInline />
        </span>
      )}
    </div>
  );
}
