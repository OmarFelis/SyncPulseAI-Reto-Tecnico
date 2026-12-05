# 02. PLAN — Arquitectura, Contratos y Diseño Técnico (SyncPulse AI)

**Metodología:** Spec-Driven Development (SDD) — Fase 2  
**Principio Rector:** Separación estricta entre Ingesta/Despacho (`n8n`), Cómputo Ligero y Reglas de Dominio (`FastAPI`), Persistencia Unificada (`MongoDB Atlas`) e Inferencia Desacoplada (`Gateway LLM/Embeddings`).

---

## 1. Stack Tecnológico e Infraestructura de Despliegue

| Capa | Tecnología / Framework | Entorno Local ($0) | Entorno Producción (Demo Pública) | Justificación Técnica |
| :--- | :--- | :--- | :--- | :--- |
| **Frontend** | **Flutter Web** (Material 3 Dark) | `flutter run -d chrome` | **Render** (*Static Site* con CDN) | Interfaz reactiva tipada con compilación estática gratuita y rápida distribución. |
| **Backend API** | **FastAPI** (Python 3.11+, Pydantic v2, PyMongo Async) | Docker / Uvicorn local | **Render** (*Web Service* Docker) | Nativo asíncrono para colas `202 Accepted`, validación estricta de esquemas y OpenAPI automático. |
| **Integración** | **n8n** | Docker con volumen local | **Render** (Docker + *Persistent Disk*) o *n8n Cloud* | Conecta Gmail, Drive/Meet y API de GitHub sin escribir *boilerplate* de OAuth/polling en el backend. |
| **Base de Datos** | **MongoDB Atlas** (`M0` / Serverless) | Atlas Cloud (DB `syncpulse_dev`) | Atlas Cloud (DB `syncpulse_prod`) | Aloja documentos polimórficos y búsqueda semántica nativa (`$vectorSearch`) en un solo motor. |
| **Gateway LLM** | Cliente Async compatible con **OpenAI SDK / PydanticAI** | **Ollama** (`qwen2.5:7b` / `14b`) | **RunPod Serverless (vLLM)**, **Modal** o **Groq** | Parametrizado 100% por variables de entorno; permite cambiar entre GPU propia o nube sin tocar código. |
| **Embeddings** | API HTTP Multilingüe (`1024` dims) | `jina-embeddings-v3` (o `bge-m3`) | `jina-embeddings-v3` (vía HTTP API) | Consume $0\text{ MB}$ de RAM en Render (evita `OOMKilled`) y alinea español conversacional con código en inglés. |

Para T-02 se adopta PyMongo Async, el controlador asíncrono que MongoDB recomienda tras la deprecación de Motor. [Guía de migración de MongoDB](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/reference/migration/)

---

## 2. Arquitectura de Seguridad en Tres Fronteras

1. **Frontera Cliente (`Flutter Web` $\rightarrow$ `FastAPI`):** Autenticación `Authorization: Bearer <JWT>` firmada con `HS256`.
   * *Claims obligatorios:* `sub` (`member_id`), `projects` (`list[str]`), `role` (`TECH_LEAD` | `DEVELOPER`), `iat`, `exp` ($8\text{ horas}$).
   * *Prevención IDOR:* Ningún endpoint protegido acepta `member_id` en el body o query; la identidad se extrae exclusivamente del token validado y se verifica pertenencia al `{project_id}` en memoria ($O(1)$).
2. **Frontera Máquina-a-Máquina (`n8n` $\rightarrow$ `FastAPI`):** Cabecera `X-Integration-Secret` verificada en tiempo constante mediante `secrets.compare_digest`. Protege a los flujos automatizados 24/7 de fallos por expiración de sesiones humanas.
3. **Frontera Pública Controlada:** Limitada estrictamente a `/api/v1/system/health` (para el balanceador de Render, consultando solo proceso + ping a MongoDB sin despertar GPUs), `/api/v1/auth/login` y `/api/v1/auth/demo-session` (conmutador de roles para evaluación controlada por `ENABLE_DEMO_AUTH=true`).

Swagger y OpenAPI se habilitan en local con `ENABLE_API_DOCS=true`. La sesión demo solo emite tokens para Elena y Sofía en el documento CorePay marcado con `is_demo=true`. La topología usa el `slug` como identificador de proyecto en rutas y JWT.

---

## 3. Diseño de Persistencia en MongoDB Atlas (6 Colecciones)

### 3.1 Esquemas e Índices B-Tree
1. **`projects_topology`:** Documento raíz con `slug` (único), `plan_tier`, arreglo acotado `members[]` (mapeando `member_id` $\leftrightarrow$ `emails[]` $\leftrightarrow$ `github_handle` $\leftrightarrow$ `meeting_aliases[]`) y arreglo `modules[]` (`module_id`, `repo_full_name`, `path_prefixes[]`, `owner_member_id`, `depends_on_module_ids[]`). Permite resolución de identidad y topología en una sola lectura $O(1)$.
2. **`raw_events`:** Bitácora inmutable con índice compuesto **único** en `(project_id, idempotency_key)`. Gestiona la máquina de estados `QUEUED` $\rightarrow$ `EXTRACTING` $\rightarrow$ `CROSSING` $\rightarrow$ `COMPLETED` | `IGNORED_NOISE` | `FAILED` y registra `stage_metrics` en milisegundos.
3. **`meeting_audits`:** Diagnóstico macro por conversación con `clarity_score` ($0\text{--}100$), `executive_summary`, `attendees[]`, `missing_stakeholders[]` y `governance_smells[]`. Índice: `(project_id, occurred_at: -1)`.
4. **`knowledge_atoms`:** Colección semántica unificada para hechos de `CONVERSATION` y `CODE`. Incluye `atom_kind`, `primary_module_id`, `related_module_ids[]`, `canonical_statement` (español técnico normalizado), `evidence` (`verbatim_snippet`, `external_url`, `ref_id`), `lifecycle_status` (`ACTIVE`, `SUPERSEDED`, `MERGED`) y `embedding` (`Array<Double>` de longitud $1024$).
5. **`dependency_impacts`:** Colisiones confirmadas usando patrón de *Extended Reference* (`origin_side` y `affected_side` listos para renderizar sin `$lookup`).
   * *Deduplicación anti-spam:* Índice **único parcial** sobre `(project_id, dedup_signature)` condicionado a `resolution_state` en `["OPEN", "ACKNOWLEDGED"]`, donde:
     $$\text{dedup\_signature} = \text{SHA256}(\text{origin\_ref} \parallel \text{target\_module\_id} \parallel \text{impact\_category})$$
6. **`notifications`:** Bandeja por destinatario (`recipient_member_id`, `is_read`) y trazabilidad de salida externa (`external_delivery.status`: `SKIPPED_LOW_SEVERITY` | `PENDING` | `SENT` | `FAILED`). Índice: `(project_id, recipient_member_id, is_read, created_at: -1)`.

### 3.2 Índice Vectorial (`idx_vector_knowledge` en `knowledge_atoms`)
* **Restricción de Motor:** `$vectorSearch` se ejecuta siempre como primera etapa del pipeline de agregación.
* **Definición:** Campo `embedding`, `numDimensions: 1024`, `similarity: "cosine"`, declarando como campos `filter` indexados: `project_id`, `lifecycle_status`, `origin_domain` y `primary_module_id` para garantizar pre-filtrado exacto antes del cálculo geométrico.

---

## 4. Pipeline de Agentes de IA y Candados Deterministas

Todos los agentes operan con `temperature = 0.0`, validación estricta de esquema JSON (Pydantic / *guided decoding*) y ordenamiento autoregresivo **Razón y Cita antes que Veredicto**:

1. **Pre-procesador Determinista (Python puro):** Resuelve identidades contra `projects_topology`, filtra archivos irrelevantes en GitHub (`*.lock`, binarios, código generado) y trunca cada `patch` a $\le 150\text{ líneas}$.
2. **Agente 1 — Extractor Conversacional (`LLM_MODEL_EXTRACTOR`):** Procesa reuniones/correos extrayendo `executive_summary`, `governance_smells`, `module_decisions` y `extracted_atoms`. Python comprueba las citas literales, contrasta los dueños de los módulos modificados con los asistentes resueltos y calcula el puntaje `clarity_score` mediante penalización acotada:
   $$\text{clarity\_score} = \max\left(0,\; 100 - 15 \cdot N_{\text{smells}} - 20 \cdot N_{\text{missing}}\right)$$
   Con una lista de asistentes identificados, cada módulo modificado cuyo dueño está ausente genera un impacto `GOVERNANCE_GAP` y la auditoría descuenta 20 puntos por dueño ausente distinto.
3. **Agente 2 — Analista de Frontera Técnica (`LLM_MODEL_EXTRACTOR`):** Evalúa eventos de GitHub. Si `is_internal_noise == true`, detiene el pipeline (`IGNORED_NOISE`). Si altera contratos o lógica compartida, traduce el cambio técnico a `canonical_statement`.
4. **Recuperador Híbrido (MongoDB Atlas):** Por cada átomo nuevo, recupera el Top-5 de `$vectorSearch` (`project_id` + `lifecycle_status: "ACTIVE"`) unido a los átomos activos recientes de módulos vecinos en `depends_on_module_ids`.
5. **Agente 3 — Juez Forense (`LLM_MODEL_JUDGE`):** Contrasta el átomo disparador contra hasta 8 candidatos vigentes. Emite veredicto (`ALIGNED_NO_ISSUE`, `UNRELATED`, `SPEC_CODE_DRIFT`, `CASCADING_IMPACT`, `DUPLICATE_WORK` o `SUPERSEDES_PREVIOUS_AGREEMENT`), `severity`, `confidence_score` y `actionable_recommendation`. Todo resultado con `confidence_score < 0.65` es descartado.

---

## 5. Contratos de Red REST (`/api/v1`)

| Dominio | Método y Ruta | Seguridad | Respuesta Clave |
| :--- | :--- | :---: | :--- |
| **Auth & Salud** | `GET /system/health`<br>`GET /system/ai-status`<br>`POST /auth/login`<br>`POST /auth/demo-session`<br>`GET /auth/me` | Público<br>JWT<br>Público<br>Público<br>JWT | Estado proceso/DB<br>Salud del endpoint LLM<br>JWT + perfil<br>JWT de rol demo<br>Perfil e hidratación |
| **Ingesta & Demo** | `POST /ingest/conversations`<br>`POST /ingest/github`<br>`POST /ingest/simulate`<br>`GET /ingest/events/{event_id}` | `X-Integration-Secret`<br>`X-Integration-Secret`<br>JWT<br>JWT | `202` + `event_id` + `deduplicated`<br>`202` + `state` (`QUEUED`/`IGNORED_NOISE`)<br>`202` + `event_ids[]`<br>Estado de telemetría y métricas |
| **Reuniones** | `GET /projects/{id}/meetings`<br>`GET /projects/{id}/meetings/{audit_id}` | JWT<br>JWT | Lista proyectada paginada<br>Auditoría completa + impactos hijos |
| **Dependencias** | `GET /projects/{id}/dependencies`<br>`GET /projects/{id}/dependencies/graph`<br>`GET /projects/{id}/dependencies/{impact_id}`<br>`PATCH /projects/{id}/dependencies/{impact_id}/state` | JWT<br>JWT<br>JWT<br>JWT | Tarjetas filtradas por severidad/módulo<br>`nodes[]` + `edges[]` (BFF para grafo)<br>Expediente forense + `evidence_timeline`<br>Transición de estado + cierre semántico |
| **Integración** | `GET /internal/integration/health` | `X-Integration-Secret` | Comprobación autenticada del secreto de n8n |
| **Alertas & Mapa** | `GET /projects/{id}/notifications`<br>`PATCH /projects/{id}/notifications/mark-read`<br>`PATCH /internal/notifications/{id}/delivery`<br>`GET` / `PUT /projects/{id}/topology` | JWT<br>JWT<br>`X-Integration-Secret`<br>JWT (`PUT` solo Lead) | `unread_count` + bandeja paginada<br>Actualización masiva de lectura<br>Callback de entrega desde `n8n`<br>Directorio de identidades y módulos |

### 5.1 Contrato de ingesta para n8n

Ambos `POST` reciben `project_id`, `idempotency_key` y `external_ref`. Admiten `occurred_at` en formato ISO 8601 con zona horaria y `external_url` HTTP(S). El índice único de `raw_events` protege la pareja `(project_id, idempotency_key)` incluso con entregas concurrentes. Ambas rutas devuelven HTTP `202` con `event_id`, `state` y `deduplicated`.

| Ruta | Campos del evento |
| :--- | :--- |
| `/ingest/conversations` | `source` (`MEET`, `DRIVE` o `GMAIL`), `text`, `title` opcional y `participants` como lista de nombres, alias o correos. |
| `/ingest/github` | `event_type` (`COMMIT` o `PULL_REQUEST`), `repo_full_name`, `author` y `branch` opcionales, y `files`. Cada archivo lleva `filename` y admite `status`, `previous_filename`, `patch`, `is_binary` e `is_generated`. |

La captura GitHub guarda los nombres descartados y los diffs relevantes truncados a 150 líneas. Los eventos relevantes permanecen en `QUEUED` durante T-05, con `preprocessed_at` y la resolución de identidades y módulos persistidos tras `BackgroundTasks`. T-06 inicia `EXTRACTING`. En telemetría, `stage_metrics.noise_filter_ms` mide el prefiltro en Python, y la prueba de aceptación HTTP mide por separado el tiempo de ida y vuelta con Atlas. La lectura por `event_id` filtra por los proyectos del JWT y devuelve `404` para IDs inaccesibles.

T-06 publica juntos la auditoría, los átomos con embeddings, los impactos de gobernanza y la transición a `CROSSING`, en una transacción. T-07 cruza cada átomo con hasta cinco resultados vectoriales y completa hasta ocho candidatos con acuerdos del mismo módulo y átomos de módulos vecinos. Corrige la diferencia de tiempo entre la escritura y la aparición en el índice al consultar también los átomos recientes en MongoDB. La decisión requiere citas literales de ambos lados y certeza de al menos 0.65. Se registra como máximo una ocurrencia por evento y firma de impacto, y `superseded_by_atom_id` vincula un acuerdo reemplazado con el nuevo. `crossed_at` y `stage_metrics.cross_ms` registran el cierre en `COMPLETED`. Las reservas de extracción y cruce limitan la ejecución simultánea del mismo evento.

### 5.2 Consultas y cierre de dependencias

Las listas de reuniones, impactos y notificaciones usan `page` y `page_size` y devuelven `items`, `total`, `page` y `page_size`. Los impactos admiten `state`, `severity` y `module_id`. La lista muestra `OPEN` y `ACKNOWLEDGED` por defecto. El detalle de reunión incluye los impactos del mismo evento y el detalle de impacto incluye las citas, el historial de evidencia y los datos del cierre.

El grafo calcula el color con los impactos activos del módulo. Rojo indica al menos un bloqueo crítico, ámbar indica advertencias y verde indica que el módulo quedó sin impactos activos. Las aristas van del módulo consumidor al módulo del que depende.

`PATCH /dependencies/{impact_id}/state` recibe `{"state":"RESOLVED_ALIGNED"}` o cualquiera de los estados del impacto. Cerrar como `RESOLVED_ALIGNED` o `DISMISSED_FALSE_POSITIVE` guarda la fecha y el miembro del JWT, libera la firma en el índice parcial y marca como leída la notificación asociada. Repetir el mismo cierre conserva la fecha. Cambiar un estado terminal devuelve `409`. La ingesta ignora evidencia de la misma firma cuya fecha sea anterior o igual al cierre y admite nueva evidencia posterior.

La bandeja se limita al destinatario autenticado y devuelve `unread_count`. `GET /notifications?unread_only=true` filtra los ítems sin leer. `PATCH /notifications/mark-read` recibe `{"notification_ids":["id"]}` o `{"all":true}`. Cada impacto nuevo con dueño crea una notificación en la misma transacción. `PUT /topology` requiere `TECH_LEAD` y recibe `display_name`, `plan_tier`, `members` y `modules`.

### 5.3 Simulación de CorePay

`POST /ingest/simulate` requiere un JWT con acceso al proyecto de demostración. Recibe `scenario`, `project_id` (por defecto `corepay`) y `reset_before` (por defecto `false`). Devuelve HTTP `202` con `run_id`, `scenario` y `event_ids` en orden de procesamiento. Cada solicitud crea una corrida independiente. `GET /ingest/events/{event_id}` devuelve sus estados y métricas con `simulation_run_id` y `simulation_scenario`.

| Escenario | Resultado esperado |
| :--- | :--- |
| `DRIFT_AND_BLINDSPOT` | `GOVERNANCE_GAP` por la ausencia de Carlos y `SPEC_CODE_DRIFT` en `payments-api`. |
| `DUPLICATE_SILENT_WIP` | `DUPLICATE_WORK` por dos autores que implementan el mismo encabezado en `payments-api` y `auth-service`. |
| `DEDUP_AND_EVOLUTION` | Un `SPEC_CODE_DRIFT` con dos ocurrencias y `SUPERSEDES_PREVIOUS_AGREEMENT` cuando el acuerdo nuevo reemplaza el anterior. |

El pipeline procesa secuencialmente los eventos de la corrida en segundo plano. Los cruces quedan acotados a la corrida. Con `reset_before: true`, el trabajo en segundo plano elimina eventos, átomos, auditorías, impactos y notificaciones de corridas anteriores que ya terminaron en ese proyecto. Las corridas activas, la topología y los datos ajenos al simulador se conservan.

---

## 6. Especificación de Flujos en `n8n` y Variables de Entorno

### 6.1 Tres Flujos Operativos en `n8n`
* **Workflow 1 (`GH-Ingest`):** Webhook GitHub $\rightarrow$ Verificación HMAC-SHA256 $\rightarrow$ `GET /pulls/{n}/files` o `/commits/{sha}` para obtener `patch` real $\rightarrow$ Poda de *lockfiles* $\rightarrow$ `POST /api/v1/ingest/github` con reintento exponencial.
* **Workflow 2 (`Conv-Ingest`):** Trigger Google Drive (transcripciones Meet) / Gmail $\rightarrow$ Limpieza de HTML y cadenas citadas $\rightarrow$ `POST /api/v1/ingest/conversations`.
* **Workflow 3 (`Critical-Dispatch`):** FastAPI entrega a n8n los bloqueos críticos nuevos de los proyectos Enterprise habilitados. El workflow reserva el envío vía `POST /api/v1/internal/notifications/{id}/delivery/claim`, envía el correo enriquecido con Gmail y confirma `SENT` o `FAILED` vía `PATCH /api/v1/internal/notifications/{id}/delivery`. La reserva se asocia al ID de ejecución de n8n. Reintentar el webhook puede repetir la reserva de esa ejecución, sin autorizar otro envío desde una ejecución distinta. El callback admite reintentos con el mismo resultado.

### 6.2 Contrato de Configuración (`.env`)
`MONGODB_URI`, `MONGODB_DB_NAME`, `JWT_SECRET_KEY`, `N8N_INTEGRATION_SECRET`, `N8N_OUTBOUND_WEBHOOK_URL`, `N8N_EXTERNAL_PROJECTS`, `SYNCPULSE_APP_URL`, `ENABLE_DEMO_AUTH`, `ENABLE_API_DOCS`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL_EXTRACTOR`, `LLM_MODEL_JUDGE`, `LLM_TIMEOUT_SECONDS`, `EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS=1024`, `CORS_ALLOWED_ORIGINS`.

---

## 7. Restricciones Técnicas y Mitigación de Riesgos

* **Techo de Memoria en Render (512 MB):** Prohibido instalar PyTorch, `sentence-transformers` o librerías pesadas de ML local en `requirements.txt`. Todo cálculo neuronal ocurre vía HTTP asíncrono (`httpx`).
* **Persistencia de `n8n`:** Prohibido desplegar `n8n` en contenedor efímero sin disco montado o base persistente para evitar pérdida de credenciales tras reinicios.
* **Política CORS Estricta:** Configurar `CORSMiddleware` desde el primer despliegue permitiendo explícitamente el dominio estático de Flutter Web en Render y `localhost`.
