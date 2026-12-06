"""Listas desplegables administrables (decisión D3 del PO).

Las opciones viven en las tablas `lista_opciones` y `opcion_lista`. Qué
campo usa cada lista lo dice Parametrización › Formularios (D4), así que
ninguna lista queda escrita a mano en el código.
"""

from django.db import transaction
from django.db.models import Q

from apps.usuarios.models import Estado

from .models import OpcionLista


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


def modelo_del_formulario(formulario):
    from apps.informes.models import Informe
    from apps.propuestas.models import Propuesta

    return Propuesta if formulario == 'propuesta' else Informe


def campos_que_usan(lista):
    """Los campos de los formularios que guardan valores de esta lista (D4).

    Incluye los inactivos: los trámites que ya tienen el dato lo conservan.
    """
    from .models import CampoFormulario

    return list(CampoFormulario.objects.filter(lista=lista, eliminado=False))


def _filtro(campo, valor):
    if campo.columna:
        return Q(**{campo.columna: valor})
    return Q(**{f'datos_extra__{campo.clave}': valor})


def usos(opcion):
    """Cuántos trámites (propuestas e informes) tienen guardado este valor."""
    total = 0
    for campo in campos_que_usan(opcion.lista):
        total += modelo_del_formulario(campo.formulario).objects.filter(_filtro(campo, opcion.valor)).count()
    return total


def renombrar(opcion, nuevo):
    """Cambia el valor y lo reemplaza en los trámites que lo tenían.

    Las opciones hijas apuntan a sus padres por id, así que siguen bien sin
    tocarlas. Todo va en una transacción: o cambia todo o no cambia nada.
    """
    anterior = opcion.valor
    with transaction.atomic():
        opcion.valor = nuevo
        opcion.save(update_fields=['valor'])
        actualizadas = 0
        for campo in campos_que_usan(opcion.lista):
            modelo = modelo_del_formulario(campo.formulario)
            if campo.columna:
                actualizadas += modelo.objects.filter(**{campo.columna: anterior}).update(**{campo.columna: nuevo})
                continue
            for tramite in modelo.objects.select_for_update().filter(_filtro(campo, anterior)):
                tramite.datos_extra[campo.clave] = nuevo
                tramite.save(update_fields=['datos_extra'])
                actualizadas += 1
    return actualizadas
