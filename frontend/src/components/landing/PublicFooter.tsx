import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { TextWithAppName } from "@/components/app/TextWithAppName";
import { baseLanguage } from "@/i18n/config";
import { setThemePreference, useTheme } from "@/lib/theme";

import { EXPORT_FORMAT_URL, SECTION_BOX } from "./landingStyles";

const FOOTER_LINK =
  "cursor-pointer border-0 bg-transparent p-0 text-[13.5px] font-medium text-lapis-text no-underline hover:underline";

/** The public pages' footer: what the name means, then the tutorial, the gallery,
 * the export format, and the other language and theme as words. */
export function PublicFooter() {
  const { t, i18n } = useTranslation();
  const { theme } = useTheme();
  const otherLanguage = baseLanguage(i18n.language) === "ar" ? "en" : "ar";

  return (
    <footer
      className={`${SECTION_BOX} flex flex-wrap items-center justify-between gap-x-7 gap-y-3 pb-10 pt-8 text-[13.5px] text-ink-3`}
    >
      <span>
        <TextWithAppName text={t("landing.footer.meaning")} />
      </span>
      <nav aria-label={t("landing.footer.label")} className="flex flex-wrap gap-x-5 gap-y-2">
        <Link to="/tutorial" className={FOOTER_LINK}>
          {t("landing.nav.tutorial")}
        </Link>
        <Link to="/gallery" className={FOOTER_LINK}>
          {t("landing.nav.gallery")}
        </Link>
        <a href={EXPORT_FORMAT_URL} target="_blank" rel="noreferrer" className={FOOTER_LINK}>
          {t("landing.footer.exportFormat")}
        </a>
        <button
          type="button"
          lang={otherLanguage}
          onClick={() => void i18n.changeLanguage(otherLanguage)}
          className={FOOTER_LINK}
        >
          {t(`lang.${otherLanguage}`)}
        </button>
        <button
          type="button"
          onClick={() => setThemePreference(theme === "dark" ? "light" : "dark")}
          className={FOOTER_LINK}
        >
          {theme === "dark" ? t("landing.footer.lightTheme") : t("landing.footer.darkTheme")}
        </button>
      </nav>
    </footer>
  );
}
