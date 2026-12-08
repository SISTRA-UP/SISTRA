"""SISTRA-12 · Reporte + evidencias (pedido del PO, 6 y 7/12/2026, opción 2).

Después del resumen del reporte va un desglose por estudiante: una hoja con sus
datos y, a continuación, cada página de su documento de **Evidencias** dentro de
la plantilla de la Universidad, con el título «Evidencias · Nombre · página x de
y». Solo entra el documento de evidencias (fotos en PDF): ni el cronograma ni el
certificado de horas. Va en el mismo orden de la tabla de aprobados.
"""

import io

from django.core.files.storage import default_storage
from pypdf import PdfReader, PdfWriter
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from apps.cargue_up.models import DocumentoExtra
from apps.parametrizacion import plantilla_universidad
from apps.reportes.services import report_pdf_service as plantilla

# El documento se llama «Evidencias» en Parametrización › Listas › Documentos
# del informe final; se busca por la palabra para que un ajuste del nombre
# («Evidencias fotográficas») no lo deje por fuera.
PALABRA_EVIDENCIAS = 'evidencia'


def documentos_del_reporte(datos):
    """Los documentos de evidencias de los informes aprobados del reporte, en su orden."""
    orden = [r['id_informe'] for r in datos.get('aprobados', []) if r.get('id_informe')]
    posicion = {id_informe: i for i, id_informe in enumerate(orden)}
    documentos = DocumentoExtra.objects.filter(
        informe_id__in=orden, tipo__icontains=PALABRA_EVIDENCIAS
    ).select_related(
        'informe__periodo_academico',
        'informe__propuesta__proceso__estudiante_carrera__estudiante__usuario',
        'informe__propuesta__proceso__estudiante_carrera__carrera',
    )
    return sorted(documentos, key=lambda d: (posicion[d.informe_id], d.fecha_carga, d.pk))


def _leer(documento):
    """Las páginas del PDF, o None si falta o no se puede leer: no tumba el reporte."""
    if not default_storage.exists(documento.ruta_archivo):
        return None
    try:
        with default_storage.open(documento.ruta_archivo, 'rb') as archivo:
            lector = PdfReader(io.BytesIO(archivo.read()))
        return list(lector.pages)
    except Exception:
        return None


def _ficha(numero, informe, paginas, estilos, primera, desde):
    """Hoja de datos del estudiante antes de sus evidencias."""
    inscripcion = informe.propuesta.proceso.estudiante_carrera
    usuario = inscripcion.estudiante.usuario
    filas = (
        ('Estudiante', usuario.nombre),
        ('Cédula', usuario.cedula),
        ('Carrera', inscripcion.carrera.nombre),
        ('Periodo', informe.periodo_academico.nombre),
        ('Propuesta', informe.propuesta.titulo or ''),
        ('Entidad', informe.propuesta.entidad or ''),
        ('Informe', informe.codigo),
        ('Estado', informe.estado),
        ('Evidencias', f'{paginas} página(s)'),
    )
    tabla = Table(
        [[Paragraph(f'<b>{etiqueta}</b>', estilos['CeldaReporte']),
          Paragraph(plantilla._texto_seguro(valor), estilos['CeldaReporte'])] for etiqueta, valor in filas],
        colWidths=[3.6 * cm, plantilla.ANCHO_UTIL - 3.6 * cm],
    )
    tabla.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.4, plantilla.LINEA_TABLA),
        ('BACKGROUND', (0, 0), (0, -1), plantilla.FILA_ALTERNA),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    historia = []
    if primera:
        historia += [Paragraph('Desglose por estudiante: evidencias', estilos['TituloReporte']), Spacer(1, 6)]
    historia += [Paragraph(f'{numero}. {plantilla._texto_seguro(usuario.nombre)}', estilos['TituloSeccion']), tabla]
    return plantilla_universidad.hojas(historia, numero_de_pagina=desde)


def pegar_evidencias(pdf_reporte, documentos):
    """Devuelve el reporte con el desglose de evidencias y cuántos documentos entraron."""
    estilos = plantilla._crear_estilos()
    escritor = PdfWriter()
    escritor.append(PdfReader(pdf_reporte))

    por_informe = {}
    pegados = 0
    for documento in documentos:
        paginas = _leer(documento)
        if paginas:
            pegados += 1
            por_informe.setdefault(documento.informe_id, (documento.informe, []))[1].extend(paginas)

    for numero, (informe, paginas) in enumerate(por_informe.values(), start=1):
        for hoja in _ficha(numero, informe, len(paginas), estilos, primera=numero == 1,
                           desde=len(escritor.pages) + 1):
            escritor.add_page(hoja)
        nombre = plantilla._texto_seguro(informe.propuesta.proceso.estudiante_carrera.estudiante.usuario.nombre)
        for indice, pagina in enumerate(paginas, start=1):
            titulo = Paragraph(f'Evidencias · {nombre} · página {indice} de {len(paginas)}', estilos['TituloSeccion'])
            hoja = plantilla_universidad.hojas([titulo], numero_de_pagina=len(escritor.pages) + 1)[0]
            plantilla_universidad.poner_dentro(escritor.add_page(hoja), pagina)

    salida = io.BytesIO()
    escritor.write(salida)
    salida.seek(0)
    return salida, pegados
