"""A line keeps its band — its box as detection found it and Review corrected it —
beside the cut Finalize trims and pads, so aya and word heights stop following the cut.

Until now Finalize wrote its padded box over the only one there was. The band of a page
it padded is found again by taking the page's recorded padding back off; a line trimmed
by hand keeps its trim, and can be put right in Review.
"""

from django.db import migrations, models

BATCH_SIZE = 2000


def take_padding_off(bbox_y: int, bbox_h: int, padding: int | None) -> tuple[int, int]:
    """The band under a cut padded by ``padding`` above and below; the cut itself when
    there is no padding to take off, or taking it off would leave no line."""
    if not padding:
        return bbox_y, bbox_h
    band_h = bbox_h - 2 * padding
    if band_h < 1:
        return bbox_y, bbox_h
    return max(0, bbox_y + padding), band_h


def fill_line_bands(apps, schema_editor) -> None:
    Line = apps.get_model("api", "Line")
    lines = Line.objects.select_related("page").only(
        "id", "type", "bbox_y", "bbox_h", "page__line_padding", "page__sura_header_padding"
    )
    batch = []
    for line in lines.iterator(chunk_size=BATCH_SIZE):
        page = line.page
        # The page-wide padding grows every line, headers too; a page records its
        # headers' own only once they were padded apart from the rest.
        padding = page.line_padding
        if line.type == "sura_header" and page.sura_header_padding is not None:
            padding = page.sura_header_padding
        line.band_y, line.band_h = take_padding_off(line.bbox_y, line.bbox_h, padding)
        batch.append(line)
        if len(batch) >= BATCH_SIZE:
            Line.objects.bulk_update(batch, ["band_y", "band_h"])
            batch = []
    if batch:
        Line.objects.bulk_update(batch, ["band_y", "band_h"])


class Migration(migrations.Migration):
    dependencies = [
        ("api", "0042_contents_keys"),
    ]

    operations = [
        migrations.AddField(
            model_name="line",
            name="band_y",
            field=models.PositiveIntegerField(
                null=True,
                help_text=(
                    "The top of the line's band: its box as detection found it (valley to valley) "
                    "and Review corrected it. Finalize's trims and padding move bbox_y and leave "
                    "this, so aya and word heights on the page come from here. Null means the "
                    "same as bbox_y."
                ),
            ),
        ),
        migrations.AddField(
            model_name="line",
            name="band_h",
            field=models.PositiveIntegerField(
                null=True, help_text="The height of the line's band (see band_y). Null means the same as bbox_h."
            ),
        ),
        migrations.AlterField(
            model_name="line",
            name="bbox_y",
            field=models.PositiveIntegerField(
                help_text="The y coordinate of the bounding box: the line's cut, as Finalize trimmed and padded it."
            ),
        ),
        migrations.AlterField(
            model_name="line",
            name="bbox_h",
            field=models.PositiveIntegerField(
                help_text="The height of the bounding box: the line's cut, as Finalize trimmed and padded it."
            ),
        ),
        migrations.RunPython(fill_line_bands, migrations.RunPython.noop),
    ]
