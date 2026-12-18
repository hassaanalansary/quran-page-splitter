# The export format

What SATR gives a Mushaf app, and how to read it. The same text is published in the
app at **`/export-format`**; this file is the copy that lives with the code. Change
both together.

There are three downloads:

| download           | schema             | what it holds                                              |
|--------------------|--------------------|------------------------------------------------------------|
| `coordinates.json` | `aya-bbox/v1`      | one entry per aya per page, with its rectangles on the page |
| `lines.zip`        | —                  | one transparent PNG per line                               |
| `export.zip`       | `mushaf-export/v2` | every line, aya, word and blob, and two pixel maps per line |

Every coordinate is in pixels, y running down, with the page rendered at **300 dpi**.

**What changed on 2026-12-18.** Aya, word and line rectangles on the page used to take
their height from the line's cut. Once the Lines step had padded a cut, the rectangles
reached halfway into the neighbouring lines. They now take the line's band (section 1),
and in a line PNG they span the whole PNG. No field was added or renamed, so the schema
names stay as they were.

---

## 1. Where to get them

**In the app.** On a published mushaf's gallery page, under *Downloads*, or from the
*Downloads* menu in its viewer:

- *Aya coordinates* is `coordinates.json`;
- *Line images* is `lines.zip`, for the whole mushaf or the page in view;
- *Words, marks & maps* is `export.zip`, for the whole mushaf or the page in view.

The owner of a mushaf has the same three on its *Export* tab. The Ink step also has
*Download this page's data (.zip)*.

**Over HTTP.** A published mushaf needs no sign-in; for your own unpublished mushafs,
use `/api/mushafs/…` instead of `/api/gallery/…`.

```
GET /api/gallery/{id}/coordinates                 coordinates.json
GET /api/gallery/{id}/lines.zip                   every exported line image
GET /api/gallery/{id}/lines.zip?page=7            one page's
GET /api/gallery/{id}/export.zip                  the full export
GET /api/gallery/{id}/export.zip?page=7           one page
                               &images=false      without the line PNGs
                               &maps=false        without the pixel maps
```

## 2. How tall a line is: band and cut

A line has two boxes, and they answer different questions.

```
 valley ───────────────────────────────  ┐
          لِلْمُتَّقِينَ ٱلَّذِينَ يُؤْمِنُونَ       │ band: valley to valley
 valley ───────────────────────────────  ┘
   ┌───────────────────────────────────┐   cut: the band trimmed or padded
   │   ...                             │   in the Lines step; the PNG is cut here
   └───────────────────────────────────┘
```

- **The band** is the line as detection found it, from the valley above it to the valley
  below, and as Review corrected it. Neighbouring bands meet without overlapping. Every
  aya, word and line rectangle **on the page** has the band's top and height.
- **The cut** is what the Lines step made of the band: trimmed, or padded so that no
  letter is clipped. Padding often reaches into the lines around it. The line's PNG is
  cut from it, and a full export gives it as `png.crop`.

**Inside a line PNG, the line is the whole PNG.** So a line's, aya's or word's rectangle
in PNG pixels has y 0 and the PNG's height.

---

## 3. `coordinates.json` (`aya-bbox/v1`)

For highlighting an aya, syncing audio and jumping to a verse.

```json
{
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
}
```

- Ayat are in reading order: line by line, then right to left within a line.
- An aya split across lines has one rect per line.
- A rect's `x` and `w` are the aya's stretch of the line. Its `y` and `h` are that line's
  band (section 2).
- `aya` is counted in the mushaf's own counting system (`qiraa`), so it may differ from
  another riwaya's numbering.
- Pages with no numbered ayat yet are left out.

---

## 4. `lines.zip`

```
page-0007/line-01.png
page-0007/line-02.png
…
```

Each line is a transparent PNG: the page cut at the text column's width and the line's
cut (section 2), with the background removed. Anything erased in the Lines and Ink
steps is gone too. Only lines whose images were exported are in the zip.

How tall a PNG is depends on the mushaf's *Line image size* (`png_size` in a full
export):

| `png_size`      | in the app                             | the PNG                                          |
|-----------------|----------------------------------------|--------------------------------------------------|
| `box`           | Each line's own box                    | the cut as it is                                  |
| `uniform`       | Same size across the page              | the cut, centred on the page's tallest cut        |
| `tight`         | Tight to the ink                       | the cut, less the empty rows above and below      |
| `tight_uniform` | Tight, then same size across the page  | tight first, then centred on the page's tallest   |

Whatever the size, the width is always the text column.

---

## 5. `export.zip` (`mushaf-export/v2`)

Everything the tool knows about a mushaf's pages.

```
mushaf-export.zip
├── README.txt                          a short version of this section
├── manifest.json                       the mushaf, the conventions, one entry per page
├── pages/page-0007.json                one page: its lines, each with ayat, words, blobs
├── lines/page-0007/line-03.png         the line image, as lines.zip has it
└── maps/
    ├── words/page-0007/line-03.png     each pixel of ink → its word
    └── blobs/page-0007/line-03.png     each pixel of ink → its blob
```

- A line PNG is in the zip only once that page's lines were exported.
- Maps exist only for lines processed in Ink, because they need the blobs.

### 5.1 The words used

```
page ─┬─ line ─┬─ aya        a stretch of the line belonging to one aya
      │        ├─ word       a word of the Quran text, with its slot and its ink
      │        └─ blob       one connected piece of ink
```

A **blob** is one connected piece of ink: neither a letter nor a word. Its `class` says
what it is:

| class      | what it is                                   | extra fields                                  |
|------------|----------------------------------------------|-----------------------------------------------|
| `body`     | a letter's body, often several letters joined | `words`, `paws`, `set_by`, `marks`, `flag`     |
| `mark`     | anything above, below or beside the letters  | `words`, `type`, `type_by`, `set_by`, `flag`   |
| `ornament` | an aya-end ring                              | `aya`: the aya it closes, `"2:5"`              |
| `symbol`   | a sajda or rub' al-hizb sign                 | `symbol`: which sign                           |

The fields:

- **`words`** lists the ids of the words a blob belongs to. A body printed touching across
  a word break belongs to two.
- **`paws`** is how many pieces of writing (PAWs) of its words a body is: 1 normally,
  2 or more for bodies printed touching, 0 for a broken fragment.
- **`type`** is a mark's type: `fatha`, `kasra`, `damma`, `sukun`, `shadda`, and so on.
  `manifest.json` lists every type in the export, with counts.
  - Two types joined by `+`, as in `hamza+kasra`, are two marks printed as one blob.
  - A mark nobody typed has `type: null`.
- **`type_by`** is `person`, or `text` when the reading set it from the Quran text and
  the mushaf's library.
- **`set_by`** says who decided a body or mark's class: `person`, `text`, `learning` or
  `engine`. On a confirmed page, a person approved every one of them.
- **`marks`** appears on a body with marks printed touching it, one blob with it: their
  types, as `"fatha"`, or several joined by `+`.
- **`flag`** says a blob is out of the ordinary:
  - `mixed`: a body with marks printed touching it;
  - `fused`: letters printed touching, several bodies in one blob;
  - `broken`: one letter or mark printed as two blobs, and this is the smaller part;
  - `uncertain`: a person was not sure what it is.

  `broken` and `uncertain` come only from a person. `mixed` and `fused` also come from
  what the blob holds.
- **`erased: true`** marks ink a person erased as noise. It belongs to no word, and the
  line PNG and both maps are cut without it.

### 5.2 Two coordinate spaces

Every rectangle is given twice, as `[x, y, w, h]`:

```
"box": { "page": [2410, 300, 186, 116],     pixels of the page image
         "png":  [2310,   0, 186, 140] }    pixels of this line's PNG
```

Each line says where its PNG came from:

```
"png": {
  "file":     "lines/page-0007/line-03.png",
  "size":     [2350, 140],              the PNG's width and height
  "crop":     [100, 292, 2350, 132],    the cut it was made from, in page pixels
  "offset":   [0, 4],                   where that cut sits inside the PNG
  "exported": true,                     the tool has a PNG for this line
  "outdated": false                     the PNG no longer matches: export again
}
```

`offset` is non-zero only for `uniform` and `tight_uniform`, which centre each cut on the
page's tallest. For any point:

```
png_x = page_x - crop_x + offset_x
png_y = page_y - crop_y + offset_y
```

Which rectangles follow the formula:

- **A blob's `box` and a word's `ink`** are measured ink, placed by the formula in both
  spaces.
- **A line's, an aya's and a word's `box`** are stretches of the line. Their x follows the
  formula. Their height is the band on the page and the whole PNG in the PNG (section 2).

A worked example. This line's band runs from page y 300 for 116 rows. The Lines step
padded it by 8, so it was cut from y 292 for 132 rows. Its page's tallest cut is 140, so
the cut sits 4 rows down a 140-row PNG.

- A word whose slot starts at page x 2410 is at 2410 − 100 + 0 = 2310 in the PNG.
- On the page, it is at y 300 for 116 rows; in the PNG, at y 0 for 140.
- Its ink starts at page y 318: in the PNG that is 318 − 292 + 4 = 30.

`outdated` is true when the stored PNG's size no longer matches its placement, or when
it was cut with different erasures than the page has now. Export the line images again
after editing a page's lines.

### 5.3 A page file

```jsonc
{
  "schema": "mushaf-export/v2",
  "page": 7,
  "pdf_page": 9,                        the page's number in the PDF
  "size": [2480, 3508],                 the page image, in pixels
  "reviewed": true,                     lines and ayat reviewed in Review
  "calibration": {
    "state": "confirmed",               see below
    "revision": 12, "confirmed_revision": 12,
    "stale": false                      the lines changed after Ink processed them
  },
  "lines": [
    {
      "line": 3, "type": "text", "sura": 2,      type: text, sura_header or besmella
      "box": { "page": [100, 300, 2350, 116], "png": [0, 0, 2350, 140] },
      "png": { … },                     section 5.2
      "ayat": [
        { "sura": 2, "aya": 5, "ends_here": true,
          "box": { "page": [2120, 300, 330, 116], "png": [2020, 0, 330, 140] } }
      ],
      "words": [
        {
          "id": 31, "ref": "2:5:1", "text": "أُو۟لَـٰٓئِكَ",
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
}
```

The words:

- **`id`** is the word's number in the whole Quran, counted from 1.
- **`ref`** is `sura:aya:position` in this mushaf's counting.
- **A word the stored text does not have** (another riwaya's) has `id: null`.
- **`words`** lists a line's words in reading order, right to left.
- **A word's `box`** is its slot: its stretch of the line, at the line's height.
- **A word's `ink`** fits tightly around its own ink. It is `null` without blobs.
- **A word cut from a shared body** has a `box` and `ink` that reach exactly as far as its
  own piece, so two neighbouring words may overlap.

**How far each page got:**

| `calibration.state` | meaning                                                       |
|---------------------|---------------------------------------------------------------|
| `confirmed`         | confirmed in Ink, and unchanged since                         |
| `edited`            | confirmed, then changed: confirm it again                     |
| `draft`             | processed in Ink, never confirmed: **nobody checked it**      |
| `none`              | never processed in Ink: word boxes only, no blobs and no maps |

The export hides nothing; which states to trust is the reading app's call.

### 5.4 The pixel maps

Both maps are RGB PNGs **exactly the size of the line PNG**, laid over it pixel for pixel.
Each pixel holds one number:

```
value = R + 256·G + 65536·B          0 = background
```

| map   | value `k` means                                           |
|-------|-----------------------------------------------------------|
| words | the line's `words[k-1]` (ornaments and stray ink are 0)  |
| blobs | the blob whose `id` is `k`                                |

A blob two words share is split between them in the word map:

- **Where a reviewer cut it with the knife,** each pixel goes to the word of the piece it
  lies in.
- **Where nobody cut it,** the split falls where the words' boxes meet, at the blob's
  middle.

The maps hold ink as the engine measured it, so the faint anti-aliased edge of a letter
in the PNG may read 0. When hit-testing a tap, look a pixel or two around.

In a browser:

```js
const img = await createImageBitmap(await (await fetch(url)).blob());
const canvas = new OffscreenCanvas(img.width, img.height);
const ctx = canvas.getContext("2d");
ctx.drawImage(img, 0, 0);
const { data } = ctx.getImageData(0, 0, img.width, img.height);
const at = (x, y) => {
  const i = (y * img.width + x) * 4;
  return data[i] + 256 * data[i + 1] + 65536 * data[i + 2];
};
// Which word was tapped:  line.words[at(x, y) - 1]
```

In Python:

```python
import numpy as np
from PIL import Image

rgb = np.asarray(Image.open(path).convert("RGB"), dtype=np.uint32)
values = rgb[..., 0] + 256 * rgb[..., 1] + 65536 * rgb[..., 2]
```

### 5.5 The manifest

`manifest.json` holds:

- **`schema`** and **`generated_at`**.
- **`mushaf`**:
  - `id`, `name`, `qiraa`, `pages`, `dpi`;
  - `png_size`, one of `box`, `uniform`, `tight` or `tight_uniform` (section 4);
  - `uniform_png_size`, true for `uniform` only, kept for readers from before
    `png_size`.
- **`contains`**: whether line images and maps were included.
- **`coordinates`**, **`maps`**, **`classes`** and **`calibration_states`**: these
  conventions, in words.
- **`types`**: every mark type found, with counts.
- **`totals`**: pages, lines, words and blobs, and pages by calibration state.
- **`pages`**: one entry per page:

```json
{ "page": 7, "file": "pages/page-0007.json", "calibration": "confirmed",
  "stale": false, "lines": 15, "words": 128, "blobs": 1012 }
```

### 5.6 Size and time

- **A page file:** a page holds about a thousand blobs, so its file is a few hundred
  kilobytes before compression.
- **Time:** the export is written while it downloads. A page starts arriving at once, and
  a whole mushaf with images and maps takes a few minutes.
- **Smaller and faster:** `images=false` and `maps=false`.
