"""Django Ninja API instance and router registration."""

from ninja import NinjaAPI
from ninja.security import django_auth

from api.views import (
    bundles,
    calibration,
    containers,
    exports,
    finalize,
    gallery,
    mushafs,
    page_images,
    pages,
    pdf_uploads,
    processing,
)
from quran.views import counting_systems, qiraat, suras

# Session-cookie auth for everything by default; routers opt out with auth=None
# below. ``django_auth`` is a SessionAuth, which is an APIKeyCookie, and those
# enforce CSRF on unsafe methods on their own — there is no csrf= argument on
# NinjaAPI in this version.
api = NinjaAPI(title="SATR API", auth=django_auth)

# Reference data: the same Quranic constants for everyone, and the sign-up and
# create-mushaf screens need them before there is a session. The routers live in
# the ``quran`` app, which owns those tables; the paths are unchanged.
api.add_router("/counting-systems", counting_systems.router, auth=None)
api.add_router("/qiraat", qiraat.router, auth=None)
api.add_router("/suras", suras.router, auth=None)

# The public gallery. Its own operations set auth individually — browsing and
# downloading are open, duplicating is not — so the whole anonymous surface of
# the project is readable in api/views/gallery.py.
api.add_router("/gallery", gallery.router, auth=None)

api.add_router("/mushafs", mushafs.router)
api.add_router("/mushafs", processing.router)
api.add_router("/mushafs", pages.router)
api.add_router("/mushafs", page_images.router)
api.add_router("/mushafs", finalize.router)
api.add_router("/mushafs", exports.router)
api.add_router("/mushafs", calibration.router)

# Sending a PDF straight to the storage, and making a mushaf of it.
api.add_router("/pdf-uploads", pdf_uploads.router)

# Reading a bundle to find out which mushaf it belongs to — the step before an
# import, and the one place bundle handling is not addressed by mushaf id.
api.add_router("/bundles", bundles.router)

# What the containers on Cloudflare report. No session: the router asks for a token.
api.add_router("/containers", containers.router)
