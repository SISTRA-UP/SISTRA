"""Validaciones que comparten varias pantallas del sistema.

La cédula se pide en tres lugares (registro uno a uno, cargue por CSV y
Usuarios) y los tres tienen que aceptar y rechazar lo mismo (decisión D10 del
PO): solo números, de 5 a 15 dígitos.
"""

import re

from django.core.exceptions import ValidationError

# `str.isdigit()` no sirve para validar una cédula: acepta superíndices (`1²3`)
# y dígitos árabe-índicos (`١٢٣`), que quedarían guardados en la columna y nunca
# volverían a coincidir con la cédula real. Se exigen dígitos ASCII y nada más.
CEDULA = re.compile(r'[0-9]{5,15}\Z')
MSG_CEDULA = 'La cédula debe tener solo números, de 5 a 15 dígitos.'


def validar_cedula(valor):
    """Devuelve la cédula sin espacios a los lados o levanta `ValidationError`."""
    cedula = (valor or '').strip()
    if not CEDULA.match(cedula):
        raise ValidationError(MSG_CEDULA, code='cedula_invalida')
    return cedula


# Nombres de personas: letras (con tildes y ñ), espacios, apóstrofo, guion y
# punto. Sin números ni símbolos (pedido del cliente, 2/12/2026).
NOMBRE_PERSONA = re.compile(r"(?:[^\W\d_]|[ '.\-])+\Z")
MSG_NOMBRE_PERSONA = 'El nombre solo puede tener letras, espacios, apóstrofo, guion y punto.'
MSG_SIN_HTML = 'No uses HTML ni scripts en el texto.'
_ETIQUETA_HTML = re.compile(r'<[^>]*>|[<>]')


def validar_nombre_persona(valor):
    """Devuelve el nombre con los espacios normalizados o levanta `ValidationError`."""
    nombre = ' '.join((valor or '').split())
    if not NOMBRE_PERSONA.match(nombre) or sum(c.isalpha() for c in nombre) < 2:
        raise ValidationError(MSG_NOMBRE_PERSONA, code='nombre_invalido')
    return nombre


def validar_sin_html(valor):
    """Devuelve el texto sin espacios a los lados; rechaza etiquetas y < >."""
    texto = (valor or '').strip()
    if _ETIQUETA_HTML.search(texto):
        raise ValidationError(MSG_SIN_HTML, code='sin_html')
    return texto
