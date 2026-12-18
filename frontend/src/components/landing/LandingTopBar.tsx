import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { PUBLIC_NAV_LINK, PublicTopBar } from "./PublicTopBar";

/** The two paths the landing page is served at. */
export type LandingPath = "/" | "/about";

/** The landing page's top bar: links to its own sections, and the tutorial. */
export function LandingTopBar({ path }: { path: LandingPath }) {
  const { t } = useTranslation();

  return (
    <PublicTopBar navLabel={t("landing.nav.label")}>
      <Link to={path} hash="what" className={PUBLIC_NAV_LINK}>
        {t("landing.nav.what")}
      </Link>
      <Link to={path} hash="how" className={PUBLIC_NAV_LINK}>
        {t("landing.nav.how")}
      </Link>
      <Link to="/tutorial" className={PUBLIC_NAV_LINK}>
        {t("landing.nav.tutorial")}
      </Link>
      <Link to={path} hash="gallery" className={PUBLIC_NAV_LINK}>
        {t("landing.nav.gallery")}
      </Link>
      <Link to={path} hash="developers" className={PUBLIC_NAV_LINK}>
        {t("landing.nav.developers")}
      </Link>
    </PublicTopBar>
  );
}
