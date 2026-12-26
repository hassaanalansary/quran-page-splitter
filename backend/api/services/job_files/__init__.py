"""The files of a job that runs in a container, away from the server that keeps them.

The server's disk holds every file but the export copies. A container starts with an
empty one: it borrows what its job reads, and sends back what the job writes.

::

    container                                             server (the droplet)
    reads   droplet_storage ─▶ download ─▶ GET /media/<name>                  nginx
    writes  droplet_storage ─┐
            run_files ───────┴▶ upload ──▶ PUT /api/internal/job-files/<name>
                                             └ views/job_files ─▶ receive ─▶ its own disk

``droplet_storage``  the default file storage, inside a container. The job's code does
                     not know the difference
``run_files``        a processing run's log and debug images, which no storage saves
``download``         one file from the server
``upload``           one file to the server
``droplet_session``  the HTTP connection both use, and what it tries again
``receive``          the server's end of an upload: which files a job may write, and where

``MEDIA_ORIGIN_URL`` is set inside a container and nowhere else. Everywhere else files are
plain files, and only ``receive`` is ever used.
"""
