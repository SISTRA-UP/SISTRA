from django.db import migrations


def sembrar(apps, schema_editor):
    """Ya no crea nada (pedido del PO, 7/12/2026).

    Antes creaba la facultad «Artes y Humanidades» y la carrera «Derecho»
    (código 52382) en cada instalación, y salían aunque se importara una base
    nueva. Las facultades y carreras se crean en Parametrización. Las bases que
    ya la tienen no cambian.
    """


class Migration(migrations.Migration):

    dependencies = [
        ('parametrizacion', '0001_crea_catalogos_y_configuracion'),
    ]

    operations = [
        migrations.RunPython(sembrar, migrations.RunPython.noop),
    ]