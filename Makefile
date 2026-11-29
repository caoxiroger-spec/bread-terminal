# DCF Research Terminal - 开发辅助命令
.PHONY: setup backend frontend test test-backend test-frontend docker-up docker-down

setup: ## 初始化本地环境(.env + 后端 venv + 前端依赖)
	@test -f .env || cp .env.example .env
	cd backend && python -m venv .venv
	cd backend && .venv/bin/pip install -r requirements.txt
	cd frontend && pnpm install --frozen-lockfile

backend: ## 启动后端(FastAPI)
	cd backend && .venv/bin/python -m app.database.init
	cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000

frontend: ## 启动前端(Next.js)
	cd frontend && pnpm dev

# Official acceptance also runs the 1b workbook suite separately (without
# ci_environment). make test stays on the isolated 1a path and does not
# overwrite live frontend/.next or touch repo data/*.json.
test: test-backend test-frontend ## 隔离回归：ruff + 1a pytest + typecheck + vitest

test-backend: ## 后端 ruff 与隔离 pytest
	cd backend && .venv/bin/ruff check app
	cd backend && .venv/bin/python -m pytest \
	  -p tests.ci_environment -m "not live_network" \
	  -ra --disable-socket --allow-unix-socket

test-frontend: ## 前端类型检查与 Vitest（不构建线上 .next）
	cd frontend && pnpm typecheck
	cd frontend && pnpm test

docker-up: ## 一键启动全部服务
	docker compose up --build

docker-down: ## 停止服务
	docker compose down
