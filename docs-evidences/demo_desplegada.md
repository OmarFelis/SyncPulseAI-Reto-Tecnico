# Demo web de CorePay

La preparación del entorno se hace una sola vez. Durante la grabación se usan SyncPulse, Drive, GitHub y Gmail desde el navegador. Los jurados reciben la URL de SyncPulse y un código para ejecutar los escenarios integrados.

Completa el [despliegue y la validación de T‑14](despliegue_render_t14.md) antes de preparar las pestañas de la grabación.

## Grabación en vivo

Antes de grabar, abre las pestañas de SyncPulse, la carpeta de Drive, el archivo de la rama de prueba en GitHub y el buzón. Verifica en incógnito que la URL admite el código. Durante la grabación, los pasos se ejecutan desde esas interfaces.

1. Entra como **Elena** y muestra el estado inicial de **Mapa**.
2. Sube a Drive la [transcripción de checkout](Transcripcion%20CorePay%20-%20Checkout.txt). Actualiza **Auditoría** y abre la reunión para mostrar la regla de HTTP 422 y la ausencia de Sofía.
3. Cambia a **Sofía** y abre **Notificaciones**. Muestra el punto ciego y **Correo confirmado** cuando Gmail devuelva el acuse. Desde Gmail, pulsa **Abrir impacto** para llegar al Inspector. Si esa pestaña pide el código, el campo lo oculta al escribir.
4. En GitHub Web, edita el archivo de la rama de prueba y cambia 422 a 200. Pulsa **Commit changes**. Cuando termine la ingesta, actualiza **Radar** y abre **Desvío entre acuerdo y código** para comparar la cita y el diff.
5. Como Elena, cierra los impactos de prueba y vuelve a **Mapa**. Sin bloqueos activos, el módulo vuelve a verde. Los expedientes quedan disponibles con el filtro **Alineado**.

Si ensayas antes con el mismo entorno, usa otra referencia de checkout coherente entre el archivo y la transcripción para identificar la corrida de la grabación.

## Entrega al jurado

Comparte la URL HTTPS, el video y la [guía breve del jurado](guia_jurado.md) con el código de evaluación por el canal de entrega. Los jurados pueden ejecutar el escenario 1, observar la telemetría y resolver un impacto desde SyncPulse. El correo real se muestra con el flujo de Drive en la grabación. El simulador genera avisos internos.

Antes de compartir, prueba en incógnito la URL, el código, el vínculo de un correo nuevo y los permisos del video.
