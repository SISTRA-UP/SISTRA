"""Ayudas de plantilla para los formularios administrables (D4)."""
from django import template

register = template.Library()


@register.filter
def ayuda_del_campo(form, campo):
    """La ayuda del ADMO o la del sistema para un campo del formulario."""
    return form.ayuda_de(campo.field.config)
