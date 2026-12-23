import { useTranslation } from "react-i18next";

import { CodeBlock, FormatList, FormatParagraph, FormatSection, FormatTable } from "./FormatParts";
import { COORDINATES_SAMPLE, INK_SAMPLE, LINES_ZIP_SAMPLE } from "./formatSamples";

/** `coordinates.json`: one entry per aya per page, with its rectangles. */
export function FormatCoordinates() {
  const { t } = useTranslation();

  return (
    <FormatSection id="coordinates" title={t("exportFormat.coordinates.title")}>
      <FormatParagraph text={t("exportFormat.coordinates.lead")} />
      <CodeBlock code={COORDINATES_SAMPLE} label={t("exportFormat.coordinates.sampleLabel")} />
      <FormatList
        items={[
          t("exportFormat.coordinates.order"),
          t("exportFormat.coordinates.split"),
          t("exportFormat.coordinates.rect"),
          t("exportFormat.coordinates.counting"),
          t("exportFormat.coordinates.omitted"),
        ]}
      />
    </FormatSection>
  );
}

// The line image sizes, by the value the full export's manifest gives as png_size.
const PNG_SIZES = ["box", "uniform", "tight", "tight_uniform"] as const;

/** `lines.zip`: one transparent PNG per line, and the four sizes it can have. The
 * names in the middle column are the ones on the Export tab. */
export function FormatLineImages() {
  const { t } = useTranslation();

  return (
    <FormatSection id="line-images" title={t("exportFormat.lines.title")}>
      <CodeBlock code={LINES_ZIP_SAMPLE} label={t("exportFormat.lines.sampleLabel")} />
      <FormatParagraph text={t("exportFormat.lines.body")} />
      <FormatParagraph
        text={t("exportFormat.lines.sizeIntro", { setting: t("details.ex_sizeLabel") })}
      />
      <FormatTable
        caption={t("exportFormat.lines.caption")}
        headers={[
          t("exportFormat.lines.value"),
          t("exportFormat.lines.inApp"),
          t("exportFormat.lines.png"),
        ]}
        rows={PNG_SIZES.map((size) => [
          `\`${size}\``,
          t(`details.ex_size_${size}`),
          t(`exportFormat.lines.size.${size}`),
        ])}
        minWidth={600}
      />
      <FormatParagraph text={t("exportFormat.lines.width")} />
      <FormatParagraph
        text={t("exportFormat.lines.dpiIntro", { setting: t("details.ex_dpiLabel") })}
      />
      <FormatParagraph text={t("exportFormat.lines.inkIntro")} />
      <CodeBlock code={INK_SAMPLE} label={t("exportFormat.lines.inkLabel")} />
      <FormatParagraph text={t("exportFormat.lines.header")} />
    </FormatSection>
  );
}
