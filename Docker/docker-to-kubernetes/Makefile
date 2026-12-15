IMAGE ?= docker-to-kubernetes:1.0.0

.PHONY: build compose-up compose-down deploy verify rollback

build:
	docker build -t $(IMAGE) .

compose-up:
	docker compose up -d --build

compose-down:
	docker compose down

deploy:
	kubectl apply -k k8s/
	kubectl rollout status deployment/web -n docker-migration

verify:
	./scripts/verify.sh

rollback:
	./scripts/rollback.sh
