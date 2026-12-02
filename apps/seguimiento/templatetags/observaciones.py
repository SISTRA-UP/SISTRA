"""Observaciones por campo en las pantallas del estudiante."""

from django import template

from apps.seguimiento import observaciones

register = template.Library()


@register.simple_tag
def observaciones_vigentes(tramite):
    """Las observaciones que el estudiante debe atender ahora, o None."""
    return observaciones.vigentes(tramite)


@register.filter
def observacion_del_campo(vigentes, clave):
    """El texto que el Director escribió para ese campo, o ''."""
    if not vigentes:
        return ''
    return vigentes['campos'].get(clave, '')
