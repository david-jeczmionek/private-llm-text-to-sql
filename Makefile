# `make venv` creates .venv (needs python3.11 on PATH, or PYTHON3=/path/to/python3.11) and installs requirements.txt; `make venv-spider` adds the Spider packages. `make test` runs the fast tests. `make benchmark` reproduces the 60-question results: builds the
# demo database, serves Llama 3.2 3B, runs prompts v1 and v2 and redraws the figure. `make spider`
# reproduces the Spider section: downloads Spider and the official scorer, serves each model in
# turn, runs the 200-question subset, scores it with the official CLI, and rebuilds the error
# taxonomy and figures. `make rescore-benchmark` and `make rescore` recomputes every score from the saved queries, no model.
PY ?= .venv/bin/python
PYTHON3 ?= python3.11
HARDWARE ?= $(shell uname -sm)
BENCH_THREADS ?= 8
SPIDER_THREADS ?= 4
SPIDER_MODELS ?= llama-3.2-3b qwen2.5-coder-7b
export LLM_URL ?= http://127.0.0.1:8081

.PHONY: all venv venv-spider test rounding-check data benchmark rescore rescore-benchmark spider-data spider spider-report

all: test benchmark spider

venv:
	$(PYTHON3) -m venv .venv
	$(PY) -m pip install -r requirements.txt

venv-spider: venv
	$(PY) -m pip install -r requirements-spider.txt

test:
	$(PY) -m pytest -q

# Needs data/company.db (make data) and, for the Spider part, the Spider data (make spider-data).
rounding-check:
	$(PY) -m eval.rounding_check

data:
	$(PY) -m t2sql.seed

benchmark: data
	THREADS=$(BENCH_THREADS) ./scripts/serve_model.sh
	hw="$(HARDWARE), llama.cpp in Docker, $(BENCH_THREADS) CPU threads"; \
	  $(PY) -m eval.run_eval --prompt v1 --hardware "$$hw" && \
	  $(PY) -m eval.run_eval --prompt v2 --hardware "$$hw"; \
	  status=$$?; docker stop t2sql-llm; exit $$status
	$(PY) -m eval.plot

# Benchmark part of rescore: needs no Spider data and no model.
rescore-benchmark: data
	$(PY) -m eval.run_eval --prompt v1 --rescore
	$(PY) -m eval.run_eval --prompt v2 --rescore
	$(PY) -m eval.plot

rescore: data
	$(PY) -m eval.run_eval --prompt v1 --rescore
	$(PY) -m eval.run_eval --prompt v2 --rescore
	$(PY) -m eval.plot
	for m in $(SPIDER_MODELS); do \
	  $(PY) -m eval.run_spider --tag $$m --rescore && $(PY) -m eval.spider_official_cli --tag $$m || exit 1; \
	done
	$(MAKE) spider-report

spider-data:
	PYTHON=$(PY) ./scripts/download_spider.sh

spider: spider-data
	for m in $(SPIDER_MODELS); do \
	  case $$m in \
	    llama-3.2-3b) label="Llama 3.2 3B Instruct (Q4_K_M)" ;; \
	    qwen2.5-coder-7b) label="Qwen2.5-Coder 7B Instruct (Q4_K_M)" ;; \
	    *) label=$$m ;; \
	  esac; \
	  MODEL_NAME=$$m THREADS=$(SPIDER_THREADS) CPUS=$(SPIDER_THREADS) ./scripts/serve_model.sh && \
	  $(PY) -m eval.run_spider --tag $$m --model-label "$$label" \
	    --hardware "$(HARDWARE), llama.cpp in Docker, $(SPIDER_THREADS) CPU threads" && \
	  $(PY) -m eval.spider_official_cli --tag $$m; \
	  docker stop t2sql-llm; \
	done
	$(MAKE) spider-report

spider-report:
	$(PY) -m eval.spider_taxonomy
	$(PY) -m eval.spider_plot
