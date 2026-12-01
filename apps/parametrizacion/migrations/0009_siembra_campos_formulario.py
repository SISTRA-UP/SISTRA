"""Campos iniciales de los formularios administrables (D4).

Los 19 de la propuesta y los 3 del informe del BRD, en el orden y las
secciones de la demo, cada uno con su columna de siempre. Todos activos y
obligatorios; solo el título es fijo.
"""

from django.db import migrations

GENERAL = 'Información general'
UBICACION = 'Ubicación y población'
FORMULACION = 'Formulación y diagnóstico'
METODOLOGIA = 'Metodología e impacto'
INFORME = 'Formulario de informe'

# columna, etiqueta, tipo, sección, lista
PROPUESTA = (
    ('titulo', 'Título de la propuesta', 'texto', GENERAL, None),
    ('entidad', 'Entidad', 'texto', GENERAL, None),
    ('sector_entidad', 'Sector de la entidad', 'lista', GENERAL, 'sector_entidad'),
    ('fecha_inicio', 'Fecha estimada de inicio', 'fecha', GENERAL, None),
    ('fecha_fin', 'Fecha estimada de finalización', 'fecha', GENERAL, None),
    ('zona', 'Zona', 'lista', UBICACION, 'zona'),
    ('unidad_regional', 'Unidad regional', 'lista', UBICACION, 'unidad_regional'),
    ('area', 'Área', 'lista', UBICACION, 'area'),
    ('sector', 'Sector', 'lista', UBICACION, 'sector'),
    ('unidad', 'Unidad', 'lista', UBICACION, 'unidad'),
    ('poblacion_beneficiada', 'Población beneficiada', 'texto', UBICACION, None),
    ('identificacion_poblacion', 'Identificación de la población', 'texto_largo', UBICACION, None),
    ('resena_historica', 'Reseña histórica', 'texto_largo', FORMULACION, None),
    ('identificacion_necesidad', 'Identificación de la necesidad', 'texto_largo', FORMULACION, None),
    ('justificacion', 'Justificación', 'texto_largo', FORMULACION, None),
    ('objetivos', 'Objetivos', 'texto_largo', FORMULACION, None),
    ('referente_teorico', 'Referente teórico', 'texto_largo', FORMULACION, None),
    ('propuesta_social', 'Propuesta social', 'texto_largo', METODOLOGIA, None),
    ('impacto_social', 'Impacto social', 'texto_largo', METODOLOGIA, None),
)
INFORME_CAMPOS = (
    ('resultados', 'Resultados'),
    ('conclusiones', 'Conclusiones'),
    ('recomendaciones', 'Recomendaciones'),
)


def sembrar(apps, schema_editor):
    CampoFormulario = apps.get_model('parametrizacion', 'CampoFormulario')
    ListaOpciones = apps.get_model('parametrizacion', 'ListaOpciones')
    for orden, (columna, etiqueta, tipo, seccion, lista) in enumerate(PROPUESTA, start=1):
        CampoFormulario.objects.get_or_create(
            formulario='propuesta', clave=columna,
            defaults={
                'etiqueta': etiqueta, 'tipo': tipo, 'seccion': seccion, 'orden': orden,
                'columna': columna, 'fijo': columna == 'titulo',
                'lista': ListaOpciones.objects.get(clave=lista) if lista else None,
            },
        )
    for orden, (columna, etiqueta) in enumerate(INFORME_CAMPOS, start=1):
        CampoFormulario.objects.get_or_create(
            formulario='informe', clave=columna,
            defaults={
                'etiqueta': etiqueta, 'tipo': 'texto_largo', 'seccion': INFORME,
                'orden': orden, 'columna': columna, 'minimo_caracteres': 50,
            },
        )


def quitar(apps, schema_editor):
    apps.get_model('parametrizacion', 'CampoFormulario').objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('parametrizacion', '0008_formularios_administrables'),
    ]

    operations = [
        migrations.RunPython(sembrar, quitar),
    ]
