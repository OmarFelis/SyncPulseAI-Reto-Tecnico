"""Check the T‑03 acceptance criteria against the local API backed by Atlas."""

import json
import sys
from http.client import HTTPConnection, HTTPException
from secrets import token_urlsafe

import jwt

from app.core.config import Settings

API = "/api/v1"
TOPOLOGY = f"{API}/projects/corepay/topology"
INTEGRATION = f"{API}/internal/integration/health"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def request(method: str, path: str, expected: int, *, headers=None, payload=None):
    headers = dict(headers or {})
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode()

    connection = HTTPConnection("127.0.0.1", 8000, timeout=15)
    try:
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        data = response.read()
        require(
            response.status == expected,
            f"{method} {path}: HTTP {response.status}, esperado {expected}.",
        )
        print(f"OK {method} {path} → {expected}")
        if response.headers.get("Content-Type", "").startswith("application/json"):
            return json.loads(data)
    finally:
        connection.close()


def verify(settings: Settings) -> None:
    health = request("GET", f"{API}/system/health", 200)
    require(health == {"status": "ok", "mongodb": "ok"}, "El ping a MongoDB debe indicar ok.")

    request("GET", f"{API}/auth/me", 401)
    request("GET", f"{API}/auth/me", 401, headers={"Authorization": "Bearer invalid"})
    headers_by_role = {}
    for role, member in (("TECH_LEAD", "elena"), ("DEVELOPER", "sofia")):
        session = request("POST", f"{API}/auth/demo-session", 200, payload={"role": role})
        token = session["access_token"]
        claims = jwt.decode(token, settings.jwt_secret_key, algorithms=["HS256"])
        require(
            claims["sub"] == member
            and claims["role"] == role
            and claims["projects"] == ["corepay"]
            and claims["exp"] - claims["iat"] == 28800,
            f"El JWT de {role} debe identificar a {member} en CorePay y durar 8 horas.",
        )
        headers = {"Authorization": f"Bearer {token}"}
        headers_by_role[role] = headers
        profile = request("GET", f"{API}/auth/me", 200, headers=headers)
        require(
            profile == session["profile"] and profile.get("member_id") == member,
            f"El perfil debe coincidir con la sesión de {role}.",
        )
        print(f"OK Sesión HS256 de {role} ({member}) con vigencia de 8 horas")

    request("GET", TOPOLOGY, 401)
    developer_headers = headers_by_role["DEVELOPER"]
    request("GET", f"{API}/projects/otro-proyecto/topology", 403, headers=developer_headers)
    topology = request("GET", TOPOLOGY, 200, headers=developer_headers)
    members = {member["member_id"] for member in topology["members"]}
    modules = {module["module_id"]: module for module in topology["modules"]}
    expected = {
        "payments-api": ("carlos", {"billing-webhooks"}),
        "mobile-checkout": ("sofia", {"payments-api", "auth-service"}),
        "auth-service": ("diego", set()),
        "billing-webhooks": ("elena", set()),
    }
    require(
        topology["slug"] == "corepay"
        and members == {"elena", "carlos", "sofia", "diego"}
        and len(topology["members"]) == 4
        and len(topology["modules"]) == 4
        and modules.keys() == expected.keys(),
        "CorePay debe contener los cuatro integrantes y módulos definidos.",
    )
    for module_id, (owner, dependencies) in expected.items():
        module = modules[module_id]
        require(
            module["owner_member_id"] == owner and set(module["depends_on_module_ids"]) == dependencies,
            f"El módulo {module_id} debe tener el dueño y las dependencias de la semilla.",
        )
    print("OK Topología de CorePay con cuatro integrantes y cuatro módulos conectados")

    request("GET", INTEGRATION, 401)
    request("GET", INTEGRATION, 403, headers={"X-Integration-Secret": token_urlsafe(32)})
    request("GET", INTEGRATION, 200, headers={"X-Integration-Secret": settings.integration_secret})

    request("GET", "/docs", 200)
    schema = request("GET", "/openapi.json", 200)
    topology_schema = schema["paths"][f"{API}/projects/{{project_id}}/topology"]
    require(
        topology_schema["get"]["security"] == [{"BearerJWT": []}]
        and schema["paths"][INTEGRATION]["get"]["security"] == [{"IntegrationSecret": []}],
        "OpenAPI debe declarar un candado JWT y otro de integración.",
    )
    print("OK Swagger distingue BearerJWT e IntegrationSecret")


def main() -> int:
    try:
        settings = Settings.from_environment()
        require(bool(settings.integration_secret), "Configura N8N_INTEGRATION_SECRET en .env.")
        verify(settings)
    except RuntimeError as error:
        print(f"T-03 pendiente: {error}", file=sys.stderr)
        return 1
    except (OSError, HTTPException):
        print("T-03 pendiente: revisa que la API local esté escuchando en 127.0.0.1:8000.", file=sys.stderr)
        return 1
    except (KeyError, TypeError, ValueError, jwt.InvalidTokenError):
        print("T-03 pendiente: la respuesta de la API o el JWT difiere del contrato.", file=sys.stderr)
        return 1
    print("T-03 validada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
