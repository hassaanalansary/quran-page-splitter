import { useTranslation } from "react-i18next";

import { TUTORIAL_HEADING, TutorialCard } from "./TutorialCard";

// The four downloads and the schema each one names itself with.
const DOWNLOADS = [
  { key: "coordinates", format: "aya-bbox/v1" },
  { key: "lines", format: "lines.zip" },
  { key: "export", format: "mushaf-export/v2" },
  { key: "bundle", format: "mushaf-work/v1" },
] as const;

const CELL = "border-b border-rule-soft px-2.5 py-2.5 align-top";

/** "Export and publish": where the downloads are, what publishing does, and a table
 * of the four downloads. */
export function TutorialPublish() {
  const { t } = useTranslation();

  return (
    <TutorialCard id="publish">
      <h2 id="publish-heading" className={TUTORIAL_HEADING}>
        {t("tutorial.publish.title")}
      </h2>
      <p className="m-0 text-[15px] leading-[1.6] text-ink-2">{t("tutorial.publish.body")}</p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[520px] border-collapse text-[14px]">
          <caption className="sr-only">{t("tutorial.publish.caption")}</caption>
          <thead>
            <tr className="text-[12.5px] text-ink-3">
              <th scope="col" className="border-b border-rule px-2.5 py-2 text-start font-semibold">
                {t("tutorial.publish.download")}
              </th>
              <th scope="col" className="border-b border-rule px-2.5 py-2 text-start font-semibold">
                {t("tutorial.publish.format")}
              </th>
              <th scope="col" className="border-b border-rule px-2.5 py-2 text-start font-semibold">
                {t("tutorial.publish.holds")}
              </th>
            </tr>
          </thead>
          <tbody>
            {DOWNLOADS.map(({ key, format }) => (
              <tr key={key} className="last:*:border-b-0">
                <th scope="row" className={`${CELL} text-start font-semibold`}>
                  {t(`tutorial.publish.${key}.name`)}
                </th>
                <td className={`${CELL} font-mono text-[13px]`}>
                  <span dir="ltr">{format}</span>
                </td>
                <td className={`${CELL} text-ink-2`}>{t(`tutorial.publish.${key}.holds`)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </TutorialCard>
  );
}
