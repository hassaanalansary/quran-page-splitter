import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { LanguageButton } from "@/components/app/LanguageSwitcher";
import { SatrLockup } from "@/components/app/SatrLockup";
import { ThemeButton } from "@/components/app/ThemeSwitcher";
import { UserMenu } from "@/components/app/UserMenu";
import { useSession } from "@/lib/api";

import { SECTION_BOX } from "./landingStyles";

/** A link in the public pages' top bar. */
export const PUBLIC_NAV_LINK = "text-[14.5px] font-medium text-ink-2 no-underline hover:text-ink";

/** The link to the page you are on. */
export const PUBLIC_NAV_CURRENT = "text-[14.5px] font-semibold text-lapis-text no-underline";

/**
 * The top bar of the public pages (the landing page and the tutorial): the lockup,
 * the page's own links, theme and language, and the way in. Signed out that is Sign
 * in and Start a mushaf (which makes the account first); signed in it is the library
 * and the account menu. On a phone the links drop to a row of their own.
 */
export function PublicTopBar({ navLabel, children }: { navLabel: string; children: ReactNode }) {
  const { t } = useTranslation();
  const { data: user } = useSession();

  return (
    <header className="border-b border-rule bg-sheet">
      <div className={`${SECTION_BOX} flex flex-wrap items-center gap-x-7 gap-y-3 py-3.5`}>
        <Link to="/" aria-label={t("topBar.home")} className="flex items-center">
          <SatrLockup size={34} />
        </Link>
        <nav
          aria-label={navLabel}
          className="order-last flex w-full flex-wrap gap-x-[22px] gap-y-1.5 lg:order-none lg:w-auto lg:flex-1"
        >
          {children}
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
