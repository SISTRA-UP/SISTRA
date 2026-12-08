"""SISTRA-06 · Documento PDF oficial del informe de Trabajo Social.

Pedido del PO (7/12/2026): la descarga trae el informe **completo**, con la
plantilla de la Universidad:

1. Datos del estudiante, la carrera, el periodo y el informe.
2. La propuesta tal como la llenó el estudiante (Formularios › Propuesta).
3. El informe (Formularios › Informe).
4. El historial de decisiones de la propuesta y del informe.
5. Al final, los PDF que el estudiante cargó con el informe (cronograma,
   certificado de horas, evidencias…), cada página dentro de la plantilla.

Se genera en memoria (sin guardarlo en disco ni en la base, decisión M4) y
reutiliza las partes comunes de la propuesta (RG-10).
"""

import io
from typing import Any

from django.core.files.storage import default_storage
from django.utils import timezone
from pypdf import PdfReader, PdfWriter
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from apps.parametrizacion import plantilla_universidad
from apps.parametrizacion.formularios import campos_para_mostrar
from apps.propuestas.services.documento_pdf import (
    _formatear_fecha,
    _obtener_nombre_periodo,
    _texto_seguro,
    construir_documento_pdf,
    construir_encabezado_pdf,
    construir_tabla_campos,
    obtener_estilos_pdf,
)
from apps.seguimiento.models import HistorialEstado


def _documentos_cargados(informe):
    """(documento, páginas) de cada PDF cargado con el informe que se pueda leer."""
    cargados = []
    for documento in informe.documentos_extra.order_by('fecha_carga', 'pk'):
        if not default_storage.exists(documento.ruta_archivo):
            continue
        try:
            with default_storage.open(documento.ruta_archivo, 'rb') as archivo:
                paginas = list(PdfReader(io.BytesIO(archivo.read())).pages)
        except Exception:
            continue
        if paginas:
            cargados.append((documento, paginas))
    return cargados


def _historial(informe, estilos):
    """Tabla con las decisiones de la propuesta y del informe, en orden."""
    registros = (
        HistorialEstado.objects.filter(propuesta=informe.propuesta)
        | HistorialEstado.objects.filter(informe=informe)
    ).select_related('usuario', 'tipo_rechazo').order_by('fecha_hora', 'pk')
    if not registros:
        return [Paragraph('Sin decisiones registradas.', estilos['CampoContenido'])]

    def celda(texto, estilo='TablaCelda'):
        return Paragraph(_texto_seguro(texto), estilos[estilo])

    filas = [[Paragraph(t, estilos['TablaHeader']) for t in ('Fecha', 'Trámite', 'Cambio', 'Quién', 'Observación')]]
    for registro in registros:
        cambio = registro.estado_nuevo
        if registro.estado_anterior:
            cambio = f'{registro.estado_anterior} → {registro.estado_nuevo}'
        detalle = registro.observacion or registro.motivo_reactivacion or ''
        if registro.tipo_rechazo:
            detalle = f'{registro.tipo_rechazo.nombre}. {detalle}'.strip()
        filas.append([
            celda(timezone.localtime(registro.fecha_hora).strftime('%d/%m/%Y %H:%M')),
            celda('Propuesta' if registro.propuesta_id else 'Informe'),
            celda(cambio),
            celda(registro.usuario.nombre if registro.usuario else ''),
            celda(detalle or '—'),
        ])
    ancho = plantilla_universidad.ANCHO_UTIL
    tabla = Table(filas, colWidths=[ancho * 0.15, ancho * 0.12, ancho * 0.25, ancho * 0.18, ancho * 0.30], repeatRows=1)
    tabla.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), plantilla_universidad.ROJO),
        ('GRID', (0, 0), (-1, -1), 0.4, plantilla_universidad.LINEA),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ] + [('BACKGROUND', (0, i), (-1, i), plantilla_universidad.FONDO_SUAVE) for i in range(2, len(filas), 2)]))
    return [tabla]


def generar_pdf_informe(informe: Any) -> bytes:
    """Bytes del PDF oficial y completo del informe de Trabajo Social."""
    estilos = obtener_estilos_pdf()
    # Un título de sección no se queda solo al final de una hoja.
    estilos['Seccion'].keepWithNext = 1
    historia: list[Any] = []

    propuesta = informe.propuesta
    estudiante_carrera = propuesta.proceso.estudiante_carrera
    usuario = estudiante_carrera.estudiante.usuario
    metadatos = [
        ('Código', f'{informe.codigo or "Sin código"} (v{informe.version_entrega})'),
        ('Estudiante', usuario.nombre or 'No asignado'),
        ('Cédula', usuario.cedula or 'No asignada'),
        ('Carrera', estudiante_carrera.carrera.nombre or 'No asignada'),
        ('Periodo académico', _obtener_nombre_periodo(propuesta)),
        ('Estado', informe.estado),
        ('Propuesta', propuesta.codigo or 'Sin código'),
        ('Fecha de envío', _formatear_fecha(informe.fecha_envio)),
    ]
    historia.extend(construir_encabezado_pdf(
        titulo='UNIVERSIDAD DE PAMPLONA',
        subtitulo='INFORME DE TRABAJO SOCIAL',
        metadatos=metadatos,
        estilos=estilos,
    ))

    historia.append(Paragraph('PROPUESTA', estilos['Seccion']))
    historia.extend(construir_tabla_campos(
        [(c['etiqueta'], c['valor']) for c in campos_para_mostrar(propuesta, 'propuesta')], estilos=estilos,
    ))

    historia.append(Paragraph('INFORME', estilos['Seccion']))
    historia.extend(construir_tabla_campos(
        [(c['etiqueta'], c['valor']) for c in campos_para_mostrar(informe, 'informe')], estilos=estilos,
    ))

    historia.append(Paragraph('HISTORIAL DE DECISIONES', estilos['Seccion']))
    historia.extend(_historial(informe, estilos))

    cargados = _documentos_cargados(informe)
    historia.append(Spacer(1, 6))
    historia.append(Paragraph('DOCUMENTOS CARGADOS CON EL INFORME', estilos['Seccion']))
    if cargados:
        for documento, paginas in cargados:
            nombre = documento.tipo or documento.nombre_archivo
            historia.append(Paragraph(
                f'• {_texto_seguro(nombre)} ({len(paginas)} página(s)): van al final del documento.',
                estilos['CampoContenido'],
            ))
    else:
        historia.append(Paragraph('El estudiante no cargó documentos con el informe.', estilos['CampoContenido']))

    extra = sum(len(paginas) for _, paginas in cargados)
    cuerpo = construir_documento_pdf(historia, paginas_extra=extra)
    if not cargados:
        return cuerpo

    escritor = PdfWriter()
    escritor.append(PdfReader(io.BytesIO(cuerpo)))
    total = len(escritor.pages) + extra
    for documento, paginas in cargados:
        nombre = _texto_seguro(documento.tipo or documento.nombre_archivo)
        for indice, pagina in enumerate(paginas, start=1):
            titulo = Paragraph(f'{nombre} · página {indice} de {len(paginas)}', estilos['Seccion'])
            hoja = plantilla_universidad.hojas(
                [titulo], numero_de_pagina=f'Página {len(escritor.pages) + 1} de {total}'
            )[0]
            plantilla_universidad.poner_dentro(escritor.add_page(hoja), pagina)
    salida = io.BytesIO()
    escritor.write(salida)
    return salida.getvalue()
