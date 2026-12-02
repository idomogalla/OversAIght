"""Imprime el SHA que se graba en la imagen, incluso si construye el script anterior del servidor."""
import os
import re
from pathlib import Path


def commit_del_clon(git: Path) -> str:
    """Lee HEAD del contexto local que permite .dockerignore (rama suelta, empaquetada o HEAD directo)."""
    head = git / "HEAD"
    if not head.is_file():
        return ""
    valor = head.read_text(encoding="utf-8", errors="surrogateescape").strip()
    if not valor.startswith("ref: "):
        return valor
    ref = valor.removeprefix("ref: ")
    rama = git / ref
    if not rama.resolve().is_relative_to((git / "refs/heads").resolve()):
        return ""
    if rama.is_file():
        return rama.read_text(encoding="utf-8").strip()
    empaquetadas = git / "packed-refs"
    if empaquetadas.is_file():
        for linea in empaquetadas.read_text(encoding="utf-8", errors="surrogateescape").splitlines():
            sha, _, nombre = linea.partition(" ")
            if nombre == ref:
                return sha
    return ""


if __name__ == "__main__":
    argumento = os.getenv("OVERSAIGHT_COMMIT")
    checkout = commit_del_clon(Path(__file__).resolve().parents[1] / ".git")
    if argumento and checkout and argumento != checkout:
        raise SystemExit("OVERSAIGHT_COMMIT no coincide con el HEAD del checkout.")
    sha = argumento or checkout
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha):
        raise SystemExit("Falta el SHA del checkout. Pasá el SHA completo en el argumento OVERSAIGHT_COMMIT.")
    print(sha)
