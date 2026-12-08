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


# --- Pegar PDF de los estudiantes dentro de la plantilla (evidencias, anexos) ---

ALTO_TITULO = 1.4 * cm


def hojas(historia, numero_de_pagina=None):
    """Arma hojas con la plantilla a partir de flowables de ReportLab.

    `numero_de_pagina` (texto) fija el número del pie, para hojas que se pegan
    dentro de un documento más largo; sin él, cada hoja lleva el suyo.
    """
    import io

    from pypdf import PdfReader
    from reportlab.platypus import SimpleDocTemplate

    def pintar(lienzo, documento):
        dibujar(lienzo, numero_de_pagina if numero_de_pagina is not None else documento.page)

    salida = io.BytesIO()
    SimpleDocTemplate(
        salida, pagesize=letter,
        leftMargin=MARGEN_IZQUIERDO, rightMargin=MARGEN_DERECHO,
        topMargin=MARGEN_SUPERIOR, bottomMargin=MARGEN_INFERIOR,
    ).build(historia, onFirstPage=pintar, onLaterPages=pintar)
    salida.seek(0)
    return PdfReader(salida).pages


def poner_dentro(destino, pagina):
    """Pone una página ajena, reducida y centrada, en el cuerpo de una hoja con plantilla."""
    import io

    from pypdf import PdfReader, PdfWriter, Transformation
    from reportlab.pdfgen import canvas

    if pagina.rotation:
        # Una página girada se endereza antes (pypdf pide un escritor).
        pagina = PdfWriter().add_page(pagina)
        pagina.transfer_rotation_to_content()
    caja = pagina.mediabox
    ancho, alto = float(caja.width), float(caja.height)
    x, y = MARGEN_IZQUIERDO, MARGEN_INFERIOR
    alto_util = letter[1] - MARGEN_SUPERIOR - MARGEN_INFERIOR - ALTO_TITULO
    escala = min(ANCHO_UTIL / ancho, alto_util / alto)
    destino.merge_transformed_page(
        pagina,
        Transformation()
        .translate(-float(caja.left), -float(caja.bottom))
        .scale(escala)
        .translate(x + (ANCHO_UTIL - ancho * escala) / 2, y + (alto_util - alto * escala) / 2),
    )
    marco = io.BytesIO()
    lienzo = canvas.Canvas(marco, pagesize=letter)
    lienzo.setStrokeColor(LINEA)
    lienzo.setLineWidth(0.6)
    lienzo.rect(x, y, ANCHO_UTIL, alto_util)
    lienzo.save()
    marco.seek(0)
    destino.merge_page(PdfReader(marco).pages[0])
