.PHONY: serve deploy test

serve:
	python3.10 -m uvicorn app.main:app --host 0.0.0.0 --port 5001 --reload

deploy:
	railway up --detach

test:
	python -m pytest tests/ -v --cov=routes --cov=schemas --cov-report=term-missing
