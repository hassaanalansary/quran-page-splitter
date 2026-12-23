import { LandingDevelopers } from "./LandingDevelopers";
import { LandingGallery } from "./LandingGallery";
import { LandingHero } from "./LandingHero";
import { LandingOutputs } from "./LandingOutputs";
import { LandingPhases } from "./LandingPhases";
import { LandingSample } from "./LandingSample";
import { LandingTopBar, type LandingPath } from "./LandingTopBar";
import { LandingWhy } from "./LandingWhy";
import { PublicFooter } from "./PublicFooter";

/**
 * The public front page: what SATR is and why, what it makes and a finished page of
 * it, how, the newest
 * published work and the export for developers. Shown at `/` to visitors who are
 * signed out and at `/about` to everyone. Unlike the app's screens it scrolls the
 * document, so the section links are ordinary in-page anchors.
 */
export function LandingPage({ path }: { path: LandingPath }) {
  return (
    <div className="min-h-screen bg-paper text-ink">
      <LandingTopBar path={path} />
      <main>
        <LandingHero />
        <LandingWhy />
        <LandingOutputs />
        <LandingSample />
        <LandingPhases />
        <LandingGallery />
        <LandingDevelopers />
      </main>
      <PublicFooter />
    </div>
  );
}
