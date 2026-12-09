<p align="center">
  <a href="https://linkedin.com/in/wisrovi-rodriguez"><img src="https://img.shields.io/badge/LinkedIn-0077B5?style=for-the-badge&logo=linkedin&logoColor=white" alt="LinkedIn" /></a>
  <a href="https://wisrovi.dev"><img src="https://img.shields.io/badge/Author-wisrovi.dev-111827?style=for-the-badge&logo=google-chrome&logoColor=white" alt="Portal" /></a>
  <a href="https://orcid.org/0009-0005-0710-1861"><img src="https://img.shields.io/badge/ORCID-0009--0005--0710--1861-A6CE39?style=for-the-badge&logo=orcid&logoColor=white" alt="ORCID" /></a>
  <a href="https://opensource.org/licenses/MIT"><img src="https://img.shields.io/badge/License-MIT-yellow.svg?style=for-the-badge" alt="License" /></a>
</p>

# Control Server - Infrastructure & Gradio Monitoring

![Version](https://img.shields.io/badge/version-2.1.1-blue.svg)
![Docker](https://img.shields.io/badge/docker-ready-2496ED.svg?logo=docker)

This repository contains the **base infrastructure services** (Redis Broker, PostgreSQL Database, MinIO S3, MLflow, Flower, Samba CIFS, Optuna Dashboard) and a backup **Gradio monitoring UI** for the NeuralForgeAI training cluster.

> **IMPORTANT**: The main FastAPI API Gateway and React UI reside in the [NeuralForgeAI](https://github.com/wisrovi/NeuralForgeAI) repository to unify the frontend and backend management stack. Gradio is strictly deployed via Docker Compose (`docker-compose.api.yaml`).

---

## 🛠️ Key Technologies and Libraries

* **Python 3.10+**: Core runtime for the Gradio monitoring UI and remote log inspector CLI.
* **Gradio**: Backup web interface (`interfaz/app.py`) for submitting YAML training configurations, inspecting active GPU workers, and cancelling studies via the FastAPI Gateway.
* **Requests & PyYAML**: HTTP REST client communication and YAML configuration handling.
* **Docker Compose**: Container orchestration for control-plane datastores (`environment/docker-compose.env.yml`) and the Gradio UI (`docker-compose.api.yaml`) over `control_network`.
* **Redis, PostgreSQL, MinIO & MLflow**: Distributed Celery task broker, Optuna relational backend, S3-compatible artifact storage, and experiment tracking.
* **Pytest & Pytest-Cov**: Containerized unit test and code coverage verification suite.

---

## 🏗️ Repository Components

1. **Infrastructure (`environment/`)**: Compose configurations running support datastores: Redis (Celery Message Broker), PostgreSQL (Optuna Sweeper DB), MinIO, MLflow, Flower, and Samba CIFS.
2. **Gradio Interface (`interfaz/`)**: Backup visual dashboard to inspect worker queues, submit studies, and request graceful cancellations against the API Gateway.

---

## 🚶 Process Workflow Diagram

```mermaid
flowchart TD
    subgraph "User Client"
        G[Gradio Interface :23444]
    end

    subgraph "NeuralForgeAI (External)"
        API[API Gateway :23442]
    end

    subgraph "Infrastructure (This Repo)"
        R[(Redis :23437)]
        P[(PostgreSQL :23436)]
    end

    G -->|1. REST Request| API
    API -->|2. Celery Task| R
    API -->|3. Optuna Trials| P
```

---

## 📂 Files & Folders Directory

| File / Folder | Purpose |
| :--- | :--- |
| `interfaz/` | Python Gradio app files for study submission, worker inspection, and cancellation |
| `environment/` | Docker Compose files launching Redis, PostgreSQL, MinIO, MLflow, and Samba |
| `docker-compose.api.yaml` | Docker Compose orchestration config for the Gradio UI on `control_network` |
| `Makefile` | Utility tasks to build, run, and halt Docker containers |
| `monitor_training.py` | CLI tool to map active trials to invokers and print remote SSH log tail commands |
| `tests/` | Unit test suite verifying Compose security, API payload parsing, and log paths |

---

## ⚙️ How to Deploy

### 1. Start Support Databases (Redis & PostgreSQL)
Navigate to the `environment/` directory, configure environment variables using safe credentials, and start Docker Compose:
```bash
cd environment
docker compose -f docker-compose.env.yml up -d
```

### 2. Start Gradio UI
Run the Makefile target (or Docker Compose directly) from the repository root:
```bash
make start
```
The interface will be exposed on `http://localhost:23444` (mapping container port `7860`).

---

## 🔌 Connection Settings
The Gradio web interface connects to the FastAPI Gateway over `control_network`:
```yaml
# In docker-compose.api.yaml
environment:
  - API_URL=${API_URL:-http://192.168.10.252:23442}
```

---

## 📊 Monitoring Training Logs

When you dispatch a training study to a public queue, it is distributed among active invokers. Run the helper CLI tool to map active tasks to their GPU worker IP and obtain exact `docker logs` and `executor_<name>.log` commands:

```bash
./monitor_training.py
```

---

## 🧪 Running Unit Tests & Coverage (Docker)

All unit tests run inside an isolated `python:3.10-slim` Docker container:

```bash
# Run unit tests inside Docker
./run_tests.sh

# Calculate code coverage inside Docker
./coverage.sh
```

---

## 📜 Changelog & Version History

### Version 2.1.1 (Current Release) - 2026-12-02
* **Security & Host Alignment (`environment/docker-compose.env.yml`, `docker-compose.api.yaml`)**: Replaced hardcoded Samba admin credentials and datastore passwords with `<your_username>` / `<your_password>` environment placeholders, updated legacy `192.168.1.137` to `${CONTROL_HOST:-192.168.10.252}`, set default `API_URL=${API_URL:-http://192.168.10.252:23442}`, and aligned `docker-compose.api.yaml` with `control_network`.
* **Gradio API Compatibility (`interfaz/app.py`)**: Added normalization for `GET /workers` (`{"count": N, "workers": {...}}` and list formats) and `GET /tasks` (`{"queued": {...}, "total_queued": N, "running": [...]}`), and replaced the dead `POST /tasks/{task_id}/requeue` call with graceful study cancellation via `POST /study/{task_id}/cancel`.
* **Executor Log Path (`monitor_training.py`)**: Updated remote log tail path to `/home/wyolo/train_service_results/executor_{executor_name}.log`.

### Version 2.1.0 - 2026-08-04
* **Sweeper Hyperparameter Tuning:** Enabled `lr0`, `momentum`, `freeze`, and `optimizer` hyperparameters in the ArchitecturePlan segmentation `config_train.yaml`.
* **Config Cleanup:** Removed unused `batch: -1` fields and commented `val`/`test` conf blocks from classification and detection dataset configs.

### Version 2.0.0 - 2026-07-03
* **Port Mapping Refactoring:** Updated the API URL mapping to point to port `23442` (REST Gateway) and Gradio to port `23444`.
* **Decoupled Stack Cleanup:** Cleaned old compose configurations to align with the React-based `WDarwin Ops` frontend.

### Version 1.0.0 (Initial Release) - 2026-02-10
* FastAPI backend routing mapping PostgreSQL and Redis services.
* Gradio dashboard panel supporting study submits and Celery workers status polling.

---

**William R.** - AI Leader & Solutions Architect

## Licensing and Usage

This project uses a **PolyForm Noncommercial License** model:
- **Community/Research**: Licensed under the PolyForm Noncommercial. See [LICENSE](LICENSE).
- **Commercial**: Requires a commercial license. See [COMMERCIAL.md](COMMERCIAL.md) for details.

### Academic Research
If you use this project in academic research, you are required to cite this repository using the provided `CITATION.cff` and notify the author with a link to your publication.


## Changelog
- Bumped version due to License update to PolyForm Noncommercial and Dual Licensing model.

---

## 👤 Autor & Afiliación Oficial

* **William Steve Rodriguez Villamizar (Wisrovi)**
* **Cargo:** Principal AI Engineer & Applied AI Solutions Architect | Scientific Researcher
* 📧 **Email:** [wisrovi.rodriguez@gmail.com](mailto:wisrovi.rodriguez@gmail.com)
* 🌐 **Portal Oficial:** [wisrovi.dev](https://wisrovi.dev)
* 💼 **LinkedIn:** [wisrovi-rodriguez](https://www.linkedin.com/in/wisrovi-rodriguez/)
* 🆔 **ORCID:** [0009-0005-0710-1861](https://orcid.org/0009-0005-0710-1861)
* 📦 **PyPI:** [pypi.org/user/wisrovi/](https://pypi.org/user/wisrovi/)
* 🐙 **GitHub:** [@wisrovi](https://github.com/wisrovi)
