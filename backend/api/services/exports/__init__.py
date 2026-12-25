"""Export copies: a mushaf's ``lines.zip`` and ``export.zip``, made once and then served.

::

    POST …/exports ─▶ jobs/kinds/line_export ─▶ for each page:
                                                  render_page    cut the page's line images
                                                  export_page    keep them for the viewer
                                                  write_copy     add the page to both zips
                                              ─▶ copies          store the zips and their row

==================  =====================================================================
``settings``        the choice a copy is made with: the line images' size and resolution;
                    and the one resolution of the loose line images, 300 DPI
``render_page``     one page's line images, cut once, written as PNG bytes; stores nothing
``export_page``     the line images the viewer and Finalize show, stored on their lines
``data_zip``        ``export.zip`` (mushaf-export/v2), page by page
``write_copy``      both zips of one copy, in a folder of the job's own
``copies``          the stored copies: list, save, find for a download, delete
``source_version``  a hash of the work a copy is made from, to tell an old copy
``describe``        the copies and the running exports, as the API returns them
==================  =====================================================================
"""
