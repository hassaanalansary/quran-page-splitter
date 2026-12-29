"""Draws every page of one PDF, once, as images. It runs alone, in a small image of its own.

No Django and no database: it is told by its environment where things are, and it speaks
plain HTTP. So its image needs PyMuPDF and nothing else (``compose/production/page-drawer``).

::

    REPORT_URL        POST {"started": true}     the machine is up
    PDF_URL           GET                        the PDF
    REPORT_URL        POST {"page_count": 604}   ◀── {"drawn_pages": [1, 2, 3]}
    PAGE_IMAGES_URL   PUT  …/0005.png            one page
    REPORT_URL        POST {"drawn_page": 5, "width": 2480, "height": 3508}
                                                 that page can be shown now
    REPORT_URL        POST {"finished": true}    every page was tried

The pages come in the order that the setup page needs them: the first ten, the last ten,
then the rest. The answer to the page count names the pages that are drawn already, so a
second container goes on where a first one died.

Whoever listens at ``REPORT_URL`` answers 410 when nobody wants the PDF any more, and the
drawing stops. A PDF that can never be drawn is reported too, as ``{"error": "<code>"}``
(``unusable_pdf``). Both end without a failure, because trying again would not help. Any
other problem ends the program with one, and whoever started the container tries again.

The modules, in the order a PDF meets them:

``__main__``        the program: ``python -m page_drawer``
``task``            what to draw, read from the environment
``drawing``         the steps, from the download to the last page
``pdf_download``    gets the PDF and checks that it is the right one
``drawing_order``   which page comes next
``http_requests``   one request, sent again when the network fails
``reports``         what is told to ``REPORT_URL``
``page_images``     the name of a page's image, and its upload
``unusable_pdf``    the error for a PDF that can never be drawn

On Cloudflare all three are the gateway of its container (``jobs-worker/src/drawing-gateway.ts``).
To try it on a real PDF without Cloudflare: ``just draw-pages <a PDF> <a folder>``.
"""
