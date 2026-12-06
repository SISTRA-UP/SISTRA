
import io
import os
from datetime import date, datetime
from xml.sax.saxutils import escape

from django.utils import timezone

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm, mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)


# Plantilla de la Universidad (pedido del PO, 6/12/2026, opción A): hoja carta
# vertical, logos arriba, sellos y lema abajo, y el rojo de la plantilla en vez
# del azul. Las imágenes salen del Word institucional que envió el PO.
RECURSOS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'recursos')
ROJO_PLANTILLA = colors.HexColor('#B03535')
GRIS_PLANTILLA = colors.HexColor('#404040')
FILA_ALTERNA = colors.HexColor('#F4F4F4')
LINEA_TABLA = colors.HexColor('#D9D9D9')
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


def _pintar_plantilla(lienzo, documento):
    """Encabezado y pie de la plantilla institucional en cada página."""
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
    lienzo.setFillColor(GRIS_PLANTILLA)
    y = 2.35 * cm
    for fuente, linea in LEMA:
        lienzo.setFont(fuente, 6.5)
        lienzo.drawString(MARGEN_IZQUIERDO + ancho_sellos + 0.4 * cm, y, linea)
        y -= 0.3 * cm
    lienzo.setFont('Helvetica', 8)
    lienzo.drawRightString(ancho - MARGEN_DERECHO, 1.4 * cm, str(documento.page))
    lienzo.restoreState()


def _texto_seguro(valor):
    """Convierte un valor en texto seguro para ReportLab."""
    if valor is None or valor == '':
        return '-'

    if isinstance(valor, datetime):
        valor = timezone.localtime(valor)
        return valor.strftime('%d/%m/%Y')

    if isinstance(valor, date):
        return valor.strftime('%d/%m/%Y')

    return escape(str(valor))


def _fecha_formato(valor):
    """Formatea fechas en DD/MM/AAAA usando la zona horaria local."""
    if not valor:
        return '-'

    if isinstance(valor, datetime):
        valor = timezone.localtime(valor)

    return valor.strftime('%d/%m/%Y')


def _parrafo(valor, estilo):
    """Crea un Paragraph escapando el contenido recibido."""
    return Paragraph(_texto_seguro(valor), estilo)


def _crear_estilos():
    """Define los estilos utilizados en el documento."""
    estilos = getSampleStyleSheet()

    estilos.add(ParagraphStyle(
        name='TituloReporte',
        parent=estilos['Title'],
        fontName='Helvetica-Bold',
        fontSize=14,
        leading=18,
        alignment=TA_CENTER,
        textColor=ROJO_PLANTILLA,
        spaceAfter=5,
    ))

    estilos.add(ParagraphStyle(
        name='SubtituloReporte',
        parent=estilos['Normal'],
        fontSize=9,
        leading=12,
        alignment=TA_CENTER,
        textColor=GRIS_PLANTILLA,
        spaceAfter=12,
    ))

    estilos.add(ParagraphStyle(
        name='CeldaReporte',
        parent=estilos['Normal'],
        fontName='Helvetica',
        fontSize=7,
        leading=9,
        alignment=TA_LEFT,
        wordWrap='CJK',
    ))

    estilos.add(ParagraphStyle(
        name='EncabezadoReporte',
        parent=estilos['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7,
        leading=9,
        alignment=TA_CENTER,
        textColor=colors.white,
        wordWrap='CJK',
    ))

    estilos.add(ParagraphStyle(
        name='TituloSeccion',
        parent=estilos['Heading2'],
        fontSize=10,
        leading=13,
        textColor=ROJO_PLANTILLA,
        spaceBefore=8,
        spaceAfter=7,
    ))

    return estilos


def _tabla(data, anchos, encabezado=True):
    """Aplica un formato común a las tablas del reporte."""
    ancho_disponible = ANCHO_UTIL
    ancho_total = sum(anchos)

    if ancho_total > ancho_disponible:
        factor = ancho_disponible / ancho_total
        anchos = [ancho * factor for ancho in anchos]

    tabla = Table(
        data,
        colWidths=anchos,
        repeatRows=1 if encabezado else 0,
        hAlign='LEFT',
    )

    instrucciones = [
        ('GRID', (0, 0), (-1, -1), 0.4, LINEA_TABLA),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]

    if encabezado:
        instrucciones.extend([
            ('BACKGROUND', (0, 0), (-1, 0), ROJO_PLANTILLA),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ])
        instrucciones.extend(
            ('BACKGROUND', (0, fila), (-1, fila), FILA_ALTERNA)
            for fila in range(2, len(data), 2)
        )

    tabla.setStyle(TableStyle(instrucciones))
    return tabla


def generar_pdf_trabajo_social(datos, rol_usuario, rango_fechas):
    """
    Genera el PDF consolidado de reportes de Trabajo Social.

    Incluye:
    - Resumen de estudiantes y entidades.
    - Detalle de propuestas aprobadas.
    - Consolidado de aprobados y rechazados.
    - Columna Carrera únicamente para usuarios con acceso global.
    """
    buffer = io.BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=MARGEN_DERECHO,
        leftMargin=MARGEN_IZQUIERDO,
        topMargin=MARGEN_SUPERIOR,
        bottomMargin=MARGEN_INFERIOR,
        title='Reporte de Trabajo Social',
        author='Universidad de Pamplona - SISTRA',
    )

    estilos = _crear_estilos()
    elementos = []

    incluir_carrera = datos.get('incluir_carrera', False)

    fecha_desde = rango_fechas.get('start')
    fecha_hasta = rango_fechas.get('end')

    elementos.append(Paragraph(
        'UNIVERSIDAD DE PAMPLONA - SISTRA',
        estilos['TituloReporte'],
    ))

    elementos.append(Paragraph(
        'Reporte Consolidado de Trabajo Social',
        estilos['TituloReporte'],
    ))

    elementos.append(Paragraph(
        f'Rango: {_texto_seguro(fecha_desde)} a '
        f'{_texto_seguro(fecha_hasta)} | '
        f'Rol: {_texto_seguro(rol_usuario)}',
        estilos['SubtituloReporte'],
    ))

    resumen = datos.get('resumen', {})

    elementos.append(Paragraph(
        '1. Resumen general de aprobados',
        estilos['TituloSeccion'],
    ))

    resumen_data = [
        [
            _parrafo('Total estudiantes Trabajo Social', estilos['EncabezadoReporte']),
            _parrafo('Número entidades sector público', estilos['EncabezadoReporte']),
            _parrafo('Número entidades sector privado', estilos['EncabezadoReporte']),
        ],
        [
            _parrafo(resumen.get('total_estudiantes', 0), estilos['CeldaReporte']),
            _parrafo(resumen.get('entidades_publicas', 0), estilos['CeldaReporte']),
            _parrafo(resumen.get('entidades_privadas', 0), estilos['CeldaReporte']),
        ],
    ]

    elementos.append(_tabla(
        resumen_data,
        [85 * mm, 85 * mm, 85 * mm],
    ))

    elementos.append(Spacer(1, 8 * mm))

    # ---------------------------------------------------------
    # TABLA 1: PROPUESTAS APROBADAS
    # ---------------------------------------------------------

    elementos.append(Paragraph(
        '2. Detalle de propuestas aprobadas',
        estilos['TituloSeccion'],
    ))

    # D13: las columnas salen de los campos activos de la propuesta.
    columnas = datos.get('columnas', [])
    encabezados = ['Nro', 'Nombres', 'Título de la propuesta', *columnas]

    if incluir_carrera:
        encabezados.insert(2, 'Carrera')

    aprobados_data = [[
        _parrafo(titulo, estilos['EncabezadoReporte'])
        for titulo in encabezados
    ]]

    for indice, item in enumerate(datos.get('aprobados', []), start=1):
        fila = [
            _parrafo(indice, estilos['CeldaReporte']),
            _parrafo(item.get('nombre'), estilos['CeldaReporte']),
            _parrafo(item.get('titulo'), estilos['CeldaReporte']),
            *[_parrafo(valor, estilos['CeldaReporte']) for valor in item.get('valores', [])],
        ]

        if incluir_carrera:
            fila.insert(
                2,
                _parrafo(item.get('carrera'), estilos['CeldaReporte']),
            )

        aprobados_data.append(fila)

    # _tabla las encoge si no caben en la hoja.
    anchos_aprobados = [9 * mm, 35 * mm, 43 * mm] + [24 * mm] * len(columnas)

    if incluir_carrera:
        anchos_aprobados.insert(2, 32 * mm)

    elementos.append(_tabla(aprobados_data, anchos_aprobados))

    elementos.append(Spacer(1, 8 * mm))

    # ---------------------------------------------------------
    # TABLA 2: APROBADOS Y RECHAZADOS
    # ---------------------------------------------------------

    total_aprobados = resumen.get('total_aprobados', 0)
    total_rechazados = resumen.get('total_rechazados', 0)

    elementos.append(Paragraph(
        '3. Consolidado de estados finales',
        estilos['TituloSeccion'],
    ))

    elementos.append(Paragraph(
        f'Total aprobados: {total_aprobados} | '
        f'Total rechazados: {total_rechazados}',
        estilos['Normal'],
    ))

    elementos.append(Spacer(1, 3 * mm))

    encabezados_finales = [
        'Nombres',
        'Cédula',
        'Estado final',
        'Fecha de envío',
        'Fecha de decisión',
        'Tipo de rechazo',
        'Observación',
    ]

    if incluir_carrera:
        encabezados_finales.insert(1, 'Carrera')

    finales_data = [[
        _parrafo(titulo, estilos['EncabezadoReporte'])
        for titulo in encabezados_finales
    ]]

    for item in datos.get('detalle_finales', []):
        fila = [
            _parrafo(item.get('nombre'), estilos['CeldaReporte']),
            _parrafo(item.get('cedula'), estilos['CeldaReporte']),
            _parrafo(item.get('estado_final'), estilos['CeldaReporte']),
            _parrafo(
                _fecha_formato(item.get('fecha_envio')),
                estilos['CeldaReporte'],
            ),
            _parrafo(
                _fecha_formato(item.get('fecha_decision')),
                estilos['CeldaReporte'],
            ),
            _parrafo(item.get('tipo_rechazo'), estilos['CeldaReporte']),
            _parrafo(item.get('observacion'), estilos['CeldaReporte']),
        ]

        if incluir_carrera:
            fila.insert(
                1,
                _parrafo(item.get('carrera'), estilos['CeldaReporte']),
            )

        finales_data.append(fila)

    anchos_finales = [
        38 * mm,
        25 * mm,
        28 * mm,
        25 * mm,
        25 * mm,
        35 * mm,
        65 * mm,
    ]

    if incluir_carrera:
        anchos_finales.insert(1, 32 * mm)

    elementos.append(_tabla(finales_data, anchos_finales))

    doc.build(elementos, onFirstPage=_pintar_plantilla, onLaterPages=_pintar_plantilla)

    buffer.seek(0)
    return buffer
