import type { CSSProperties, MouseEvent, ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { ExportPage, ExportRect, ViewerAya } from "@/lib/api";
import {
  findAyaOfOrnament,
  findAyaOfWord,
  findMarkBlobsOfWord,
  findSelectedWord,
  formatAyaRef,
  type Layers,
  type Selection,
} from "@/lib/viewer/model";

type Props = {
  page: ExportPage;
  ayat: ViewerAya[];
  layers: Layers;
  selection: Selection;
  onSelect: (selection: Selection) => void;
  /** The page image's size, which the overlay's coordinates are in. */
  size: [number, number];
  /** One screen pixel, in page pixels: strokes and labels keep their size at any zoom. */
  unit: number;
};

/** The two tints the ayat alternate in, so a reader sees where one ends and the next begins. */
const AYA_TINTS = [
  "color-mix(in srgb, var(--ov-line-selected) 10%, transparent)",
  "color-mix(in srgb, var(--ov-word) 10%, transparent)",
];

/**
 * Everything the viewer draws over a page scan, in the scan's own pixels: an SVG
 * whose viewBox is the page image, so every rectangle of the export is drawn as it
 * comes. Read only: a click selects a word or an aya, and that is all it can do.
 *
 * Drawn bottom to top: aya regions (click to pick the aya), line boxes, cuts, words
 * (click to pick the word), marks, ornaments (click to pick the aya they close).
 */
export function ViewerOverlay({ page, ayat, layers, selection, onSelect, size, unit }: Props) {
  const { t } = useTranslation();
  const picked = findSelectedWord(page, selection);
  const litAya = selection?.kind === "aya" ? selection : picked ? findAyaOfWord(picked.word) : null;
  const tintOf = new Map(ayat.map((aya, index) => [formatAyaRef(aya.sura, aya.aya), index % 2]));
  const pickedMarks = picked ? findMarkBlobsOfWord(picked.line, picked.word) : [];

  const pick = (next: Selection) => (event: MouseEvent) => {
    event.stopPropagation();
    onSelect(next);
  };

  return (
    <svg
      className="absolute inset-0 h-full w-full"
      viewBox={`0 0 ${size[0]} ${size[1]}`}
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      {page.lines.map((line) =>
        line.ayat.map((aya, index) => {
          if (aya.sura == null) return null;
          const lit = litAya?.sura === aya.sura && litAya.aya === aya.aya;
          const tint = tintOf.get(formatAyaRef(aya.sura, aya.aya)) ?? 0;
          const fill = lit ? "var(--ov-aya-lit)" : layers.ayat ? AYA_TINTS[tint] : "transparent";
          return (
            <Box
              key={`aya-${line.line}-${index}`}
              rect={aya.box.page}
              style={{ fill, cursor: "pointer" }}
              onClick={pick({ kind: "aya", sura: aya.sura, aya: aya.aya })}
            />
          );
        }),
      )}

      {layers.lines &&
        page.lines.map((line) => (
          <g key={`line-${line.line}`} pointerEvents="none">
            <Box
              rect={line.box.page}
              style={{
                fill: "color-mix(in srgb, var(--ov-line-selected) 5%, transparent)",
                stroke: "var(--ov-line)",
                strokeWidth: 1.5 * unit,
              }}
            />
            <text
              x={line.box.page[0] + 4 * unit}
              y={line.box.page[1] + 12 * unit}
              style={{
                fill: "var(--ov-text-quiet)",
                fontSize: 11 * unit,
                fontFamily: "var(--font-mono)",
              }}
            >
              {line.line}
            </text>
          </g>
        ))}

      {layers.cuts && (
        <g pointerEvents="none">
          {page.lines.map((line) => {
            const [x, y, w, h] = line.box.page;
            return (
              <line
                key={`cut-${line.line}`}
                x1={x}
                x2={x + w}
                y1={y + h}
                y2={y + h}
                style={{
                  stroke: "var(--ov-line-selected)",
                  strokeWidth: 1.25 * unit,
                  strokeDasharray: `${5 * unit} ${4 * unit}`,
                }}
              />
            );
          })}
          {page.lines.map((line) =>
            line.ayat
              .filter((aya) => aya.ends_here)
              .map((aya, index) => {
                const [x, y, , h] = aya.box.page;
                // An aya ends at its left edge: the text runs right to left.
                return (
                  <rect
                    key={`aya-cut-${line.line}-${index}`}
                    x={x - 1.5 * unit}
                    y={y}
                    width={3 * unit}
                    height={h}
                    style={{ fill: "var(--ov-aya-cut)" }}
                  />
                );
              }),
          )}
        </g>
      )}

      {page.lines.map((line) =>
        line.words.map((word, index) => {
          const selected =
            selection?.kind === "word" && selection.line === line.line && selection.index === index;
          const outline = (word.ink ?? word.box).page;
          const ref = word.ref ?? word.text;
          return (
            <g key={`word-${line.line}-${index}`}>
              {/* The word's whole column between its cuts is its target: easy to hit. */}
              <Box
                rect={word.box.page}
                style={{ fill: "transparent", cursor: "pointer" }}
                onClick={pick({ kind: "word", line: line.line, index })}
              >
                <title>{t("viewer.word.target", { ref })}</title>
              </Box>
              {(layers.words || selected) && (
                <Box
                  rect={outline}
                  pointerEvents="none"
                  style={{
                    fill: selected ? "var(--ov-selected-wash)" : "none",
                    stroke: selected ? "var(--ov-selected)" : "var(--ov-word)",
                    strokeWidth: (selected ? 2.5 : 1.5) * unit,
                  }}
                />
              )}
            </g>
          );
        }),
      )}

      <g pointerEvents="none">
        {layers.harakat &&
          page.lines.map((line) =>
            line.blobs
              .filter((blob) => blob.class === "mark")
              .map((blob) => (
                <Box
                  key={`mark-${line.line}-${blob.id}`}
                  rect={blob.box.page}
                  style={{
                    fill: "color-mix(in srgb, var(--ov-mark) 22%, transparent)",
                    stroke: "var(--ov-mark)",
                    strokeWidth: 1.25 * unit,
                  }}
                />
              )),
          )}
        {pickedMarks.map((blob) => (
          <Box
            key={`picked-mark-${blob.id}`}
            rect={blob.box.page}
            style={{
              fill: "color-mix(in srgb, var(--ov-mark) 40%, transparent)",
              stroke: "var(--ov-mark)",
              strokeWidth: 2 * unit,
            }}
          />
        ))}
      </g>

      {layers.cuts &&
        page.lines.map((line) =>
          line.blobs
            .filter((blob) => blob.class === "ornament" || blob.class === "symbol")
            .map((blob) => {
              const closes = blob.class === "ornament" ? findAyaOfOrnament(line, blob) : null;
              const lit = closes && litAya?.sura === closes.sura && litAya.aya === closes.aya;
              return (
                <Box
                  key={`ornament-${line.line}-${blob.id}`}
                  rect={blob.box.page}
                  radius={4 * unit}
                  pointerEvents={closes ? undefined : "none"}
                  onClick={closes ? pick({ kind: "aya", ...closes }) : undefined}
                  style={{
                    fill: lit ? "var(--ov-aya-lit)" : "transparent",
                    stroke: blob.class === "ornament" ? "var(--ov-ornament)" : "var(--ov-symbol)",
                    strokeWidth: 2 * unit,
                    cursor: closes ? "pointer" : undefined,
                  }}
                >
                  {closes && (
                    <title>
                      {t("viewer.aya.target", { ref: formatAyaRef(closes.sura, closes.aya) })}
                    </title>
                  )}
                </Box>
              );
            }),
        )}
    </svg>
  );
}

function Box({
  rect,
  style,
  radius,
  onClick,
  pointerEvents,
  children,
}: {
  rect: ExportRect;
  style: CSSProperties;
  radius?: number;
  onClick?: (event: MouseEvent) => void;
  pointerEvents?: "none";
  children?: ReactNode;
}) {
  const [x, y, w, h] = rect;
  return (
    <rect
      x={x}
      y={y}
      width={Math.max(0, w)}
      height={Math.max(0, h)}
      rx={radius}
      style={style}
      onClick={onClick}
      pointerEvents={pointerEvents}
    >
      {children}
    </rect>
  );
}
