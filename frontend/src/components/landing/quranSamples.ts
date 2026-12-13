// The Quran words the landing page's drawings set, generated from
// backend/quran/data/quran-uthmani.txt (the text the word engine reads) rather than
// typed: al-Baqara 1 to the first word of 4, al-Fatiha 2, 3 and 5, and three words
// of al-Baqara 5. Regenerate them from that file if they ever need to change.

/** One item on a drawn line, right to left: a word (lit when its aya is the
 * selected one) or an aya-end ornament with its number. */
export type DrawnItem = { word: string; lit?: boolean } | { ornament: string };

/** The sura header the drawn page opens with: the name as printed in the frame,
 * not Quran text, so it is the one string here not taken from that file. */
export const SURA_TITLE = "سُورَةُ البَقَرَةِ";

/** Al-Baqara 1 to 4, as three lines of a page. */
export const HERO_LINES: DrawnItem[][] = [
  [
    { word: "الٓمٓ", lit: true },
    { ornament: "١" },
    { word: "ذَٰلِكَ" },
    { word: "ٱلْكِتَٰبُ" },
    { word: "لَا" },
    { word: "رَيْبَ" },
    { word: "فِيهِ" },
    { word: "هُدًى" },
  ],
  [
    { word: "لِّلْمُتَّقِينَ" },
    { ornament: "٢" },
    { word: "ٱلَّذِينَ" },
    { word: "يُؤْمِنُونَ" },
    { word: "بِٱلْغَيْبِ" },
    { word: "وَيُقِيمُونَ" },
  ],
  [
    { word: "ٱلصَّلَوٰةَ" },
    { word: "وَمِمَّا" },
    { word: "رَزَقْنَٰهُمْ" },
    { word: "يُنفِقُونَ" },
    { ornament: "٣" },
    { word: "وَٱلَّذِينَ" },
  ],
];

/** Al-Fatiha 2 and 3, as two line images. */
export const LINE_SAMPLES = ["ٱلْحَمْدُ لِلَّهِ رَبِّ ٱلْعَٰلَمِينَ", "ٱلرَّحْمَٰنِ ٱلرَّحِيمِ"];

/** Al-Fatiha 5, as one aya box. */
export const AYA_SAMPLE = "إِيَّاكَ نَعْبُدُ وَإِيَّاكَ نَسْتَعِينُ";

/** The end of al-Baqara 2 and the start of 3, either side of an aya cut. */
export const CUT_SAMPLE = { before: "هُدًى لِّلْمُتَّقِينَ", after: "ٱلَّذِينَ يُؤْمِنُونَ" };

/** Three words of al-Baqara 5, each with its letters alone (the marks taken out),
 * so the drawing can set the marks in their own colour, and the pieces of writing
 * (PAWs) it prints as: a new piece starts after every letter that does not join on. */
export const MARKED_WORDS = [
  { marked: "هُدًى", bare: "هدى", paws: 2 },
  { marked: "مِّن", bare: "من", paws: 1 },
  { marked: "رَّبِّهِمْ", bare: "ربهم", paws: 2 },
];

/** The first word of al-Baqara 5, as the export's sample word. */
export const SAMPLE_WORD = "أُو۟لَٰٓئِكَ";
