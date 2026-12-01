from django.db import migrations


def create_grid(apps, schema_editor):
    """Create the fixed 5x5 grid (A1 = transfer point) so a fresh migrate is usable."""
    Location = apps.get_model("warehouse", "Location")
    for row in range(1, 6):
        for col in "ABCDE":
            code = f"{col}{row}"
            Location.objects.get_or_create(
                code=code, defaults={"column": col, "row": row, "is_transfer_point": code == "A1"}
            )


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0001_initial")]

    operations = [migrations.RunPython(create_grid, migrations.RunPython.noop)]
