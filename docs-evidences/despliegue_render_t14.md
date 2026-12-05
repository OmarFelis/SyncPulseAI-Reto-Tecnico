# T‑14 · Desplegar SyncPulse en Render

Esta tarea termina cuando el frontend público funciona en incógnito, el simulador termina un escenario, el Radar permite resolver un impacto y un bloqueo real llega por Gmail desde n8n. La preparación de la grabación va después de esa prueba.

## 1. Preparar Atlas y publicar el código

Usa el repositorio de **SyncPulseAI** para los servicios de Render. El repositorio **Portafolio** se utiliza para probar la ingesta de GitHub. Publica en la rama que conectarás a Render los cambios de la API, Flutter y los flujos de n8n. Conserva el PEM y las claves en tus entornos privados.

Puedes publicar la preparación en una rama dedicada y seleccionar esa misma rama para ambos servicios enlazados al repo. Revisa el estado antes de agregar los archivos.

~~~bash
cd "$HOME/Escritorio/Proyectos/SyncPulseAI Reto Tecnico"
git status --short
git switch -c codex/t14-render
git add .env.example README.md backend frontend docs-evidences n8n-workflows/README.md
git diff --cached --stat
git commit -m "Prepara el despliegue de SyncPulse en Render"
git push -u origin codex/t14-render
~~~

Desde tu equipo, prepara la base aislada en Atlas. El comando pide un buzón de prueba para Sofía y espera que el índice vectorial quede en READY.

~~~bash
cd "$HOME/Escritorio/Proyectos/SyncPulseAI Reto Tecnico/backend"
../.venv/bin/python -m scripts.manual_e2e prepare syncpulse_manual_demo \
  --repo OmarFelis/Portafolio
~~~

Si el usuario X.509 de Atlas tiene permisos por base, habilita el acceso de preparación y uso en **syncpulse_manual_demo**. El proceso que ejecuta la API necesita leer y escribir allí. Para preparar la base se requieren también permisos para crear los índices.

## 2. Crear la API en Render

Abre **New → Web Service**, conecta el repo de SyncPulseAI y elige la rama que publicaste. Estos valores son relativos al directorio raíz del servicio. [Primer despliegue en Render](https://render.com/docs/your-first-deploy) · [Monorepos](https://render.com/docs/monorepo-support)

| Campo | Valor |
| --- | --- |
| Name | **syncpulse-api** o un nombre disponible |
| Runtime | **Docker** |
| Root Directory | **backend** |
| Dockerfile Path | **./Dockerfile** |
| Docker Build Context | **.** |
| Health Check Path | **/api/v1/system/health** |

En **Secret Files**, agrega **atlas.pem**. Construye la **MONGODB_URI** de Render con la URI X.509 validada y reemplaza solamente la ruta del PEM por **/etc/secrets/atlas.pem**. Si ocupas codificarla en la URI, el valor es **%2Fetc%2Fsecrets%2Fatlas.pem**. En Atlas, agrega los rangos de salida de la API de Render, visibles en **Connect → Outbound** del servicio. Si el primer deploy queda esperando salud, guarda el archivo y el acceso de red y vuelve a desplegar. [Archivos secretos en Docker](https://render.com/docs/docker-secrets#accessing-secret-files-at-runtime) · [Rangos de salida](https://render.com/docs/outbound-ip-addresses)

| Variable | Valor |
| --- | --- |
| MONGODB_URI | URI Atlas con el PEM de Render |
| MONGODB_DB_NAME | **syncpulse_manual_demo** |
| ENABLE_DEMO_AUTH | **true** |
| ENABLE_API_DOCS | **false** |
| DEMO_ACCESS_CODE | Código aleatorio reservado para la demo |
| JWT_SECRET_KEY | Secreto aleatorio de al menos 32 bytes |
| N8N_INTEGRATION_SECRET | Otro secreto aleatorio. Se reutiliza en la credencial Header Auth de n8n. |
| LLM_BASE_URL | **https://api.groq.com/openai/v1** |
| LLM_API_KEY | Tu clave de Groq |
| LLM_MODEL_EXTRACTOR | **openai/gpt-oss-20b** |
| LLM_MODEL_JUDGE | **openai/gpt-oss-20b** |
| LLM_TIMEOUT_SECONDS | **60** |
| EMBEDDING_BASE_URL | **https://api.jina.ai/v1** |
| EMBEDDING_API_KEY | Tu clave de Jina |
| EMBEDDING_MODEL | **jina-embeddings-v3** |
| EMBEDDING_DIMENSIONS | **1024** |

Despliega y abre **/api/v1/system/health** en la URL que Render asigne a la API. Debe responder con **status=ok** y **mongodb=ok**. Los ajustes de CORS y despacho se completan cuando estén asignadas las otras dos URLs.

## 3. Publicar Flutter Web

En Render, abre **New → Static Site** con el mismo repo y rama. Deja **Root Directory** vacío. [Static Sites en Render](https://render.com/docs/static-sites)

| Campo | Valor |
| --- | --- |
| Build Command | **bash frontend/build_render.sh** |
| Publish Directory | **frontend/build/web** |
| PUBLIC_API_BASE_URL | URL pública de la API, incluyendo **/api/v1** |

Al obtener la URL pública del frontend, configura en la API **CORS_ALLOWED_ORIGINS** y **SYNCPULSE_WEB_URL** con ese origen HTTPS, sin barra final. El primero habilita las peticiones del navegador. El segundo genera el enlace **Abrir impacto** de Gmail.

## 4. Publicar n8n con persistencia

Crea n8n como **Web Service** desde la imagen oficial **docker.n8n.io/n8nio/n8n**. Usa la versión estable que ya probaste en T‑10. Elige **disco persistente en /home/node** para almacenar la base SQLite y las credenciales, o configura un **Postgres** persistente con la guía de Render. El disco requiere un plan de pago. Los recursos gratuitos de Render tienen suspensión por inactividad y el Postgres gratuito tiene fecha de expiración. [Desplegar n8n en Render](https://render.com/docs/deploy-n8n) · [Límites gratuitos](https://render.com/docs/free)

Configura **PORT=5678** y el health check **/healthz/readiness**. Cuando tengas su URL pública, completa estas variables desde el panel de n8n en Render.

| Variable | Valor |
| --- | --- |
| N8N_EDITOR_BASE_URL | Origen público de n8n |
| N8N_WEBHOOK_URL | URL pública de n8n. Usa **WEBHOOK_URL** si tu versión de n8n usa ese nombre. |
| N8N_PROXY_HOPS | **1** |
| N8N_ENCRYPTION_KEY | Clave aleatoria estable reservada a n8n |
| N8N_RUNNERS_MODE | **internal**, como en la instancia de T‑10 |
| N8N_BLOCK_ENV_ACCESS_IN_NODE | **false**, para las referencias a variables de los flujos de T‑10 |
| NODE_FUNCTION_ALLOW_BUILTIN | **crypto** |
| SYNCPULSE_API_BASE_URL | Origen HTTPS de la API, sin **/api/v1** |
| SYNCPULSE_PROJECT_ID | **corepay** |
| SYNCPULSE_GITHUB_PROJECT_ID | **corepay** |
| SYNCPULSE_DRIVE_FOLDER_ID | ID de la carpeta de Drive para las pruebas desplegadas |
| SYNCPULSE_GITHUB_REPOS | **OmarFelis/Portafolio** o el repo usado al preparar Atlas |
| SYNCPULSE_GITHUB_WEBHOOK_SECRET | Secreto del webhook de ese repo de prueba |

Crea la cuenta de propietario, importa los tres flujos de T‑10 y asigna las credenciales otra vez en esta instancia. Agrega en Google Cloud las URLs de retorno HTTPS que muestra n8n para Drive y Gmail. Publica los tres flujos. En el repo de GitHub de prueba, configura **Pushes** con JSON y la URL pública **/webhook/syncpulse/github** de n8n. Usa el secreto de webhook de la tabla. [Flujos y credenciales de T‑10](../n8n-workflows/README.md) · [URL pública de webhooks](https://docs.n8n.io/deploy/host-n8n/configure-n8n/basic-configuration/configuration-examples/configure-webhook-urls-with-reverse-proxy.md)

Completa en Render las dos variables de la API que habilitan el despacho. Guarda y despliega la API.

| Variable | Valor |
| --- | --- |
| N8N_EXTERNAL_PROJECTS | **corepay** |
| N8N_OUTBOUND_WEBHOOK_URL | Origen HTTPS de n8n más **/webhook/syncpulse/critical** |

## 5. Validar la T‑14 desde tu equipo

Reemplaza los tres hosts de ejemplo por los reales de Render. El verificador pedirá el código de acceso y comprobará los servicios, CORS, los dos roles y el gateway. El comando solo consulta los servicios y solicita sesiones de demostración.

~~~bash
cd "$HOME/Escritorio/Proyectos/SyncPulseAI Reto Tecnico/backend"
../.venv/bin/python -m scripts.verify_t14 \
  --api https://tu-api.onrender.com \
  --frontend https://tu-frontend.onrender.com \
  --n8n https://tu-n8n.onrender.com
~~~

Luego completa la prueba de aceptación desde el navegador.

1. Abre el frontend HTTPS en incógnito, ingresa el código y ejecuta **Simular → Escenario 1**. Comprueba la telemetría y resuelve un impacto en el Radar.
2. Sube una [transcripción de checkout](Transcripcion%20CorePay%20-%20Checkout.txt) nueva a la carpeta de Drive de prueba. Comprueba en Auditoría la ausencia de Sofía y, en su buzón, la recepción del aviso del punto ciego. El nodo **Confirmar envío** y la bandeja de Sofía deben confirmar el despacho. Abre el enlace del mensaje y comprueba que navega al Inspector.
3. Revisa la consola y la pestaña **Red** de la ejecución en incógnito. Guarda la URL pública, el ID de la simulación, el ID de Gmail y una captura del cierre como evidencia. El simulador muestra avisos internos y el caso de Drive comprueba el correo real.

Con la T‑14 validada, continúa con la [preparación de la grabación](demo_desplegada.md#grabación-en-vivo).
