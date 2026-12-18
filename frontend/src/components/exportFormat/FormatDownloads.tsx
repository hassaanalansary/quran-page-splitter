import { useTranslation } from "react-i18next";

import { CodeBlock, FormatList, FormatParagraph, FormatSection, FormatTable } from "./FormatParts";
import { HTTP_SAMPLE } from "./formatSamples";

/** The three downloads, what each holds, and the change that made their heights right. */
export function FormatDownloads() {
  const { t } = useTranslation();

  return (
    <FormatSection id="downloads" title={t("exportFormat.downloads.title")}>
      <FormatParagraph text={t("exportFormat.downloads.intro")} />
      <FormatTable
        caption={t("exportFormat.downloads.caption")}
        headers={[
          t("exportFormat.downloads.download"),
          t("exportFormat.downloads.schema"),
          t("exportFormat.downloads.holds"),
        ]}
        rows={[
          ["`coordinates.json`", "`aya-bbox/v1`", t("exportFormat.downloads.coordinates")],
          ["`lines.zip`", "—", t("exportFormat.downloads.lines")],
          ["`export.zip`", "`mushaf-export/v2`", t("exportFormat.downloads.export")],
        ]}
      />
      <FormatParagraph text={t("exportFormat.downloads.units")} />
      <div className="flex flex-col gap-1.5 rounded-lg border border-gold/40 bg-gold-wash px-4 py-3.5">
        <p className="m-0 text-[14px] font-semibold text-gold-text">
          {t("exportFormat.downloads.changedTitle")}
        </p>
        <FormatParagraph text={t("exportFormat.downloads.changedBody")} />
      </div>
    </FormatSection>
  );
}

/** Where the downloads are, in the app and over HTTP. The app's own labels are put
 * into the sentences, so a name quoted here is always the name on the button. */
export function FormatWhere() {
  const { t } = useTranslation();
  const quote = (label: string) => t("exportFormat.where.quoted", { label });

  return (
    <FormatSection id="where" title={t("exportFormat.where.title")}>
      <FormatParagraph
        text={t("exportFormat.where.app", { downloads: quote(t("gallery.detail.downloads")) })}
      />
      <FormatList
        items={[
          t("exportFormat.where.coordinates", {
            label: quote(t("gallery.detail.coordinatesTitle")),
          }),
          t("exportFormat.where.lines", { label: quote(t("gallery.detail.imagesTitle")) }),
          t("exportFormat.where.export", { label: quote(t("gallery.detail.fullTitle")) }),
        ]}
      />
      <FormatParagraph
        text={t("exportFormat.where.owner", {
          tab: quote(t("details.tab_export")),
          step: t("header.steps.ink"),
          download: quote(t("calibration.downloadPage")),
        })}
      />
      <FormatParagraph text={t("exportFormat.where.http")} />
      <CodeBlock code={HTTP_SAMPLE} label={t("exportFormat.where.httpLabel")} />
    </FormatSection>
  );
}
