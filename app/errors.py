"""Errores de dominio con mensajes en español y códigos estables para la UI."""

from __future__ import annotations


class AppError(Exception):
    """Error previsto, seguro para devolver al cliente."""

    status_code = 400
    code = "error"

    def __init__(
        self,
        message: str,
        *,
        hint: str | None = None,
        status_code: int | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code

    def to_payload(self) -> dict[str, str]:
        payload = {"detail": self.message, "code": self.code}
        if self.hint:
            payload["hint"] = self.hint
        return payload


class EmptyFileError(AppError):
    status_code = 400
    code = "archivo_vacio"

    def __init__(self) -> None:
        super().__init__(
            "El archivo está vacío.",
            hint="Selecciona una grabación que contenga audio y vuelve a intentarlo.",
        )


class FileTooLargeError(AppError):
    status_code = 413
    code = "archivo_demasiado_grande"

    def __init__(self, max_mb: int) -> None:
        super().__init__(
            f"El archivo supera el límite de {max_mb} MB.",
            hint=(
                "Comprime el audio o divide la grabación en fragmentos más cortos "
                "antes de subirla."
            ),
        )


class InvalidAudioError(AppError):
    status_code = 422
    code = "audio_invalido"

    def __init__(
        self,
        message: str = "El archivo no contiene un audio válido o está dañado.",
        *,
        hint: str | None = (
            "Prueba a reproducirlo en tu dispositivo y, si es de WhatsApp, "
            "vuelve a exportarlo o reenvíalo como archivo."
        ),
    ) -> None:
        super().__init__(message, hint=hint)


class AudioTooLongError(AppError):
    status_code = 422
    code = "audio_demasiado_largo"

    def __init__(self, max_seconds: float) -> None:
        minutes = max_seconds / 60
        super().__init__(
            f"El audio supera la duración máxima permitida ({minutes:g} minutos).",
            hint="Divide la grabación en partes más cortas y transcríbelas por separado.",
        )


class AudioConversionError(AppError):
    status_code = 422
    code = "conversion_fallida"

    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            message
            or (
                "No se pudo convertir el audio a un formato compatible. "
                "El archivo puede estar incompleto o usar un códec no disponible."
            ),
            hint=(
                "Comprueba que FFmpeg esté instalado con soporte para el códec del "
                "archivo, o convierte el audio a WAV/MP3 antes de subirlo."
            ),
        )


class NoSpeechDetectedError(AppError):
    status_code = 422
    code = "sin_voz"

    def __init__(self) -> None:
        super().__init__(
            "No se detectó voz en el audio.",
            hint=(
                "Comprueba que el volumen sea audible, que la grabación no esté en "
                "silencio y que no contenga solo música o ruido."
            ),
        )


class InvalidLanguageError(AppError):
    status_code = 422
    code = "idioma_invalido"

    def __init__(self, language: str) -> None:
        super().__init__(
            f"El idioma seleccionado no es válido: {language!r}.",
            hint="Recarga la página y elige un idioma de la lista.",
        )


class MediaToolsUnavailableError(AppError):
    status_code = 503
    code = "ffmpeg_no_disponible"

    def __init__(self, tool: str = "FFmpeg") -> None:
        super().__init__(
            f"{tool} no está instalado o no se encuentra disponible.",
            hint=(
                "Instala FFmpeg, añádelo al PATH y reinicia la aplicación. "
                "Consulta la sección de instalación del README."
            ),
        )


class ModelUnavailableError(AppError):
    status_code = 503
    code = "modelo_no_disponible"

    def __init__(self, model_name: str, detail: str | None = None) -> None:
        message = (
            f"No se pudo cargar el modelo Whisper «{model_name}». "
            "La primera ejecución necesita descargar el modelo."
        )
        if detail:
            message = f"{message} Detalle: {detail}"
        super().__init__(
            message,
            hint=(
                "Comprueba la conexión a Internet y el espacio libre en disco, o "
                "revisa WHISPER_MODEL en el archivo .env."
            ),
        )


class TranscriptionFailedError(AppError):
    status_code = 500
    code = "transcripcion_fallida"

    def __init__(self) -> None:
        super().__init__(
            "El motor de transcripción falló al procesar el audio.",
            hint=(
                "Vuelve a intentarlo. Si el problema persiste, prueba con un audio "
                "más corto o revisa la consola del servidor."
            ),
        )


class ProcessingTimeoutError(AppError):
    status_code = 504
    code = "tiempo_agotado"

    def __init__(self, operation: str) -> None:
        super().__init__(
            f"La {operation} tardó demasiado y se canceló.",
            hint="Prueba con un archivo más pequeño o aumenta el tiempo límite en .env.",
        )
