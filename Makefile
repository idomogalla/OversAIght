# OversAIght — pipeline agéntico y evaluación (paquete agent/).
# Variables: PROVIDER=openai|openrouter|gemini|ollama  MODEL=<id>  SPLIT=dev|test|all
PROVIDER ?= openai
MODEL    ?=
SPLIT    ?= test
RUN      := uv run --package oversaight-agent oversaight
LLM      := --provider $(PROVIDER) $(if $(MODEL),--model $(MODEL),)
MODEL_TAG = $(if $(MODEL),$(subst /,-,$(MODEL)),default)

.PHONY: help setup test gt-prefill b2 b1 agent eval all ingest clean-runs

help:
	@echo "make setup        instala el workspace (uv sync)"
	@echo "make test         tests sin llamadas pagas (MVP + agente)"
	@echo "make gt-prefill   regenera la pre-anotación del ground truth (pisa los JSON)"
	@echo "make b2           baseline determinístico (sin LLM)"
	@echo "make b1           baseline zero-shot        PROVIDER=... MODEL=..."
	@echo "make agent        agente con herramientas    PROVIDER=... MODEL=..."
	@echo "make eval         puntúa las corridas en runs/ y escribe reports/evaluacion.md"
	@echo "make all          b2 + b1 + agent + eval"
	@echo "make ingest PDFS='data/corpus/pdf/*.pdf'   pipeline completo con historial y alertas"

setup:
	uv sync

test:
	cd agent && uv run pytest -q
	cd workflow && uv run python -m unittest discover -s tests

gt-prefill:
	cd agent && uv run python scripts/build_ground_truth_prefill.py

b2:
	$(RUN) predict --system deterministic --split $(SPLIT) --run-name deterministic

b1:
	$(RUN) predict --system zero_shot --split $(SPLIT) $(LLM) --run-name zero_shot_$(MODEL_TAG)

agent:
	$(RUN) predict --system agent --split $(SPLIT) $(LLM) --run-name agent_$(MODEL_TAG)

eval:
	$(RUN) score $(wildcard runs/agent_*) $(wildcard runs/zero_shot_*) $(wildcard runs/deterministic) --split $(SPLIT)

all: b2 b1 agent eval

ingest:
	$(RUN) ingest $(PDFS) $(LLM)

clean-runs:
	rm -rf runs reports
