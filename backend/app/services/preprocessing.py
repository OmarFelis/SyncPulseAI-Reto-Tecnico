from io import StringIO
from itertools import islice
from pathlib import PurePosixPath

from app.models.ingest import GitHubFile
from app.models.topology import ProjectTopology

MAX_PATCH_LINES = 150
LOCKFILE_NAMES = {"package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "bun.lockb"}
DOCUMENT_EXTENSIONS = {".md", ".markdown", ".rst", ".adoc"}
BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".pdf", ".zip", ".gz", ".jar",
    ".woff", ".woff2", ".mp3", ".mp4", ".exe", ".bin", ".wasm",
}
NOISE_EXTENSIONS = DOCUMENT_EXTENSIONS | BINARY_EXTENSIONS | {".lock"}
GENERATED_SUFFIXES = (".g.dart", ".freezed.dart", "_pb2.py", "_pb2_grpc.py", ".min.js", ".min.css")


def is_noise_path(filename: str) -> bool:
    path = PurePosixPath(filename.casefold())
    return (
        path.name in LOCKFILE_NAMES
        or path.name in {"readme", "changelog", "license"}
        or path.suffix in NOISE_EXTENSIONS
        or path.name.endswith(GENERATED_SUFFIXES)
        or "__generated__" in path.parts
        or ".generated." in path.name
    )


def is_noise_file(file: GitHubFile) -> bool:
    if file.is_binary or file.is_generated:
        return True
    return is_noise_path(file.filename) and (
        file.previous_filename is None or is_noise_path(file.previous_filename)
    )


def clip_patch(patch: str | None) -> str | None:
    if patch is None:
        return None
    return "".join(islice(StringIO(patch), MAX_PATCH_LINES))


def resolve_members(
    topology: ProjectTopology, identities: list[str], *, github: bool = False
) -> tuple[list[str], list[str]]:
    members_by_alias: dict[str, set[str]] = {}
    for member in topology.members:
        aliases = [member.github_handle, *member.emails]
        if not github:
            aliases.extend([member.display_name, *member.meeting_aliases])
        for alias in aliases:
            key = alias.strip().casefold().removeprefix("@")
            members_by_alias.setdefault(key, set()).add(member.member_id)

    member_ids: set[str] = set()
    unresolved: set[str] = set()
    for identity in identities:
        candidates = members_by_alias.get(identity.strip().casefold().removeprefix("@"), set())
        if len(candidates) == 1:
            member_ids.update(candidates)
        else:
            unresolved.add(identity)
    return sorted(member_ids), sorted(unresolved)


def resolve_modules(topology: ProjectTopology, repo: str, filenames: list[str]) -> list[str]:
    matching = []
    for module in topology.modules:
        if module.repo_full_name.casefold() != repo.casefold():
            continue
        for prefix in module.path_prefixes:
            directory = prefix.rstrip("/")
            if not directory or any(
                name == directory or name.startswith(f"{directory}/") for name in filenames
            ):
                matching.append(module.module_id)
                break
    return sorted(matching)
