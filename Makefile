# `make test` runs the fast tests. `make spider` reproduces the Spider section of the README:
# downloads Spider and the official scorer, serves each model in turn, runs the 200-question
# subset, scores it with the official CLI, and rebuilds the error taxonomy and figures.
PY ?= .venv/bin/python
SPIDER_MODELS ?= llama-3.2-3b qwen2.5-coder-7b
export LLM_URL ?= http://127.0.0.1:8081

.PHONY: test spider-data spider spider-report

test:
	$(PY) -m pytest -q

spider-data:
	./scripts/download_spider.sh

spider: spider-data
	for m in $(SPIDER_MODELS); do \
	  MODEL_NAME=$$m THREADS=4 CPUS=4 ./scripts/serve_model.sh && \
	  $(PY) -m eval.run_spider --tag $$m && \
	  $(PY) -m eval.spider_official_cli --tag $$m; \
	  docker stop t2sql-llm; \
	done
	$(MAKE) spider-report

spider-report:
	$(PY) -m eval.spider_taxonomy
	$(PY) -m eval.spider_plot
