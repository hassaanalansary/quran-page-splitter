import { useTranslation } from "react-i18next";

import { CodeBlock, FormatList, FormatSection, FormatSubheading } from "./FormatParts";
import { MANIFEST_PAGE_SAMPLE } from "./formatSamples";

/** manifest.json: the mushaf, the conventions in words, the totals and one entry per
 * page; then the size and time of an export. */
export function FormatManifest() {
  const { t } = useTranslation();

  return (
    <FormatSection id="manifest" title={t("exportFormat.manifest.title")}>
      <FormatList
        items={[
          t("exportFormat.manifest.schema"),
          t("exportFormat.manifest.mushaf"),
          t("exportFormat.manifest.pngSize"),
          t("exportFormat.manifest.uniform"),
          t("exportFormat.manifest.pngDpi"),
          t("exportFormat.manifest.contains"),
          t("exportFormat.manifest.conventions"),
          t("exportFormat.manifest.types"),
          t("exportFormat.manifest.totals"),
          t("exportFormat.manifest.pages"),
        ]}
      />
      <CodeBlock code={MANIFEST_PAGE_SAMPLE} label={t("exportFormat.manifest.pageLabel")} />
      <FormatSubheading>{t("exportFormat.manifest.sizeTitle")}</FormatSubheading>
      <FormatList
        items={[
          t("exportFormat.manifest.pageSize"),
          t("exportFormat.manifest.time"),
          t("exportFormat.manifest.smaller"),
        ]}
      />
    </FormatSection>
  );
}
