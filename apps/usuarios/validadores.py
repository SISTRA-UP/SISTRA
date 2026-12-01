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
