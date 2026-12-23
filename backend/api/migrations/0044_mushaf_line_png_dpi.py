"""Exported line PNGs get a resolution of their own: 300, 200 or 150 DPI.

A mushaf already here keeps 300, the resolution its exported files were written at,
so its next export does not change size under it. A mushaf created from now on
starts at 200.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("api", "0043_line_band"),
    ]

    operations = [
        migrations.AddField(
            model_name="mushaf",
            name="line_png_dpi",
            field=models.PositiveSmallIntegerField(
                choices=[(300, "300 DPI"), (200, "200 DPI"), (150, "150 DPI")],
                default=300,
                help_text=(
                    "The resolution exported line PNGs are written at. The page is worked on at "
                    "300 DPI; only the finished line is scaled to this. Only future exports "
                    "follow a change."
                ),
            ),
        ),
        migrations.AlterField(
            model_name="mushaf",
            name="line_png_dpi",
            field=models.PositiveSmallIntegerField(
                choices=[(300, "300 DPI"), (200, "200 DPI"), (150, "150 DPI")],
                default=200,
                help_text=(
                    "The resolution exported line PNGs are written at. The page is worked on at "
                    "300 DPI; only the finished line is scaled to this. Only future exports "
                    "follow a change."
                ),
            ),
        ),
    ]
