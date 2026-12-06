.PHONY: up bot run down logs check

up:
	uv run dev up

bot:
	uv run dev bot

run:
	uv run dev run

down:
	uv run dev down

logs:
	uv run dev logs

check:
	uv run dev check
