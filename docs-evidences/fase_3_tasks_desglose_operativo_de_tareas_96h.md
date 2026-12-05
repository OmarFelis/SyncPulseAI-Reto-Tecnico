# 03. TASKS — Plan de Trabajo Desglosado y Revisable (96 Horas)

**Metodología:** Spec-Driven Development (SDD) — Fase 3  
**Regla de Ejecución:** Ninguna tarea se da por terminada sin superar su **Criterio de Verificación (DoD)**. Cada bloque completado genera capturas inmediatas para la carpeta de **Evidencias del SDLC**.

---

## Bloque 1: Cimientos, Infraestructura Base y Seguridad (Horas 01 – 14)

- [x] **T-01: Inicialización de Monorepo y Estructura Limpia**
  * **Acción:** Crear estructura `/backend` (FastAPI modular: `api`, `core`, `models`, `services`, `agents`), `/frontend` (Flutter Web), `/n8n-workflows` (exportaciones JSON) y `/docs-evidences` (artefactos SDD y capturas).
  * **Verificación:** Repositorio Git inicializado con `.env.example` documentado y `Dockerfile` ligero para `/backend`.
  * **Resultado.** Git inicializado en `main`. Documentos y maquetas reubicados, `.env.example` documentado y `backend/Dockerfile` incorporado. FastAPI respondió `200` en `/openapi.json` y `/docs`. Flutter 3.50.2 pasó `flutter analyze` y `flutter build web`. La imagen del contenedor queda por construir en un entorno con Docker.

- [x] **T-02: Aprovisionamiento de MongoDB Atlas e Índices Estrictos**
  * **Acción:** Crear clúster en MongoDB Atlas, configurar *Network Access*, programar script de arranque (`init_indexes.py`) que cree todos los índices B-Tree (incluyendo el único de idempotencia en `raw_events` y el único parcial en `dependency_impacts`) y configurar el índice `idx_vector_knowledge` ($1024$ dims, `cosine`, con pre-filtros).
  * **Verificación:** El índice vectorial aparece en estado `READY` en Atlas y una inserción duplicada de prueba en `raw_events` es rechazada por el motor.
  * **Resultado en Atlas (2026-12-05).** `Cluster0` aceptó la conexión mediante X.509. En `syncpulse_dev` se aplicaron los cinco índices B-Tree y MongoDB rechazó un duplicado en `raw_events`. La consulta de metadatos devolvió `status=READY` y `queryable=true` para `idx_vector_knowledge` en `knowledge_atoms`, con 1024 dimensiones, similitud `cosine` y los cuatro filtros del plan. Se repitió la verificación con la configuración local y terminó correctamente.

- [x] **T-03: Núcleo de Seguridad en 3 Fronteras y Semilla Topológica (*CorePay*)**
  * **Acción:** Implementar `GET /system/health`, emisión/validación de JWT (`HS256`), dependencia `verify_project_access`, validación `X-Integration-Secret` con `compare_digest` y script semilla del proyecto **CorePay** (4 miembros: Elena, Carlos, Sofía, Diego; 4 módulos conectados).
  * **Verificación:** `POST /auth/demo-session` devuelve JWT válido por rol; peticiones sin cabecera a rutas protegidas responden `401/403` y Swagger (`/docs`) muestra los candados diferenciados.
  * **Resultado.** El usuario ejecutó `scripts.seed_corepay` en `syncpulse_dev` y confirmó `T-03 validada.` con `scripts.verify_t03`. El verificador cubre las sesiones JWT de ambos roles, los rechazos `401` y `403`, los cuatro integrantes y módulos de CorePay y los dos esquemas de seguridad en Swagger. [Guía de ejecución y verificación](../README.md#cargar-y-validar-corepay-t-03)

---

## Bloque 2: Gateway de IA y Pipeline de Agentes en Backend (Horas 15 – 36)

- [x] **T-04: Cliente Desacoplado de LLM y Embeddings por Variables de Entorno**
  * **Acción:** Construir `LLMGateway` y `EmbeddingClient` asíncronos usando `httpx` / `PydanticAI` parametrizados por `.env`, incluyendo reintentos automáticos ante errores de validación Pydantic y endpoint protegido `GET /system/ai-status`.
  * **Verificación:** Prueba unitaria pasando primero contra Ollama local y luego contra el endpoint remoto cambiando únicamente variables de entorno, validando vectores de longitud exacta $1024$.
  * **Resultado.** El usuario confirmó las cinco pruebas unitarias y `scripts.verify_t04 --check-api` en ambos entornos. Ollama (`qwen2.5:7b` y `bge-m3`) y el perfil remoto (Groq `openai/gpt-oss-20b` y Jina `jina-embeddings-v3`) devolvieron JSON válido para ambos roles, vectores de 1024 dimensiones y HTTP `401` sin JWT / `200` con JWT en `GET /system/ai-status`. [Guía de validación](../README.md#probar-el-gateway-de-ia-t-04)

- [x] **T-05: Endpoints de Ingesta Asíncrona (`202`) y Pre-filtro Determinista**
  * **Acción:** Implementar `POST /ingest/conversations`, `POST /ingest/github` y `GET /ingest/events/{event_id}` con `BackgroundTasks`, resolución de identidades contra `projects_topology` y descarte inmediato (`IGNORED_NOISE`) de archivos irrelevantes en GitHub.
  * **Verificación:** Un payload con solo `README.md` y `pubspec.lock` pasa a `IGNORED_NOISE` en $< 20\text{ ms}$ sin invocar al LLM; un reenvío con el mismo `idempotency_key` devuelve `deduplicated: true`.
  * **Resultado.** El usuario confirmó cinco pruebas de preprocesamiento, cuatro de persistencia y `T-05 validada.` contra Atlas. El prefiltro descartó `README.md` y `pubspec.lock` en 0.033 ms. Dos envíos concurrentes conservaron un solo registro, y la aceptación HTTP alcanzó un máximo de 128.4 ms con el `upsert` atómico. [Comandos de validación](../README.md#validar-la-ingesta-t-05)

- [x] **T-06: Implementación de Agentes Extractor Conversacional y Analista GitHub**
  * **Acción:** Codificar esquemas Pydantic ordenados (*Reason-Before-Verdict*) y *prompts* de sistema para los Agentes 1 y 2; calcular `clarity_score` determinista, guardar `meeting_audits`, vectorizar `canonical_statement` en `knowledge_atoms` y generar impactos automáticos `GOVERNANCE_GAP` ante dueños ausentes.
  * **Verificación:** Al inyectar una transcripción de prueba sin Sofía, se crea el documento en `meeting_audits`, sus átomos vectorizados en `knowledge_atoms` y el alerta de ausencia crítica.
  * **Resultado.** El usuario confirmó tres pruebas unitarias y `T-06 validada.` con Groq, Jina y Atlas. La auditoría dio 80/100 y detectó la ausencia de Sofía en `mobile-checkout`; se abrió el `GOVERNANCE_GAP` sin duplicados al reenviar y se verificaron citas literales y vectores de 1024 dimensiones para ambos orígenes. [Comandos de validación](../README.md#validar-los-extractores-t-06)

- [x] **T-07: Búsqueda Híbrida, Agente Juez Forense y Higiene de Memoria**
  * **Acción:** Implementar consulta `$vectorSearch` pre-filtrada + vecinos topológicos, lógica del Agente 3 (Juez), umbral de confianza $\ge 0.65$, firma `dedup_signature` (SHA-256) para actualizar `occurrence_count` sin duplicar alertas, y transición a `SUPERSEDED` cuando un acuerdo nuevo reemplaza a uno anterior.
  * **Verificación:** Dos *commits* consecutivos con el mismo conflicto incrementan `occurrence_count` a $2$ sobre el mismo documento en `dependency_impacts`.
  * **Resultado.** El usuario confirmó `T-07 validada.` en Atlas con la corrida `t07-check-da6ead044496`. Dos commits dejaron una sola alerta `SPEC_CODE_DRIFT`, `occurrence_count=2` y dos entradas de evidencia literal. El acuerdo anterior quedó `SUPERSEDED` y su reemplazo quedó `ACTIVE`. [Comandos de validación](../README.md#validar-el-cruce-forense-t-07)
  * **Lección aprendida.** El error inicial `CROSS_JUDGE_ERROR` agrupaba fallos HTTP y de validación, así que esa corrida por sí sola no permite identificar la causa exacta. Añadimos detalle seguro y JSON estructurado. Después, los `200` de telemetría y `COMPLETED` confirmaron que el cruce terminó, pero el diagnóstico mostró dos problemas de dominio: el juez clasificaba un reemplazo como desvío, y un campo parecido podía vincular un commit al acuerdo de una corrida anterior. Separamos la revisión de acuerdos, conservamos el contexto literal del diff, comparamos los identificadores explícitos de los campos y validamos la alerta por `agreement_ref_id` más los eventos de su `evidence_timeline`. El criterio de aceptación debe comprobar esas relaciones en MongoDB además del estado final del evento.

---

## Bloque 3: Endpoints de Lectura, Simulador y Orquestación `n8n` (Horas 37 – 54)

- [x] **T-08: APIs de Consulta BFF y Cierre de Ciclo de Dependencias**
  * **Acción:** Construir endpoints de listado/detalle de `meetings`, `dependencies`, `dependencies/graph` (nodos y aristas calculados), `PATCH /dependencies/{id}/state`, `notifications` y `topology`.
  * **Verificación:** Marcar un bloqueo como `RESOLVED_ALIGNED` vía API actualiza el documento, libera el índice parcial y refleja el nodo en verde al consultar `/dependencies/graph`.
  * **Resultado.** El usuario confirmó `T-08 validada.` en el proyecto de prueba `t08-check-b2f58bba31c3428bb09715e4ffad8ba4` de Atlas. El cierre quedó auditado y el nodo pasó de rojo a verde. El índice permitió reutilizar la firma con evidencia posterior, rechazó duplicados activos y el sistema descartó evidencia antigua. También se verificaron el aislamiento de las bandejas y la edición de topología por el Tech Lead.
  * **Pruebas negativas.** El verificador exige `401` sin JWT, `403` para un proyecto fuera del alcance del JWT y para editar topología como Developer, y `409` al intentar reabrir un impacto cerrado.

- [x] **T-09: Motor de los 3 Escenarios de Simulación (*Zero-Setup*)**
  * **Acción:** Implementar `POST /ingest/simulate` con los payloads curados de `DRIFT_AND_BLINDSPOT`, `DUPLICATE_SILENT_WIP` y `DEDUP_AND_EVOLUTION` (incluyendo bandera `reset_before` para limpiar átomos de pruebas previas sin borrar la topología base).
  * **Verificación:** Ejecutar los 3 escenarios produce exactamente los veredictos esperados y actualiza `stage_metrics` paso a paso.
  * **Resultado.** El usuario confirmó `T-09 validada.` en Atlas con el proyecto `t09-check-084ae5d0df484fc09dc5661627afe334`. Pasaron los tres escenarios, la evidencia literal, las métricas por etapa y la limpieza selectiva de `reset_before`. La aceptación HTTP máxima fue de 199.3 ms. El cruce del último evento tomó 55.8 s en esa corrida. [Comandos de validación](../README.md#validar-el-simulador-t-09)
  * **Qué falló.** En una corrida, el segundo commit de `DUPLICATE_SILENT_WIP` recuperó al primero y el juez clasificó dos implementaciones como `ALIGNED_NO_ISSUE`. En la siguiente, el commit de `auth-service` terminó con `GITHUB_NO_GROUNDED_ATOMS` antes del cruce. Ese código no distinguía entre archivo desconocido, módulo inválido y cita no literal.
  * **Lecciones aprendidas.** Acotar los veredictos según el tipo de evidencia y comprobar la compatibilidad del par al guardar el resultado. Si una cita del diff falla, reintentar con archivo y líneas numeradas, reconstruir la cita en el backend y conservar el motivo por etapa en la telemetría. Medir por separado la aceptación HTTP y la duración del procesamiento de extremo a extremo.

- [x] **T-10: Construcción y Conexión de los 3 Workflows en `n8n`**
  * **Acción:** Configurar en `n8n` los flujos `GH-Ingest` (webhook + consulta de `patch` a GitHub API), `Conv-Ingest` (Drive/Gmail limpio) y `Critical-Dispatch` (envío de correo enriquecido + callback `PATCH /internal/notifications/{id}/delivery`). Exportar respaldos `.json` a `/n8n-workflows`.
  * **Verificación:** Un impacto `CRITICAL_BLOCKER` dispara un correo real vía `n8n` y cambia `external_delivery.status` a `SENT` en MongoDB Atlas.
  * **Resultado en Atlas (2026-12-05).** La corrida final imprimió `T-10 validada.` con GitHub (`6b146fe82fd6d3ae033690d4`), Drive (`6b1466a52fd6d3ae033690ca`) y Gmail (`6b146a212fd6d3ae033690ce`) en `COMPLETED`. El webhook de GitHub se probó mediante una entrega firmada a n8n local con un commit real de `OmarFelis/Portafolio`. `Critical-Dispatch` registró `SENT` para el bloqueo crítico con el ID de Gmail `1a247ebc84a61e42`. La advertencia quedó en `SKIPPED_LOW_SEVERITY`. [Configuración y validación](../n8n-workflows/README.md)
  * **Lección sobre la validación.** El primer verificador aceptó la existencia del patch de GitHub en Atlas aunque el evento terminara en `FAILED`. Ahora exige `COMPLETED` en los eventos indicados y muestra el código del fallo antes de iniciar el despacho. La ejecución de n8n puede indicar éxito cuando el flujo manejó un error y lo registró correctamente. La evidencia de envío es la rama de confirmación, el ID de Gmail y `external_delivery.status` en Atlas.
  * **Lección sobre la extracción.** El límite de líneas por archivo deja abierta la posibilidad de una solicitud acumulada demasiado grande. El proveedor devolvió `413` por tamaño y luego `400` al rechazar el JSON. La extracción divide los diffs cuando corresponde, solicita un esquema estricto en modelos GPT-OSS compatibles de Groq y comprueba las citas contra el diff original. El reproceso del proyecto de prueba conserva el ID del evento.
  * **Lección sobre la configuración.** n8n Cloud rechazó el acceso a `$env` del flujo de desarrollo. La prueba pasó en n8n local con el token OAuth de Gmail autorizado en esa instancia. Los errores de reserva, envío y callback se revisan por separado.

---

## Bloque 4: Construcción de Interfaz en Flutter Web (Horas 55 – 78)

- [x] **T-11: Mockups en Stitch AI, Sistema de Diseño y Shell de Navegación**
  * **Acción:** Generar y exportar las 3 pantallas de referencia en Stitch AI hacia `/docs-evidences/ui-designs`. Configurar en Flutter Web `AppTheme` oscuro (`#0B0F17` / `#131A26`), cliente HTTP con interceptor JWT, `NavigationRail` lateral y barra superior con Conmutador de Rol Demo, campana de notificaciones e indicador de salud IA.
  * **Verificación:** Cambio en vivo entre "Elena (Tech Lead)" y "Sofía (Mobile Dev)" refresca el JWT y actualiza el contador de notificaciones sin recargar el navegador.
  * **Resultado en navegador (2026-12-05).** Flutter Web mostró el resumen de CorePay y actualizó el perfil de Elena (Tech Lead) a Sofía (Mobile Dev). Ambas bandejas mostraron `0 sin leer`. El indicador de IA mostró el servicio operativo con `openai/gpt-oss-20b` como extractor y juez. Se reutilizaron las tres referencias exportadas de Stitch. [Comandos y comprobaciones](../README.md#validar-el-frontend-y-el-cambio-de-rol-t-11)
  * **Resultado de pruebas unitarias.** `flutter test` reportó dos pruebas aprobadas. Con respuestas simuladas, se comprobó que cada rol consulta con su propio JWT, que el contador cambia de 2 a 1 y que una respuesta tardía de Elena conserva la bandeja activa de Sofía. [Pruebas de sesión](../frontend/test/workspace_controller_test.dart)

- [x] **T-12: Pantalla Principal — Radar de Dependencias e Inspector Forense**
  * **Acción:** Implementar vista dividida maestro-detalle con chips de filtro, tarjetas de impacto y panel derecho con comparador lado a lado (cita conversacional vs. bloque *diff* monoespaciado coloreado) y botones de resolución (`Marcar Alineado`, `En Seguimiento`, `Descartar`).
  * **Verificación:** Seleccionar una colisión renderiza ambas evidencias legibles y resolverla actualiza la lista en tiempo real.
  * **Resultado en navegador (2026-12-05).** En CorePay, Elena filtró los bloqueantes de `payments-api` y abrió un desvío con dos ocurrencias. El Inspector mostró la cita del acuerdo y el diff de `src/payments.py` que cambiaba HTTP 422 por HTTP 200. Tras alinearlo, el impacto apareció bajo el filtro **Alineado** con el cierre atribuido a Elena. También se descartó un punto ciego de gobernanza de `mobile-checkout`. Salió de la lista activa y su expediente conservó la cita y el registro del cierre. [Comandos y comprobaciones](../README.md#validar-el-radar-y-el-inspector-forense-t-12)

- [x] **T-13: Vistas de Auditoría de Reuniones, Mapa Topológico y Consola de Simulación**
  * **Acción:** Construir la vista de *Auditoría de Reuniones* (puntaje de claridad, ausencias críticas y *governance smells*), el *Mapa Topológico* consumiendo `/dependencies/graph` y el *Drawer de Simulación* con *polling* cada $2\text{ s}$ a `/ingest/events/{id}` mostrando el *stepper* de telemetría en vivo.
  * **Verificación:** Al pulsar "Ejecutar Escenario 1" desde Flutter Web, el *stepper* avanza en vivo por las etapas y al terminar ilumina en rojo el módulo `payments-api` y la alerta nueva.
  * **Resultado en navegador.** El usuario ejecutó el escenario 1 y confirmó la finalización de la telemetría, el nodo rojo de `payments-api` y la ausencia de Carlos en la auditoría de la reunión. [Comandos y comprobaciones](../README.md#validar-auditoría-mapa-y-consola-de-simulación-t-13)

---

## Bloque 5: Despliegue en Nube, QA Integral y Sustentación (Horas 79 – 96)

- [ ] **T-14: Despliegue Productivo End-to-End (Render + Gateway IA + Atlas)**
  * **Acción:** Desplegar Backend FastAPI y `n8n` (con persistencia) en Render, apuntar variables `LLM_BASE_URL` al endpoint productivo de inferencia, compilar `flutter build web` y publicarlo como *Static Site* en Render validando CORS.
  * **Verificación:** Prueba completa desde navegador en modo incógnito sobre la URL pública ejecutando simulación, resolución de dependencias y recepción de alerta vía `n8n` sin errores en consola.
  * **Avance:** Preparados el acceso por código, el vínculo del correo al Inspector, el build de Flutter y el verificador de conectividad. Pendientes la publicación en Render y la prueba en incógnito. [Despliegue y validación](despliegue_render_t14.md)

- [ ] **T-15: Empaquetado de Evidencias del SDLC y Grabación de Defensa ($\le 20\text{ min}$)**
  * **Acción:** Consolidar repositorio y carpeta de evidencias (documentos SDD `01`–`03`, matriz de *Benchmark*, diagramas de arquitectura/secuencia, diseños de Stitch AI y flujos `n8n`). Grabar video con rostro bien iluminado todo el tiempo y pantalla compartida cubriendo los 7 puntos exigidos por FractalUp.
  * **Verificación:** Video revisado ($< 20\text{ minutos}$), permisos de visualización públicos comprobados en ventana privada y correo listo para `talento.fractalup@gmail.com` con asunto exacto `Nombre completo | Programador FullStack`.
