"""Búsqueda en vivo (D9): saber si hay una búsqueda puesta y qué decir si no encuentra nada.

Va con `static/js/busqueda_en_vivo.js`. Un campo vacío no cuenta como
búsqueda: con todo vacío la lista se ve completa, igual que con «Limpiar».
"""

from django import template

register = template.Library()

MSG_SIN_RESULTADOS = (
    'No hay resultados que coincidan con la búsqueda. '
    'Borra los campos o pulsa Limpiar para ver todos.'
)

# Parámetros que no son de búsqueda: la pestaña de la lista y la página.
_NO_SON_BUSQUEDA = {'vista', 'page', 'pagina'}


@register.simple_tag(takes_context=True)
def busqueda_activa(context):
    """True si la petición trae algún campo de búsqueda con valor."""
    peticion = context.get('request')
    if peticion is None:
        return False
    return any(
        valor.strip()
        for clave, valores in peticion.GET.lists()
        if clave not in _NO_SON_BUSQUEDA
        for valor in valores
    )


@register.simple_tag
def mensaje_sin_resultados():
    return MSG_SIN_RESULTADOS
