/** The export-format page's sections, in order: their anchors, and whether they are a
 * part of the full export (the contents list groups those under its name). */
export const FORMAT_SECTIONS = [
  { id: "downloads", inExport: false },
  { id: "where", inExport: false },
  { id: "heights", inExport: false },
  { id: "coordinates", inExport: false },
  { id: "line-images", inExport: false },
  { id: "export", inExport: true },
  { id: "spaces", inExport: true },
  { id: "page-file", inExport: true },
  { id: "maps", inExport: true },
  { id: "manifest", inExport: true },
] as const;

export type FormatSectionId = (typeof FORMAT_SECTIONS)[number]["id"];

/** Each section's title key. Written out, so the catalog check sees every key. */
export const FORMAT_SECTION_TITLES = {
  downloads: "exportFormat.downloads.title",
  where: "exportFormat.where.title",
  heights: "exportFormat.heights.title",
  coordinates: "exportFormat.coordinates.title",
  "line-images": "exportFormat.lines.title",
  export: "exportFormat.full.title",
  spaces: "exportFormat.spaces.title",
  "page-file": "exportFormat.page.title",
  maps: "exportFormat.maps.title",
  manifest: "exportFormat.manifest.title",
} as const satisfies Record<FormatSectionId, string>;
