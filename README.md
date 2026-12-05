# SyncPulse AI

MVP de un radar de alineación y dependencias para equipos de ingeniería remotos.

## Especificación y seguimiento

1. [Especificación del producto](docs-evidences/fase_1_specify_especificaciones_de_producto.md)
2. [Arquitectura y contratos](docs-evidences/fase_2_plan_planificaci_n_t_cnica_y_arquitectura.md)
3. [Plan de 96 horas y criterios de verificación](docs-evidences/fase_3_tasks_desglose_operativo_de_tareas_96h.md)

`backend/` contiene FastAPI y los scripts de inicialización. `frontend/` contiene el cliente Flutter Web. `n8n-workflows/` es el destino de las exportaciones de T-10. Los archivos de [diseño y prototipos](docs-evidences/ui-designs/) viven con las evidencias del proyecto.

## Ejecutar la base local

Desde la raíz, con Python 3.11 o posterior:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
cd backend
../.venv/bin/python -m uvicorn app.main:app --reload
```

El esquema OpenAPI y Swagger se habilitan para desarrollo con `ENABLE_API_DOCS=true`. Para el backend en Docker, construye la imagen con `docker build -t syncpulse-api backend` e inyecta la configuración con `--env-file .env`. Si usas X.509, monta el PEM en modo de solo lectura en la ruta que indica la URI.

Desde `frontend/`, con Flutter 3.50 o posterior:

```bash
flutter pub get
flutter run -d chrome --web-hostname localhost --web-port 8080
```

## Aplicar y verificar los índices de Atlas

En la raíz, copia `.env.example` a `.env` y completa `MONGODB_URI` y `MONGODB_DB_NAME` con el clúster de desarrollo y una cuenta con permisos para crear índices. Configura en Atlas el acceso desde la red donde ejecutarás el script.

Si usas autenticación X.509, conserva `authSource=%24external` y `authMechanism=MONGODB-X509` en la URI. Agrega `tlsCertificateKeyFile` con la ruta absoluta del PEM codificada como parámetro de URI. [Configuración X.509 en PyMongo](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/security/authentication/x509/)

```bash
cd backend
../.venv/bin/python -m scripts.init_indexes --verify
```

El comando aplica los índices B-Tree, confirma que MongoDB rechaza dos eventos con la misma clave de idempotencia y espera a que `idx_vector_knowledge` esté `READY` y disponible para consultas. Puedes volver a ejecutarlo con la misma definición. Si Atlas tarda más de tres minutos, amplía la espera con `--timeout`.

## Cargar y validar CorePay (T-03)

Usa el `.env` de la raíz con la URI X.509 de T-02 y `MONGODB_DB_NAME=syncpulse_dev`. En ese archivo configura `JWT_SECRET_KEY` y `N8N_INTEGRATION_SECRET` con valores distintos. Puedes generar ambos valores localmente con este comando y copiarlos al `.env`.

```bash
python3 -c 'import secrets; print("JWT_SECRET_KEY=" + secrets.token_urlsafe(48)); print("N8N_INTEGRATION_SECRET=" + secrets.token_urlsafe(48))'
```

Desde la raíz, instala las dependencias en el entorno Python del proyecto y carga la semilla de desarrollo. Si aún no tienes `.venv`, créalo con `python3 -m venv .venv`.

```bash
.venv/bin/python -m pip install -r backend/requirements.txt
cd backend
../.venv/bin/python -m scripts.seed_corepay
```

Si tu instalación de Python carece de `ensurepip`, puedes preparar `.venv` con el paquete ejecutable de pip y luego ejecutar el bloque anterior.

```bash
python3 -m venv --without-pip .venv
curl -fsSLo /tmp/syncpulse-pip.pyz https://bootstrap.pypa.io/pip/pip.pyz
.venv/bin/python /tmp/syncpulse-pip.pyz install pip
```

La semilla inserta el documento `corepay` en `syncpulse_dev.projects_topology`. Una segunda ejecución conserva el documento existente. En DbGate puedes filtrar la colección por `{"slug":"corepay"}` para ver los cuatro integrantes y sus módulos.

Desde `backend/`, arranca la API con los modos de demo y documentación habilitados para esta sesión local.

```bash
ENABLE_DEMO_AUTH=true ENABLE_API_DOCS=true ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Con la API en ejecución, abre una segunda terminal en `backend/` y ejecuta la verificación.

```bash
../.venv/bin/python -m scripts.verify_t03
```

El resultado esperado es `T-03 validada.` El verificador revisa el ping de MongoDB, las sesiones HS256 de Elena y Sofía, el acceso a la topología de CorePay, los rechazos `401` y `403`, y la autenticación de n8n. En `http://127.0.0.1:8000/docs`, **Authorize** muestra `BearerJWT` e `IntegrationSecret`.

## Probar el gateway de IA (T-04)

Desde `backend/`, instala la dependencia HTTP y ejecuta las pruebas unitarias. Las pruebas simulan los proveedores para comprobar la recuperación tras una respuesta inválida, el límite de intentos y la validación de vectores.

```bash
../.venv/bin/python -m pip install -r requirements.txt
../.venv/bin/python -m unittest discover -s tests -p 'test_ai_gateway.py' -v
```

### Ollama local

Si Ollama aún no está en marcha, inicia `ollama serve` en una terminal aparte. Descarga los dos modelos. [Compatibilidad OpenAI de Ollama](https://docs.ollama.com/api/openai-compatibility)

```bash
ollama pull qwen2.5:7b
ollama pull bge-m3
```

En el `.env` de la raíz ajusta solo las variables de IA. Conserva la configuración de Atlas y los secretos de T-03.

```dotenv
LLM_BASE_URL=http://127.0.0.1:11434/v1
LLM_API_KEY=
LLM_MODEL_EXTRACTOR=qwen2.5:7b
LLM_MODEL_JUDGE=qwen2.5:7b
LLM_TIMEOUT_SECONDS=120
EMBEDDING_BASE_URL=http://127.0.0.1:11434/v1
EMBEDDING_API_KEY=
EMBEDDING_MODEL=bge-m3
EMBEDDING_DIMENSIONS=1024
```

### Groq y Jina en remoto

Tras validar Ollama, cambia esas mismas variables y coloca tus claves en el `.env` local. [Groq GPT-OSS 20B](https://console.groq.com/docs/model/openai/gpt-oss-20b) · [Jina Embeddings v3](https://jina.ai/en-US/models/jina-embeddings-v3/)

```dotenv
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=TU_CLAVE_GROQ
LLM_MODEL_EXTRACTOR=openai/gpt-oss-20b
LLM_MODEL_JUDGE=openai/gpt-oss-20b
LLM_TIMEOUT_SECONDS=60
EMBEDDING_BASE_URL=https://api.jina.ai/v1
EMBEDDING_API_KEY=TU_CLAVE_JINA
EMBEDDING_MODEL=jina-embeddings-v3
EMBEDDING_DIMENSIONS=1024
```

### Verificación para ambos perfiles

Reinicia la API después de cada cambio del `.env`. Desde `backend/`, deja la API abierta en una terminal y ejecuta el segundo bloque en otra terminal, también desde `backend/`.

```bash
ENABLE_DEMO_AUTH=true ENABLE_API_DOCS=true ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```bash
../.venv/bin/python -m scripts.verify_t04 --check-api
```

Cada perfil debe validar el JSON de ambos roles, devolver un vector de 1024 dimensiones y comprobar HTTP `401` sin JWT y `200` con JWT en `GET /api/v1/system/ai-status`. El verificador usa texto ficticio y mantiene intactos los datos en Atlas. Cuando un modelo configurado falta o el proveedor falla, el endpoint devuelve `503`.

Si `ai-status` devuelve `404` en la comprobación sin JWT, detén el Uvicorn anterior con `Ctrl+C` y vuelve a iniciarlo desde `backend/` para cargar la ruta nueva. Puedes seguir usando la configuración local de Ollama con las dos claves de IA vacías hasta que tengas las claves del perfil remoto.

## Validar la ingesta (T-05)

Usa el `.env` de desarrollo de T-03/T-04. Las pruebas unitarias comprueban la clasificación de archivos, el recorte a 150 líneas y la resolución de identidades y módulos. Desde `backend/`:

```bash
../.venv/bin/python -m unittest discover -s tests -p 'test_preprocessing.py' -v
../.venv/bin/python -m unittest discover -s tests -p 'test_ingest_persistence.py' -v
```

Reinicia Uvicorn desde `backend/` para activar las rutas de ingesta y usa otra terminal para el verificador.

```bash
ENABLE_DEMO_AUTH=true ENABLE_API_DOCS=true ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```bash
../.venv/bin/python -m scripts.verify_t05
```

El verificador comprueba `401` sin credencial, `202` con el secreto de integración, `IGNORED_NOISE` para `README.md` y `pubspec.lock`, un único documento en Atlas tras dos envíos concurrentes y el preprocesamiento de una reunión y un cambio de código. Deja los eventos ficticios en `syncpulse_dev.raw_events` con claves que empiezan por `t05-check-`. El resultado esperado es `T-05 validada.`

La salida muestra dos tiempos en milisegundos. El prefiltro de ruido debe tardar menos de 20 ms. La aceptación HTTP debe tardar menos de 300 ms e incluye el viaje a Atlas. Los eventos relevantes deben permanecer en `QUEUED` con `preprocessed_at` poblado antes de T-06.

La API prepara las conexiones a Atlas y precarga proyectos al iniciar. Las comprobaciones positivas de proyecto caducan en 60 segundos. Cada `202` incluye `Server-Timing` con `project` y `atlas_write` para distinguir la consulta de proyecto de la escritura idempotente. Espera el mensaje `Application startup complete` al reiniciar Uvicorn antes de volver a medir.

## Validar los extractores (T-06)

Usa el `.env` con Atlas `syncpulse_dev`, Groq y Jina que validaste en T-04. Las pruebas unitarias comprueban citas, resolución de ausencias, puntaje, evidencia de GitHub y la reserva de extracción. Desde `backend/`:

```bash
../.venv/bin/python -m unittest discover -s tests -p 'test_extraction.py' -v
```

Reinicia Uvicorn para cargar el pipeline y espera a que termine el arranque.

```bash
ENABLE_DEMO_AUTH=true ENABLE_API_DOCS=true ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

En otra terminal, también desde `backend/`, ejecuta el verificador.

```bash
../.venv/bin/python -m scripts.verify_t06
```

La prueba inyecta una transcripción ficticia sin Sofía y un diff que cambia el contrato de `payments-api`. Busca en Atlas una auditoría con el puntaje calculado, un `GOVERNANCE_GAP` abierto para Sofía, átomos de ambos orígenes con citas literales y vectores de 1024 dimensiones. Comprueba que reenviar la reunión conserva el mismo ID y una sola auditoría y alerta. Los datos de prueba usan el prefijo `t06-check-` y la salida muestra sus identificadores. El resultado esperado es `T-06 validada.`

`CROSSING` indica que la extracción quedó publicada y `COMPLETED` confirma que el juez terminó el cruce. Si necesitas esperar más de 120 segundos por evento, usa `scripts.verify_t06 --timeout 240`. Para un evento fallido, el verificador muestra su ID y `error_code`.

## Validar el cruce forense (T-07)

Usa el mismo `.env` que validaste con Atlas `syncpulse_dev`, Groq y Jina. Desde `backend/`, ejecuta las pruebas unitarias y reinicia la API.

```bash
../.venv/bin/python -m unittest discover -s tests -p 'test_crossing.py' -v
ENABLE_DEMO_AUTH=true ENABLE_API_DOCS=true ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

En otra terminal, desde `backend/`, ejecuta la prueba de integración.

```bash
../.venv/bin/python -m scripts.verify_t07
```

El verificador crea un acuerdo de `payments-api`, dos commits distintos que lo contradicen y un acuerdo posterior que lo reemplaza. Comprueba un único `SPEC_CODE_DRIFT` abierto con `occurrence_count=2`, dos citas verificadas y una transición del átomo anterior a `SUPERSEDED`. También vuelve a enviar el segundo commit para comprobar que conservar el mismo ID mantiene el contador. Los datos de prueba usan el prefijo `t07-check-`. La última línea esperada es `T-07 validada.`

El juez solicita JSON con esquema estricto cuando usa GPT-OSS en Groq. Si aparece `CROSS_JUDGE_ERROR`, el verificador muestra el detalle HTTP o de validación. El gateway reintenta temporalmente los `429` según `Retry-After`. Puedes ampliar la espera por evento con `scripts.verify_t07 --timeout 240`. Cada ejecución crea nuevos eventos de prueba. [Salidas estructuradas de Groq](https://console.groq.com/docs/structured-outputs) · [Límites de Groq](https://console.groq.com/docs/rate-limits)

Si el evento terminó y falta la alerta esperada, el verificador imprime su diagnóstico con los átomos, los acuerdos recuperados, los veredictos y las causas de descarte disponibles. Para inspeccionar un evento anterior sin reenviarlo, usa `scripts.verify_t07 --inspect EVENT_ID`.

El verificador consulta `GET /api/v1/ingest/events/{event_id}` para esperar a que cada evento aceptado termine. El intervalo empieza en 1 segundo y aumenta hasta 4 segundos. La comparación de acuerdos del mismo módulo se evalúa por separado, con el contexto de la transcripción, para distinguir el reemplazo de un contraste entre acuerdo y código.

El cruce prioriza campos de contrato identificados en la evidencia y descarta desvíos o reemplazos cuando ambos lados nombran campos distintos. El verificador busca el desvío por `agreement_ref_id` y comprueba en `evidence_timeline` que la evidencia pertenece a los commits de esa corrida.

## Validar las consultas y el cierre de dependencias (T-08)

Desde `backend/`, ejecuta las pruebas unitarias y reinicia la API con el `.env` de desarrollo.

```bash
../.venv/bin/python -m unittest discover -s tests -p 'test_project_views.py' -v
ENABLE_DEMO_AUTH=true ENABLE_API_DOCS=true ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

En otra terminal, desde `backend/`, ejecuta la verificación en Atlas.

```bash
../.venv/bin/python -m scripts.verify_t08
```

El verificador crea un proyecto de prueba `t08-check-…` con una copia de la topología inicial de CorePay. Comprueba las consultas y los permisos, cierra un bloqueo y verifica que el nodo cambie de rojo a verde. Después comprueba que la firma admite evidencia nueva y que el índice rechaza un segundo impacto activo. Los documentos quedan en Atlas para inspección. La última línea esperada es `T-08 validada.`

Si quieres incorporar a la bandeja los impactos de CorePay generados antes de T-08, puedes cargarlos como leídos. Repetir el comando conserva las notificaciones que ya existen.

```bash
../.venv/bin/python -m scripts.backfill_notifications --project corepay
```

## Validar el simulador (T-09)

Desde `backend/`, ejecuta las pruebas unitarias y reinicia Uvicorn con el `.env` de desarrollo.

```bash
../.venv/bin/python -m unittest discover -s tests -p 'test_extraction.py' -v
../.venv/bin/python -m unittest discover -s tests -p 'test_crossing.py' -v
../.venv/bin/python -m unittest discover -s tests -p 'test_simulation.py' -v
ENABLE_DEMO_AUTH=true ENABLE_API_DOCS=true ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

En otra terminal, desde `backend/`, valida los tres escenarios en Atlas.

```bash
../.venv/bin/python -m scripts.verify_t09 --timeout 240
```

El verificador copia la topología de CorePay a un proyecto de prueba `t09-check-…`. Mide la demora de aceptación HTTP, comprueba las marcas de tiempo y las métricas de cada evento, y valida las alertas y el reemplazo del acuerdo en Atlas. Ejecuta el último escenario con `reset_before=true` para comprobar que la limpieza conserva los datos ajenos al simulador. La última línea esperada es `T-09 validada.`

## Validar n8n y el correo de bloqueos críticos (T-10)

Importa los tres flujos en n8n y asigna las credenciales de GitHub, Drive, Gmail e integración. El verificador de Atlas confirma el callback de Gmail y el estado `SENT`. [Configuración y comandos de T-10](n8n-workflows/README.md)
