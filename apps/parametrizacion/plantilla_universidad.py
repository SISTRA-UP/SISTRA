"""Plantilla de la Universidad para todos los PDF que arma SISTRA.

Pedido del PO (6 y 7/12/2026): el reporte, la propuesta y el informe usan la
misma hoja: carta vertical, logos arriba, sellos y lema abajo, y el rojo
institucional. Las imágenes salen del Word de la Universidad que envió el PO.
"""

import os

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader

RECURSOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'recursos')
ROJO = colors.HexColor('#B03535')
GRIS = colors.HexColor('#404040')
TEXTO = colors.HexColor('#1F2430')
FONDO_SUAVE = colors.HexColor('#F4F4F4')
LINEA = colors.HexColor('#D9D9D9')
MARGEN_IZQUIERDO = MARGEN_DERECHO = 2.5 * cm
MARGEN_SUPERIOR = 4.2 * cm
MARGEN_INFERIOR = 3.2 * cm
ANCHO_UTIL = letter[0] - MARGEN_IZQUIERDO - MARGEN_DERECHO
LEMA = (
    ('Helvetica-BoldOblique', '"Formando nuevas generaciones con sello de excelencia comprometidos'),
    ('Helvetica-BoldOblique', 'con la transformación social de las regiones y un país en paz"'),
    ('Helvetica', 'Universidad de Pamplona · Pamplona - Norte de Santander - Colombia'),
    ('Helvetica', 'Tels: (+57) 3153429495 - 3160244475 · www.unipamplona.edu.co'),
)

_IMAGENES = {}


def _imagen(nombre):
    """La imagen se lee una sola vez y el PDF la guarda una sola vez."""
    if nombre not in _IMAGENES:
        _IMAGENES[nombre] = ImageReader(os.path.join(RECURSOS, nombre))
    return _IMAGENES[nombre]


def dibujar(lienzo, numero_de_pagina):
    """Pinta el encabezado y el pie de la plantilla en la página actual."""
    ancho, alto = letter
    lienzo.saveState()
    alto_logos = 2.2 * cm
    ancho_logos = alto_logos * 1350 / 347
    lienzo.drawImage(
        _imagen('plantilla_logos.jpg'),
        (ancho - ancho_logos) / 2, alto - 1.2 * cm - alto_logos,
        ancho_logos, alto_logos, mask='auto',
    )
    alto_sellos = 1.5 * cm
    ancho_sellos = alto_sellos * 385 / 239
    lienzo.drawImage(
        _imagen('plantilla_sellos.jpg'),
        MARGEN_IZQUIERDO, 1.1 * cm, ancho_sellos, alto_sellos, mask='auto',
    )
    lienzo.setFillColor(GRIS)
    y = 2.35 * cm
    for fuente, linea in LEMA:
        lienzo.setFont(fuente, 6.5)
        lienzo.drawString(MARGEN_IZQUIERDO + ancho_sellos + 0.4 * cm, y, linea)
        y -= 0.3 * cm
    lienzo.setFont('Helvetica', 8)
    lienzo.drawRightString(ancho - MARGEN_DERECHO, 1.4 * cm, str(numero_de_pagina))
    lienzo.restoreState()


def en_cada_pagina(lienzo, documento):
    """Para `SimpleDocTemplate.build(onFirstPage=..., onLaterPages=...)`."""
    dibujar(lienzo, documento.page)
