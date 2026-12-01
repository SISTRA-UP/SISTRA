"""Listas desplegables administrables (decisión D3 del PO).

Las opciones viven en las tablas `lista_opciones` y `opcion_lista`; el
formulario de la propuesta, sus validaciones y el JavaScript leen de aquí,
así que ninguna lista queda escrita a mano en el código.
"""

from django.db import transaction
from django.db.models import Q

from apps.usuarios.models import Estado

from .models import ListaOpciones, OpcionLista

# Campo de la propuesta → clave de su lista. Es fijo en este paso; el
# formulario administrable (PR-07) lo saca de la configuración.
CAMPOS_PROPUESTA_CON_LISTA = {
    'zona': 'zona',
    'unidad_regional': 'unidad_regional',
    'area': 'area',
    'sector': 'sector',
    'unidad': 'unidad',
    'sector_entidad': 'sector_entidad',
}


def opciones_activas(clave, valor_padre=None):
    """Los valores activos de la lista, en orden.

    Con `valor_padre`, solo los que se muestran con esa opción de la lista
    padre, más los que no tienen padres (se muestran siempre).
    """
    opciones = OpcionLista.objects.filter(lista__clave=clave, estado=Estado.ACTIVO)
    if valor_padre is not None:
        opciones = opciones.filter(
            Q(padres__isnull=True) | Q(padres__valor=valor_padre)
        ).distinct()
    return list(opciones.order_by('orden', 'id_opcion_lista').values_list('valor', flat=True))


def mapa_para_pantalla(clave):
    """Lo que necesita el JavaScript para pintar una lista, con sus dependencias.

    `{'depende_de': 'area' | None, 'opciones': [{'valor': ..., 'padres': [...]}]}`
    """
    lista = ListaOpciones.objects.filter(clave=clave).select_related('depende_de').first()
    if lista is None:
        return {'depende_de': None, 'opciones': []}
    opciones = (
        lista.opciones.filter(estado=Estado.ACTIVO)
        .prefetch_related('padres')
        .order_by('orden', 'id_opcion_lista')
    )
    return {
        'depende_de': lista.depende_de.clave if lista.depende_de else None,
        'opciones': [
            {'valor': opcion.valor, 'padres': [padre.valor for padre in opcion.padres.all()]}
            for opcion in opciones
        ],
    }


def campos_que_usan(lista):
    """Los campos de la propuesta que guardan valores de esta lista."""
    return [campo for campo, clave in CAMPOS_PROPUESTA_CON_LISTA.items() if clave == lista.clave]


def usos(opcion):
    """Cuántas propuestas tienen guardado este valor en un campo de su lista."""
    from apps.propuestas.models import Propuesta

    campos = campos_que_usan(opcion.lista)
    if not campos:
        return 0
    condicion = Q()
    for campo in campos:
        condicion |= Q(**{campo: opcion.valor})
    return Propuesta.objects.filter(condicion).count()


def renombrar(opcion, nuevo):
    """Cambia el valor y lo reemplaza en las propuestas que lo tenían.

    Las opciones hijas apuntan a sus padres por id, así que siguen bien sin
    tocarlas. Todo va en una transacción: o cambia todo o no cambia nada.
    """
    from apps.propuestas.models import Propuesta

    anterior = opcion.valor
    with transaction.atomic():
        opcion.valor = nuevo
        opcion.save(update_fields=['valor'])
        actualizadas = 0
        for campo in campos_que_usan(opcion.lista):
            actualizadas += Propuesta.objects.filter(**{campo: anterior}).update(**{campo: nuevo})
    return actualizadas
