# Run `make help` for the list of targets. Variables can be overridden on the command line,
# for example `make benchmark BENCH_THREADS=4`.
PY ?= .venv/bin/python
PYTHON3 ?= python3.11
HARDWARE ?= $(shell uname -sm)
BENCH_THREADS ?= 8
SPIDER_THREADS ?= 4
SPIDER_MODELS ?= llama-3.2-3b qwen2.5-coder-7b
VARIANCE_THREADS ?= 8
VARIANCE_RUNS ?= 1 2 3
SERVE ?= ./scripts/serve_model.sh
DOCKER ?= docker
export LLM_URL ?= http://127.0.0.1:8081

.PHONY: help all venv venv-dev venv-spider lint test rounding-check rounding-check-benchmark data benchmark heldout variance rescore rescore-benchmark spider-data spider spider-runs spider-report

help: ## List the targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-26s %s\n", $$1, $$2}'

all: test benchmark spider ## Tests, benchmark and Spider run (needs the model server and Spider data)

venv: ## Create .venv and install requirements.txt
	$(PYTHON3) -m venv .venv
	$(PY) -m pip install -r requirements.txt

venv-dev: venv ## Add ruff for `make lint`
	$(PY) -m pip install -r requirements-dev.txt

venv-spider: venv ## Add the Spider packages to .venv
	$(PY) -m pip install -r requirements-spider.txt

lint: ## ruff check and format check (needs make venv-dev)
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

test: ## Run the fast tests (what CI runs)
	$(PY) -m pytest -q

# Every committed run: the benchmark runs on data/company.db and the Spider runs on the Spider
# data (make spider-data). rounding-check-benchmark needs no Spider data: it recomputes the
# benchmark entries and keeps the committed Spider ones.
rounding-check: data ## Measure the effect of float rounding on every saved run (needs Spider data)
	$(PY) -m eval.rounding_check

rounding-check-benchmark: data ## The rounding check of the benchmark runs only (no Spider data)
	$(PY) -m eval.rounding_check --benchmark-only

data: ## Build the demo database data/company.db
	$(PY) -m t2sql.seed

benchmark: data ## Reproduce the 60-question results: serve Llama 3.2 3B, run prompts v1 and v2, redraw the figure
	THREADS=$(BENCH_THREADS) $(SERVE)
	hw="$(HARDWARE), llama.cpp in Docker, $(BENCH_THREADS) CPU threads"; \
	  $(PY) -m eval.run_eval --prompt v1 --batch 1 --hardware "$$hw" && \
	  $(PY) -m eval.run_eval --prompt v2 --batch 1 --hardware "$$hw"; \
	  status=$$?; $(DOCKER) stop t2sql-llm; exit $$status
	$(PY) -m eval.plot

# Held-out batch 2 (h16-h55, written after the v1 and v2 runs) with the benchmark model: v1 and v2
# on those 40 questions, v3 on all 100.
heldout: data ## Serve Llama 3.2 3B; run v1 and v2 on held-out batch 2 and v3 on all 100 questions
	THREADS=$(BENCH_THREADS) $(SERVE) || exit 1
	hw="$(HARDWARE), llama.cpp in Docker, $(BENCH_THREADS) CPU threads"; \
	  $(PY) -m eval.run_eval --prompt v1 --batch 2 --out results/v1_batch2 --hardware "$$hw" && \
	  $(PY) -m eval.run_eval --prompt v2 --batch 2 --out results/v2_batch2 --hardware "$$hw" && \
	  $(PY) -m eval.run_eval --prompt v3 --hardware "$$hw"; \
	  status=$$?; $(DOCKER) stop t2sql-llm; exit $$status

# Run-to-run spread: the same model and prompt several times, each run in its own random order.
variance: data ## Serve Qwen2.5-Coder 7B; run v2 on all 100 questions 3 times in shuffled order, then v3 once
	MODEL_NAME=qwen2.5-coder-7b THREADS=$(VARIANCE_THREADS) $(SERVE) || exit 1
	hw="$(HARDWARE), llama.cpp in Docker, $(VARIANCE_THREADS) CPU threads"; \
	  label="Qwen2.5-Coder 7B Instruct (Q4_K_M)"; d=results/qwen2.5-coder-7b; status=0; \
	  for s in $(VARIANCE_RUNS); do \
	    $(PY) -m eval.run_eval --prompt v2 --shuffle $$s --out $$d/v2_run$$s \
	      --model-label "$$label" --hardware "$$hw" || { status=1; break; }; \
	  done; \
	  [ $$status -eq 0 ] && $(PY) -m eval.run_eval --prompt v3 --out $$d/v3 \
	    --model-label "$$label" --hardware "$$hw" || status=1; \
	  $(DOCKER) stop t2sql-llm; [ $$status -eq 0 ] || exit 1
	$(PY) -m eval.variance $(foreach s,$(VARIANCE_RUNS),results/qwen2.5-coder-7b/v2_run$(s)) \
	  --out results/qwen2.5-coder-7b/variance_v2.json

# Benchmark part of rescore: needs no Spider data and no model.
rescore-benchmark: data ## Recompute the benchmark scores from the saved queries (no model, no Spider data)
	$(PY) -m eval.run_eval --prompt v1 --rescore
	$(PY) -m eval.run_eval --prompt v2 --rescore
	$(PY) -m eval.run_eval --prompt v1 --rescore --out results/v1_batch2
	$(PY) -m eval.run_eval --prompt v2 --rescore --out results/v2_batch2
	$(PY) -m eval.run_eval --prompt v3 --rescore
	for s in 1 2 3; do \
	  $(PY) -m eval.run_eval --prompt v2 --rescore --out results/qwen2.5-coder-7b/v2_run$$s || exit 1; \
	done
	$(PY) -m eval.run_eval --prompt v3 --rescore --out results/qwen2.5-coder-7b/v3
	$(PY) -m eval.variance results/qwen2.5-coder-7b/v2_run1 results/qwen2.5-coder-7b/v2_run2 \
	  results/qwen2.5-coder-7b/v2_run3 --out results/qwen2.5-coder-7b/variance_v2.json
	$(PY) -m eval.plot
	$(PY) -m eval.plot_runs
	$(PY) -m eval.compare

rescore: rescore-benchmark ## Recompute every score from the saved queries (no model; needs Spider data)
	for m in $(SPIDER_MODELS); do \
	  $(PY) -m eval.run_spider --tag $$m --rescore && $(PY) -m eval.spider_official_cli --tag $$m || exit 1; \
	done
	$(MAKE) spider-report

spider-data: ## Download Spider 1.0 dev and the official scorer
	PYTHON=$(PY) ./scripts/download_spider.sh

spider: spider-data ## Reproduce the Spider section: serve each model, run 200 questions, score, report
	$(MAKE) spider-runs

# Stops at the first failed model run, so no report is built from partial or stale records.
spider-runs: ## Serve each model, run and score the 200 questions, report (needs Spider data)
	for m in $(SPIDER_MODELS); do \
	  case $$m in \
	    llama-3.2-3b) label="Llama 3.2 3B Instruct (Q4_K_M)" ;; \
	    qwen2.5-coder-7b) label="Qwen2.5-Coder 7B Instruct (Q4_K_M)" ;; \
	    *) label=$$m ;; \
	  esac; \
	  MODEL_NAME=$$m THREADS=$(SPIDER_THREADS) CPUS=$(SPIDER_THREADS) $(SERVE) || exit 1; \
	  $(PY) -m eval.run_spider --tag $$m --model-label "$$label" \
	    --hardware "$(HARDWARE), llama.cpp in Docker, $(SPIDER_THREADS) CPU threads" && \
	  $(PY) -m eval.spider_official_cli --tag $$m; \
	  status=$$?; $(DOCKER) stop t2sql-llm; \
	  [ $$status -eq 0 ] || exit $$status; \
	done
	$(MAKE) spider-report

spider-report: ## Rebuild the error taxonomy and Spider figures
	$(PY) -m eval.spider_taxonomy
	$(PY) -m eval.spider_plot
