"""Skills y prompt del agente de monitoreo: archivos `.md` versionados junto a este módulo.

Cada skill es una carpeta `skills/<nombre>/` con un `SKILL.md` que empieza con un frontmatter YAML (`name`,
`description` y `version`) y sigue con las instrucciones. Divulgación progresiva: el prompt de sistema lista
solo nombre y descripción, y el agente lee el cuerpo con la tool `cargar_skill` cuando lo necesita. Las skills
de otro agente viven junto a su propio módulo y este no las ve.
"""
from dataclasses import dataclass
from pathlib import Path
from string import Template

import yaml

CARPETA = Path(__file__).parent
SKILLS = CARPETA / "skills"
PROMPT = CARPETA / "prompt_sistema.md"


@dataclass(frozen=True)
class Skill:
    """Una skill: nombre, descripción, versión y cuerpo."""

    nombre: str
    descripcion: str
    version: str
    cuerpo: str


def _partes(texto: str) -> tuple[dict, str]:
    """Frontmatter y cuerpo de un `.md` que empieza con `---`."""
    _, cabecera, cuerpo = texto.split("---", 2)
    return yaml.safe_load(cabecera), cuerpo.strip()


def cargar() -> dict[str, Skill]:
    """Las skills del agente, por nombre; el nombre del frontmatter tiene que ser el de su carpeta."""
    skills = {}
    for archivo in sorted(SKILLS.glob("*/SKILL.md")):
        cabecera, cuerpo = _partes(archivo.read_text(encoding="utf-8"))
        if cabecera["name"] != archivo.parent.name:
            raise ValueError(f"{archivo}: name {cabecera['name']!r} no es el de su carpeta")
        skills[cabecera["name"]] = Skill(cabecera["name"], cabecera["description"], str(cabecera["version"]),
                                         cuerpo)
    return skills


def prompt(skills: dict[str, Skill], **valores: str) -> tuple[str, str]:
    """El prompt de sistema con la lista de skills y los `valores` (`$nombre`), y su versión."""
    cabecera, cuerpo = _partes(PROMPT.read_text(encoding="utf-8"))
    lista = "\n".join(f"- `{s.nombre}`: {s.descripcion}" for s in skills.values())
    return Template(cuerpo).substitute(skills=lista, **valores), str(cabecera["version"])
