# OversAIght — pipeline agéntico y evaluación (paquete agent/).
# Variables: PROVIDER=openai|openrouter|gemini|ollama  MODEL=<id>  SPLIT=dev|test|all
PROVIDER ?= openai
MODEL    ?=
SPLIT    ?= test
RUN      := uv run --package oversaight-agent oversaight
LLM      := --provider $(PROVIDER) $(if $(MODEL),--model $(MODEL),)
MODEL_TAG = $(if $(MODEL),$(subst /,-,$(MODEL)),default)
# RUNS_DIR: dónde se guardan las corridas (por defecto OVERSAIGHT_RUNS_DIR o runs/).
RUNS_DIR ?= $(if $(OVERSAIGHT_RUNS_DIR),$(OVERSAIGHT_RUNS_DIR),runs)
# SEED=<n> fija la semilla del modelo y la agrega al nombre de la corrida (repeticiones).
SEED_FLAG = $(if $(SEED),--seed $(SEED),)
SEED_TAG = $(if $(SEED),_s$(SEED),)
# RESUME=1 saltea los informes ya procesados (p. ej. tras agotar la cuota del día).
RESUME_FLAG = $(if $(RESUME),--resume,)

.PHONY: help setup test gt-prefill b2 b1 b15 agent eval all ingest clean-runs

help:
	@echo "make setup        instala el workspace (uv sync)"
	@echo "make test         tests sin llamadas pagas (MVP + agente)"
	@echo "make gt-prefill   regenera la pre-anotación del ground truth (pisa los JSON)"
	@echo "make b2           baseline determinístico (sin LLM)"
	@echo "make b1           baseline zero-shot        PROVIDER=... MODEL=..."
	@echo "make b15          baseline zero-shot con el PDF adjunto, sin parser   PROVIDER=... MODEL=..."
	@echo "make agent        agente con herramientas    PROVIDER=... MODEL=..."
	@echo "make eval         puntúa las corridas en $(RUNS_DIR)/ y escribe reports/evaluacion.md"
	@echo "make all          b2 + b1 + b15 + agent + eval"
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
	$(RUN) predict --system zero_shot --split $(SPLIT) $(LLM) --run-name zero_shot_$(MODEL_TAG)$(SEED_TAG) $(SEED_FLAG) $(RESUME_FLAG)

b15:
	$(RUN) predict --system zero_shot_pdf --split $(SPLIT) $(LLM) --run-name zero_shot_pdf_$(MODEL_TAG)$(SEED_TAG) $(SEED_FLAG) $(RESUME_FLAG)

agent:
	$(RUN) predict --system agent --split $(SPLIT) $(LLM) --run-name agent_$(MODEL_TAG)$(SEED_TAG) $(SEED_FLAG) $(RESUME_FLAG)

eval:
	$(RUN) score $(wildcard $(RUNS_DIR)/agent_*) $(wildcard $(RUNS_DIR)/zero_shot_*) $(wildcard $(RUNS_DIR)/deterministic) --split $(SPLIT)

all: b2 b1 b15 agent eval

ingest:
	$(RUN) ingest $(PDFS) $(LLM)

clean-runs:
	rm -rf runs reports
