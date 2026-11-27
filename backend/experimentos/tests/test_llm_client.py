from openai.types.chat import ChatCompletion

from oversaight_experimentos.llm import OpenAICompatibleChatModel, Usage, UsageTracker, estimate_cost


def _completion(**message):
    return ChatCompletion.model_validate({
        "id": "x", "object": "chat.completion", "created": 0, "model": "gpt-5-mini",
        "choices": [{"index": 0, "finish_reason": "tool_calls",
                     "message": {"role": "assistant", "content": None, **message}}],
        "usage": {"prompt_tokens": 1200, "completion_tokens": 300, "total_tokens": 1500,
                  "prompt_tokens_details": {"cached_tokens": 1000}},
    })


def test_openai_compatible_parses_tool_calls(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    model = OpenAICompatibleChatModel(provider="openai", model="gpt-5-mini")
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return _completion(tool_calls=[
            {"id": "c1", "type": "function", "function": {"name": "finish", "arguments": '{"comparability_notes": []}'}},
            {"id": "c2", "type": "function", "function": {"name": "read_pages", "arguments": "{bad json"}},
        ])

    monkeypatch.setattr(model.client.chat.completions, "create", fake_create)
    resp = model.chat([{"role": "user", "content": "hola"}], tools=[{"type": "function", "function": {
        "name": "finish", "parameters": {"type": "object"}}}])

    assert captured["max_completion_tokens"] == 16000 and captured["tool_choice"] == "auto"
    assert resp.tool_calls[0].arguments == {"comparability_notes": []}
    assert resp.tool_calls[1].parse_error  # JSON inválido se devuelve al modelo, no rompe el loop
    assert resp.usage == Usage(1200, 300, 1000)
    assert resp.assistant_message["tool_calls"][0]["function"]["name"] == "finish"


def test_gemini_and_ollama_presets(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    g = OpenAICompatibleChatModel(provider="gemini")
    assert "generativelanguage.googleapis.com" in str(g.client.base_url)
    assert g.max_tokens_param == "max_tokens"
    o = OpenAICompatibleChatModel(provider="ollama", model="qwen2.5:14b")
    assert "11434" in str(o.client.base_url)


def test_cost_uses_pricing_file():
    cost = estimate_cost("gpt-5-mini", Usage(1_000_000, 100_000, 500_000))
    assert cost == round((500_000 * 0.25 + 500_000 * 0.025 + 100_000 * 2.0) / 1_000_000, 6)
    assert estimate_cost("modelo-sin-precio", Usage(10, 10)) is None
    t = UsageTracker("openai", "gpt-5-mini")
    assert t.as_dict()["total"]["calls"] == 0


def test_costo_de_la_api_si_vino_en_todas_las_llamadas(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    model = OpenAICompatibleChatModel(provider="openrouter", model="gpt-5-mini")
    respuestas = []

    def fake_create(**kwargs):
        completion = _completion(content="hola")
        if respuestas:
            completion.usage.cost = 0.002  # OpenRouter suma el costo al uso
        respuestas.append(completion)
        return completion

    monkeypatch.setattr(model.client.chat.completions, "create", fake_create)
    t = UsageTracker("openrouter", "gpt-5-mini")
    t.record("a", model.chat([{"role": "user", "content": "x"}]))  # sin costo de la API: precios
    t.record("b", model.chat([{"role": "user", "content": "x"}]))
    t.record("b", model.chat([{"role": "user", "content": "x"}]))

    etapas = t.as_dict()["stages"]
    assert etapas["a"]["cost_usd"] == estimate_cost("gpt-5-mini", Usage(1200, 300, 1000))
    assert etapas["b"]["cost_usd"] == 0.004
    assert t.as_dict()["total"]["cost_usd"] == round(etapas["a"]["cost_usd"] + 0.004, 6)


def test_uso_registra_razonamiento_y_escritura_en_cache(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    model = OpenAICompatibleChatModel(provider="openrouter", model="gpt-5-mini")

    def fake_create(**kwargs):
        datos = _completion(content="hola").model_dump()
        datos["usage"]["prompt_tokens_details"]["cache_write_tokens"] = 100  # campo de OpenRouter
        datos["usage"]["completion_tokens_details"] = {"reasoning_tokens": 250}
        return ChatCompletion.model_validate(datos)

    monkeypatch.setattr(model.client.chat.completions, "create", fake_create)
    t = UsageTracker("openrouter", "gpt-5-mini")
    t.record("a", model.chat([{"role": "user", "content": "x"}]))

    total = t.as_dict()["total"]
    assert (total["cache_write_tokens"], total["reasoning_tokens"]) == (100, 250)


def test_sanitize_tools_for_gemini():
    import json

    from oversaight_experimentos.agent import TOOLS
    from oversaight_experimentos.llm import sanitize_tools

    text = json.dumps(sanitize_tools(TOOLS))
    assert "additionalProperties" not in text and '"null"' not in text and "anyOf" not in text
    assert '"nullable": true' in text


def test_narrative_grounding_rejects_invented_numbers():
    from oversaight_experimentos.alerts import Alert
    from oversaight_experimentos.llm import ScriptedChatModel, text_response
    from oversaight_experimentos.narrative import write_narratives

    def alert():
        return Alert("rating_change", "medium", "Suba de calificación: Emisor A+(arg) → AA-(arg)",
                     {"previous_rating": "A+(arg)", "new_rating": "AA-(arg)", "notches": 1},
                     [{"report_date": "2025-10-13", "page": 1, "quote": "Emisor de Largo Plazo AA-(arg)"}])

    good, bad = alert(), alert()
    write_narratives([good], ScriptedChatModel([text_response("FIX subió la nota 1 escalón a AA-(arg) [p. 1].")]))
    write_narratives([bad], ScriptedChatModel([text_response("Subió 2 escalones; EBITDA +35% [p. 4].")]))
    assert good.narrative.startswith("FIX subió")
    assert bad.narrative.startswith("Suba de calificación")  # se descartó y quedó la plantilla


def test_gemini_thought_signature_is_sent_back(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    model = OpenAICompatibleChatModel(provider="gemini", model="gemini-3.5-flash-lite")
    sig = {"google": {"thought_signature": "abc"}}
    monkeypatch.setattr(model.client.chat.completions, "create", lambda **kw: _completion(tool_calls=[
        {"id": "c1", "type": "function", "function": {"name": "finish", "arguments": "{}"},
         "extra_content": sig}]))
    resp = model.chat([{"role": "user", "content": "hola"}])
    assert resp.assistant_message["tool_calls"][0]["extra_content"] == sig


def test_daily_quota_is_not_retried():
    from oversaight_experimentos.llm import _retry_delay, is_quota_exhausted

    daily = "Error code: 429 - quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier"
    per_minute = "Error code: 429 - quotaId: GenerateContentInputTokensPerModelPerMinute-FreeTier, retryDelay: '27s'"
    assert is_quota_exhausted(daily) and not is_quota_exhausted(per_minute)
    assert not is_quota_exhausted(None)
    assert _retry_delay(Exception(per_minute), default=30) == 29


def test_pdf_part_depends_on_provider(tmp_path):
    import pytest

    from oversaight_experimentos.baselines.zero_shot import pdf_content_part

    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    assert pdf_content_part("gemini", pdf)["type"] == "image_url"
    assert pdf_content_part("openrouter", pdf)["file"]["filename"] == "x.pdf"
    with pytest.raises(ValueError):
        pdf_content_part("ollama", pdf)
