import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { LanguageButton } from "@/components/app/LanguageSwitcher";
import { SatrLockup } from "@/components/app/SatrLockup";
import { ThemeButton } from "@/components/app/ThemeSwitcher";
import { UserMenu } from "@/components/app/UserMenu";
import { useSession } from "@/lib/api";

import { SECTION_BOX } from "./landingStyles";

/** The two paths the landing page is served at. */
export type LandingPath = "/" | "/about";

const NAV_LINK = "text-[14.5px] font-medium text-ink-2 no-underline hover:text-ink";

/**
 * The landing page's own top bar: the lockup, links to the page's sections and the
 * tutorial, theme and language, and the way in. Signed out that is Sign in and Start
 * a mushaf (which makes the account first); signed in, at /about, it is the library
 * and the account menu. On a phone the section links drop to a row of their own.
 */
export function LandingTopBar({ path }: { path: LandingPath }) {
  const { t } = useTranslation();
  const { data: user } = useSession();

  return (
    <header className="border-b border-rule bg-sheet">
      <div className={`${SECTION_BOX} flex flex-wrap items-center gap-x-7 gap-y-3 py-3.5`}>
        <Link to="/" aria-label={t("topBar.home")} className="flex items-center">
          <SatrLockup size={34} />
        </Link>
        <nav
          aria-label={t("landing.nav.label")}
          className="order-last flex w-full flex-wrap gap-x-[22px] gap-y-1.5 lg:order-none lg:w-auto lg:flex-1"
        >
          <Link to={path} hash="what" className={NAV_LINK}>
            {t("landing.nav.what")}
          </Link>
          <Link to={path} hash="how" className={NAV_LINK}>
            {t("landing.nav.how")}
          </Link>
          {/* A plain link until the tutorial's route exists. */}
          <a href="/tutorial" className={NAV_LINK}>
            {t("landing.nav.tutorial")}
          </a>
          <Link to={path} hash="gallery" className={NAV_LINK}>
            {t("landing.nav.gallery")}
          </Link>
          <Link to={path} hash="developers" className={NAV_LINK}>
            {t("landing.nav.developers")}
          </Link>
        </nav>
        <div className="ms-auto flex flex-wrap items-center gap-2">
          <ThemeButton size={38} />
          <LanguageButton size={38} />
          {user ? (
            <>
              <Link
                to="/"
                className="inline-flex h-10 items-center rounded-control bg-lapis px-4 text-[14px] font-semibold text-on-lapis no-underline transition-colors hover:bg-lapis/90"
              >
                {t("gallery.myMushafs")}
              </Link>
              <UserMenu size={38} />
            </>
          ) : (
            <>
              <Link
                to="/auth/login"
                className="inline-flex h-10 items-center rounded-control border border-rule-2 px-3.5 text-[14px] font-semibold text-ink no-underline transition-colors hover:bg-sunk"
              >
                {t("auth.signIn")}
              </Link>
              <Link
                to="/auth/signup"
                className="inline-flex h-10 items-center rounded-control bg-lapis px-4 text-[14px] font-semibold text-on-lapis no-underline transition-colors hover:bg-lapis/90"
              >
                {t("landing.startMushaf")}
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
