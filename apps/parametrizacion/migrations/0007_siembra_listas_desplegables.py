"""Valores iniciales de las listas desplegables (D3), los de la PR #86.

Están pendientes de validar con el cliente; el ADMO los cambia desde
Parametrización › Listas desplegables sin tocar la base de datos.
"""

from django.db import migrations

# clave, nombre, lista padre, [(valor, [valores de la lista padre con los que se muestra])]
LISTAS = (
    ('zona', 'Zona', None, [(v, []) for v in (
        'Nacional', 'Regional', 'Departamental', 'Municipal', 'Urbana', 'Rural')]),
    ('unidad_regional', 'Unidad regional', None, [(v, []) for v in (
        'Pamplona', 'Villa del Rosario', 'Cúcuta', 'Bogotá')]),
    ('area', 'Área', None, [(v, []) for v in (
        'Administrativa', 'Apoyo institucional', 'Desarrollo comunitario',
        'Educación', 'Otros', 'Salud')]),
    ('sector', 'Sector', 'area', [
        ('Entidad privada', []),
        ('Entidad pública', []),
        ('Unipamplona', []),
        ('Básica primaria', ['Educación']),
    ]),
    ('unidad', 'Unidad', 'area', [
        ('Desarrollo curricular', ['Educación']),
        ('Procesos', ['Educación']),
        ('Servicios', ['Educación']),
        ('Gestión administrativa', ['Administrativa', 'Apoyo institucional']),
        ('Bienestar universitario', ['Apoyo institucional']),
        ('Atención comunitaria', ['Desarrollo comunitario']),
        ('Promoción y prevención', ['Salud']),
        ('Otro', []),
    ]),
    ('sector_entidad', 'Sector de la entidad', None, [('Público', []), ('Privado', [])]),
)


def sembrar(apps, schema_editor):
    ListaOpciones = apps.get_model('parametrizacion', 'ListaOpciones')
    OpcionLista = apps.get_model('parametrizacion', 'OpcionLista')
    for clave, nombre, padre, opciones in LISTAS:
        lista, _ = ListaOpciones.objects.get_or_create(
            clave=clave,
            defaults={
                'nombre': nombre,
                'depende_de': ListaOpciones.objects.get(clave=padre) if padre else None,
            },
        )
        for orden, (valor, padres) in enumerate(opciones, start=1):
            opcion, creada = OpcionLista.objects.get_or_create(
                lista=lista, valor=valor, defaults={'orden': orden},
            )
            if creada and padres:
                opcion.padres.set(OpcionLista.objects.filter(lista=lista.depende_de, valor__in=padres))


def quitar(apps, schema_editor):
    ListaOpciones = apps.get_model('parametrizacion', 'ListaOpciones')
    OpcionLista = apps.get_model('parametrizacion', 'OpcionLista')
    claves = [clave for clave, *_ in LISTAS]
    OpcionLista.objects.filter(lista__clave__in=claves).delete()
    for clave in reversed(claves):
        ListaOpciones.objects.filter(clave=clave).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('parametrizacion', '0006_listas_desplegables'),
    ]

    operations = [
        migrations.RunPython(sembrar, quitar),
    ]
