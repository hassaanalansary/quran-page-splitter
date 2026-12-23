import { useTranslation } from "react-i18next";

import {
  CodeBlock,
  FormatList,
  FormatParagraph,
  FormatSection,
  FormatSubheading,
  FormatTable,
} from "./FormatParts";
import { PAGE_SAMPLE } from "./formatSamples";

const CALIBRATION_STATES = ["confirmed", "edited", "draft", "none"] as const;

/** A page file: a sample of one, its words, and how far each page got in Ink. */
export function FormatPageFile() {
  const { t } = useTranslation();

  return (
    <FormatSection id="page-file" title={t("exportFormat.page.title")}>
      <FormatParagraph text={t("exportFormat.page.lead")} />
      <CodeBlock code={PAGE_SAMPLE} label={t("exportFormat.page.sampleLabel")} />
      <FormatList
        items={[
          t("exportFormat.page.fields.pdfPage"),
          t("exportFormat.page.fields.pngDpi"),
          t("exportFormat.page.fields.reviewed"),
          t("exportFormat.page.fields.stale"),
          t("exportFormat.page.fields.lineType"),
        ]}
      />

      <FormatSubheading>{t("exportFormat.page.wordsTitle")}</FormatSubheading>
      <FormatList
        items={[
          t("exportFormat.page.words.id"),
          t("exportFormat.page.words.ref"),
          t("exportFormat.page.words.missing"),
          t("exportFormat.page.words.order"),
          t("exportFormat.page.words.box"),
          t("exportFormat.page.words.ink"),
          t("exportFormat.page.words.shared"),
        ]}
      />

      <FormatSubheading>{t("exportFormat.page.statesTitle")}</FormatSubheading>
      <FormatTable
        caption={t("exportFormat.page.statesCaption")}
        headers={[t("exportFormat.page.state"), t("exportFormat.page.meaning")]}
        rows={CALIBRATION_STATES.map((state) => [
          `\`${state}\``,
          t(`exportFormat.page.states.${state}`),
        ])}
        minWidth={420}
      />
      <FormatParagraph text={t("exportFormat.page.trust")} />
    </FormatSection>
  );
}
