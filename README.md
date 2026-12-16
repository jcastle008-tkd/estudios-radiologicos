# Estudios Radiológicos

**Estudios Radiológicos** es una aplicación web autocontenida para convertir notas
de voz y archivos de audio en texto, con especial atención al vocabulario de
**mamografía y radiología**. Está pensada para audios que llegan por WhatsApp
(OGG/Opus), M4A y cualquier otro formato que FFmpeg pueda leer.

- **Backend:** Python + FastAPI.
- **Frontend:** HTML, CSS y JavaScript sin frameworks.
- **Transcripción:** [`faster-whisper`](https://github.com/SYSTRAN/faster-whisper) ejecutado localmente.
- **Audio:** FFmpeg/FFprobe para validar, convertir y normalizar.
- **Privacidad:** el audio se procesa en el servidor local y no se envía a una API
  de transcripción en la nube. Los temporales se eliminan al terminar.

> **Aviso clínico:** es una herramienta de apoyo al dictado. No sustituye la
> revisión profesional ni la verificación de un informe médico. No debe usarse
> como dispositivo médico ni con datos de pacientes sin las garantías legales y
> de seguridad correspondientes.

![Interfaz de la aplicación](docs/captura-interfaz.png)

![Resultado de una transcripción con copia y descarga](docs/captura-resultado.png)

> **Demo pública (URL fija):** <https://trans-im-diagnosticas.onrender.com>
> — desplegada en Render y conectada a este repositorio. Por las limitaciones del plan gratuito
> usa Whisper `base` y límites de 25 MB / 5 min; la primera petición tras inactividad puede tardar
> alrededor de un minuto. Para mayor precisión, usa `small` en local o sube de plan.

---

## Índice

1. [Qué incluye](#qué-incluye)
2. [Decisiones técnicas](#decisiones-técnicas)
3. [Estructura del proyecto](#estructura-del-proyecto)
4. [Requisitos](#requisitos)
5. [Instalación](#instalación)
6. [Ejecución](#ejecución)
7. [Uso](#uso)
8. [Configuración](#configuración)
9. [API](#api)
10. [Pruebas](#pruebas)
11. [Privacidad y seguridad](#privacidad-y-seguridad)
12. [Limitaciones conocidas](#limitaciones-conocidas)
13. [Mejoras futuras](#mejoras-futuras)
14. [Solución de problemas](#solución-de-problemas)
15. [GitHub](#github)
16. [Despliegue en Render](#despliegue-en-render)
17. [Documentación adicional](#documentación-adicional)
18. [Licencia](#licencia)

---

## Qué incluye

- Zona de carga con **arrastrar y soltar** y selector de archivo.
- Acepta **cualquier extensión**: OGG/Opus de WhatsApp, M4A, MP3, WAV, AMR, AAC,
  FLAC, WebM, vídeos con pista de audio, etc.
- Validación real del contenido con **FFprobe**: no se confía en la extensión ni
  en el `Content-Type` declarado por el navegador.
- Conversión automática a **WAV mono, 16 kHz, PCM 16 bits** con FFmpeg antes de
  transcribir.
- Selector de idioma con **español por defecto** y detección automática entre
  otras opciones.
- **Glosario fijo versionado** (`terminology.json`) con más de 800 términos
  radiológicos y de mama: alimenta el prompt y las `hotwords`, y se puede ampliar
  editando el archivo.
- Texto visible en pantalla, con **copiar al portapapeles** y **descarga .txt**.
- Barra de progreso de subida y estado indeterminado durante la transcripción.
- Mensajes de error claros para archivo vacío, dañado, demasiado grande, sin voz
  o con FFmpeg/modelo no disponible.
- Límite de tamaño, límite de duración y limpieza de temporales incluso ante
  errores.
- Pruebas automatizadas de conversión, validación, errores y limpieza.
- Documento Word y PDF con el informe de procesamiento y la evidencia de la
  prueba de extremo a extremo.

## Captura del flujo

```text
Archivo de WhatsApp (OGG/Opus, M4A, ...)
        │
        ▼
[1] Validación de tamaño + FFprobe (¿es audio legible?)
        │
        ▼
[2] FFmpeg → WAV mono 16 kHz, PCM 16 bits
        │
        ▼
[3] Comprobación de silencio digital + VAD de Whisper
        │
        ▼
[4] faster-whisper (modelo configurable, glosario fijo en español)
        │
        ▼
Texto en pantalla → copiar / descargar .txt
```

## Decisiones técnicas

### ¿Por qué `faster-whisper` y no `openai-whisper`?

Se eligió **faster-whisper** porque usa CTranslate2 y suele ser varias veces más
rápido que `openai-whisper` en CPU, consume menos memoria y permite cuantización
`int8`, algo importante para un servidor modesto. Mantiene la misma arquitectura
Whisper y permite cambiar de modelo (`tiny` a `large-v3`) sin tocar el código.

No se eligió una API en la nube porque el caso de uso incluye terminología médica
y posibles datos sensibles. El procesamiento local evita enviar audio a terceros
y permite funcionar sin conexión una vez descargado el modelo. La contrapartida es
que la primera ejecución descarga el modelo y la velocidad depende del hardware.

### ¿Por qué Whisper local y no un servicio en la nube?

Por privacidad, coste predecible y control del vocabulario. Si en el futuro se
necesita mayor precisión, se puede sustituir el contenido de
`app/transcriber.py` por un proveedor externo sin cambiar el frontend ni la API.

### Otras decisiones

| Ambigüedad | Decisión |
|---|---|
| Formatos aceptados | Se acepta cualquier extensión; FFprobe decide si el contenido es audio. |
| Validación de MIME | El `Content-Type` es solo informativo. Se valida el contenido real porque el navegador puede mentir o enviar `application/octet-stream`. |
| Límite de subida | 100 MB por defecto, configurable con `MAX_UPLOAD_MB`. |
| Duración máxima | 30 minutos por defecto, configurable con `MAX_AUDIO_MINUTES`. |
| Idioma por defecto | Español (`es`), que activa el glosario y su prompt. |
| Detección automática | Se ofrece `auto`; en ese modo no se impone el prompt español para no sesgar el idioma. |
| Glosario | Fijo y versionado en `terminology.json`. El prompt y las `hotwords` se generan por prioridad y presupuesto de caracteres. |
| Progreso | La subida muestra porcentaje real; la transcripción muestra un indicador indeterminado. No se añadió una cola con SSE porque el alcance es una sola petición. |
| Concurrencia | La inferencia se serializa con un lock. Whisper consume mucha CPU/RAM y no conviene ejecutar varias a la vez en un equipo pequeño. |
| Modelo | `small` por defecto: buen equilibrio entre precisión y requisitos. Se puede subir a `medium` o `large-v3`. |
| Carga del modelo | Perezosa: el primer audio descarga/carga el modelo. Opcionalmente `WHISPER_PRELOAD=true` lo carga al arrancar. |
| Autenticación / base de datos | Fuera de alcance. La app está pensada para ejecución local o red interna controlada. |
| Frontend | Sin frameworks: un único HTML, CSS y JS, para minimizar dependencias y facilitar el despliegue. |
| Dependencia `av` | Se fija `av<17`: faster-whisper 1.2.1 llama a `av.open(..., metadata_errors=...)`, un argumento eliminado en PyAV 17. La app se probó con PyAV 16.1.0. |

## Estructura del proyecto

```text
.
├── app/
│   ├── __init__.py
│   ├── audio.py            # FFprobe, FFmpeg, WAV, silencio
│   ├── config.py           # Settings, límites, idiomas y rutas
│   ├── errors.py           # Errores de dominio y mensajes en español
│   ├── glossary.py         # Carga del glosario y construcción de prompt/hotwords
│   ├── main.py             # FastAPI, endpoints, seguridad y limpieza
│   └── transcriber.py      # Carga de faster-whisper y transcripción
├── docs/
│   ├── Informe-procesamiento.docx
│   ├── Informe-procesamiento.pdf
│   ├── arquitectura.png
│   ├── captura-interfaz.png
│   ├── captura-resultado.png
│   └── evidencia-e2e.json  # Resultado reproducible de la prueba real
├── samples/
│   ├── consulta-mamografia.ogg
│   ├── consulta-mamografia.m4a
│   └── consulta-mamografia.txt
├── scripts/
│   ├── run.ps1
│   ├── run.sh
│   └── e2e_transcribe.py
├── static/
│   ├── app.js
│   ├── favicon.svg
│   ├── index.html
│   └── styles.css
├── tests/
│   ├── __init__.py
│   ├── conftest.py
│   ├── test_api.py
│   ├── test_audio.py
│   ├── test_glossary.py
│   └── test_transcriber.py
├── .env.example
├── .gitattributes
├── .gitignore
├── ci/
│   └── tests.yml           # plantilla de GitHub Actions
├── LICENSE
├── pyproject.toml
├── README.md
├── requirements-dev.txt
├── requirements.txt
└── terminology.json        # Glosario fijo editable
```

## Requisitos

- **Python 3.10 o superior**. Recomendado **3.11/3.12** por disponibilidad de
  ruedas de CTranslate2.
- **FFmpeg y FFprobe** en `PATH` (o rutas absolutas en `.env`). Se recomienda
  FFmpeg 6 o superior con soporte para Opus, AAC y AMR.
- Espacio en disco: el modelo `small` ocupa aproximadamente 0,5 GB; `large-v3`
  ronda los 3 GB. La primera descarga necesita Internet.
- RAM: 2 GB como mínimo para `small` en CPU; más para modelos grandes.
- Opcional: GPU NVIDIA con CUDA/cuDNN si se configura `WHISPER_DEVICE=cuda`.

Tamaños orientativos de los modelos de faster-whisper:

| Modelo | Disco aprox. | Velocidad CPU | Precisión orientativa |
|---|---:|---|---|
| `tiny` | 75 MB | Muy rápida | Baja |
| `base` | 145 MB | Rápida | Aceptable |
| `small` | 0,5 GB | Media | Buena para dictado claro |
| `medium` | 1,5 GB | Lenta | Muy buena |
| `large-v3` | 3,1 GB | Muy lenta en CPU | Máxima |
| `large-v3-turbo` | 1,6 GB | Rápida/media | Alta |

Los nombres y tamaños exactos dependen de la versión de faster-whisper y de la
conversión descargada.

## Instalación

### 1. Instalar FFmpeg

**Windows (winget):**

```powershell
winget install --id Gyan.FFmpeg -e
```

**Windows (Chocolatey):**

```powershell
choco install ffmpeg
```

**macOS (Homebrew):**

```bash
brew install ffmpeg
```

**Ubuntu/Debian:**

```bash
sudo apt update
sudo apt install -y ffmpeg
```

Comprueba la instalación:

```bash
ffmpeg -version
ffprobe -version
```

Si no quieres modificar el `PATH`, descarga una build estática y apunta
`FFMPEG_BINARY` y `FFPROBE_BINARY` a los ejecutables en `.env`.

### 2. Crear el entorno virtual e instalar dependencias

**Windows (PowerShell):**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Si PowerShell bloquea la activación:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

**macOS / Linux:**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

### 3. Revisar `.env` (opcional)

La aplicación funciona con los valores por defecto. Para cambiar el modelo, los
límites o el idioma:

```dotenv
WHISPER_MODEL=small
MAX_UPLOAD_MB=100
MAX_AUDIO_MINUTES=30
DEFAULT_LANGUAGE=es
```

La primera vez que transcribas, faster-whisper descargará el modelo en `models/`.
Esa carpeta está excluida de Git.

## Ejecución

**Windows:**

```powershell
.\scripts\run.ps1
```

o manualmente:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

**macOS / Linux:**

```bash
./scripts/run.sh
```

o manualmente:

```bash
source .venv/bin/activate
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Abre **<http://127.0.0.1:8000>**. La documentación interactiva de FastAPI está en
**<http://127.0.0.1:8000/docs>** (la CSP se desactiva solo en esa ruta para que
Swagger UI funcione).

## Uso

1. Arrastra el audio a la zona de carga o pulsa para seleccionarlo.
2. Elige el idioma. **Español** activa el glosario de terminología; `auto` deja
   que Whisper detecte el idioma.
3. Pulsa **Transcribir audio**.
4. Cuando termine, revisa el texto. Puedes **copiarlo** o **descargarlo** como
   `.txt`.
5. Para otro audio, pulsa **Nuevo audio**.

Formatos de WhatsApp habituales:

- Nota de voz: normalmente `.ogg` con códec Opus.
- Audio reenviado/exportado: `.m4a` con AAC, `.mp3`, `.wav`, `.amr`.

No hace falta renombrar el archivo. Si WhatsApp lo entrega como documento sin
extensión, también se procesa.

### Ejemplo con `curl`

```bash
curl -X POST http://127.0.0.1:8000/api/transcribe \
  -F "file=@samples/consulta-mamografia.ogg" \
  -F "language=es"
```

Respuesta resumida:

```json
{
  "text": "Paciente de cincuenta y cuatro años...",
  "language": "es",
  "language_label": "Español",
  "language_probability": 0.99,
  "duration_seconds": 31.2,
  "processing_seconds": 8.4,
  "model": "small",
  "segments": [
    {"start": 0.0, "end": 5.2, "text": "Paciente de cincuenta y cuatro años."}
  ]
}
```

## Configuración

Todas las variables se leen de `.env` o del entorno. Los valores por defecto están
en `app/config.py`.

| Variable | Por defecto | Descripción |
|---|---|---|
| `MAX_UPLOAD_MB` | `100` | Tamaño máximo del archivo, en MB (1–2048). |
| `MAX_AUDIO_MINUTES` | `30` | Duración máxima del audio (0.1–240 min). |
| `FFMPEG_BINARY` | `ffmpeg` | Nombre o ruta absoluta de FFmpeg. |
| `FFPROBE_BINARY` | `ffprobe` | Nombre o ruta absoluta de FFprobe. |
| `FFMPEG_TIMEOUT_SECONDS` | `300` | Tiempo máximo de conversión. |
| `FFPROBE_TIMEOUT_SECONDS` | `30` | Tiempo máximo de análisis. |
| `WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3` o `large-v3-turbo`. |
| `WHISPER_DEVICE` | `cpu` | `cpu`, `cuda` o `auto`. |
| `WHISPER_COMPUTE_TYPE` | `int8` | `int8`, `int8_float16`, `float16`, `bfloat16`, `float32` o `auto`. |
| `WHISPER_CPU_THREADS` | `0` | Hilos de CPU; `0` deja que CTranslate2 decida. |
| `WHISPER_BEAM_SIZE` | `5` | Beam search de 1 a 10. |
| `WHISPER_PRELOAD` | `false` | Carga el modelo al arrancar en vez de en la primera petición. |
| `WHISPER_MODEL_DIR` | `models` | Carpeta de descarga/caché del modelo. |
| `DEFAULT_LANGUAGE` | `es` | Idioma preseleccionado en la interfaz. |
| `GLOSSARY_FILE` | `terminology.json` | Glosario fijo que genera el prompt y las `hotwords`. |
| `WHISPER_INITIAL_PROMPT` | no definido | Si se define, sustituye el prompt del glosario. Vacío lo desactiva. |
| `WHISPER_HOTWORDS` | no definido | Si se define, sustituye las `hotwords` del glosario; vacío las desactiva. |

### Glosario fijo de terminología

El glosario está en [`terminology.json`](terminology.json). Tiene **813
términos** en su versión inicial:

- **782 términos** tomados del [Glosario de términos de RadiologyInfo.org](https://www.radiologyinfo.org/es/glossary-index?showall=true)
  (consulta realizada el 16 de diciembre de 2026). Se usan los términos como
  vocabulario; no se copiaron las definiciones de la fuente.
- **31 términos manuales** de mama y radiología (BI-RADS, HER2, tomosíntesis,
  microcalcificaciones, receptores hormonales, etc.) para cubrir vocabulario
  frecuente que el glosario de origen no incluye.

El archivo tiene esta forma:

```json
{
  "version": 1,
  "source": {"name": "RadiologyInfo.org", "url": "https://www.radiologyinfo.org/es/glossary-index?showall=true"},
  "prompt": {"intro": "Transcripción de una consulta médica en español... Vocabulario: ", "max_chars": 420},
  "hotwords": {"max_chars": 380},
  "entries": [
    {"term": "BI-RADS", "priority": 1, "enabled": true, "source": "manual"},
    {"term": "mamografía", "priority": 1, "enabled": true, "source": "radiologyinfo"}
  ]
}
```

Cómo funciona:

1. Se toman los términos con `enabled: true`, ordenados por `priority` (1 antes
   que 2, y 2 antes que 3) y, dentro de la misma prioridad, en el orden del
   archivo.
2. Los primeros se añaden al **prompt inicial** hasta agotar `prompt.max_chars`.
3. Los siguientes se añaden a **`hotwords`** hasta agotar `hotwords.max_chars`.
4. Los presupuestos evitan superar el contexto útil de Whisper (~224 tokens); los
   términos que no caben siguen en el archivo y pueden promoverse cuando se
   necesiten.
5. El prompt y las `hotwords` del glosario solo se aplican cuando el idioma es
   **español**. Las `hotwords` configuradas por variable de entorno se aplican en
   cualquier idioma.

Para **alimentar el glosario**:

1. Añade el término al **inicio** de `entries` (o muévelo allí) con
   `"priority": 1`, por ejemplo:
   ```json
   {"term": "carcinoma lobulillar in situ", "priority": 1, "enabled": true, "source": "manual"}
   ```
2. Usa `"enabled": false` para retirar temporalmente un término sin borrarlo.
3. Ejecuta `pytest -q` y haz `git push`; Render despliega automáticamente.
4. Comprueba `/api/health`: el bloque `glossary` muestra el número de términos y
   el tamaño del prompt y de las `hotwords`.

> El glosario es un **sesgo de contexto**, no un diccionario obligatorio. Un
> término añadido no garantiza su transcripción correcta; conviene validar los
> cambios con audios reales. Si el archivo falta o es inválido, la aplicación usa
> el prompt de respaldo de `app/config.py` y lo registra en el log.

### GPU opcional

```dotenv
WHISPER_DEVICE=cuda
WHISPER_COMPUTE_TYPE=float16
```

Requiere una GPU NVIDIA compatible, controladores y las bibliotecas CUDA/cuDNN
que exija la versión de CTranslate2. Si falla, vuelve a `cpu`/`int8`.

## API

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/` | Interfaz web. |
| `GET` | `/api/config` | Límites, idiomas y estado de FFmpeg. |
| `GET` | `/api/health` | Salud del servicio y del modelo. |
| `POST` | `/api/transcribe` | Sube y transcribe un audio. |
| `GET` | `/docs` | Swagger UI. |

### `POST /api/transcribe`

`multipart/form-data`:

- `file` (obligatorio): archivo de audio. Se acepta cualquier nombre/extensión.
- `language` (opcional): código ISO 639-1 o `auto`. Por defecto `es`.

Códigos de error relevantes:

| HTTP | `code` | Significado |
|---:|---|---|
| 400 | `archivo_vacio` | El archivo no tiene bytes. |
| 413 | `archivo_demasiado_grande` | Supera `MAX_UPLOAD_MB`. |
| 422 | `audio_invalido` | FFprobe no encuentra audio legible o está dañado. |
| 422 | `audio_demasiado_largo` | Supera `MAX_AUDIO_MINUTES`. |
| 422 | `conversion_fallida` | FFmpeg no pudo decodificar/convertir. |
| 422 | `sin_voz` | Silencio digital, VAD sin voz o texto vacío. |
| 422 | `idioma_invalido` | Código de idioma no admitido. |
| 422 | `solicitud_invalida` | Falta el archivo o el formulario es incorrecto. |
| 503 | `ffmpeg_no_disponible` | FFmpeg/FFprobe no están instalados o no se encuentran. |
| 503 | `modelo_no_disponible` | No se pudo descargar/cargar el modelo. |
| 504 | `tiempo_agotado` | FFmpeg/FFprobe excedieron su timeout. |
| 500 | `transcripcion_fallida` | Error interno del motor Whisper. |

Los errores incluyen `detail`, `code` y, cuando procede, `hint`.

## Pruebas

Instala las dependencias de desarrollo (incluyen las de ejecución):

```bash
pip install -r requirements-dev.txt
```

Asegúrate de tener FFmpeg/FFprobe en `PATH` y ejecuta:

```bash
pytest -q
```

Cobertura de la suite:

- Conversión real de OGG/Opus y M4A/AAC a WAV mono 16 kHz con FFmpeg.
- Validación por contenido, no por extensión.
- Archivos vacíos, corruptos, demasiado grandes y demasiado largos.
- Silencio digital y respuesta `sin_voz` antes de cargar Whisper.
- Errores de FFmpeg y del modelo.
- Limpieza de archivos temporales después de éxito y de error.
- Endpoint completo con un transcriptor falso (sin descargar modelos).
- Carga, prioridades, presupuesto y ampliación del glosario; uso de prompt y
  `hotwords` solo en español; fallback ante un glosario inválido.

Resultado de referencia en Windows 11, Python 3.12.14 y FFmpeg 9.1:

```text
38 passed in 14.74s
```

La suite no descarga modelos de Whisper: usa un doble de prueba para que CI sea
rápido y determinista. La plantilla de integración continua está en
[`ci/tests.yml`](ci/tests.yml); cópiala a `.github/workflows/tests.yml` para
activarla en GitHub. La prueba real de extremo a extremo se documenta en
[`docs/Informe-procesamiento.pdf`](docs/Informe-procesamiento.pdf) y su salida
queda en [`docs/evidencia-e2e.json`](docs/evidencia-e2e.json).

### Resultado de la prueba real de extremo a extremo

Se generó un audio sintético en español (voz de Windows, sin datos de pacientes)
con terminología de mamografía, se codificó como **OGG/Opus** y se envió por HTTP
al endpoint real. Entorno: Windows 11, Python 3.12.14, FFmpeg 9.1,
faster-whisper 1.2.1, CTranslate2 4.9.2, modelo `small` en CPU.

| Métrica | Resultado |
|---|---:|
| Duración del audio | 32,51 s |
| Tiempo de procesamiento de la API | 22,03 s |
| Tiempo total de la solicitud E2E | 22,09 s |
| Idioma detectado / probabilidad | `es` / 1,00 |
| Palabras de referencia | 61 |
| WER literal | 3,28 % |
| WER con equivalencias de formato | 0,00 % |

Con el glosario, la transcripción fue fiel en todo el contenido clínico. Las
únicas diferencias fueron de formato: minúsculas al inicio, coma en lugar de punto
y `BI-RADS cuatro B` → `BI-RADS 4B`. El WER literal incluye ese cambio de formato;
el WER normalizado lo considera equivalente y queda en 0,00 %.

Transcripción obtenida:

> paciente de cincuenta y cuatro años, se realiza mamografía bilateral de
> cribado, se observa un nódulo en el cuadrante superior externo de la mama
> derecha, con microcalcificaciones agrupadas y distorsión arquitectural. El
> estudio se clasifica como BI-RADS 4B, se recomienda biopsia estereotáctica y
> correlación con ecografía mamaria. Los receptores de estrógeno y progesterona
> están pendientes, al igual que HER2.

Este resultado ilustra el efecto del glosario: en la prueba previa, sin él,
`HER2` se transcribió como `ER2`; con el glosario fijo salió correcto. No es una
garantía: el glosario sesga el reconocimiento y debe validarse con audios reales.
Para un uso asistencial, revisa siempre siglas y valores críticos.

Además, la interfaz se probó con Playwright + Microsoft Edge: carga del OGG,
transcripción, copia al portapapeles y descarga `.txt` funcionaron sin errores de
consola ni de página. La segunda captura muestra el estado real con el resultado
y el botón de descarga ya ejecutado.

### Prueba E2E reproducible

El script incluido usa el audio sintético de `samples/` y el modelo configurado:

```bash
python scripts/e2e_transcribe.py samples/consulta-mamografia.ogg
```

La primera ejecución descarga el modelo. El resultado se imprime y se guarda en
`docs/evidencia-e2e.json`.

## Privacidad y seguridad

- **Procesamiento local:** el audio no se envía a OpenAI ni a otro servicio. La
  única llamada externa es la descarga del modelo desde Hugging Face la primera
  vez (si no está en caché).
- **Validación real:** FFprobe inspecciona el contenido; el nombre y el MIME no
  se usan como prueba de legitimidad.
- **Límites:** tamaño máximo, duración máxima, timeouts de FFmpeg/FFprobe y
  lectura por bloques.
- **Temporales:** cada petición usa un `TemporaryDirectory`; el archivo original
  y el WAV se eliminan en el `finally`, también si hay error.
- **Sin persistencia:** no hay base de datos, historial ni autenticación.
- **Cabeceras:** CSP, `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`, `Permissions-Policy` y `Cross-Origin-Opener-Policy`.
- **Un proceso de inferencia a la vez** para evitar agotar RAM/CPU.
- **No exponer a Internet sin protección:** al no tener autenticación ni rate
  limiting, para uso real en red se debe poner detrás de un reverse proxy con
  TLS, autenticación, control de acceso y límites de peticiones.

### Sobre datos clínicos

El proyecto no implementa cifrado en reposo, auditoría, control de accesos ni
cumplimiento HIPAA/FERPA/GDPR. Si se van a procesar datos identificables de
pacientes, es imprescindible un despliegue con controles adicionales y una
evaluación legal. Para pruebas, usa únicamente audios sintéticos o anonimizados.

## Limitaciones conocidas

Estas limitaciones son relevantes para el vocabulario de mamografía:

1. **El glosario no es un diccionario.** Whisper puede ignorar términos poco
   frecuentes o escribirlos de forma fonética. El glosario reduce esos fallos,
   pero no los elimina. Ejemplos posibles: `BI-RADS 4A` → `birads cuatro A` o
   `BI-RADS 4 a`; `HER2` → `her dos`; `tamoxifeno` → `tamoxifén`; `letrozol` →
   `letrosol`.
2. **Siglas y abreviaturas.** `BI-RADS`, `HER2`, `RE`, `RP`, `CDIS`, `MHO` o
   `CC` pueden desarrollarse o separarse de forma inconsistente.
3. **Números, unidades y rangos.** Medidas en milímetros, porcentajes,
   categorías `4A/4B/4C` y fechas pueden variar en formato.
4. **Nombres de fármacos y anatomía poco frecuentes** tienen más riesgo,
   especialmente con `small` o `base`. Para mayor fidelidad usa `medium` o
   `large-v3` y revisa siempre el texto.
5. **Audio ruidoso o comprimido.** WhatsApp recomprime y puede reducir la
   calidad; el habla solapada, la música o el ruido de fondo aumentan errores y
   falsos positivos.
6. **VAD.** El filtro de actividad de voz puede descartar voz muy baja o
   susurros; si ocurre, sube el volumen o desactiva el filtro en el código.
7. **Puntuación y párrafos.** Whisper añade puntuación aproximada; no conserva
   pausas, muletillas ni estructura de informe. No es un transcriptor literal
   para actas.
8. **Sin diarización.** No distingue quién habla; todo el texto es una sola voz.
9. **Prompt solo en español.** En otros idiomas o en `auto` no se aplica el
   vocabulario clínico español. Se puede añadir un prompt por idioma si se
   necesita.
10. **Modelo local y primera descarga.** Requiere Internet y espacio en disco la
    primera vez. En CPU, `small` puede tardar minutos según el audio.
11. **Límites de tamaño/duración.** Audios de más de 30 minutos o 100 MB se
    rechazan por defecto; se pueden ajustar, pero aumentan el consumo.
12. **Sin progreso real de inferencia.** La barra es indeterminada durante la
    transcripción; no se muestra el porcentaje interno de Whisper.
13. **No es una herramienta médica certificada.** La salida puede contener
    errores clínicamente relevantes y debe ser revisada por una persona.

## Mejoras futuras

- Postprocesado con un diccionario de correcciones (BI-RADS, HER2, fármacos).
- Glosario específico por idioma y edición del glosario desde la interfaz.
- Diarización (por ejemplo, `pyannote`) y marcas de hablante.
- Timestamps por palabra y editor de transcripción sincronizado con el audio.
- Cola de trabajos con progreso real vía SSE/WebSocket y cancelación.
- Chunking automático de audios largos con solape para superar el límite.
- Pruebas de precisión con un corpus validado de mamografía y cálculo de WER.
- Docker/Compose con FFmpeg y modelo predescargado.
- Autenticación, rate limiting, auditoría y cifrado para un despliegue clínico.
- Empaquetado del modelo y modo totalmente offline.

## Solución de problemas

| Síntoma | Causa probable | Solución |
|---|---|---|
| `ffmpeg_no_disponible` | FFmpeg no está en `PATH`. | Instálalo, define `FFMPEG_BINARY`/`FFPROBE_BINARY` y reinicia. |
| `modelo_no_disponible` | Sin Internet, disco lleno o nombre de modelo inválido. | Revisa la conexión, el espacio y `WHISPER_MODEL`. |
| `sin_voz` con audio audible | VAD demasiado agresivo o volumen bajo. | Sube el volumen, prueba otro modelo o desactiva `vad_filter` en `transcriber.py`. |
| `audio_invalido` | Archivo truncado o códec no soportado. | Reproduce el audio y reconviértelo a WAV/MP3 antes de subir. |
| La primera transcripción tarda mucho | Descarga y carga del modelo. | Espera la primera vez; usa `tiny`/`base` o `WHISPER_PRELOAD=true`. |
| Error al activar el venv en Windows | Política de ejecución. | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`. |
| Puerto 8000 ocupado | Otro proceso lo usa. | `--port 8001`. |
| GPU/CUDA falla | Falta CUDA/cuDNN o compute type incompatible. | Vuelve a `WHISPER_DEVICE=cpu` y `WHISPER_COMPUTE_TYPE=int8`. |

## GitHub

Repositorio **público**:
**<https://github.com/jcastle008-tkd/estudios-radiologicos>**.

Clonar:

```bash
git clone https://github.com/jcastle008-tkd/estudios-radiologicos.git
cd estudios-radiologicos
```

Inicialización y publicación desde cero:

```bash
git init
git add .
git commit -m "feat: Estudios Radiológicos, transcripción local de audios con Whisper y FFmpeg"
git branch -M main

# Crea el repositorio vacío en GitHub (sin README ni .gitignore),
# o usa: gh repo create jcastle008-tkd/estudios-radiologicos --public --source=. --remote=origin
git remote add origin https://github.com/jcastle008-tkd/estudios-radiologicos.git
git push -u origin main
```

Con GitHub CLI:

```bash
gh auth login
gh repo create jcastle008-tkd/estudios-radiologicos \
  --public --source=. --remote=origin --push
```

**Nunca** guardes un PAT, contraseña o `.env` en el repositorio. Usa
`gh auth login`, el Credential Manager de Git o un token con permisos mínimos y
caducidad. Si un token se ha compartido por un canal inseguro, revócalo.

Archivos que no deben subirse y ya están en `.gitignore`:

- `.venv/`
- `models/` (modelos descargados, gigas)
- `.env` y variantes
- `__pycache__/`, `.pytest_cache/`
- temporales y logs
- audios locales de prueba con datos reales

## Despliegue en Render

La demo pública está desplegada como servicio web de Render y conectada a este
repositorio:

- **URL fija:** <https://trans-im-diagnosticas.onrender.com>
- **Servicio:** `estudios-radiologicos` (web service, región Virginia, plan Free).
- **Repositorio y rama:** este repo, rama `main`.
- **Despliegue automático:** activado con `autoDeployTrigger: commit`; cada push a
  `main` construye y despliega una nueva versión sin pasos manuales.
- **Health check:** `/api/health`.
- **Runtime:** Python nativo de Render; FFmpeg y FFprobe ya están disponibles en
  la imagen.
- **Build command:** `pip install -r requirements.txt`.
- **Start command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.

Variables configuradas en Render para que el servicio quepa en el plan gratuito
(512 MB de RAM y 0,1 CPU):

| Variable | Valor | Motivo |
|---|---|---|
| `WHISPER_MODEL` | `base` | `small` agota la memoria del plan gratuito. |
| `WHISPER_COMPUTE_TYPE` | `int8` | Menor consumo de RAM. |
| `WHISPER_CPU_THREADS` | `1` | Ajuste al CPU disponible. |
| `WHISPER_BEAM_SIZE` | `1` | Reduce el tiempo de inferencia en el plan gratuito. |
| `WHISPER_PRELOAD` | `false` | Evita bloquear el arranque descargando el modelo. |
| `WHISPER_MODEL_DIR` | `models` | Caché local del modelo (no persistente). |
| `MAX_UPLOAD_MB` | `25` | Límite prudente para el plan gratuito. |
| `MAX_AUDIO_MINUTES` | `5` | Evita audios que puedan superar el tiempo razonable de respuesta. |
| `OMP_NUM_THREADS`, `MALLOC_ARENA_MAX` | `1`, `2` | Limitan el uso de CPU/RAM. |

Notas del plan gratuito:

- La instancia **se duerme tras 15 minutos de inactividad**; la primera petición
  posterior puede tardar alrededor de un minuto en despertar y descargar/cargar el
  modelo.
- Con `base` la precisión es menor que con `small`: en la prueba pública
  `BI-RADS` se transcribió como `VirADS4B` y «cincuenta y cuatro» como «50 y 4»;
  el glosario sí permitió conservar `HER2` y el resto del vocabulario. Para uso
  real se recomienda `small` o superior en un plan con al menos 2 GB de RAM o en
  un servidor propio.
- El plan gratuito no incluye disco persistente. El modelo se descarga de nuevo
  cuando la instancia se recrea.

Comprobación rápida tras un despliegue:

```bash
curl https://trans-im-diagnosticas.onrender.com/api/health
```

## Documentación adicional

- [`docs/Informe-procesamiento.docx`](docs/Informe-procesamiento.docx): informe
  detallado del proyecto, arquitectura, pruebas y resultado del procesamiento.
- [`docs/Informe-procesamiento.pdf`](docs/Informe-procesamiento.pdf): misma
  versión en PDF.
- [`docs/evidencia-e2e.json`](docs/evidencia-e2e.json): salida JSON de la
  transcripción real del audio de ejemplo.

## Licencia

MIT. Consulta [`LICENSE`](LICENSE).
