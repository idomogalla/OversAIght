@AGENTS.md

# Solo para Claude Code

Las reglas del repo están en `AGENTS.md` (importado arriba). Acá va únicamente lo propio de Claude Code.

- Empezá cada spec en modo plan: leé la spec, proponé el plan y esperá el visto bueno antes de editar.
- Antes de cerrar una spec, pasala por el subagente `spec-reviewer` (`.claude/agents/spec-reviewer.md`).
  Si todavía no existe, avisá y cerrá sin él.
- Entre una spec y la siguiente, `/clear`: cada spec arranca con el contexto limpio.
