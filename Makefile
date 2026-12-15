# Việc thật nằm ở scripts/dev.py để chạy giống nhau trên Windows, macOS, Linux.
ifeq ($(OS),Windows_NT)
PYTHON ?= py -3.11
else
PYTHON ?= python3.11
endif
DEV = $(PYTHON) scripts/dev.py

PLAIN = setup setup-backend setup-frontend run run-backend run-frontend \
	test test-platform test-e2e lint lint-backend format gen-api
WITH_CASE = setup-case run-case test-case eval

.PHONY: help $(PLAIN) $(WITH_CASE)

help:
	@echo make setup, run, test, lint, format, gen-api
	@echo make run-backend, run-frontend
	@echo make setup-case N=1, run-case N=1, test-case N=1, eval N=1

$(PLAIN):
	@$(DEV) $@

$(WITH_CASE):
	@$(DEV) $@ $(N)
