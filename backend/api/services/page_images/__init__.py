"""The images of a PDF's pages, drawn once and kept.

Everything SATR does starts from a picture of a page at 300 DPI: the browser shows it, and
the engines measure it. Drawing one takes about half a second of a processor. So each page
is drawn once for each PDF, and every mushaf made from that PDF uses the same picture::

    whoever needs page 5 ──▶ is it drawn?  ── yes ──▶ pages/<sha>/0005.png
                                  │ no
                                  └─▶ draw it, keep it, use it      (like get_or_create)

``KEEP_PAGE_IMAGES`` turns the keeping on. When it is off, every use draws the page again
and nothing is stored.

====================  =================================================================
``source_pdfs``       the row of a stored PDF, which the images belong to
``kept_images``       one page's image: its name, its row, saving and deleting
``open_images``       **where the engines and the export get their pages**
``page_urls``         where the browser gets its pages
``drawing_dispatch``  has a whole PDF drawn in the background, after its upload
``drawing``           that drawing: the first 10 pages, the last 10, then the rest
``page_sizes``        how big each page is, without opening its image
====================  =================================================================

An image is deleted with its PDF and never before (``services.files.mushaf_files``).
"""
