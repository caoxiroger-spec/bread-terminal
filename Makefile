# DCF Research Terminal - 开发辅助命令
.PHONY: setup backend frontend test test-backend docker-up docker-down

setup: ## 初始化本地环境(.env + 后端 venv + 前端依赖)
	@test -f .env || cp .env.example .env
	cd backend && python -m venv .venv
	cd backend && .venv/bin/pip install -r requirements.txt
	cd frontend && npm install

backend: ## 启动后端(FastAPI)
	cd backend && .venv/bin/python -m app.database.init
	cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000

frontend: ## 启动前端(Next.js)
	cd frontend && npm run dev

test: test-backend ## 运行全部测试

test-backend: ## 运行后端测试
	cd backend && .venv/bin/python -m pytest -v

docker-up: ## 一键启动全部服务
	docker compose up --build

docker-down: ## 停止服务
	docker compose down
