.PHONY: serve deploy

serve:
	uvicorn app.main:app --host 0.0.0.0 --port 5001 --reload

deploy:
	railway up --detach
