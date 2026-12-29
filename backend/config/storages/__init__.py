"""Where the app's files live: on this machine's disk, or in Cloudflare R2.

Both storages here are Django storages with a little more, the same on each
(``file_storage.FileStorage``), so the code that uses them never asks which one it has.
``STORAGES`` in the settings picks one for each kind of file.
"""
