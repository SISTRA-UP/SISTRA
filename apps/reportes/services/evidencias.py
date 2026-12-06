"""SISTRA-12 · Reporte + evidencias (pedido del PO, 6/12/2026).

Al reporte de siempre se le pegan, al final, los documentos extra (evidencias)
que cargó cada estudiante de los informes aprobados en UP que salen en el
reporte, en el mismo orden de la tabla y tal como los subió.
"""

import io

from django.core.files.storage import default_storage
from pypdf import PdfReader, PdfWriter

from apps.cargue_up.models import DocumentoExtra


def documentos_del_reporte(datos):
    """Los documentos extra de los informes aprobados del reporte, en su orden."""
    orden = [r['id_informe'] for r in datos.get('aprobados', []) if r.get('id_informe')]
    posicion = {id_informe: i for i, id_informe in enumerate(orden)}
    documentos = DocumentoExtra.objects.filter(informe_id__in=orden)
    return sorted(documentos, key=lambda d: (posicion[d.informe_id], d.fecha_carga, d.pk))


def pegar_evidencias(pdf_reporte, documentos):
    """Devuelve el reporte con las evidencias al final y cuántas se pegaron.

    Un archivo que ya no está en el almacenamiento o que no se puede leer como
    PDF se salta: no debe tumbar el reporte entero.
    """
    escritor = PdfWriter()
    escritor.append(PdfReader(pdf_reporte))
    pegadas = 0
    for documento in documentos:
        if not default_storage.exists(documento.ruta_archivo):
            continue
        try:
            with default_storage.open(documento.ruta_archivo, 'rb') as archivo:
                escritor.append(PdfReader(io.BytesIO(archivo.read())))
        except Exception:
            continue
        pegadas += 1
    salida = io.BytesIO()
    escritor.write(salida)
    salida.seek(0)
    return salida, pegadas
