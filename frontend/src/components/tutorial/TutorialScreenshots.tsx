import * as DialogPrimitive from "@radix-ui/react-dialog";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { SatrDialogClose, SatrDialogFrame } from "@/components/app/SatrDialog";
import { cn } from "@/lib/utils";

/** One whole-window screenshot of a step, with its alt text. A step with several
 * also gives each a short label, which names it under the filmstrip and in the
 * dialog. */
export interface StepImage {
  src: string;
  alt: string;
  label?: string;
}

const SCREENSHOT_IMAGE =
  "block h-auto w-full rounded-lg border border-rule shadow-[var(--shadow-card)]";

const ROUND_ARROW =
  "flex flex-none cursor-pointer items-center justify-center rounded-full border border-rule-2 bg-card/95 text-ink shadow-[var(--shadow-card)] transition-opacity hover:bg-sheet disabled:pointer-events-none";

/**
 * A step's screenshots: one sits as wide as the card, several run in a filmstrip.
 * A click opens the image full size in a dialog, so the tutorial keeps its place.
 * `title` names the dialog when the image has no label of its own.
 */
export function StepScreenshots({ images, title }: { images: StepImage[]; title: string }) {
  const [openIndex, setOpenIndex] = useState<number | null>(null);

  return (
    <>
      {images.length === 1 ? (
        <ScreenshotButton image={images[0]} onClick={() => setOpenIndex(0)} />
      ) : (
        <ScreenshotFilmstrip images={images} onOpen={setOpenIndex} />
      )}
      <ScreenshotDialog
        images={images}
        title={title}
        index={openIndex}
        onIndexChange={setOpenIndex}
      />
    </>
  );
}

/** The screenshot itself, as a button that opens it. */
function ScreenshotButton({ image, onClick }: { image: StepImage; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-haspopup="dialog"
      onClick={onClick}
      className="block w-full cursor-zoom-in rounded-lg border-0 bg-transparent p-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-lapis focus-visible:ring-offset-2 focus-visible:ring-offset-card"
    >
      <img
        src={image.src}
        alt={image.alt}
        loading="lazy"
        decoding="async"
        className={SCREENSHOT_IMAGE}
      />
    </button>
  );
}

/**
 * Several screenshots in a strip, like the Setup step's filmstrip: the current one
 * in the middle, its neighbours faded at the edges. It scrolls by swipe or by the
 * arrows, and the labels under it jump straight to one. It runs in reading order,
 * so in Arabic the next screenshot is to the left. A click on the current one opens
 * it; a click on a neighbour brings it to the middle.
 */
function ScreenshotFilmstrip({
  images,
  onOpen,
}: {
  images: StepImage[];
  onOpen: (index: number) => void;
}) {
  const { t } = useTranslation();
  const stripRef = useRef<HTMLDivElement>(null);
  const slideRefs = useRef<(HTMLDivElement | null)[]>([]);
  const [current, setCurrent] = useState(0);

  function showSlide(index: number) {
    slideRefs.current[index]?.scrollIntoView({
      behavior: "smooth",
      inline: "center",
      block: "nearest",
    });
  }

  // The current slide is whichever sits nearest the middle of the strip.
  function findCurrentSlide() {
    const strip = stripRef.current;
    if (!strip) return;
    const box = strip.getBoundingClientRect();
    const middle = box.left + box.width / 2;
    let nearest = 0;
    let nearestDistance = Infinity;
    slideRefs.current.forEach((slide, index) => {
      if (!slide) return;
      const slideBox = slide.getBoundingClientRect();
      const distance = Math.abs(slideBox.left + slideBox.width / 2 - middle);
      if (distance < nearestDistance) {
        nearest = index;
        nearestDistance = distance;
      }
    });
    setCurrent(nearest);
  }

  return (
    <div
      role="region"
      aria-roledescription="carousel"
      aria-label={t("tutorial.images.label")}
      className="flex flex-col gap-3"
    >
      <div className="relative">
        <div
          ref={stripRef}
          onScroll={findCurrentSlide}
          className="flex snap-x snap-mandatory gap-4 overflow-x-auto px-[7%] py-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        >
          {images.map((image, index) => (
            <div
              key={image.src}
              ref={(slide) => {
                slideRefs.current[index] = slide;
              }}
              role="group"
              aria-roledescription="slide"
              aria-label={image.label}
              className={cn(
                "w-[86%] flex-none snap-center transition-opacity duration-200",
                index === current ? "opacity-100" : "opacity-45",
              )}
            >
              <ScreenshotButton
                image={image}
                onClick={() => (index === current ? onOpen(index) : showSlide(index))}
              />
            </div>
          ))}
        </div>
        <button
          type="button"
          aria-label={t("tutorial.images.previous")}
          disabled={current === 0}
          onClick={() => showSlide(current - 1)}
          className={cn(
            ROUND_ARROW,
            "absolute start-2 top-1/2 h-10 w-10 -translate-y-1/2 disabled:opacity-0",
          )}
        >
          <ChevronLeft className="h-5 w-5 rtl:rotate-180" aria-hidden="true" />
        </button>
        <button
          type="button"
          aria-label={t("tutorial.images.next")}
          disabled={current === images.length - 1}
          onClick={() => showSlide(current + 1)}
          className={cn(
            ROUND_ARROW,
            "absolute end-2 top-1/2 h-10 w-10 -translate-y-1/2 disabled:opacity-0",
          )}
        >
          <ChevronRight className="h-5 w-5 rtl:rotate-180" aria-hidden="true" />
        </button>
      </div>
      <div className="flex flex-wrap items-center justify-center gap-2">
        {images.map((image, index) => (
          <button
            key={image.src}
            type="button"
            aria-current={index === current ? "true" : undefined}
            onClick={() => showSlide(index)}
            className={cn(
              "inline-flex h-8 cursor-pointer items-center rounded-full border px-3 text-[13px] font-medium transition-colors",
              index === current
                ? "border-lapis bg-lapis-wash text-lapis-text"
                : "border-rule-2 bg-card text-ink-2 hover:bg-sunk hover:text-ink",
            )}
          >
            {image.label ?? t("tutorial.images.count", { n: index + 1, total: images.length })}
          </button>
        ))}
      </div>
    </div>
  );
}

/**
 * A screenshot full size, as large as the window allows, with its description
 * under it. With several, the arrows and ← → walk through them in reading order.
 */
function ScreenshotDialog({
  images,
  title,
  index,
  onIndexChange,
}: {
  images: StepImage[];
  title: string;
  /** The screenshot to show, or null when closed. */
  index: number | null;
  onIndexChange: (index: number | null) => void;
}) {
  const { t, i18n } = useTranslation();
  const image = index == null ? null : images[index];
  const readsRightToLeft = i18n.dir() === "rtl";

  useEffect(() => {
    if (index == null || images.length < 2) return;
    const shown = index;
    const forwardKey = readsRightToLeft ? "ArrowLeft" : "ArrowRight";
    const backwardKey = readsRightToLeft ? "ArrowRight" : "ArrowLeft";
    function stepWithArrowKeys(event: KeyboardEvent) {
      if (event.key === forwardKey && shown < images.length - 1) onIndexChange(shown + 1);
      else if (event.key === backwardKey && shown > 0) onIndexChange(shown - 1);
      else return;
      event.preventDefault();
    }
    window.addEventListener("keydown", stepWithArrowKeys);
    return () => window.removeEventListener("keydown", stepWithArrowKeys);
  }, [index, images.length, readsRightToLeft, onIndexChange]);

  return (
    <SatrDialogFrame
      open={image != null}
      onOpenChange={(open) => !open && onIndexChange(null)}
      width={1480}
    >
      <div className="flex flex-none items-center gap-3 border-b border-rule-soft px-5 py-2.5">
        <DialogPrimitive.Title className="m-0 min-w-0 flex-1 truncate font-display text-[19px] font-semibold leading-tight">
          {image?.label ?? title}
        </DialogPrimitive.Title>
        {index != null && images.length > 1 && (
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              aria-label={t("tutorial.images.previous")}
              disabled={index === 0}
              onClick={() => onIndexChange(index - 1)}
              className={cn(ROUND_ARROW, "h-[34px] w-[34px] shadow-none disabled:opacity-40")}
            >
              <ChevronLeft className="h-[18px] w-[18px] rtl:rotate-180" aria-hidden="true" />
            </button>
            <span className="min-w-[56px] text-center text-[13px] tabular-nums text-ink-3">
              {t("tutorial.images.count", { n: index + 1, total: images.length })}
            </span>
            <button
              type="button"
              aria-label={t("tutorial.images.next")}
              disabled={index === images.length - 1}
              onClick={() => onIndexChange(index + 1)}
              className={cn(ROUND_ARROW, "h-[34px] w-[34px] shadow-none disabled:opacity-40")}
            >
              <ChevronRight className="h-[18px] w-[18px] rtl:rotate-180" aria-hidden="true" />
            </button>
          </div>
        )}
        <SatrDialogClose />
      </div>
      <div className="min-h-0 flex-1 overflow-auto bg-sunk p-3">
        {image && (
          // The description under it says what the picture shows.
          <img
            src={image.src}
            alt=""
            className="mx-auto block h-auto max-h-[calc(100vh-180px)] w-auto max-w-full rounded-md"
          />
        )}
      </div>
      <DialogPrimitive.Description className="m-0 flex-none border-t border-rule-soft px-5 py-3 text-[13.5px] leading-normal text-ink-2">
        {image?.alt}
      </DialogPrimitive.Description>
    </SatrDialogFrame>
  );
}
