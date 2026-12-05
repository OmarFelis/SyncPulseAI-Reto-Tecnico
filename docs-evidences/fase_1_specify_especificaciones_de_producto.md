# 01. SPECIFY — Especificación Funcional y de Producto (SyncPulse AI)

**Proyecto:** SyncPulse AI — Radar de Alineación y Dependencias para Equipos Remotos  
**Metodología:** Spec-Driven Development (SDD) — Fase 1  
**Horizonte de Ejecución:** MVP Funcional en 96 Horas  
**Categoría:** Productividad en Ingeniería de Software con IA  

---

## 1. Visión y Declaración del Problema

Los equipos de desarrollo de software remotos no fracasan por falta de herramientas de comunicación o gestores de tareas, sino por la **fragmentación entre donde se conversa (reuniones/correo) y donde se construye la verdad (código en GitHub)**. Las decisiones cambian en llamadas rápidas o hilos de correo sin reflejarse en los repositorios, las dependencias implícitas entre módulos permanecen invisibles y actualizar tableros manualmente exige una fricción cognitiva que los desarrolladores evitan.

**SyncPulse AI** es una capa de inteligencia pasiva (*Zero-Admin Agility*) que captura acuerdos conversacionales y actividad técnica mediante `n8n`, los destila en átomos semánticos y utiliza agentes de IA con búsqueda vectorial para detectar contradicciones acuerdo-código, impactos en cascada, trabajo duplicado y puntos ciegos de gobernanza antes de que rompan producción.

---

## 2. Perfiles de Usuario y Segmentación de Negocio

### 2.1 Arquetipos de Usuario (*Personas*)
* **Elena — Tech Lead / Engineering Manager:** Responsable de la arquitectura global y entregas de múltiples subequipos. Necesita visibilidad inmediata sobre bloqueos cruzados, decisiones tomadas sin dueños técnicos presentes y desalineaciones de alcance sin perseguir desarrolladores en reuniones diarias.
* **Carlos — Backend Developer (`payments-api`):** Modifica contratos de servicios centrales y esquemas de datos. Necesita saber si un cambio suyo impacta consumidores aguas abajo o contradice acuerdos recientes.
* **Sofía — Mobile / Frontend Developer (`mobile-checkout`):** Consume APIs internas desde otro huso horario. Necesita enterarse al instante si una reunión a la que no asistió o un *Pull Request* ajeno rompe los supuestos sobre los que está programando.
* **Evaluador Técnico (Jurado):** Usuario que accede al prototipo sin credenciales corporativas privadas y requiere comprobar el valor de extremo a extremo en menos de 60 segundos.

### 2.2 Niveles de Servicio (Usuarios No Pagantes vs. Pagantes)
* **Tier Free (*Single-Squad*):** Permite vincular 1 repositorio de GitHub y 1 canal conversacional, entregando auditoría operativa de reuniones, detección de acciones huérfanas y bandeja de alertas internas en la interfaz web.
* **Tier Enterprise (*Multi-Squad Pagante*):** Soporta múltiples repositorios interdependientes, cruce vectorial multilingüe entre equipos, despacho proactivo externo vía `n8n` para bloqueos críticos y ejecución del motor de IA sobre infraestructura privada/aislada (*Open Weights*).

---

## 3. Historias de Usuario y Criterios de Aceptación (BDD)

### US-01: Detección de Desvío entre Acuerdo y Código (`SPEC_CODE_DRIFT`)
> **Como** Tech Lead o Desarrollador, **quiero** que el sistema contraste automáticamente los cambios en GitHub contra los acuerdos vigentes de reuniones o correos, **para** detectar contradicciones antes de fusionar código erróneo.

* **CA-01.1:** **Dado** un acuerdo conversacional activo que establece una regla técnica o de negocio sobre un módulo, **cuando** ingresa un evento de GitHub (*commit* o *Pull Request*) que implementa la lógica opuesta, **entonces** el sistema registra un impacto de categoría `SPEC_CODE_DRIFT` con severidad `CRITICAL_BLOCKER` o `WARNING` y certeza $\ge 0.65$.
* **CA-01.2:** **Dado** un impacto detectado, **cuando** el usuario abre el Inspector Forense, **entonces** visualiza lado a lado la cita literal de la conversación y el fragmento exacto del *diff* de código junto con la recomendación accionable de la IA.
* **CA-01.3:** **Dado** un desarrollador que sube código alineado con lo que él mismo acordó en una reunión previa, **cuando** el motor evalúa la alta similitud semántica, **entonces** lo clasifica como `ALIGNED_NO_ISSUE` y **no** genera falsos positivos.

### US-02: Alerta de Impacto en Cascada entre Módulos (`CASCADING_IMPACT`)
> **Como** Desarrolladora consumidora de un servicio interno, **quiero** recibir alertas cuando otro módulo altere contratos o reglas de las que dependo, **para** adaptar mi código a tiempo sin sufrir bloqueos sorpresivos al integrar.

* **CA-02.1:** **Dado** que el módulo A depende declarada o semánticamente del módulo B, **cuando** B sufre una modificación de contrato en código o por acuerdo verbal, **entonces** el sistema genera un impacto `CASCADING_IMPACT` vinculado al propietario del módulo A.
* **CA-02.2:** **Dado** un impacto clasificado como `CRITICAL_BLOCKER` en un proyecto con despacho externo activo, **cuando** se persiste por primera vez, **entonces** el backend ordena a `n8n` enviar una notificación externa al propietario afectado y registra la confirmación de entrega (`SENT` o `FAILED`).

### US-03: Prevención de Trabajo Duplicado Silencioso (`DUPLICATE_WORK`)
> **Como** Líder Técnico de un equipo distribuido, **quiero** identificar cuando dos desarrolladores implementan funcionalidades equivalentes en ramas o servicios separados, **para** unificar esfuerzos y evitar desperdicio de horas de ingeniería.

* **CA-03.1:** **Dado** un cambio técnico activo en una rama del módulo A, **cuando** otro autor sube cambios con intención funcional equivalente en el módulo B (incluso usando nombres de variables o idiomas distintos), **entonces** la búsqueda vectorial recupera el candidato y el Agente Juez emite una alerta `DUPLICATE_WORK`.

### US-04: Auditoría Operativa y Puntos Ciegos de Reuniones (`GOVERNANCE_GAP`)
> **Como** Engineering Manager, **quiero** obtener retroalimentación objetiva sobre la claridad de cada reunión y saber si faltaron responsables clave, **para** corregir fallas de comunicación asíncrona de inmediato.

* **CA-04.1:** **Dada** una transcripción de reunión o hilo de correo ingresado, **cuando** finaliza su extracción, **entonces** se genera una auditoría con puntaje determinista de claridad ($0$ a $100$), resumen técnico ejecutivo y lista de olores de gestión (`ORPHAN_ACTION`, `AMBIGUOUS_SCOPE`, `UNRESOLVED_BLOCKER`) respaldados por citas textuales.
* **CA-04.2:** **Dado** que en una conversación se decide modificar un módulo cuyo propietario registrado en la topología **no figura entre los asistentes**, **entonces** el sistema marca al propietario en `missing_stakeholders` y abre automáticamente un impacto `GOVERNANCE_GAP`.

### US-05: Control Anti-Spam y Evolución de Memoria Viva
> **Como** miembro del equipo, **quiero** que múltiples *commits* sobre un mismo problema no inunden mi bandeja y que los acuerdos nuevos reemplacen a los obsoletos, **para** confiar en las notificaciones sin sufrir fatiga de alertas.

* **CA-05.1:** **Dado** un impacto en estado `OPEN` o `ACKNOWLEDGED`, **cuando** ingresa nueva evidencia sobre la misma colisión, **entonces** el sistema incrementa `occurrence_count` y actualiza `evidence_timeline` sin duplicar tarjetas ni reenviar correos externos.
* **CA-05.2:** **Dado** un usuario autenticado en el panel, **cuando** cambia el estado de un impacto a `RESOLVED_ALIGNED` o `DISMISSED_FALSE_POSITIVE`, **entonces** la alerta sale de la bandeja activa y actualiza la vigencia semántica para no reabrirse con eventos antiguos.
* **CA-05.3:** **Dado** un acuerdo conversacional nuevo que modifica explícitamente un acuerdo previo del mismo módulo, **cuando** se procesa, **entonces** el átomo anterior pasa a estado `SUPERSEDED` quedando excluido de futuros cruces de conflicto.

### US-06: Simulación Interactiva Instantánea (*Zero-Setup Demo*)
> **Como** Evaluador del prototipo, **quiero** inyectar escenarios realistas preconfigurados con un clic y alternar entre vistas de roles distintos, **para** verificar en vivo el procesamiento de IA, la base vectorial y las notificaciones sin configurar cuentas externas.

* **CA-06.1:** **Dado** el panel de simulación, **cuando** el usuario ejecuta uno de los 3 escenarios semilla, **entonces** el evento recorre el pipeline asíncrono real mostrando su telemetría en vivo (`QUEUED` $\rightarrow$ `EXTRACTING` $\rightarrow$ `CROSSING` $\rightarrow$ `COMPLETED`).
* **CA-06.2:** **Dado** el selector de rol demo en la barra superior, **cuando** el usuario alterna entre *Tech Lead* y *Developer*, **entonces** recibe un JWT válido correspondiente a ese perfil y visualiza permisos y notificaciones filtradas según su identidad.

---

## 4. Comportamientos Esperados del Sistema (Reglas Invariantes)

1. **Ingesta No Bloqueante:** Toda entrada desde `n8n` o el simulador debe responder en $< 300\text{ ms}$ con código HTTP `202 Accepted`, delegando la inferencia pesada a ejecución en segundo plano.
2. **Idempotencia Estricta:** Reenviar exactamente el mismo evento desde `n8n` no debe duplicar registros ni consumir cómputo de IA adicional.
3. **Filtro Temprano de Ruido:** Cambios en GitHub limitados a documentación estética, archivos de bloqueo (`lockfiles`) o código autogenerado se descartan determinísticamente como `IGNORED_NOISE` sin invocar modelos generativos.
4. **Evidencia Obligatoria:** Ninguna alerta de dependencia puede mostrarse al usuario si carece de fragmento de evidencia verificable o si su nivel de confianza es inferior a $0.65$.

---

## 5. Límites de Alcance (In-Scope vs. Out-of-Scope)

| En Alcance (MVP 96 Horas) | Fuera de Alcance (Excluido Deliberadamente) |
| :--- | :--- |
| • Ingesta vía `n8n` de transcripciones (Meet/Drive), correos (Gmail) y *webhooks* enriquecidos de GitHub.<br>• Motor de 3 escenarios simulados sobre un caso realista (*CorePay*).<br>• Auditoría de gobernanza de reuniones y detección de ausencias críticas.<br>• Búsqueda vectorial multilingüe (ES/EN) + Agente Juez de colisiones.<br>• Interfaz Flutter Web con Inspector Forense, Mapa Topológico, Auditoría de Reuniones y Conmutador de Rol JWT.<br>• Despacho externo de bloqueos críticos vía `n8n` con confirmación de entrega. | • Bots propios uniéndose en vivo a llamadas por audio/video WebRTC.<br>• Tableros Kanban tradicionales, estimación de puntos de historia o *time-tracking*.<br>• Revisión de estilo sintáctico (*linting*) o escaneo de vulnerabilidades SAST.<br>• Generación automática de Pull Requests correctivos sobre el repositorio.<br>• Chat mensajero interno dentro de la plataforma. |

---

## 6. Métricas y Criterios de Éxito del Prototipo

* **Precisión en Escenarios de Control:** $100\%$ de detección esperada en los 3 escenarios de prueba (`DRIFT_AND_BLINDSPOT`, `DUPLICATE_SILENT_WIP`, `DEDUP_AND_EVOLUTION`) con $0$ errores de parseo JSON desde el LLM.
* **Tiempo de Valor para el Evaluador (*Time-to-Wow*):** $< 45\text{ segundos}$ desde que abre la URL pública hasta que ejecuta una simulación y audita una colisión forense completa.
* **Rendimiento de Lectura en UI:** Respuesta $< 200\text{ ms}$ en listados y vistas de detalle gracias al modelo de referencias extendidas en NoSQL.