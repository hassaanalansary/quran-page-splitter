import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import {
  DIALOG_DESTRUCTIVE,
  DIALOG_SECONDARY,
  SatrConfirmDialog,
} from "@/components/app/SatrDialog";
import { BusyLabel } from "@/components/app/SatrLoader";
import { ApiError, deleteExportCopy, queryKeys, type ExportCopy } from "@/lib/api";

type Props = {
  mushafId: string;
  copy: ExportCopy;
  /** The gallery offers nothing else to download, so its visitors lose something. */
  isOnlyPublicCopy: boolean;
  onClose: () => void;
};

/** Deleting one finished copy. It can be made again by exporting, so nothing has to be
 * typed; but the download links already handed out die with it. */
export function DeleteExportCopyDialog({ mushafId, copy, isOnlyPublicCopy, onClose }: Props) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: () => deleteExportCopy(mushafId, copy.id),
    onSuccess: () => {
      toast.success(t("exports.deleted"));
      onClose();
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : t("exports.deleteFailed")),
    // After a refusal too: it means that the copy is already gone.
    onSettled: () => queryClient.invalidateQueries({ queryKey: queryKeys.exports(mushafId) }),
  });

  const settings = t("exports.settings", {
    dpi: copy.line_png_dpi,
    size: t(`details.ex_size_${copy.line_png_size}`),
  });
  return (
    <SatrConfirmDialog
      open
      onOpenChange={(open) => !open && !remove.isPending && onClose()}
      icon={<Trash2 className="h-[18px] w-[18px]" aria-hidden="true" />}
      title={t("exports.deleteTitle")}
      body={t("exports.deleteBody", { settings })}
      actions={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={remove.isPending}
            className={DIALOG_SECONDARY}
          >
            {t("common.cancel")}
          </button>
          <button
            type="button"
            onClick={() => remove.mutate()}
            disabled={remove.isPending}
            className={DIALOG_DESTRUCTIVE}
          >
            {remove.isPending ? (
              <BusyLabel>{t("deleteDialog.deleting")}</BusyLabel>
            ) : (
              t("exports.deleteConfirm")
            )}
          </button>
        </>
      }
    >
      {isOnlyPublicCopy && (
        <p className="m-0 text-[13.5px] leading-normal text-warn-text">
          {t("exports.deleteOnlyPublic")}
        </p>
      )}
    </SatrConfirmDialog>
  );
}
