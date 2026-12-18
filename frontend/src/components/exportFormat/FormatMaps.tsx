import { useTranslation } from "react-i18next";

import {
  CodeBlock,
  FormatList,
  FormatParagraph,
  FormatSection,
  FormatSubheading,
  FormatTable,
} from "./FormatParts";
import { MAP_BROWSER_SAMPLE, MAP_PYTHON_SAMPLE, MAP_VALUE_SAMPLE } from "./formatSamples";

/** The pixel maps: how a pixel holds a number, what the number means in each map, how
 * a shared blob is split, and reading one in a browser and in Python. */
export function FormatMaps() {
  const { t } = useTranslation();

  return (
    <FormatSection id="maps" title={t("exportFormat.maps.title")}>
      <FormatParagraph text={t("exportFormat.maps.lead")} />
      <CodeBlock code={MAP_VALUE_SAMPLE} label={t("exportFormat.maps.valueLabel")} />
      <FormatTable
        caption={t("exportFormat.maps.caption")}
        headers={[t("exportFormat.maps.map"), t("exportFormat.maps.means")]}
        rows={[
          ["`words`", t("exportFormat.maps.words")],
          ["`blobs`", t("exportFormat.maps.blobs")],
        ]}
        minWidth={420}
      />
      <FormatParagraph text={t("exportFormat.maps.sharedIntro")} />
      <FormatList items={[t("exportFormat.maps.knife"), t("exportFormat.maps.uncut")]} />
      <FormatParagraph text={t("exportFormat.maps.edges")} />
      <FormatSubheading>{t("exportFormat.maps.browser")}</FormatSubheading>
      <CodeBlock code={MAP_BROWSER_SAMPLE} label={t("exportFormat.maps.browser")} />
      <FormatSubheading>{t("exportFormat.maps.python")}</FormatSubheading>
      <CodeBlock code={MAP_PYTHON_SAMPLE} label={t("exportFormat.maps.python")} />
    </FormatSection>
  );
}
