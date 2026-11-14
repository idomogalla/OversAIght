---
name: OversAIght pipeline
description: El repositorio tiene un solo pipeline de extracción y alertas.
---

El sistema que corre es `agent/` (`oversaight-agent`), contrato v0.2 en `schema.py`. B1, B1.5 y B2 son baselines de evaluación dentro de ese paquete, no otro producto.

**Why:** El MVP de EBITDA y la app de Replit se retiraron para que no haya dos contratos.

**How to apply:** No recrees `workflow/`, una UI ni una API salvo que te lo pidan. Los cambios de contrato se documentan en `SPECS.md` y en la sección 6.2 de la arquitectura.
