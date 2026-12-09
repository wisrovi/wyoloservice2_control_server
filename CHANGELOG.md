# Changelog
All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [2.1.1] - 2026-12-02
### Security & Fixed
- Replaced hardcoded Samba admin credentials and datastore passwords in `environment/docker-compose.env.yml` with environment variable placeholders (`<your_username>` / `<your_password>`) and updated stale `192.168.1.137` to `${CONTROL_HOST:-192.168.10.252}`.
- Aligned `docker-compose.api.yaml` default `API_URL` (`${API_URL:-http://192.168.10.252:23442}`) and external Docker network (`control_network`).
- Fixed `interfaz/app.py` to support dictionary and list `GET /workers` responses, `{"queued": {...}, "total_queued": N, "running": [...]}` `GET /tasks` responses, and replaced the obsolete `POST /tasks/{task_id}/requeue` endpoint with `POST /study/{task_id}/cancel`.
- Updated `monitor_training.py` remote log file path to `/home/wyolo/train_service_results/executor_{executor_name}.log`.
- Expanded Dockerized `pytest` unit tests in `tests/test_example.py`.

## [2.1.0] - 2026-08-04
### Added
- Standardized testing infrastructure (`tests/` folder, `run_tests.sh`, `coverage.sh` via Docker).
- GitHub issue and PR templates.
- Enabled `lr0`, `momentum`, `freeze`, and `optimizer` hyperparameters in dataset configurations.
