import { useTranslation } from "react-i18next";

import { CodeBlock, FormatList, FormatParagraph, FormatSection } from "./FormatParts";
import { BOX_SAMPLE, FORMULA_SAMPLE, PNG_SAMPLE } from "./formatSamples";

/** Page pixels and PNG pixels: where a line's PNG came from, the formula between the
 * two, and which rectangles follow it. */
export function FormatSpaces() {
  const { t } = useTranslation();

  return (
    <FormatSection id="spaces" title={t("exportFormat.spaces.title")}>
      <FormatParagraph text={t("exportFormat.spaces.lead")} />
      <CodeBlock code={BOX_SAMPLE} label={t("exportFormat.spaces.boxLabel")} />
      <FormatParagraph text={t("exportFormat.spaces.pngIntro")} />
      <CodeBlock code={PNG_SAMPLE} label={t("exportFormat.spaces.pngLabel")} />
      <FormatList
        items={[
          t("exportFormat.spaces.png.size"),
          t("exportFormat.spaces.png.crop"),
          t("exportFormat.spaces.png.offset"),
          t("exportFormat.spaces.png.exported"),
          t("exportFormat.spaces.png.ink"),
          t("exportFormat.spaces.png.outdated"),
        ]}
      />
      <FormatParagraph text={t("exportFormat.spaces.formulaIntro")} />
      <CodeBlock code={FORMULA_SAMPLE} label={t("exportFormat.spaces.formulaLabel")} />
      <FormatParagraph text={t("exportFormat.spaces.rounding")} />
      <FormatList items={[t("exportFormat.spaces.measured"), t("exportFormat.spaces.stretches")]} />
      <FormatParagraph text={t("exportFormat.spaces.exampleIntro")} />
      <FormatList
        items={[
          t("exportFormat.spaces.example.x"),
          t("exportFormat.spaces.example.height"),
          t("exportFormat.spaces.example.ink"),
          t("exportFormat.spaces.example.dpi"),
        ]}
      />
    </FormatSection>
  );
}
