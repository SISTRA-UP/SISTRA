"""Ayudas de plantilla para los formularios administrables (D4)."""
from django import template

register = template.Library()


@register.filter
def ayuda_del_campo(form, campo):
    """La ayuda del ADMO o la del sistema para un campo del formulario."""
    return form.ayuda_de(campo.field.config)


@register.simple_tag
def campos_de(instancia, formulario):
    """Los campos activos del formulario con su valor, para mostrarlos (D4)."""
    from apps.parametrizacion.formularios import campos_para_mostrar

    return campos_para_mostrar(instancia, formulario)


@register.simple_tag
def campos_cortos_de_la_propuesta(propuesta, cuantos=6):
    """Hasta seis campos cortos activos (texto, lista o número), sin el título (D4)."""
    from apps.parametrizacion.formularios import campos_para_mostrar

    cortos = [
        c for c in campos_para_mostrar(propuesta, 'propuesta')
        if c['tipo'] in ('texto', 'lista', 'numero') and c['clave'] != 'titulo'
    ]
    return cortos[:cuantos]
