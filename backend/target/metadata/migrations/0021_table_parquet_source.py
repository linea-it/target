from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("metadata", "0020_photoz_table"),
    ]

    operations = [
        migrations.AddField(
            model_name="table",
            name="source_kind",
            field=models.CharField(
                choices=[("database", "database"), ("parquet", "parquet")],
                default="database",
                help_text="Where the catalog data lives: a database table or a parquet file.",
                max_length=10,
                verbose_name="Source kind",
            ),
        ),
        migrations.AddField(
            model_name="table",
            name="file_path",
            field=models.CharField(
                blank=True,
                default="",
                help_text=(
                    "Parquet file of the catalog, relative to PARQUET_CATALOGS_DIR. "
                    "Only for source_kind=parquet."
                ),
                max_length=1024,
                verbose_name="File path",
            ),
        ),
    ]
