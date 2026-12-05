from datetime import datetime, timedelta

from app.models.ingest import ConversationEvent, GitHubEvent, GitHubFile
from app.models.simulation import Scenario


def contract_patch(handler: str, field: str) -> str:
    return (
        f"@@ -12,2 +12,2 @@ def {handler}(request):\n"
        f"     if request.{field} is None:\n"
        "-        return Response(status_code=422)\n"
        "+        return Response(status_code=200)\n"
    )


def duplicate_patch(handler: str, key: str) -> str:
    return (
        f"@@ -8 +8,4 @@ def {handler}(request, response):\n"
        "+    # Public API: copy the incoming Correlation-ID header into the response.\n"
        f'+    {key} = request.headers.get("X-Correlation-ID")\n'
        f'+    response.headers["X-Correlation-ID"] = {key}\n'
        "     return response\n"
    )


def scenario_events(
    scenario: Scenario, project_id: str, run_id: str, now: datetime,
) -> list[ConversationEvent | GitHubEvent]:
    events: list[ConversationEvent | GitHubEvent] = []

    def envelope(label: str) -> dict:
        ref = f"simulation-{run_id}-{label}"
        return {
            "project_id": project_id, "external_ref": ref, "idempotency_key": ref,
            "occurred_at": now + timedelta(milliseconds=len(events)),
        }

    def meeting(label: str, title: str, text: str, participants: list[str]) -> None:
        events.append(ConversationEvent(
            **envelope(label), source="MEET", title=title, text=text, participants=participants,
        ))

    def commit(label: str, module: str, author: str, filename: str, patch: str) -> None:
        events.append(GitHubEvent(
            **envelope(label), event_type="COMMIT", repo_full_name=f"corepay/{module}", author=author,
            branch=f"demo/{module}/{run_id}", files=[GitHubFile(filename=filename, patch=patch)],
        ))

    match scenario:
        case Scenario.DRIFT_AND_BLINDSPOT:
            field = "settlement_reference"
            meeting(
                "agreement", "CorePay · Contrato de liquidación",
                "Asistieron Elena y Sofía. Carlos, dueño de payments-api, no asistió. "
                "Elena: Queda aprobado el cambio del contrato público de payments-api. "
                f"La API debe devolver HTTP 422 si falta el campo {field}. Sofía confirma la decisión.",
                ["Elena", "Sofía"],
            )
            commit("change", "payments-api", "corepay-carlos", "src/settlement.py", contract_patch("settlement", field))
        case Scenario.DUPLICATE_SILENT_WIP:
            commit("payments", "payments-api", "corepay-carlos", "src/payments_response.py",
                   duplicate_patch("payment_response", "correlation_id"))
            commit("auth", "auth-service", "corepay-diego", "src/auth_response.py",
                   duplicate_patch("respuesta_autenticacion", "id_correlacion"))
        case Scenario.DEDUP_AND_EVOLUTION:
            field = "reconciliation_reference"
            original = f"En el contrato público de payments-api, la API debe devolver HTTP 422 si falta el campo {field}."
            meeting(
                "agreement", "CorePay · Regla de reconciliación",
                f"Asistieron Carlos y Elena. Carlos, dueño de payments-api: Se aprueba esta regla. "
                f"{original} Elena confirma el acuerdo.",
                ["Elena", "Carlos"],
            )
            commit("change-1", "payments-api", "corepay-carlos", "src/reconciliation.py", contract_patch("reconcile", field))
            commit("change-2", "payments-api", "corepay-carlos", "src/legacy.py", contract_patch("legacy_reconcile", field))
            meeting(
                "replacement", "CorePay · Revocación de la regla de reconciliación",
                f"Carlos y Elena aprueban reemplazar explícitamente el acuerdo anterior de payments-api: {original} "
                f"Esa regla queda revocada. Desde ahora, {field} es opcional y si falta la API debe devolver HTTP 200.",
                ["Elena", "Carlos"],
            )
    return events
