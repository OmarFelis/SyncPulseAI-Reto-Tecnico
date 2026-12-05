"""Comprueba la conectividad HTTPS de la demo de Render desde un equipo local."""

import argparse
from getpass import getpass
from urllib.parse import urlsplit

import httpx


def https_origin(value: str) -> str:
    url = urlsplit(value)
    if (
        url.scheme != "https" or not url.hostname or url.username or url.password
        or url.path not in ("", "/") or url.query or url.fragment
    ):
        raise argparse.ArgumentTypeError("Usa el origen HTTPS del servicio, sin ruta ni credenciales.")
    return f"https://{url.netloc}"


def check(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def expect(response: httpx.Response, status: int, label: str) -> httpx.Response:
    check(response.status_code == status, f"{label}: HTTP {response.status_code}, esperado {status}.")
    return response


def verify(client: httpx.Client, api: str, frontend: str, n8n: str, access_code: str) -> None:
    web = expect(client.get(frontend), 200, "Frontend")
    check("flutter_bootstrap.js" in web.text, "El sitio no está sirviendo la entrada de Flutter Web.")
    print("OK Flutter Web publicado.")

    base = f"{api}/api/v1"
    health = expect(client.get(f"{base}/system/health"), 200, "API y Atlas").json()
    check(health.get("mongodb") == "ok", "La API todavía no confirma la conexión con Atlas.")
    print("OK API HTTPS y Atlas.")

    expect(client.get(f"{n8n}/healthz/readiness"), 200, "n8n readiness")
    print("OK n8n disponible.")

    login = f"{base}/auth/demo-session"
    graph = f"{base}/projects/corepay/dependencies/graph"
    for url, method, request_headers in (
        (login, "POST", "content-type"),
        (graph, "GET", "authorization"),
    ):
        preflight = expect(client.options(url, headers={
            "Origin": frontend,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": request_headers,
        }), 200, f"CORS {method}")
        check(
            preflight.headers.get("Access-Control-Allow-Origin") == frontend,
            "CORS no devuelve el origen exacto del frontend.",
        )
    print("OK CORS para sesión y consultas autenticadas.")

    origin = {"Origin": frontend}
    expect(client.get(graph, headers=origin), 401, "Consulta sin JWT")
    expect(client.post(login, json={"role": "TECH_LEAD"}, headers=origin), 403, "Sesión sin código")
    for role in ("TECH_LEAD", "DEVELOPER"):
        session = expect(client.post(login, json={
            "role": role, "access_code": access_code,
        }, headers=origin), 200, f"Sesión de {role}").json()
        profile = session["profile"]
        check(profile["role"] == role and "corepay" in profile["projects"], f"Perfil inesperado de {role}.")
        headers = {**origin, "Authorization": f"Bearer {session['access_token']}"}
        result = expect(client.get(graph, headers=headers), 200, f"Mapa para {role}")
        check(result.headers.get("Access-Control-Allow-Origin") == frontend, "CORS no se aplicó al mapa.")
        check(len(result.json()["nodes"]) > 0, "El mapa de CorePay está vacío. Revisa su semilla en Atlas.")
        if role == "TECH_LEAD":
            status = expect(client.get(f"{base}/system/ai-status", headers=headers), 200, "Gateway IA").json()
            check(status.get("status") == "ok" and bool(status.get("models")), "El gateway de IA no está listo.")
    print("OK código de acceso, sesiones de Elena y Sofía, mapa y gateway de IA.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", required=True, type=https_origin)
    parser.add_argument("--frontend", required=True, type=https_origin)
    parser.add_argument("--n8n", required=True, type=https_origin)
    args = parser.parse_args()
    access_code = getpass("Código de acceso del demo: ").strip()
    if not access_code:
        parser.error("El código de acceso es obligatorio.")
    try:
        with httpx.Client(timeout=75, trust_env=False) as client:
            verify(client, args.api, args.frontend, args.n8n, access_code)
    except (RuntimeError, httpx.RequestError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"T-14 pendiente: {error}\n")
    print("Conectividad validada. Falta la prueba en incógnito con simulación, cierre y correo real.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
