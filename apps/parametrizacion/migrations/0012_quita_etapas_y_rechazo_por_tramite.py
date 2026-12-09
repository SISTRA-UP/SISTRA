"""Pedido del PO (7/12/2026).

- Se quitan las «Etapas generales» (tabla `actividad`): nadie registraba el
  avance por etapa. `proceso_actividad` se quita antes, en procesos 0002.
- Los tipos de rechazo pasan a ser de un trámite: propuesta o informe. Los que
  ya existen quedan para propuesta y se copian iguales para informe; los
  rechazos de informes ya registrados apuntan a la copia de informe.
"""

from django.db import migrations, models


def separar_por_tramite(apps, schema_editor):
    TipoRechazo = apps.get_model('parametrizacion', 'TipoRechazo')
    HistorialEstado = apps.get_model('seguimiento', 'HistorialEstado')
    for tipo in TipoRechazo.objects.filter(tramite='Propuesta').order_by('pk'):
        copia = TipoRechazo.objects.create(
            nombre=tipo.nombre, descripcion=tipo.descripcion, estado=tipo.estado,
            orden=tipo.orden, tramite='Informe',
        )
        HistorialEstado.objects.filter(tipo_rechazo=tipo, informe__isnull=False).update(
            tipo_rechazo=copia
        )


def juntar(apps, schema_editor):
    TipoRechazo = apps.get_model('parametrizacion', 'TipoRechazo')
    HistorialEstado = apps.get_model('seguimiento', 'HistorialEstado')
    for copia in TipoRechazo.objects.filter(tramite='Informe'):
        original = TipoRechazo.objects.filter(tramite='Propuesta', nombre=copia.nombre).first()
        if original:
            HistorialEstado.objects.filter(tipo_rechazo=copia).update(tipo_rechazo=original)
            copia.delete()


class Migration(migrations.Migration):

    dependencies = [
        ("parametrizacion", "0011_lista_documentos_informe"),
        ("procesos", "0002_quita_etapas_del_proceso"),
        ("seguimiento", "0002_observaciones_por_campo"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="actividad",
            name="actividad_estado_valido",
        ),
        migrations.DeleteModel(
            name="Actividad",
        ),
        migrations.AddField(
            model_name="tiporechazo",
            name="tramite",
            field=models.CharField(
                choices=[("Propuesta", "Propuesta"), ("Informe", "Informe")],
                default="Propuesta",
                max_length=15,
            ),
        ),
        migrations.AlterField(
            model_name="tiporechazo",
            name="nombre",
            field=models.CharField(max_length=100),
        ),
        migrations.AddConstraint(
            model_name="tiporechazo",
            constraint=models.CheckConstraint(
                condition=models.Q(("tramite__in", ["Propuesta", "Informe"])),
                name="tipo_rechazo_tramite_valido",
            ),
        ),
        migrations.AddConstraint(
            model_name="tiporechazo",
            constraint=models.UniqueConstraint(
                fields=("tramite", "nombre"), name="tipo_rechazo_unico_por_tramite"
            ),
        ),
        migrations.RunPython(separar_por_tramite, juntar),
    ]
