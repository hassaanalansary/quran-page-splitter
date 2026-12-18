// What the read-only viewer works out from a page's mushaf-export/v2 document.
// Pure functions over the server's data: no React, no fetching.

import type {
  ExportBlob,
  ExportLine,
  ExportPage,
  ExportRect,
  ExportWord,
  PageSummary,
  ViewerAya,
} from "@/lib/api";

/** The overlay layers a visitor can switch on and off. */
export type LayerKey = "lines" | "cuts" | "ayat" | "words" | "harakat";

export const LAYER_KEYS: readonly LayerKey[] = ["lines", "cuts", "ayat", "words", "harakat"];

export type Layers = Record<LayerKey, boolean>;

/** As the design opens: the structure on, the word-level detail a click away. */
export const DEFAULT_LAYERS: Layers = {
  lines: true,
  cuts: true,
  ayat: true,
  words: false,
  harakat: false,
};

/** A word by where it sits (its id can be null), or an aya by its number. */
export type Selection =
  | { kind: "word"; line: number; index: number }
  | { kind: "aya"; sura: number; aya: number }
  | null;

export function formatAyaRef(sura: number, aya: number): string {
  return `${sura}:${aya}`;
}

export function formatRect(rect: ExportRect): string {
  return `[${rect.join(", ")}]`;
}

/** `"2:5"` → `{ sura: 2, aya: 5 }`, or null for anything else. */
export function parseAyaRef(ref: string | null | undefined): { sura: number; aya: number } | null {
  const match = /^(\d+):(\d+)$/.exec(ref ?? "");
  return match ? { sura: Number(match[1]), aya: Number(match[2]) } : null;
}

/** The aya a word belongs to, from its `sura:aya:n` reference. */
export function findAyaOfWord(word: ExportWord): { sura: number; aya: number } | null {
  const match = /^(\d+):(\d+):\d+$/.exec(word.ref ?? "");
  return match ? { sura: Number(match[1]), aya: Number(match[2]) } : null;
}

export function countWordsOfPage(page: ExportPage): number {
  return page.lines.reduce((sum, line) => sum + line.words.length, 0);
}

export function pageHasWords(page: ExportPage): boolean {
  return page.lines.some((line) => line.words.length > 0);
}

export function pageHasMarks(page: ExportPage): boolean {
  return page.lines.some((line) => line.blobs.some((blob) => blob.class === "mark"));
}

/** The blobs that are a word's ink: by the word's own list where the page has one,
 * else every text blob that names the word. */
export function findBlobsOfWord(line: ExportLine, word: ExportWord): ExportBlob[] {
  if (word.blobs) {
    const ids = new Set(word.blobs);
    return line.blobs.filter((blob) => ids.has(blob.id));
  }
  if (word.id == null) return [];
  const id = word.id;
  return line.blobs.filter((blob) => blob.words?.includes(id));
}

export function findMarkBlobsOfWord(line: ExportLine, word: ExportWord): ExportBlob[] {
  return findBlobsOfWord(line, word).filter((blob) => blob.class === "mark");
}

/** One kind of mark on a word, and how many: `type` is null while a mark's type is
 * open. A pair printed as one ("hamza+kasra") counts as its own kind. */
export type MarkCount = { type: string | null; count: number };

/** A word's marks by type: its mark blobs, and the marks printed touching its letters
 * (which share a body's blob and have no box of their own). Most first. */
export function countMarksOfWord(line: ExportLine, word: ExportWord): MarkCount[] {
  const counts = new Map<string | null, number>();
  for (const blob of findBlobsOfWord(line, word)) {
    if (blob.class === "mark") {
      const type = blob.type ?? null;
      counts.set(type, (counts.get(type) ?? 0) + 1);
    } else if (blob.class === "body" && blob.marks) {
      counts.set(blob.marks, (counts.get(blob.marks) ?? 0) + 1);
    }
  }
  return [...counts.entries()]
    .map(([type, count]) => ({ type, count }))
    .sort((a, b) => b.count - a.count || String(a.type).localeCompare(String(b.type)));
}

export function findSelectedWord(
  page: ExportPage,
  selection: Selection,
): { line: ExportLine; word: ExportWord } | null {
  if (selection?.kind !== "word") return null;
  const line = page.lines.find((each) => each.line === selection.line);
  const word = line?.words[selection.index];
  return line && word ? { line, word } : null;
}

/** The line numbers an aya has a box on, on this page, in order. */
export function findLinesOfAya(page: ExportPage, sura: number, aya: number): number[] {
  return page.lines
    .filter((line) => line.ayat.some((each) => each.sura === sura && each.aya === aya))
    .map((line) => line.line);
}

/** `"3"`, or `"3–5"` for an aya over several lines. */
export function formatLineSpan(lines: number[]): string {
  if (lines.length === 0) return "—";
  const first = lines[0];
  const last = lines[lines.length - 1];
  return first === last ? String(first) : `${first}–${last}`;
}

/** How many of an aya's words this page holds. */
export function countWordsOfAyaOnPage(page: ExportPage, sura: number, aya: number): number {
  const prefix = `${formatAyaRef(sura, aya)}:`;
  return page.lines.reduce(
    (sum, line) => sum + line.words.filter((word) => word.ref?.startsWith(prefix)).length,
    0,
  );
}

/** The ayat on the page, in reading order: the server's list, which carries their
 * text, or, failing that, the ones the lines place. */
export function listAyatOfPage(page: ExportPage, ayat: ViewerAya[]): ViewerAya[] {
  if (ayat.length > 0) return ayat;
  const seen = new Map<string, ViewerAya>();
  for (const line of page.lines) {
    for (const each of line.ayat) {
      if (each.sura == null) continue;
      const key = formatAyaRef(each.sura, each.aya);
      if (!seen.has(key)) {
        seen.set(key, {
          sura: each.sura,
          aya: each.aya,
          text: null,
          word_count: null,
          ends_on_page: null,
        });
      }
    }
  }
  return [...seen.values()];
}

/** Which aya an ornament closes: the one it names, else the aya ending nearest its
 * right edge on its line (an aya ends at its left edge, the text running right to left). */
export function findAyaOfOrnament(
  line: ExportLine,
  blob: ExportBlob,
): { sura: number; aya: number } | null {
  const named = parseAyaRef(blob.aya);
  if (named) return named;
  const [x, , w] = blob.box.page;
  let best: { sura: number; aya: number; distance: number } | null = null;
  for (const each of line.ayat) {
    if (!each.ends_here || each.sura == null) continue;
    const distance = Math.abs(each.box.page[0] - (x + w));
    if (!best || distance < best.distance) best = { sura: each.sura, aya: each.aya, distance };
  }
  return best ? { sura: best.sura, aya: best.aya } : null;
}

/** A sura and the first page it appears on, for "go to sura". */
export type SuraStart = {
  number: number;
  transliteration: string;
  name_arabic: string;
  page: number;
};

export function findSuraStarts(pages: PageSummary[]): SuraStart[] {
  const starts = new Map<number, SuraStart>();
  for (const page of [...pages].sort((a, b) => a.page_number - b.page_number)) {
    for (const sura of page.suras) {
      if (!starts.has(sura.number)) starts.set(sura.number, { ...sura, page: page.page_number });
    }
  }
  return [...starts.values()].sort((a, b) => a.number - b.number);
}

/** What "Copy as JSON" puts on the clipboard: where the word is, its entry as the
 * export has it, and its mark blobs in full. */
export function describeWordAsJson(page: ExportPage, line: ExportLine, word: ExportWord): string {
  return JSON.stringify(
    {
      page: page.page,
      line: line.line,
      word,
      marks: findMarkBlobsOfWord(line, word),
    },
    null,
    2,
  );
}
