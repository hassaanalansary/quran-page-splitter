// Checks for the viewer's helpers. Run with plain Node, like the calibration checks:
//
//     node src/lib/viewer/model.check.ts
//
// Silent on success, a stack trace on the first failure.
import assert from "node:assert/strict";

import type { ExportBlob, ExportLine, ExportPage, ExportWord, PageSummary } from "../api/index.ts";

import {
  countMarksOfWord,
  countWordsOfAyaOnPage,
  findAyaOfOrnament,
  findLinesOfAya,
  findSuraStarts,
  formatLineSpan,
  listAyatOfPage,
  pageHasMarks,
  pageHasWords,
  parseAyaRef,
} from "./model.ts";

const placed = (x: number, y: number, w: number, h: number) => ({
  page: [x, y, w, h] as [number, number, number, number],
  png: [x - 100, 0, w, h] as [number, number, number, number],
});

const blob = (id: number, extra: Partial<ExportBlob>): ExportBlob => ({
  id,
  class: "body",
  box: placed(0, 0, 1, 1),
  area: 1,
  ...extra,
});

const word = (id: number, ref: string, blobs?: number[]): ExportWord => ({
  id,
  ref,
  text: `w${id}`,
  box: placed(500 - id * 100, 20, 90, 40),
  ink: null,
  ...(blobs ? { blobs } : {}),
});

// A line of two words of aya 2:5, then aya 2:6 starting; the ornament closes 2:5.
const line: ExportLine = {
  line: 1,
  type: "text",
  sura: 2,
  box: placed(100, 20, 600, 40),
  png: { file: null, size: [600, 40], crop: [100, 20, 600, 40], offset: [0, 0], exported: false },
  ayat: [
    { sura: 2, aya: 5, ends_here: true, box: placed(300, 20, 400, 40) },
    { sura: 2, aya: 6, ends_here: false, box: placed(100, 20, 180, 40) },
  ],
  words: [word(1, "2:5:1", [10, 11, 12]), word(2, "2:5:2", [13, 14]), word(3, "2:6:1")],
  blobs: [
    blob(10, { class: "body", words: [1], marks: "hamza+kasra" }),
    blob(11, { class: "mark", words: [1], type: "fatha" }),
    blob(12, { class: "mark", words: [1], type: "fatha" }),
    blob(13, { class: "mark", words: [2], type: null }),
    blob(14, { class: "body", words: [2] }),
    blob(15, { class: "ornament", box: placed(285, 30, 14, 20), aya: null }),
    blob(16, { class: "mark", words: [3], type: "sukun" }),
  ],
};
const page: ExportPage = {
  schema: "mushaf-export/v2",
  page: 7,
  pdf_page: 9,
  size: [800, 200],
  png_dpi: 300,
  reviewed: true,
  calibration: { state: "confirmed" },
  lines: [line, { ...line, line: 2, ayat: [line.ayat[1]], words: [], blobs: [] }],
};

// Marks: two fathas, the pair touching the first letter, and an untyped one on word 2.
assert.deepEqual(countMarksOfWord(line, line.words[0]), [
  { type: "fatha", count: 2 },
  { type: "hamza+kasra", count: 1 },
]);
assert.deepEqual(countMarksOfWord(line, line.words[1]), [{ type: null, count: 1 }]);
// Without the word's own blob list, the blobs that name it.
assert.deepEqual(countMarksOfWord(line, line.words[2]), [{ type: "sukun", count: 1 }]);

// An ornament with no aya named closes the aya whose end is nearest its right edge.
assert.deepEqual(findAyaOfOrnament(line, line.blobs[5]), { sura: 2, aya: 5 });
assert.deepEqual(findAyaOfOrnament(line, { ...line.blobs[5], aya: "3:1" }), { sura: 3, aya: 1 });

assert.deepEqual(findLinesOfAya(page, 2, 6), [1, 2]);
assert.equal(formatLineSpan([1, 2]), "1–2");
assert.equal(formatLineSpan([4]), "4");
assert.equal(formatLineSpan([]), "—");
assert.equal(countWordsOfAyaOnPage(page, 2, 5), 2);
assert.equal(pageHasWords(page), true);
assert.equal(pageHasMarks(page), true);
assert.equal(pageHasWords({ ...page, lines: [page.lines[1]] }), false);

// With no list from the server, the ayat the lines place, once each, in order.
assert.deepEqual(
  listAyatOfPage(page, []).map((aya) => `${aya.sura}:${aya.aya}`),
  ["2:5", "2:6"],
);

assert.deepEqual(parseAyaRef("2:255"), { sura: 2, aya: 255 });
assert.equal(parseAyaRef("2:5:1"), null);
assert.equal(parseAyaRef(null), null);

// Each sura's first page, whatever order the summaries come in.
const summary = (n: number, suras: number[]): PageSummary => ({
  page_number: n,
  reviewed: true,
  lines_finalized: false,
  source_pdf_page: n + 2,
  lines: 15,
  ayat: 7,
  segments: 9,
  has_header: false,
  suras: suras.map((number) => ({
    number,
    transliteration: `S${number}`,
    name_arabic: `س${number}`,
  })),
});
assert.deepEqual(
  findSuraStarts([summary(3, [2]), summary(1, [1]), summary(2, [1, 2])]).map((s) => [
    s.number,
    s.page,
  ]),
  [
    [1, 1],
    [2, 2],
  ],
);
