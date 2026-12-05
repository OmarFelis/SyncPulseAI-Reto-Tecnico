# Prueba manual de CorePay antes del despliegue

## Caso de uso

Elena y Carlos acuerdan que `POST /checkout` debe devolver HTTP 422 cuando falte `manual_checkout_reference`. Sofía, responsable de `mobile-checkout`, está ausente. Tú subes la transcripción a Drive. SyncPulse debe auditar la reunión, abrir un punto ciego de gobernanza y enviar el bloqueo al buzón de prueba que representa a Sofía.

Luego publicas un commit de prueba que devuelve HTTP 200 cuando falta ese mismo campo. El Radar debe mostrar el desvío y el Inspector debe permitir cotejar el acuerdo con el diff. Cierras los impactos desde Flutter y verificas cómo cambian el mapa y la bandeja.

## 1. Preparar la sesión de prueba

Usa el Atlas de desarrollo, el n8n local de T‑10 y una rama de tu repositorio de prueba. El ejemplo usa `OmarFelis/Portafolio`. Sus credenciales deben poder leer commits en el nodo **Consultar patches** y el repositorio debe estar incluido en `SYNCPULSE_GITHUB_REPOS`.

En n8n, verifica que **Conv-Ingest** y **GH-Ingest** apunten al proyecto `corepay` y que los tres flujos estén publicados. Si en T‑10 dejaste `'t10-github-check'` fijo en **Eventos GitHub**, cámbialo temporalmente a `'corepay'` y publica la versión. Usa la carpeta de Drive que ya observa **Carpeta Drive**.

Detén el Uvicorn que está en el puerto 8000. En esta terminal se genera una base nueva en el mismo clúster y se registra tu buzón como el de Sofía. El usuario de Atlas necesita permiso para crear índices y escribir en esa base. Conserva el nombre que imprime el comando para usarlo en DbGate o en otra terminal.

```bash
cd "$HOME/Escritorio/Proyectos/SyncPulseAI Reto Tecnico/backend"
export SYNCPULSE_MANUAL_DB="syncpulse_manual_$(date +%Y%m%d%H%M%S)"
../.venv/bin/python -m scripts.manual_e2e prepare "$SYNCPULSE_MANUAL_DB" \
  --repo OmarFelis/Portafolio
```

Cuando aparezca `idx_vector_knowledge en READY`, arranca el backend en esa misma terminal. El despacho se habilita para CorePay dentro de la base aislada. Usa el mismo secreto de integración que configuraste en T‑10.

```bash
MONGODB_DB_NAME="$SYNCPULSE_MANUAL_DB" \
N8N_EXTERNAL_PROJECTS=corepay \
N8N_OUTBOUND_WEBHOOK_URL=http://127.0.0.1:5678/webhook/syncpulse/critical \
SYNCPULSE_APP_URL="" \
SYNCPULSE_WEB_URL="" \
ENABLE_DEMO_AUTH=true ENABLE_API_DOCS=true \
CORS_ALLOWED_ORIGINS=http://localhost:8080,http://127.0.0.1:8080 \
  ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

El correo de esta prueba lleva la recomendación y la evidencia. Se omite el enlace protegido de la API y el expediente se consulta desde el Radar. En otra terminal, arranca Flutter o reutiliza el servidor Web local si sigue activo. Recarga el navegador tras cambiar de base.

```bash
cd "$HOME/Escritorio/Proyectos/SyncPulseAI Reto Tecnico/frontend"
flutter run -d web-server --web-hostname localhost --web-port 8080 \
  --dart-define=API_BASE_URL=http://127.0.0.1:8000/api/v1
```

## 2. Crear la referencia de código

En tu repo de prueba, parte de una rama normal con el directorio de trabajo limpio. Crea una rama para esta prueba y publica el código base que devuelve HTTP 422. La topología de la prueba asigna a `mobile-checkout` el directorio `syncpulse-e2e/` de ese repo.

```bash
cd "$HOME/Escritorio/Proyectos/Portafolio"
git switch -c "syncpulse/e2e-$(date +%Y%m%d%H%M%S)"
mkdir -p syncpulse-e2e
cat > syncpulse-e2e/checkout.py <<'PY'
from starlette.responses import Response


def public_checkout(request):
    if request.manual_checkout_reference is None:
        return Response(status_code=422)
    return Response(status_code=201)
PY
git add -- syncpulse-e2e/checkout.py
git commit --only -m "test: contrato base del checkout de CorePay" -- syncpulse-e2e/checkout.py
git push -u origin HEAD
```

## 3. Disparar el caso desde Drive

Sube [la transcripción de prueba](Transcripcion%20CorePay%20-%20Checkout.txt) directamente a la carpeta vigilada, como archivo nuevo. En **Conv-Ingest → Executions → Entregar conversación → Output**, copia el `event_id` que devuelve el backend. El `202` confirma la aceptación y el procesamiento termina cuando el evento llega a `COMPLETED`.

Comprueba los resultados antes de continuar con el commit contradictorio.

- En **Auditoría**, abre **Transcripcion CorePay - Checkout.txt**, verifica la claridad, el acuerdo de HTTP 422 y que Sofía figura ausente en `mobile-checkout`.
- En **Radar**, filtra por `mobile-checkout` y verifica **Punto ciego de gobernanza**. Cambia el rol a Sofía y abre la campana para ver el aviso en su bandeja.
- En **Critical-Dispatch**, verifica que la ejecución pasó por **Enviar Gmail → Confirmar envío**. En el buzón indicado debe llegar **SyncPulse AI | Bloqueo crítico** para `mobile-checkout`. En DbGate, el documento correspondiente en `notifications` debe tener `recipient_member_id=sofia`, `external_delivery.status=SENT` y un `provider_message_id`.

[Frontend local](http://localhost:8080) · [n8n local](http://localhost:5678)

## 4. Publicar el cambio contradictorio y entregarlo a n8n

Cuando la auditoría y el correo estén visibles, cambia únicamente HTTP 422 a HTTP 200 dentro de la rama de prueba y publica el commit. Conserva la rama de prueba para revisar la evidencia en GitHub.

```bash
cd "$HOME/Escritorio/Proyectos/Portafolio"
sed -i 's/status_code=422/status_code=200/' syncpulse-e2e/checkout.py
git diff -- syncpulse-e2e/checkout.py
git commit --only -m "test: checkout acepta una referencia ausente" -- syncpulse-e2e/checkout.py
git push
```

Con n8n en `localhost`, haz una entrega firmada del commit publicado. El comando pide el secreto existente del webhook sin mostrarlo. n8n valida la firma y consulta el diff real en GitHub con su credencial.

```bash
REPO_PRUEBA="$HOME/Escritorio/Proyectos/Portafolio"
cd "$HOME/Escritorio/Proyectos/SyncPulseAI Reto Tecnico/backend"
../.venv/bin/python -m scripts.manual_e2e deliver \
  --repo OmarFelis/Portafolio \
  --commit "$(git -C "$REPO_PRUEBA" rev-parse HEAD)" \
  --branch "$(git -C "$REPO_PRUEBA" branch --show-current)" \
  --timestamp "$(git -C "$REPO_PRUEBA" show -s --format=%cI HEAD)"
```

Si tu repo ya tiene un webhook que llega a n8n, usa la ejecución del push en su lugar. En **GH-Ingest**, confirma **Consultar patches** y copia el `event_id` de **Entregar eventos GitHub**.

En el Radar, actualiza la lista y busca **Desvío entre acuerdo y código** de `mobile-checkout`. El Inspector debe mostrar la frase que exige HTTP 422 y el diff que devuelve HTTP 200. La severidad del desvío la reporta el juez. El correo obligatorio para pasar este caso es el del punto ciego de gobernanza generado por la reunión.

Si falta un resultado, consulta cada evento en Atlas desde el backend. Reemplaza los marcadores por el nombre de base y el ID que obtuviste. El comando lee el estado, los átomos y los veredictos.

```bash
../.venv/bin/python -m scripts.manual_e2e inspect NOMBRE_BASE_MANUAL ID_DEL_EVENTO
```

## 5. Cerrar el caso

1. Verifica en **Mapa** que `mobile-checkout` esté en rojo antes del cierre.
2. Como Elena, pon el desvío **En seguimiento** y luego aplica **Marcar alineado** una vez decidida la resolución de prueba. Atiende también el punto ciego y ciérralo. En el filtro **Alineado** deben quedar los registros con el cierre atribuido a Elena.
3. Comprueba que ambos salgan del radar activo y que `mobile-checkout` quede verde al quedar sin impactos activos. Vuelve a Sofía y verifica que el contador de no leídas se actualice.
4. Guarda los `event_id` de Drive y GitHub, el ID de mensaje de Gmail y las capturas de Auditoría, Inspector y Mapa. Para comprobar idempotencia, repite **la misma entrega firmada** una vez procesada y antes del cierre. El nodo de entrega de n8n debe devolver el mismo `event_id`, y el impacto debe conservar las ocurrencias y el despacho.

Si también quieres probar **Gmail como entrada**, envía un correo nuevo al buzón que vigila Conv-Ingest. Usa el filtro `syncpulse-ingest` con el asunto **Seguimiento de la prueba de checkout** y el cuerpo «Se revisó la evidencia del caso de mobile-checkout y quedó registrado el cierre en el Radar». Comprueba que **Correos Gmail → Entregar conversación** genere otro `event_id` y que el mensaje aparezca en Auditoría con origen **Gmail**.

Para volver al entorno habitual, detén el Uvicorn de prueba, restaura el proyecto anterior de **Eventos GitHub** si lo cambiaste y arranca el backend con la configuración de `syncpulse_dev`. La base de la prueba queda disponible para revisar la evidencia.
