"""Estructura institucional, catálogos y configuración de SISTRA.

Tablas del diccionario de datos (docs/database/01_diccionario_de_datos.md,
secciones 1 y 8): facultad, carrera, periodo_academico, actividad,
tipo_rechazo, parametro, plantilla y version_plantilla.
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone

from apps.usuarios.models import Estado


class EstadoPeriodo(models.TextChoices):
    VIGENTE = 'Vigente', 'Vigente'
    CERRADO = 'Cerrado', 'Cerrado'


class Facultad(models.Model):
    id_facultad = models.BigAutoField(primary_key=True)
    nombre = models.CharField(max_length=120, unique=True)
    descripcion = models.TextField(blank=True)
    estado = models.CharField(max_length=15, choices=Estado, default=Estado.ACTIVO)

    class Meta:
        db_table = 'facultad'
        verbose_name = 'facultad'
        verbose_name_plural = 'facultades'
        constraints = [
            models.CheckConstraint(
                condition=Q(estado__in=Estado.values), name='facultad_estado_valido'
            ),
        ]

    def __str__(self):
        return self.nombre


class Carrera(models.Model):
    id_carrera = models.BigAutoField(primary_key=True)
    facultad = models.ForeignKey(
        Facultad, on_delete=models.PROTECT, db_column='id_facultad', related_name='carreras'
    )
    nombre = models.CharField(max_length=120)
    codigo = models.CharField(max_length=20, unique=True)
    estado = models.CharField(max_length=15, choices=Estado, default=Estado.ACTIVO)

    class Meta:
        db_table = 'carrera'
        verbose_name = 'carrera'
        verbose_name_plural = 'carreras'
        constraints = [
            models.UniqueConstraint(
                fields=['facultad', 'nombre'], name='carrera_nombre_unico_por_facultad'
            ),
            models.CheckConstraint(
                condition=Q(estado__in=Estado.values), name='carrera_estado_valido'
            ),
        ]

    def __str__(self):
        return self.nombre


class PeriodoAcademico(models.Model):
    id_periodo_academico = models.BigAutoField(primary_key=True)
    nombre = models.CharField(max_length=20, unique=True)
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    fecha_cierre_propuesta = models.DateField()
    fecha_cierre_informe = models.DateField()
    estado = models.CharField(max_length=15, choices=EstadoPeriodo)
    fecha_creacion = models.DateTimeField(default=timezone.now, editable=False)
    # Decisión D6 del PO: cada periodo dice a qué carreras aplica. Con
    # `aplica_todas` aplica a todas, también a las que se creen después.
    aplica_todas = models.BooleanField(default=True)
    carreras = models.ManyToManyField(
        Carrera, blank=True, through='PeriodoCarrera', related_name='periodos'
    )

    class Meta:
        db_table = 'periodo_academico'
        verbose_name = 'periodo académico'
        verbose_name_plural = 'periodos académicos'
        constraints = [
            models.CheckConstraint(
                condition=Q(estado__in=EstadoPeriodo.values), name='periodo_estado_valido'
            ),
            models.CheckConstraint(
                condition=Q(fecha_fin__gte=F('fecha_inicio')), name='periodo_fechas_en_orden'
            ),
            # BRD SISTRA-11: el cierre de propuesta va dentro del periodo y el
            # cierre de informe es posterior al cierre de propuesta.
            models.CheckConstraint(
                condition=Q(fecha_cierre_propuesta__gte=F('fecha_inicio'))
                & Q(fecha_cierre_propuesta__lte=F('fecha_fin')),
                name='periodo_cierre_propuesta_en_periodo',
            ),
            models.CheckConstraint(
                condition=Q(fecha_cierre_informe__gt=F('fecha_cierre_propuesta')),
                name='periodo_cierre_informe_posterior',
            ),
            # Ya no hay un solo vigente en todo el sistema: la regla es un
            # solo vigente por carrera (D6), y la cuida el formulario con
            # `servicios.carreras_en_conflicto`, porque depende de la tabla
            # periodo_carrera y no se puede escribir como restricción.
        ]

    def __str__(self):
        return self.nombre


class PeriodoCarrera(models.Model):
    """Carreras a las que aplica un periodo que no es para todas (D6)."""

    id_periodo_carrera = models.BigAutoField(primary_key=True)
    periodo = models.ForeignKey(
        PeriodoAcademico, on_delete=models.CASCADE, db_column='id_periodo_academico'
    )
    carrera = models.ForeignKey(Carrera, on_delete=models.PROTECT, db_column='id_carrera')

    class Meta:
        db_table = 'periodo_carrera'
        verbose_name = 'carrera del periodo'
        verbose_name_plural = 'carreras del periodo'
        constraints = [
            models.UniqueConstraint(fields=['periodo', 'carrera'], name='periodo_carrera_unico'),
        ]


class Actividad(models.Model):
    """Catálogo de etapas generales del proceso de Trabajo Social.

    La cantidad, nombres y orden de las etapas están pendientes de
    confirmación de la profesora.
    """

    id_actividad = models.BigAutoField(primary_key=True)
    nombre = models.CharField(max_length=150)
    descripcion = models.TextField(blank=True)
    orden = models.SmallIntegerField(unique=True)
    obligatoria = models.BooleanField()
    estado = models.CharField(max_length=15, choices=Estado)

    class Meta:
        db_table = 'actividad'
        verbose_name = 'actividad'
        verbose_name_plural = 'actividades'
        ordering = ['orden']
        constraints = [
            models.CheckConstraint(
                condition=Q(estado__in=Estado.values), name='actividad_estado_valido'
            ),
        ]

    def __str__(self):
        return self.nombre


class TipoRechazo(models.Model):
    """Catálogo de tipos de rechazo de propuestas e informes (valores pendientes)."""

    id_tipo_rechazo = models.BigAutoField(primary_key=True)
    nombre = models.CharField(max_length=100, unique=True)
    descripcion = models.TextField(blank=True)
    estado = models.CharField(max_length=15, choices=Estado)
    # D7: orden en que el Director ve las causales al rechazar.
    orden = models.SmallIntegerField(default=0)

    class Meta:
        db_table = 'tipo_rechazo'
        verbose_name = 'tipo de rechazo'
        verbose_name_plural = 'tipos de rechazo'
        constraints = [
            models.CheckConstraint(
                condition=Q(estado__in=Estado.values), name='tipo_rechazo_estado_valido'
            ),
        ]

    def __str__(self):
        return self.nombre


class Parametro(models.Model):
    """Valores configurables por el Administrador (semáforo, recordatorios,
    URL de UP, formatos, tamaños, límites de CSV, plazos de archivado...)."""

    id_parametro = models.BigAutoField(primary_key=True)
    clave = models.CharField(max_length=100, unique=True)
    valor = models.TextField()
    descripcion = models.TextField(blank=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)
    usuario_actualizacion = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        db_column='id_usuario_actualizacion',
        related_name='parametros_actualizados',
    )

    class Meta:
        db_table = 'parametro'
        verbose_name = 'parámetro'
        verbose_name_plural = 'parámetros'

    def __str__(self):
        return self.clave


class Plantilla(models.Model):
    """Plantillas descargables: Word de propuesta y CSV de registro de estudiantes."""

    id_plantilla = models.BigAutoField(primary_key=True)
    nombre = models.CharField(max_length=120)
    tipo = models.CharField(max_length=30)
    descripcion = models.TextField(blank=True)
    estado = models.CharField(max_length=15)

    class Meta:
        db_table = 'plantilla'
        verbose_name = 'plantilla'
        verbose_name_plural = 'plantillas'

    def __str__(self):
        return self.nombre


class VersionPlantilla(models.Model):
    id_version_plantilla = models.BigAutoField(primary_key=True)
    plantilla = models.ForeignKey(
        Plantilla, on_delete=models.PROTECT, db_column='id_plantilla', related_name='versiones'
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        db_column='id_usuario',
        related_name='versiones_plantilla_cargadas',
    )
    numero_version = models.IntegerField()
    nombre_archivo = models.CharField(max_length=200)
    ruta_archivo = models.TextField()
    fecha_carga = models.DateTimeField(default=timezone.now)
    es_vigente = models.BooleanField()

    class Meta:
        db_table = 'version_plantilla'
        verbose_name = 'versión de plantilla'
        verbose_name_plural = 'versiones de plantilla'
        constraints = [
            models.UniqueConstraint(
                fields=['plantilla', 'numero_version'], name='version_plantilla_numero_unico'
            ),
            models.UniqueConstraint(
                fields=['plantilla'],
                condition=Q(es_vigente=True),
                name='version_plantilla_una_vigente',
            ),
        ]

    def __str__(self):
        return f'{self.plantilla} v{self.numero_version}'


class ListaOpciones(models.Model):
    """Lista desplegable que administra el ADMO (decisión D3 del PO).

    Con `depende_de`, cada opción dice con qué opciones de la lista padre se
    muestra (por ejemplo Unidad depende de Área).
    """

    id_lista_opciones = models.BigAutoField(primary_key=True)
    clave = models.SlugField(max_length=60, unique=True)
    nombre = models.CharField(max_length=100, unique=True)
    depende_de = models.ForeignKey(
        'self',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        db_column='id_lista_padre',
        related_name='listas_hijas',
    )

    class Meta:
        db_table = 'lista_opciones'
        verbose_name = 'lista de opciones'
        verbose_name_plural = 'listas de opciones'

    def __str__(self):
        return self.nombre


class OpcionLista(models.Model):
    """Una opción de una lista desplegable."""

    id_opcion_lista = models.BigAutoField(primary_key=True)
    lista = models.ForeignKey(
        ListaOpciones, on_delete=models.CASCADE, db_column='id_lista_opciones',
        related_name='opciones',
    )
    valor = models.CharField(max_length=150)
    orden = models.PositiveIntegerField(default=0)
    estado = models.CharField(max_length=10, choices=Estado, default=Estado.ACTIVO)
    # Opciones de la lista padre con las que se muestra; vacío quiere decir siempre.
    padres = models.ManyToManyField(
        'self', symmetrical=False, blank=True, db_table='opcion_lista_padre',
        related_name='hijas',
    )

    class Meta:
        db_table = 'opcion_lista'
        verbose_name = 'opción de lista'
        verbose_name_plural = 'opciones de lista'
        ordering = ['orden', 'id_opcion_lista']
        constraints = [
            models.UniqueConstraint(
                Lower('valor'), 'lista', name='opcion_lista_valor_unico',
            ),
        ]

    def __str__(self):
        return self.valor


class FormularioAdministrable(models.TextChoices):
    PROPUESTA = 'propuesta', 'Propuesta'
    INFORME = 'informe', 'Informe'


class TipoCampo(models.TextChoices):
    TEXTO = 'texto', 'Texto corto'
    TEXTO_LARGO = 'texto_largo', 'Texto largo'
    LISTA = 'lista', 'Lista desplegable'
    FECHA = 'fecha', 'Fecha'
    NUMERO = 'numero', 'Número'


class CampoFormulario(models.Model):
    """Un campo del formulario de la propuesta o del informe (decisión D4 del PO).

    Los campos del BRD guardan su valor en la columna de siempre (`columna`);
    los que agregue el ADMO, en `datos_extra[clave]` de la propuesta o el informe.
    """

    id_campo_formulario = models.BigAutoField(primary_key=True)
    formulario = models.CharField(max_length=15, choices=FormularioAdministrable)
    # Se genera del nombre al crearlo y no cambia nunca.
    clave = models.SlugField(max_length=60)
    etiqueta = models.CharField(max_length=150)
    ayuda = models.CharField(max_length=300, blank=True)
    tipo = models.CharField(max_length=15, choices=TipoCampo)
    lista = models.ForeignKey(
        ListaOpciones, on_delete=models.PROTECT, null=True, blank=True,
        db_column='id_lista_opciones', related_name='campos',
    )
    seccion = models.CharField(max_length=60)
    orden = models.PositiveIntegerField(default=0)
    obligatorio = models.BooleanField(default=True)
    estado = models.CharField(max_length=10, choices=Estado, default=Estado.ACTIVO)
    eliminado = models.BooleanField(default=False)
    # Solo el título: no se quita, no se inactiva y no cambia de tipo.
    fijo = models.BooleanField(default=False)
    minimo_caracteres = models.PositiveIntegerField(null=True, blank=True)
    # Columna de propuesta o informe donde se guarda; vacío = datos_extra.
    columna = models.CharField(max_length=60, blank=True)

    class Meta:
        db_table = 'campo_formulario'
        verbose_name = 'campo de formulario'
        verbose_name_plural = 'campos de formulario'
        constraints = [
            models.UniqueConstraint(fields=['formulario', 'clave'], name='campo_formulario_clave_unica'),
            models.CheckConstraint(
                condition=~Q(tipo='lista') | Q(lista__isnull=False),
                name='campo_formulario_lista_si_es_lista',
            ),
        ]

    def __str__(self):
        return self.etiqueta
