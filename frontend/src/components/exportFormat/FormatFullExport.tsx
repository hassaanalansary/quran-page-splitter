import { useTranslation } from "react-i18next";

import {
  CodeBlock,
  FormatList,
  FormatParagraph,
  FormatSection,
  FormatSubheading,
  FormatTable,
} from "./FormatParts";
import { EXPORT_ZIP_SAMPLE } from "./formatSamples";

const CLASSES = ["body", "mark", "ornament", "symbol"] as const;

/** `export.zip`: what is in it, and the words it uses — blob classes and their fields. */
export function FormatFullExport() {
  const { t } = useTranslation();

  return (
    <FormatSection id="export" title={t("exportFormat.full.title")}>
      <FormatParagraph text={t("exportFormat.full.lead")} />
      <CodeBlock code={EXPORT_ZIP_SAMPLE} label={t("exportFormat.full.sampleLabel")} />
      <FormatList
        items={[
          t("exportFormat.full.files.readme"),
          t("exportFormat.full.files.manifest"),
          t("exportFormat.full.files.pages"),
          t("exportFormat.full.files.lines"),
          t("exportFormat.full.files.wordMaps"),
          t("exportFormat.full.files.blobMaps"),
        ]}
      />
      <FormatParagraph text={t("exportFormat.full.when")} />

      <FormatSubheading>{t("exportFormat.blobs.title")}</FormatSubheading>
      <FormatList
        items={[
          t("exportFormat.blobs.aya"),
          t("exportFormat.blobs.word"),
          t("exportFormat.blobs.blob"),
        ]}
      />
      <FormatParagraph text={t("exportFormat.blobs.classIntro")} />
      <FormatTable
        caption={t("exportFormat.blobs.caption")}
        headers={[
          t("exportFormat.blobs.class"),
          t("exportFormat.blobs.what"),
          t("exportFormat.blobs.fields"),
        ]}
        rows={CLASSES.map((name) => [
          `\`${name}\``,
          t(`exportFormat.blobs.classes.${name}.what`),
          t(`exportFormat.blobs.classes.${name}.fields`),
        ])}
        minWidth={600}
      />
      <FormatList
        items={[
          t("exportFormat.blobs.field.words"),
          t("exportFormat.blobs.field.paws"),
          t("exportFormat.blobs.field.type"),
          t("exportFormat.blobs.field.typeBy"),
          t("exportFormat.blobs.field.setBy"),
          t("exportFormat.blobs.field.marks"),
          t("exportFormat.blobs.field.flag"),
          t("exportFormat.blobs.field.erased"),
        ]}
      />
    </FormatSection>
  );
}
