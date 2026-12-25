import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import {
  ApiError,
  queryKeys,
  startGalleryExport,
  type LinePngDpi,
  type LinePngSettings,
  type LinePngSize,
} from "@/lib/api";

import { LinePngSettingsPicker } from "./LinePngSettingsPicker";

type Props = {
  mushafId: string;
  title: string;
  body: string;
  /** What is chosen at first. */
  initial: LinePngSettings;
  /** Whether there is a copy with these settings, or one being made. */
  isTaken: (settings: LinePngSettings) => boolean;
  onStarted?: () => void;
};

/** A visitor picks the settings and has a copy made, for everyone who comes after. */
export function VisitorExportForm({ mushafId, title, body, initial, isTaken, onStarted }: Props) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [size, setSize] = useState<LinePngSize>(initial.line_png_size);
  const [dpi, setDpi] = useState<LinePngDpi>(initial.line_png_dpi);
  const taken = isTaken({ line_png_size: size, line_png_dpi: dpi });

  const start = useMutation({
    mutationFn: () => startGalleryExport(mushafId, { line_png_size: size, line_png_dpi: dpi }),
    onSuccess: onStarted,
    onError: (e) => toast.error(e instanceof ApiError ? e.message : t("exports.startFailed")),
    // After a refusal too: it often means that someone else was faster.
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.galleryExports(mushafId) }),
  });

  return (
    <div className="flex flex-col gap-3.5 rounded-card border border-rule bg-card p-[18px]">
      <div className="flex flex-col gap-1">
        <h3 className="m-0 text-[16px] font-semibold">{title}</h3>
        <p className="m-0 max-w-[680px] text-[13.5px] leading-[1.55] text-ink-2">{body}</p>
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
      <div className="flex flex-wrap items-center gap-x-3.5 gap-y-2">
        <button
          type="button"
          disabled={taken || start.isPending}
          onClick={() => start.mutate()}
          className="inline-flex h-10 cursor-pointer items-center rounded-control bg-lapis px-4 text-[14px] font-semibold text-on-lapis transition-colors hover:bg-lapis/90 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {t("exports.visitorStart")}
        </button>
        {taken && (
          <span role="status" className="text-[13px] text-ink-2">
            {t("exports.visitorTaken")}
          </span>
        )}
      </div>
    </div>
  );
}
