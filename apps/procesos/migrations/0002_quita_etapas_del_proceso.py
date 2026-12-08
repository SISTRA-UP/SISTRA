"""Pedido del PO (7/12/2026): se quita `proceso_actividad`, que nunca se llenaba."""

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("procesos", "0001_crea_procesos"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="procesoactividad",
            name="proceso_actividad_unica",
        ),
        migrations.RemoveConstraint(
            model_name="procesoactividad",
            name="proceso_actividad_estado_valido",
        ),
        migrations.RemoveConstraint(
            model_name="procesoactividad",
            name="proceso_actividad_fechas_en_orden",
        ),
        migrations.DeleteModel(
            name="ProcesoActividad",
        ),
    ]
