import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import {
  ApiError,
  queryKeys,
  startGalleryExport,
  type LinePngDpi,
  type LinePngSize,
} from "@/lib/api";

import { LinePngSettingsPicker } from "./LinePngSettingsPicker";

/** For a published mushaf nobody has exported: a visitor picks the settings and has the
 * first copy made, for everyone who comes after. */
export function VisitorExportForm({ mushafId }: { mushafId: string }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [size, setSize] = useState<LinePngSize>("box");
  const [dpi, setDpi] = useState<LinePngDpi>(200);

  const start = useMutation({
    mutationFn: () => startGalleryExport(mushafId, { line_png_size: size, line_png_dpi: dpi }),
    onError: (e) => toast.error(e instanceof ApiError ? e.message : t("exports.startFailed")),
    // After a refusal too: it often means that someone else was faster.
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.galleryExports(mushafId) }),
  });

  return (
    <div className="flex flex-col gap-3.5 rounded-card border border-rule bg-card p-[18px]">
      <div className="flex flex-col gap-1">
        <h3 className="m-0 text-[16px] font-semibold">{t("exports.visitorTitle")}</h3>
        <p className="m-0 max-w-[680px] text-[13.5px] leading-[1.55] text-ink-2">
          {t("exports.visitorBody")}
        </p>
      </div>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(300px,1fr))] items-start gap-4">
        <LinePngSettingsPicker
          audience="visitor"
          size={size}
          dpi={dpi}
          onSizeChange={setSize}
          onDpiChange={setDpi}
          disabled={start.isPending}
        />
      </div>
      <button
        type="button"
        disabled={start.isPending}
        onClick={() => start.mutate()}
        className="inline-flex h-10 cursor-pointer items-center self-start rounded-control bg-lapis px-4 text-[14px] font-semibold text-on-lapis transition-colors hover:bg-lapis/90 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {t("exports.visitorStart")}
      </button>
    </div>
  );
}
