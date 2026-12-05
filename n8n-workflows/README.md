# Configurar y validar T‑10

Los [flujos GH-Ingest](GH-Ingest.json), [Conv-Ingest](Conv-Ingest.json) y [Critical-Dispatch](Critical-Dispatch.json) se importan en n8n. Las exportaciones requieren asignar las credenciales de tu instancia antes de publicarlas.

## n8n local en Linux

Si ya tienes n8n, configura las variables en su proceso. Para una instancia local nueva con Docker y almacenamiento persistente, crea un archivo de entorno privado.

```bash
install -d -m 700 "$HOME/.config/syncpulse"
umask 077
nano "$HOME/.config/syncpulse/n8n.env"
```

```dotenv
N8N_HOST=localhost
N8N_LISTEN_ADDRESS=127.0.0.1
N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS=true
N8N_RUNNERS_MODE=internal
N8N_BLOCK_ENV_ACCESS_IN_NODE=false
NODE_FUNCTION_ALLOW_BUILTIN=crypto
SYNCPULSE_API_BASE_URL=http://127.0.0.1:8000
SYNCPULSE_PROJECT_ID=corepay
SYNCPULSE_DRIVE_FOLDER_ID=ID_DE_TU_CARPETA_DE_PRUEBA
SYNCPULSE_GITHUB_REPOS=TU_ORG/TU_REPO_DE_PRUEBA
SYNCPULSE_GITHUB_WEBHOOK_SECRET=SECRETO_DEL_WEBHOOK_GITHUB
```

Usa esta configuración de desarrollo con editores de confianza en n8n. Los tokens de GitHub y Google se configuran como credenciales en n8n, y el secreto de integración se configura en la credencial Header Auth. [Acceso a variables de n8n](https://docs.n8n.io/hosting/configuration/environment-variables/security/) · [Módulos en Code](https://docs.n8n.io/hosting/configuration/configuration-examples/modules-in-code-node/)

```bash
docker volume create syncpulse_n8n_data
docker run -d --name syncpulse-n8n --network host \
  --env-file "$HOME/.config/syncpulse/n8n.env" \
  -v syncpulse_n8n_data:/home/node/.n8n \
  docker.n8n.io/n8nio/n8n
```

Abre [n8n local](http://localhost:5678), importa los tres JSON y asigna las credenciales siguientes. Los nodos de una misma fila pueden compartir credencial.

| Nodos | Credencial |
| --- | --- |
| **Entregar eventos GitHub**, **Entregar conversación**, **Webhook crítico**, **Reservar envío**, **Confirmar envío**, **Registrar fallo** | Header Auth con **Name** `X-Integration-Secret` y **Value** igual a `N8N_INTEGRATION_SECRET` del backend. |
| **Consultar patches** | Header Auth con **Name** `Authorization` y **Value** `Bearer <TOKEN>`. Usa acceso de lectura a Contents y Pull requests del repo de prueba. |
| **Carpeta Drive** y **Descargar texto Drive** | Google Drive OAuth2 de una cuenta con acceso a la carpeta de prueba. |
| **Correos Gmail** y **Enviar Gmail** | Gmail OAuth2 con permisos de lectura para la ingesta y de envío para el despacho. |

Usa la URL de redirección OAuth que muestra n8n al configurar cada credencial. En Gmail, crea la etiqueta `syncpulse-ingest` y configura un filtro para aplicarla a los correos de prueba nuevos. En Drive, usa una carpeta de prueba. Publica los flujos para habilitar las URLs de producción y los disparadores. [Credenciales de Google](https://docs.n8n.io/integrations/builtin/credentials/google/) · [Webhooks de n8n](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.webhook/)

## Configuración del backend

Agrega estas variables al `.env` de la raíz. Conserva el secreto de integración que ya usas y asígnalo también a la credencial de n8n. `t10-check` es un proyecto de prueba dedicado al envío.

```dotenv
N8N_OUTBOUND_WEBHOOK_URL=http://127.0.0.1:5678/webhook/syncpulse/critical
N8N_EXTERNAL_PROJECTS=t10-check
SYNCPULSE_APP_URL=http://127.0.0.1:8000/api/v1
```

En desarrollo, el enlace del correo puede apuntar al detalle autenticado de la API. Configura **SYNCPULSE_WEB_URL** con la URL de Flutter para que **Abrir impacto** abra el Inspector después de iniciar sesión. El trabajador procesa bloqueos críticos nuevos de proyectos Enterprise habilitados. Las simulaciones, advertencias y notificaciones históricas se quedan en la bandeja interna.

## Comprobar los tres flujos

1. Reinicia la API y ejecuta las pruebas unitarias desde el backend.

   ```bash
   cd "$HOME/Escritorio/Proyectos/SyncPulseAI Reto Tecnico/backend"
   ../.venv/bin/python -m unittest discover -s tests -p 'test_delivery.py' -v
   ENABLE_DEMO_AUTH=true ENABLE_API_DOCS=true ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

2. **GH-Ingest.** En un repo de prueba habilitado, configura un webhook GitHub con contenido `application/json`, el mismo secreto que `SYNCPULSE_GITHUB_WEBHOOK_SECRET` y los eventos **Pushes** y **Pull requests**. Si GitHub está fuera de tu red, usa una URL HTTPS que llegue a `/webhook/syncpulse/github` mediante tu túnel o proxy de desarrollo. Registra en la topología el repo y rutas del módulo que vas a probar. Abre un PR técnico o haz un push y copia el `event_id` de **Entregar eventos GitHub**. La aceptación devuelve `202` y Atlas guarda el patch. Puedes verificar el rechazo de una solicitud sin firma en el n8n local.

   ```bash
   curl -i -X POST http://localhost:5678/webhook/syncpulse/github \
     -H 'Content-Type: application/json' -d '{}'
   ```

   El código esperado para esa solicitud es `403`. GitHub firma los bytes originales del cuerpo y el flujo los verifica antes de consultar la API de GitHub. [Validación de entregas de GitHub](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries)

3. **Conv-Ingest.** Sube un Google Doc o un `.txt` con una transcripción a la carpeta configurada. Envía un correo de prueba que coincida con el filtro de Gmail. Copia los `event_id` de **Entregar conversación**. Los archivos de Drive se ingieren como `MEET` si el nombre empieza por «Transcripción» o «Transcript», y como `DRIVE` en los demás casos. Los correos se ingieren como `GMAIL`.

4. **Critical-Dispatch.** Desde otra terminal, ejecuta el verificador. Te pedirá el buzón donde puedes revisar un correo real. Puedes añadir los IDs que acabas de obtener para que valide también la ingesta en Atlas.

   ```bash
   cd "$HOME/Escritorio/Proyectos/SyncPulseAI Reto Tecnico/backend"
   ../.venv/bin/python -m scripts.verify_t10 --timeout 200
   ```

   ```bash
   ../.venv/bin/python -m scripts.verify_t10 --timeout 200 \
     --github-event-id ID_GITHUB --drive-event-id ID_DRIVE --gmail-event-id ID_GMAIL
   ```

   Ejecuta una de las dos variantes. El verificador espera `COMPLETED` en cada evento de ingesta indicado y reporta el código de error si el procesamiento falla. Después crea un bloqueo crítico y una advertencia en `t10-check`. Comprueba `SKIPPED_LOW_SEVERITY` para la advertencia y `SENT` con el ID de Gmail para el bloqueo. Con los tres IDs de ingesta completos imprime `T-10 validada.` Confirma también que el correo llegó al buzón. Un `202` del webhook de n8n indica recepción del trabajo. El estado `SENT` se escribe al recibir el callback de Gmail desde n8n.

### Repositorio de pruebas fuera de la topología de CorePay

Si el diagnóstico del evento devuelve `GITHUB_NO_MAPPED_PATCH`, usa un proyecto de Atlas de desarrollo dedicado a ese repo. El verificador puede crearlo con un módulo que abarca las rutas del repositorio.

```bash
../.venv/bin/python -m scripts.verify_t07 --inspect ID_GITHUB
../.venv/bin/python -m scripts.verify_t10 --prepare-github-project DUEÑO/REPO
```

La semilla crea `t10-github-check` y conserva los proyectos existentes. En una instancia nueva puedes configurar `SYNCPULSE_GITHUB_PROJECT_ID=t10-github-check` en el entorno de n8n antes de iniciar el contenedor. Si ya tienes el flujo publicado, cambia el campo `project` en el nodo **Eventos GitHub** a `'t10-github-check'` y vuelve a publicar. Reenvía el evento y copia su nuevo `event_id`. La clave de idempotencia incluye el proyecto, así que el mismo commit puede ingresar en el proyecto de prueba independiente.

### Reprocesar la extracción de GitHub

Si un evento de GitHub de `t10-github-check` falló por tamaño de solicitud o formato de salida JSON, el verificador puede volver a procesar ese documento y conservar el ID. La extracción solicita un esquema estricto en los modelos GPT-OSS compatibles de Groq y divide el diff por archivos o fragmentos si recibe `413` o si se agotan los reintentos de formato. Usa los proveedores del `.env` de desarrollo.

```bash
../.venv/bin/python -m scripts.verify_t10 --retry-github-extraction ID_GITHUB --timeout 200
```

El comando espera a que termine el pipeline antes de consultar el estado. `--timeout 200` fija el límite de esa consulta en 200 segundos (3 minutos y 20 segundos). El tiempo total del reproceso depende de la extracción y el cruce.
