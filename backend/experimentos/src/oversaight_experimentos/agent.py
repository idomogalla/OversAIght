"""Agente de extracción con tool calling y verificación-reintento.

El LLM no devuelve un JSON gigante de una vez: completa la ficha por
secciones con herramientas tipadas. Cada `submit_*` valida contra el PDF
(cita literal, valor presente en la página, escala de rating, consistencia
de períodos) y devuelve los errores para que el modelo corrija. `finish`
corre la validación completa; si quedan errores y hay intentos, el loop
sigue. Al agotar turnos o intentos se entrega lo que haya y el router
decide el estado de cada observación.

La tabla financiera se envía como estructura (columnas definidas una vez +
filas) y Python la expande a observaciones: menos tokens de salida y menos
errores de asignación período↔valor que pedir cada celda por separado.
"""

from __future__ import annotations

import copy
import json
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel, Field, ValidationError

from oversaight_experimentos.catalog import BY_ID
from oversaight_experimentos.llm import ChatModel, ToolCall, UsageTracker
from oversaight_experimentos.numbers import fold
from oversaight_experimentos.parsing import ParsedDocument
from oversaight_experimentos.prompts import AGENT_PROMPT_VERSION, AGENT_SYSTEM, AGENT_USER
from oversaight_experimentos.schema import (
    Currency,
    Evidence,
    MetricId,
    MetricObservation,
    PeriodType,
    QualitativeFactor,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
    Scale,
    _Strict,
)
from oversaight_experimentos.store import Store, issuer_key_for
from oversaight_experimentos.validation import (
    Issue,
    summarize,
    validate_extraction,
    validate_factors,
    validate_metrics,
    validate_ratings,
    validate_report_info,
)

# --------------------------------------------------------------------------- tool args


class ColumnSpec(_Strict):
    column_id: str = Field(min_length=1, description="Identificador corto, p. ej. «c1».")
    header: str = Field(min_length=1, description="Encabezado tal como figura, p. ej. «sep-24 9 meses».")
    period_end: str = Field(description="YYYY-MM")
    period_months: int = Field(ge=1, le=12)
    period_type: PeriodType


class CellValue(_Strict):
    column_id: str
    value_raw: str = Field(min_length=1)


class RowSpec(_Strict):
    metric: MetricId
    label_original: str = Field(min_length=1, description="Rótulo de la fila tal como figura.")
    page: int | None = Field(default=None, description="Página de la fila si difiere de la tabla.")
    values: list[CellValue] = Field(min_length=1)


class FinancialTableArgs(_Strict):
    table_title: str = Field(min_length=1, description="Título tal como figura.")
    page: int = Field(ge=1, description="Página donde empieza la tabla.")
    currency: Currency
    scale: Scale = Field(description="Escala de los montos de la tabla.")
    currency_basis: str | None = None
    columns: list[ColumnSpec] = Field(min_length=1)
    rows: list[RowSpec] = Field(min_length=1)


class RatingsArgs(_Strict):
    ratings: list[RatingObservation]


class FactorsArgs(_Strict):
    factors: list[QualitativeFactor]


class SearchArgs(_Strict):
    query: str = Field(min_length=2)
    max_hits: int = Field(default=8, ge=1, le=20)


class ReadPagesArgs(_Strict):
    pages: list[int] = Field(min_length=1, max_length=4)


class FinishArgs(_Strict):
    comparability_notes: list[str] = Field(default_factory=list)


class NoArgs(_Strict):
    pass


def _inline(schema: dict[str, Any]) -> dict[str, Any]:
    """Inline $refs and drop titles: some OpenAI-compatible backends reject $defs."""

    defs = schema.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                target = copy.deepcopy(defs[node["$ref"].split("/")[-1]])
                return walk(target)
            return {k: walk(v) for k, v in node.items() if k != "title"}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


def _tool(name: str, description: str, model: type[BaseModel]) -> dict[str, Any]:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": _inline(model.model_json_schema())}}


TOOLS = [
    _tool("submit_report_info", "Registra emisor, agencia, fecha y tipo de informe.", ReportInfo),
    _tool("get_issuer_history", "Devuelve calificaciones y columnas de informes previos del mismo "
          "emisor (anteriores a la fecha de este informe). Requiere submit_report_info.", NoArgs),
    _tool("submit_ratings", "Registra TODAS las calificaciones del informe (reemplaza el envío previo).",
          RatingsArgs),
    _tool("submit_financial_table", "Registra la tabla resumen financiero: columnas de período una vez "
          "y filas del catálogo con sus valores literales (reemplaza un envío previo con el mismo título).",
          FinancialTableArgs),
    _tool("submit_factors", "Registra TODOS los factores cualitativos (reemplaza el envío previo).",
          FactorsArgs),
    _tool("search_document", "Busca un texto en el documento y devuelve página y línea de cada aparición.",
          SearchArgs),
    _tool("read_pages", "Devuelve el texto de hasta 4 páginas.", ReadPagesArgs),
    _tool("finish", "Termina: corre la validación completa. Si hay errores, corregilos y volvé a llamar.",
          FinishArgs),
]

# --------------------------------------------------------------------------- state


@dataclass
class AgentConfig:
    max_turns: int = 16
    max_finish_attempts: int = 3
    max_tokens: int = 16000
    issue_limit: int = 25


@dataclass
class AgentResult:
    extraction: ReportExtraction | None
    issues: list[Issue]
    trace: list[dict[str, Any]]
    turns: int
    finished: bool
    prompt_version: str = AGENT_PROMPT_VERSION
    error: str | None = None


@dataclass
class _State:
    info: ReportInfo | None = None
    ratings: list[RatingObservation] = field(default_factory=list)
    tables: dict[str, list[MetricObservation]] = field(default_factory=dict)
    factors: list[QualitativeFactor] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    finish_attempts: int = 0
    finished: bool = False

    def extraction(self) -> ReportExtraction | None:
        if self.info is None:
            return None
        return ReportExtraction(
            report=self.info,
            ratings=self.ratings,
            metrics=[m for rows in self.tables.values() for m in rows],
            factors=self.factors,
            comparability_notes=self.notes,
        )


def expand_table(args: FinancialTableArgs) -> tuple[list[MetricObservation], list[str]]:
    """Turn a column/row table submission into flat observations."""

    cols = {c.column_id: c for c in args.columns}
    out: list[MetricObservation] = []
    errors: list[str] = []
    for r_i, row in enumerate(args.rows):
        kind = BY_ID[row.metric].kind
        for cell in row.values:
            col = cols.get(cell.column_id)
            if col is None:
                errors.append(f"rows[{r_i}] ({row.metric}): column_id «{cell.column_id}» no definido.")
                continue
            try:
                out.append(MetricObservation(
                    metric=row.metric,
                    label_original=row.label_original,
                    value_raw=cell.value_raw,
                    kind=kind,
                    currency=args.currency,
                    scale=args.scale if kind == "currency" else None,
                    currency_basis=args.currency_basis,
                    period_end=col.period_end,
                    period_months=col.period_months,
                    period_type=col.period_type,
                    origin="extracted",
                    evidence=[Evidence(page=row.page or args.page, quote=row.label_original,
                                       table=args.table_title, row=row.label_original,
                                       column=col.header)],
                ))
            except ValidationError as exc:
                errors.append(f"rows[{r_i}] ({row.metric}, {col.column_id}): {_short(exc)}")
    return out, errors


def _short(exc: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5])


# --------------------------------------------------------------------------- agent


class ExtractionAgent:
    def __init__(self, model: ChatModel, store: Store | None = None,
                 config: AgentConfig | None = None) -> None:
        self.model = model
        self.store = store
        self.config = config or AgentConfig()

    def run(self, doc: ParsedDocument, tracker: UsageTracker | None = None) -> AgentResult:
        tracker = tracker or UsageTracker(self.model.provider, self.model.model)
        state = _State()
        trace: list[dict[str, Any]] = []
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": AGENT_SYSTEM},
            {"role": "user", "content": AGENT_USER.format(
                file_name=doc.path.name, document=doc.text_with_markers())},
        ]
        handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "submit_report_info": lambda a: self._report_info(doc, state, a),
            "get_issuer_history": lambda a: self._history(doc, state),
            "submit_ratings": lambda a: self._ratings(doc, state, a),
            "submit_financial_table": lambda a: self._table(doc, state, a),
            "submit_factors": lambda a: self._factors(doc, state, a),
            "search_document": lambda a: self._search(doc, a),
            "read_pages": lambda a: self._read(doc, a),
            "finish": lambda a: self._finish(doc, state, a),
        }

        turns = 0
        nudges = 0
        try:
            while turns < self.config.max_turns and not state.finished:
                turns += 1
                resp = self.model.chat(messages, tools=TOOLS, max_tokens=self.config.max_tokens)
                tracker.record("extraction", resp)
                messages.append(resp.assistant_message)
                if not resp.tool_calls:
                    nudges += 1
                    trace.append({"turn": turns, "tool": None, "note": "sin tool calls"})
                    if nudges > 2:
                        break
                    messages.append({"role": "user", "content":
                                     "Continuá usando las herramientas submit_* y terminá con finish."})
                    continue
                for call in resp.tool_calls:
                    t0 = time.perf_counter()
                    result = self._dispatch(handlers, call)
                    trace.append({
                        "turn": turns, "tool": call.name,
                        "ok": result.get("ok", True),
                        "errors": result.get("n_errors", 0),
                        "warnings": result.get("n_warnings", 0),
                        # Solo para la traza (no se le muestra al modelo): qué controles fallaron.
                        "codes": result.pop("_codes", None),
                        "ms": round((time.perf_counter() - t0) * 1000, 1),
                    })
                    messages.append({"role": "tool", "tool_call_id": call.id,
                                     "content": json.dumps(result, ensure_ascii=False)})
        except Exception as exc:  # noqa: BLE001 - keep partial work, report the failure
            ex = state.extraction()
            return AgentResult(ex, validate_extraction(doc, ex) if ex else [], trace, turns,
                               False, error=f"{type(exc).__name__}: {exc}")

        ex = state.extraction()
        issues = validate_extraction(doc, ex) if ex else []
        return AgentResult(ex, issues, trace, turns, state.finished,
                           error=None if ex else "el agente no registró los datos del informe")

    # ------------------------------------------------------------------ handlers

    def _dispatch(self, handlers, call: ToolCall) -> dict[str, Any]:
        if call.parse_error:
            return {"ok": False, "error": call.parse_error, "_codes": {"invalid_json": 1}}
        handler = handlers.get(call.name)
        if handler is None:
            return {"ok": False, "error": f"herramienta desconocida: {call.name}",
                    "_codes": {"unknown_tool": 1}}
        try:
            return handler(call.arguments)
        except ValidationError as exc:
            return {"ok": False, "n_errors": len(exc.errors()),
                    "error": "argumentos inválidos para el esquema", "details": _short(exc),
                    "_codes": {"schema": len(exc.errors())}}

    def _feedback(self, issues: list[Issue], extra_errors: list[str] | None = None) -> dict[str, Any]:
        errors = [i for i in issues if i.level == "error"]
        warnings = [i for i in issues if i.level == "warning"]
        out: dict[str, Any] = {
            "ok": not errors and not extra_errors,
            "n_errors": len(errors) + len(extra_errors or []),
            "n_warnings": len(warnings),
        }
        if issues:
            out["validation"] = summarize(issues, self.config.issue_limit)
            out["_codes"] = dict(Counter(i.code for i in issues))
        if extra_errors:
            out["schema_errors"] = extra_errors[: self.config.issue_limit]
        return out

    def _report_info(self, doc, state: _State, args) -> dict[str, Any]:
        state.info = ReportInfo.model_validate(args)
        return self._feedback(validate_report_info(doc, state.info))

    def _history(self, doc, state: _State) -> dict[str, Any]:
        if state.info is None:
            return {"ok": False, "error": "primero llamá a submit_report_info."}
        if self.store is None:
            return {"ok": True, "previous_reports": [], "note": "sin base histórica configurada."}
        key = issuer_key_for(doc.path.name, state.info.issuer_name)
        return {"ok": True, **self.store.history_summary(key, before=state.info.report_date)}

    def _ratings(self, doc, state: _State, args) -> dict[str, Any]:
        state.ratings = RatingsArgs.model_validate(args).ratings
        agency = state.info.agency if state.info else None
        report_date = state.info.report_date if state.info else None
        return self._feedback(validate_ratings(doc, agency, state.ratings, report_date))

    def _table(self, doc, state: _State, args) -> dict[str, Any]:
        table = FinancialTableArgs.model_validate(args)
        rows, errors = expand_table(table)
        state.tables[table.table_title] = rows
        agency = state.info.agency if state.info else None
        result = self._feedback(validate_metrics(doc, rows, agency), errors)
        result["observations"] = len(rows)
        return result

    def _factors(self, doc, state: _State, args) -> dict[str, Any]:
        state.factors = FactorsArgs.model_validate(args).factors
        return self._feedback(validate_factors(doc, state.factors))

    def _search(self, doc: ParsedDocument, args) -> dict[str, Any]:
        a = SearchArgs.model_validate(args)
        q = fold(a.query)
        hits = []
        for p in range(1, doc.n_pages + 1):
            for line in doc.pages[p - 1].splitlines():
                if q in fold(line):
                    hits.append({"page": p, "line": " ".join(line.split())[:240]})
                    if len(hits) >= a.max_hits:
                        return {"ok": True, "hits": hits}
        return {"ok": True, "hits": hits}

    def _read(self, doc: ParsedDocument, args) -> dict[str, Any]:
        a = ReadPagesArgs.model_validate(args)
        return {"ok": True, "text": doc.text_with_markers(a.pages)}

    def _finish(self, doc, state: _State, args) -> dict[str, Any]:
        state.notes = FinishArgs.model_validate(args).comparability_notes
        state.finish_attempts += 1
        ex = state.extraction()
        if ex is None:
            return {"ok": False, "n_errors": 1, "error": "falta submit_report_info."}
        issues = validate_extraction(doc, ex)
        has_errors = any(i.level == "error" for i in issues)
        if has_errors and state.finish_attempts < self.config.max_finish_attempts:
            out = self._feedback(issues)
            out["instruction"] = (f"Quedan errores (intento {state.finish_attempts} de "
                                  f"{self.config.max_finish_attempts}). Corregí y volvé a llamar finish.")
            return out
        state.finished = True
        out = self._feedback(issues)
        out["status"] = "finalizado"
        return out
