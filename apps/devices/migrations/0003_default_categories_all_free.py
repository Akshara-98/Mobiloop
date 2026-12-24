from django.db import migrations

CATEGORIES = [
    # name, slug, loan days, max extensions, icon
    ("Wheelchairs", "wheelchairs", 60, 2, "bi-person-wheelchair"),
    ("Walkers", "walkers", 45, 2, "bi-universal-access"),
    ("Crutches", "crutches", 30, 2, "bi-plus-circle"),
    ("Walking Sticks", "walking-sticks", 30, 2, "bi-slash-lg"),
    ("Hearing Aids", "hearing-aids", 90, 1, "bi-ear"),
]


def forwards(apps, schema_editor):
    DeviceCategory = apps.get_model("devices", "DeviceCategory")
    for name, slug, days, extensions, icon in CATEGORIES:
        if not DeviceCategory.objects.filter(name=name).exists():
            DeviceCategory.objects.get_or_create(
                slug=slug,
                defaults={"name": name, "default_loan_days": days, "max_extensions": extensions, "icon": icon},
            )
    apps.get_model("devices", "Device").objects.update(pricing_type="FREE", amount=0)


class Migration(migrations.Migration):
    dependencies = [("devices", "0002_device_amount_device_pricing_type")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
