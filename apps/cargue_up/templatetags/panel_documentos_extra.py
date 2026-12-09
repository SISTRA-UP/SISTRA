"""Datos del panel «Documentos del informe final» dentro de «Mi informe»."""

from django import template

from apps.cargue_up.forms import documentos_extra as servicio

register = template.Library()


@register.simple_tag
def panel_documentos_extra(informe):
    """Una fila por documento obligatorio; None si todavía no hay informe."""
    return servicio.panel_del_informe(informe)
