// The code on the export-format page. One set of numbers runs through all of it, the
// same as docs/EXPORT_FORMAT.md and the landing page's sample: line 3 of page 7, its
// band at page y 300 for 116 rows, padded by 8 in the Lines step (cut at y 292 for 132),
// and centred 4 rows down a 140-row PNG cut from page x 100.

import { SAMPLE_WORD } from "@/components/landing/quranSamples";

export const HTTP_SAMPLE = `GET /api/gallery/{id}/coordinates                 coordinates.json
GET /api/gallery/{id}/lines.zip                   every line image, the newest copy
GET /api/gallery/{id}/lines.zip?size=box&dpi=200  the copy made with these settings
GET /api/gallery/{id}/lines.zip?page=7            one page's
GET /api/gallery/{id}/export.zip                  the full export, the newest copy
GET /api/gallery/{id}/export.zip?size=box&dpi=200 the copy made with these settings
GET /api/gallery/{id}/export.zip?page=7           one page
                               &images=false      without the line PNGs
                               &maps=false        without the pixel maps`;

export const COORDINATES_SAMPLE = `{
  "schema": "aya-bbox/v1",
  "mushaf": { "id": "4f1c…", "name": "Madinah 1405", "qiraa": "Hafs", "pages": 604 },
  "pages": [
    {
      "page": 7,
      "ayas": [
        { "sura": 2, "aya": 5,
          "rects": [ { "x": 1210, "y": 184, "w": 1240, "h": 116 },
                     { "x": 2120, "y": 300, "w":  330, "h": 116 } ] }
      ]
    }
  ]
}`;

export const LINES_ZIP_SAMPLE = `page-0007/line-01.png
page-0007/line-02.png
…`;

export const EXPORT_ZIP_SAMPLE = `mushaf-export.zip
├── README.txt
├── manifest.json
├── pages/page-0007.json
├── lines/page-0007/line-03.png
└── maps/
    ├── words/page-0007/line-03.png
    └── blobs/page-0007/line-03.png`;

export const BOX_SAMPLE = `"box": { "page": [2410, 300, 186, 116],
         "png":  [2310,   0, 186, 140] }`;

export const PNG_SAMPLE = `"png": {
  "file":     "lines/page-0007/line-03.png",
  "size":     [2350, 140],
  "crop":     [100, 292, 2350, 132],
  "offset":   [0, 4],
  "exported": true,
  "ink":      "alpha",
  "outdated": false
}`;

export const FORMULA_SAMPLE = `png_x = round((page_x - crop_x + offset_x) * png_dpi / 300)
png_y = round((page_y - crop_y + offset_y) * png_dpi / 300)`;

export const INK_SAMPLE = `/* CSS: the PNG as a mask, your colour behind it */
.line {
  background-color: var(--ink);
  mask: url(page-0007/line-03.png) center / contain no-repeat;
}

// iOS
imageView.image = UIImage(named: "line-03")?.withRenderingMode(.alwaysTemplate)
imageView.tintColor = ink

// Android
imageView.setColorFilter(ink, PorterDuff.Mode.SRC_IN)

// Flutter
Image.asset("line-03.png", color: ink, colorBlendMode: BlendMode.srcIn)`;

export const PAGE_SAMPLE = `{
  "schema": "mushaf-export/v2",
  "page": 7,
  "pdf_page": 9,
  "size": [2480, 3508],
  "png_dpi": 300,
  "reviewed": true,
  "calibration": {
    "state": "confirmed",
    "revision": 12, "confirmed_revision": 12,
    "stale": false
  },
  "lines": [
    {
      "line": 3, "type": "text", "sura": 2,
      "box": { "page": [100, 300, 2350, 116], "png": [0, 0, 2350, 140] },
      "png": { … },
      "ayat": [
        { "sura": 2, "aya": 5, "ends_here": true,
          "box": { "page": [2120, 300, 330, 116], "png": [2020, 0, 330, 140] } }
      ],
      "words": [
        {
          "id": 31, "ref": "2:5:1", "text": "${SAMPLE_WORD}",
          "box": { "page": [2410, 300, 186, 116], "png": [2310, 0, 186, 140] },
          "ink": { "page": [2418, 318, 170, 84], "png": [2318, 30, 170, 84] },
          "blobs": [12, 13, 15]
        }
      ],
      "blobs": [
        { "id": 12, "class": "body", "box": { … }, "area": 4120,
          "words": [31], "paws": 1, "set_by": "engine" },
        { "id": 15, "class": "mark", "box": { … }, "area": 380,
          "words": [31], "type": "damma", "type_by": "text", "set_by": "engine" },
        { "id": 40, "class": "ornament", "box": { … }, "area": 18030, "aya": "2:5" }
      ],
      "maps": {
        "words": "maps/words/page-0007/line-03.png",
        "blobs": "maps/blobs/page-0007/line-03.png"
      }
    }
  ]
}`;

export const MAP_VALUE_SAMPLE = `value = R + 256·G + 65536·B          0 = background`;

export const MAP_BROWSER_SAMPLE = `const img = await createImageBitmap(await (await fetch(url)).blob());
const canvas = new OffscreenCanvas(img.width, img.height);
const ctx = canvas.getContext("2d");
ctx.drawImage(img, 0, 0);
const { data } = ctx.getImageData(0, 0, img.width, img.height);
const at = (x, y) => {
  const i = (y * img.width + x) * 4;
  return data[i] + 256 * data[i + 1] + 65536 * data[i + 2];
};
// Which word was tapped:  line.words[at(x, y) - 1]`;

export const MAP_PYTHON_SAMPLE = `import numpy as np
from PIL import Image

rgb = np.asarray(Image.open(path).convert("RGB"), dtype=np.uint32)
values = rgb[..., 0] + 256 * rgb[..., 1] + 65536 * rgb[..., 2]`;

export const MANIFEST_PAGE_SAMPLE = `{ "page": 7, "file": "pages/page-0007.json", "calibration": "confirmed",
  "stale": false, "lines": 15, "words": 128, "blobs": 1012 }`;
