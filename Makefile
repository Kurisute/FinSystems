SHELL := /bin/zsh
export PATH := /opt/miniconda3/bin:/opt/homebrew/bin:/usr/local/bin:$(HOME)/.local/bin:$(PATH)
unexport ELECTRON_RUN_AS_NODE

.PHONY: install desktop rebuild-ui package test

install:
	cd backend && uv sync --python 3.12
	cd frontend && pnpm install
	cd desktop && pnpm install

desktop:
	python3 scripts/run_desktop.py

rebuild-ui:
	python3 scripts/run_desktop.py --rebuild-ui

package:
	python3 scripts/package_desktop.py

test:
	cd backend && uv run pytest -q
