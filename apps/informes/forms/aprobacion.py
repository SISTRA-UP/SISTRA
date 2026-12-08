"""SISTRA-07 · Formularios para la aprobación de informes."""

from django import forms
from apps.propuestas.forms.aprobacion import LONGITUD_MAXIMA_TEXTO

from apps.parametrizacion.models import FormularioAdministrable, TipoRechazo, TramiteRechazo
from apps.seguimiento import observaciones as obs_campos
from apps.propuestas.models import EstadoTramite
from apps.usuarios.models import Estado


class DecisionInformeForm(obs_campos.LimiteObservacionMixin, forms.Form):
    """Valida los datos enviados al decidir sobre un informe."""

    campos_con_limite = ('observacion', 'justificacion')

    nuevo_estado = forms.ChoiceField(
        label="Decisión",
        choices=[
            ("", "Selecciona una decisión"),
            (EstadoTramite.APROBADO, "Aprobado"),
            (
                EstadoTramite.REQUIERE_MODIFICACION,
                "Requiere modificación",
            ),
            (EstadoTramite.RECHAZADO, "Rechazado"),
        ],
        widget=forms.Select(
            attrs={"class": "form-select"}
        ),
        error_messages={
            "required": "Selecciona una decisión.",
            "invalid_choice": "La decisión seleccionada no es válida.",
        },
    )

    tipo_rechazo = forms.ModelChoiceField(
        label="Tipo de rechazo",
        queryset=TipoRechazo.objects.none(),
        required=False,
        empty_label="Selecciona un tipo de rechazo",
        widget=forms.Select(
            attrs={"class": "form-select"}
        ),
        error_messages={
            "invalid_choice": "Selecciona un tipo de rechazo activo.",
        },
    )

    observacion = forms.CharField(
        max_length=LONGITUD_MAXIMA_TEXTO,
        label="Observación",
        required=False,
        strip=True,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 4,
                "placeholder": "Escribe la observación para el estudiante.",
            }
        ),
    )

    justificacion = forms.CharField(
        label="Justificación interna del cambio",
        required=False, strip=True, max_length=LONGITUD_MAXIMA_TEXTO,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["tipo_rechazo"].queryset = (
            TipoRechazo.objects.filter(
                estado=Estado.ACTIVO,
                tramite=TramiteRechazo.INFORME,
            ).order_by("orden", "nombre")
        )

    def clean(self):
        datos = super().clean()

        decision = datos.get("nuevo_estado")
        observacion = datos.get("observacion")
        tipo_rechazo = datos.get("tipo_rechazo")

        # Al pedir una modificación, las observaciones por campo bastan
        # (pedido del cliente, 2/12/2026).
        self.observaciones_campos = []
        if decision == EstadoTramite.REQUIERE_MODIFICACION:
            self.observaciones_campos, errores = obs_campos.leer_de_la_peticion(
                self.data, FormularioAdministrable.INFORME)
            for error in errores:
                self.add_error(None, error)
            if errores:
                return datos

        exige_observacion = decision == EstadoTramite.RECHAZADO or (
            decision == EstadoTramite.REQUIERE_MODIFICACION
            and not self.observaciones_campos
        )

        if exige_observacion and not observacion and "observacion" not in self.errors:
            self.add_error(
                "observacion",
                obs_campos.MSG_SIN_OBSERVACIONES
                if decision == EstadoTramite.REQUIERE_MODIFICACION
                else "Escribe una observación para explicar la decisión.",
            )

        if decision == EstadoTramite.RECHAZADO:
            if (
                not tipo_rechazo
                and "tipo_rechazo" not in self.errors
            ):
                self.add_error(
                    "tipo_rechazo",
                    "Selecciona el tipo de rechazo.",
                )
        else:
            # Las decisiones distintas de rechazo no guardan una causal.
            datos["tipo_rechazo"] = None

        return datos
