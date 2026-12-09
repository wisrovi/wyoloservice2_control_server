"""Comprehensive unit test suite for `wyoloservice2_control_server`.

This test module validates all components of the Control Server repository without
importing prohibited direct database/broker drivers (`sqlite3`, `redis`, etc.):
1. Infrastructure Docker Compose (`environment/docker-compose.env.yml`):
   - Confirms Samba admin credentials and datastore passwords use safe environment
     variable placeholders (`<your_username>` / `<your_password>`) rather than hardcoded secrets.
   - Confirms legacy host `192.168.1.137` is replaced with `${CONTROL_HOST:-192.168.10.252}`.
2. Gradio API Docker Compose (`docker-compose.api.yaml`):
   - Confirms `API_URL` defaults to `${API_URL:-http://192.168.10.252:23442}` and attaches
     to the external `control_network` bridge.
3. Gradio Monitoring Logic (`interfaz/app.py`):
   - Validates `GET /workers` parsing for both dictionary payloads (`{"count": N, "workers": {...}}`)
     and legacy list payloads (`["worker1", "worker2"]`).
   - Validates `GET /tasks` normalization for modern payloads (`{"queued": {...}, "total_queued": N, "running": [...]}`)
     and legacy `{"queued_tasks": [...]}` payloads.
   - Validates study submission (`start_training`), status lookup (`check_status`), task deletion,
     and confirms `requeue_task` / `cancel_study` call `POST /study/{id}/cancel` rather than the
     non-existent `/tasks/{id}/requeue` endpoint.
4. CLI Log Monitor (`monitor_training.py`):
   - Validates IP extraction from worker metadata and worker names.
   - Validates printed remote tail command targets `/home/wyolo/train_service_results/executor_{executor_name}.log`.
"""

from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest
import yaml

from interfaz import app as gradio_app
import monitor_training

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_environment_compose_security_and_control_host():
    """Validates `environment/docker-compose.env.yml` removes hardcoded secrets and stale host IPs.

    Ensures Samba admin credentials (`admin_deployd;...`) are absent, `<your_password>` /
    `<your_username>` placeholders are configured, and `192.168.1.137` is replaced with `192.168.10.252`.
    """
    env_compose_path = REPO_ROOT / "environment" / "docker-compose.env.yml"
    raw_text = env_compose_path.read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw_text)

    assert "admin_deployd" not in raw_text
    assert "qoyaJYuFVsGvLOlz45Ad" not in raw_text
    assert "192.168.1.137" not in raw_text
    assert "${CONTROL_HOST:-192.168.10.252}" in raw_text
    assert "<your_username>" in raw_text
    assert "<your_password>" in raw_text
    assert parsed["networks"]["control_network"]["external"] is True


def test_gradio_api_compose_network_and_default_url():
    """Validates `docker-compose.api.yaml` default `API_URL` and `control_network` alignment.

    Ensures the Gradio container points by default to `http://192.168.10.252:23442` and
    joins `control_network` rather than the obsolete `train_service` network.
    """
    compose_path = REPO_ROOT / "docker-compose.api.yaml"
    raw_text = compose_path.read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw_text)

    gui_service = parsed["services"]["gui"]
    assert "API_URL=${API_URL:-http://192.168.10.252:23442}" in gui_service["environment"]
    assert "control_network" in gui_service["networks"]
    assert "control_network" in parsed["networks"]
    assert "train_service" not in gui_service["networks"]
    assert "train_service" not in parsed["networks"]


def test_workers_parsing_supports_dict_and_list_schemas():
    """Validates `get_workers()` and `refresh_workers_table()` with dict and list `/workers` responses.

    Verifies that `{"count": 2, "workers": {"celery@node1": ["192.168.10.11"], "celery@node2": []}}`
    correctly yields 2 worker rows instead of iterating over top-level dict keys (`count`, `workers`).
    """
    mock_resp = MagicMock(status_code=200)
    mock_resp.json.return_value = {
        "count": 2,
        "workers": {
            "celery@wyolo_invoker_192.168.10.11": ["192.168.10.11", "gpus_high"],
            "celery@wyolo_invoker_192.168.10.12": ["192.168.10.12", "gpus_medium"],
        },
    }

    with patch.object(gradio_app.requests, "get", return_value=mock_resp):
        workers = gradio_app.get_workers()
        assert workers == [
            "celery@wyolo_invoker_192.168.10.11",
            "celery@wyolo_invoker_192.168.10.12",
        ]
        rows = gradio_app.refresh_workers_table()
        assert len(rows) == 2
        assert rows[0] == ["celery@wyolo_invoker_192.168.10.11"]
        assert gradio_app.load_workers() == workers

    # Also validate legacy list response format and empty error fallback
    list_resp = MagicMock(status_code=200)
    list_resp.json.return_value = ["worker_alpha"]
    with patch.object(gradio_app.requests, "get", return_value=list_resp):
        assert gradio_app.get_workers() == ["worker_alpha"]

    with patch.object(gradio_app.requests, "get", side_effect=RuntimeError("offline")):
        assert gradio_app.get_workers() == []
        assert gradio_app.refresh_workers_table() == [["No workers available"]]


def test_tasks_normalization_supports_queued_dict_and_running_list():
    """Validates `get_all_status()` and `refresh_tasks_table()` with modern `/tasks` schema.

    Verifies `{"queued": {...}, "total_queued": N, "running": [...]}` accurately reports
    `total_queued` and populates Dataframe rows for both queued and running tasks.
    """
    workers_resp = MagicMock(status_code=200)
    workers_resp.json.return_value = {"count": 1, "workers": {"celery@node1": ["192.168.10.11"]}}

    tasks_resp = MagicMock(status_code=200)
    tasks_resp.json.return_value = {
        "queued": {
            "gpus_high": [
                {"id": "1234567890abcdef1234", "args": "{'model': 'yolo11n.pt', 'epochs': 50}"}
            ],
            "gpus_low": 2,
        },
        "total_queued": 3,
        "running": [
            {
                "id": "abcdef1234567890abcd",
                "worker": "celery@node1",
                "args": "{'model': 'yolov8s.pt'}",
            }
        ],
    }

    def fake_get(url, timeout=10):
        if url.endswith("/workers"):
            return workers_resp
        return tasks_resp

    with patch.object(gradio_app.requests, "get", side_effect=fake_get):
        w_count, q_count = gradio_app.load_stats()
        assert w_count == 1
        assert q_count == 3

        table_rows = gradio_app.refresh_tasks_table()
        assert len(table_rows) == 3
        assert table_rows[0][0] == "1234567890abcdef..."
        assert "QUEUED" in table_rows[0][1]
        assert table_rows[2][1] == "RUNNING"


def test_cancel_study_and_requeue_replacement_avoid_dead_endpoint(tmp_path):
    """Validates `cancel_study`, `requeue_task`, `delete_task`, `check_status`, and `start_training`.

    Confirms that `requeue_task` dispatches `POST /study/{task_id}/cancel` rather than the
    removed `/tasks/{task_id}/requeue` endpoint, and verifies training upload and status lookups.
    """
    assert "⚠️" in gradio_app.requeue_task("", "high")
    assert "⚠️" in gradio_app.cancel_study("")
    assert "⚠️" in gradio_app.delete_task("")
    assert "⚠️" in gradio_app.check_status("")
    assert "⚠️" in gradio_app.start_training(None, "public", "high", "")

    cancel_resp = MagicMock(status_code=200, content=b'{"status":"Cancellation requested"}')
    cancel_resp.json.return_value = {"status": "Cancellation requested"}

    with patch.object(gradio_app.requests, "post", return_value=cancel_resp) as mock_post:
        msg = gradio_app.requeue_task("study_abc_123", "high")
        called_url = mock_post.call_args[0][0]
        assert called_url.endswith("/study/study_abc_123/cancel")
        assert "/requeue" not in called_url
        assert "Study Cancellation Requested" in msg
        assert "high" in msg

    # Verify YAML upload via start_training
    cfg_file = tmp_path / "train.yaml"
    cfg_file.write_text("model: yolo11n.pt\n", encoding="utf-8")
    train_resp = MagicMock(status_code=200)
    train_resp.json.return_value = {
        "study_id": "study_999",
        "mode": "public",
        "routing": "gpus_high",
    }
    with patch.object(gradio_app.requests, "post", return_value=train_resp):
        file_handle = MagicMock()
        file_handle.name = str(cfg_file)
        started_html = gradio_app.start_training(file_handle, "public", "high", "")
        assert "study_999" in started_html

    # Verify check_status and delete_task
    status_resp = MagicMock(status_code=200)
    status_resp.json.return_value = {"state": "COMPLETED", "result": {"mAP50": 0.91}}
    with patch.object(gradio_app.requests, "get", return_value=status_resp):
        status_html = gradio_app.check_status("study_999")
        assert "COMPLETED" in status_html

    del_resp = MagicMock(status_code=200)
    with patch.object(gradio_app.requests, "delete", return_value=del_resp):
        del_html = gradio_app.delete_task("task_0001")
        assert "Task Revoked" in del_html


def test_monitor_training_log_path_and_worker_ip_resolution(capsys):
    """Validates `monitor_training.py` worker IP extraction and executor `.log` path output.

    Confirms the printed SSH `tail -f` command points to
    `/home/wyolo/train_service_results/executor_wyolo_executor_<ip>.log` rather than `logs_*.txt`.
    """
    workers_map = {"celery@custom_node": ["192.168.10.55", "gpus_high"]}
    assert monitor_training.extract_ip_from_worker("celery@custom_node", workers_map) == "192.168.10.55"
    assert (
        monitor_training.extract_ip_from_worker("celery@wyolo_invoker_192.168.10.77", {})
        == "192.168.10.77"
    )
    assert monitor_training.extract_ip_from_worker("", {}) == "Unknown"

    def fake_fetch(endpoint):
        if endpoint == "workers":
            return {"count": 1, "workers": workers_map}
        return {
            "running": [
                {
                    "id": "run_001",
                    "worker": "celery@custom_node",
                    "name": "worker_gpu.train_on_gpu",
                    "args": "{'model': 'yolo11n.pt', 'data': '/datasets/coco8.yaml'}",
                }
            ]
        }

    with patch.object(monitor_training, "fetch_json", side_effect=fake_fetch):
        monitor_training.main()

    captured = capsys.readouterr().out
    expected_log = "/home/wyolo/train_service_results/executor_wyolo_executor_192.168.10.55.log"
    assert expected_log in captured
    assert "logs_wyolo_executor_" not in captured
