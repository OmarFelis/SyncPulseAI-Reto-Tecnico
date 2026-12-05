"""Prepara y observa la prueba manual de CorePay en el entorno local."""

import argparse
import asyncio
import hashlib
import hmac
import json
import re
from datetime import datetime
from getpass import getpass

import httpx
from pymongo.errors import PyMongoError

from app.core.config import Settings
from app.core.database import create_mongo_client
from app.services.delivery import EMAIL
from scripts.init_indexes import create_btree_indexes, create_vector_index, wait_for_vector_index
from scripts.seed_corepay import COREPAY
from scripts.verify_t07 import show_diagnostics

TEST_DIRECTORY = "syncpulse-e2e"
GITHUB_WEBHOOK = "http://127.0.0.1:5678/webhook/syncpulse/github"


def demo_topology(repo: str, email: str, github_author: str) -> dict:
    topology = COREPAY.model_dump(mode="json")
    for member in topology["members"]:
        member["emails"] = [email] if member["member_id"] == "sofia" else []
        if member["member_id"] == "carlos":
            member["github_handle"] = github_author
    for module in topology["modules"]:
        if module["module_id"] == "mobile-checkout":
            module.update(repo_full_name=repo, path_prefixes=[TEST_DIRECTORY])
    return {**topology, "is_demo": True, "is_manual_e2e": True}


async def prepare(uri: str, database_name: str, repo: str, email: str, github_author: str) -> None:
    topology = demo_topology(repo, email, github_author)
    async with create_mongo_client(uri) as mongo:
        database = mongo[database_name]
        projects = database.projects_topology
        selector = {"slug": COREPAY.slug}
        existing = await projects.find_one(selector, {"_id": 0})
        if existing is not None and existing != topology:
            raise RuntimeError("La topología existente difiere de la prueba. Usa un nombre de base nuevo.")
        await create_btree_indexes(database)
        vector = await create_vector_index(database)
        await wait_for_vector_index(vector, 240)
        await projects.update_one(selector, {"$setOnInsert": topology}, upsert=True)
    print(f"{database_name}: CorePay de prueba preparado e idx_vector_knowledge en READY.")


async def inspect(uri: str, database_name: str, event_id: str) -> None:
    async with create_mongo_client(uri) as mongo:
        await show_diagnostics(mongo[database_name], event_id)


def deliver(repo: str, commit: str, branch: str, timestamp: str, secret: str) -> None:
    occurred_at = datetime.fromisoformat(timestamp)
    if occurred_at.utcoffset() is None:
        raise ValueError("Indica la fecha del commit con zona horaria.")
    body = json.dumps({
        "repository": {"full_name": repo},
        "ref": f"refs/heads/{branch}",
        "commits": [{
            "id": commit,
            "timestamp": occurred_at.isoformat(),
            "url": f"https://github.com/{repo}/commit/{commit}",
        }],
    }, separators=(",", ":")).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    with httpx.Client(timeout=15, trust_env=False) as client:
        response = client.post(GITHUB_WEBHOOK, content=body, headers={
            "Content-Type": "application/json",
            "X-GitHub-Event": "push",
            "X-Hub-Signature-256": f"sha256={signature}",
        })
    print(f"n8n HTTP {response.status_code}: {response.text}")
    if response.status_code != 202:
        raise RuntimeError("La entrega no quedó en cola en n8n. Revisa el resultado del webhook.")


def manual_database(value: str) -> str:
    if not re.fullmatch(r"syncpulse_manual_[a-zA-Z0-9_]{1,32}", value):
        raise argparse.ArgumentTypeError("Usa una base aislada con prefijo syncpulse_manual_.")
    return value


def github_repository(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value):
        raise argparse.ArgumentTypeError("Indica un repositorio de prueba en formato dueño/repo.")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    setup = commands.add_parser("prepare", help="Crea la base aislada y carga CorePay.")
    setup.add_argument("database", type=manual_database)
    setup.add_argument("--repo", required=True, type=github_repository)
    setup.add_argument("--github-author", help="Cuenta GitHub del autor. Por defecto, el dueño del repo.")

    diagnostic = commands.add_parser("inspect", help="Consulta un evento de la prueba en Atlas.")
    diagnostic.add_argument("database", type=manual_database)
    diagnostic.add_argument("event_id")

    delivery = commands.add_parser("deliver", help="Entrega un push firmado al webhook local de n8n.")
    delivery.add_argument("--repo", required=True, type=github_repository)
    delivery.add_argument("--commit", required=True)
    delivery.add_argument("--branch", required=True)
    delivery.add_argument("--timestamp", required=True)

    args = parser.parse_args()
    try:
        if args.command == "deliver":
            if not re.fullmatch(r"[a-fA-F0-9]{40}", args.commit) or not args.branch.strip():
                parser.error("Indica el SHA completo de un commit publicado y el nombre de su rama.")
            secret = getpass("Secreto del webhook GitHub configurado en n8n: ")
            if not secret:
                parser.error("El secreto es obligatorio.")
            deliver(args.repo, args.commit, args.branch, args.timestamp, secret)
        else:
            settings = Settings.from_environment()
            if not settings.mongodb_uri:
                parser.error("Configura MONGODB_URI para el clúster de desarrollo.")
            if args.command == "prepare":
                email = input("Buzón de prueba que controlas, asignado a Sofía: ").strip()
                if not EMAIL.fullmatch(email):
                    parser.error("Indica un correo válido.")
                author = args.github_author or args.repo.split("/", 1)[0]
                asyncio.run(prepare(settings.mongodb_uri, args.database, args.repo, email, author))
            else:
                asyncio.run(inspect(settings.mongodb_uri, args.database, args.event_id))
    except (RuntimeError, ValueError) as error:
        parser.exit(1, f"Prueba manual pendiente: {error}\n")
    except (PyMongoError, OSError) as error:
        parser.exit(1, f"Prueba manual pendiente: revisa Atlas y los permisos ({type(error).__name__}).\n")
    except httpx.RequestError:
        parser.exit(1, "Prueba manual pendiente: n8n no está accesible en el puerto 5678.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
