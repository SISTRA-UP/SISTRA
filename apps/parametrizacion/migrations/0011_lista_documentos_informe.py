"""Documentos obligatorios del informe final (pedido del cliente, 2/12/2026).

Sin cargar estos PDF el estudiante no puede enviar su informe final. Son una
lista más de Parametrización › Listas desplegables: el ADMO los agrega,
renombra, ordena o inactiva sin tocar la base de datos.
"""

from django.db import migrations

CLAVE = 'documentos_informe'
DOCUMENTOS = ('Cronograma de actividades', 'Certificado de las 60 horas', 'Evidencias fotográficas')


def sembrar(apps, schema_editor):
    ListaOpciones = apps.get_model('parametrizacion', 'ListaOpciones')
    OpcionLista = apps.get_model('parametrizacion', 'OpcionLista')
    lista, _ = ListaOpciones.objects.get_or_create(
        clave=CLAVE, defaults={'nombre': 'Documentos del informe final'})
    for orden, valor in enumerate(DOCUMENTOS, start=1):
        OpcionLista.objects.get_or_create(lista=lista, valor=valor, defaults={'orden': orden})


def quitar(apps, schema_editor):
    apps.get_model('parametrizacion', 'ListaOpciones').objects.filter(clave=CLAVE).delete()


class Migration(migrations.Migration):
    dependencies = [('parametrizacion', '0010_orden_tipos_rechazo')]
    operations = [migrations.RunPython(sembrar, quitar)]
