import json
import os
from datetime import datetime

import requests

try:
    import gradio as gr
except ImportError:  # pragma: no cover - enables headless unit testing without Gradio UI wheels
    gr = None

VERSION = "2.1.1"
API_URL = os.getenv("API_URL", "http://192.168.10.252:23442")


def parse_workers_payload(payload) -> list:
    """Normalizes the `/workers` API payload into a list of worker identifiers.

    Supports both the modern NeuralForgeAI schema (`{"count": N, "workers": {...}}`)
    and legacy list responses (`["worker_a", "worker_b"]`).
    """
    if isinstance(payload, list):
        return [str(worker) for worker in payload]
    if isinstance(payload, dict):
        workers_field = payload.get("workers", {})
        if isinstance(workers_field, dict):
            return [str(worker) for worker in workers_field.keys()]
        if isinstance(workers_field, list):
            return [str(worker) for worker in workers_field]
    return []


def get_workers():
    """Fetches active cluster workers from `GET /workers`."""
    try:
        r = requests.get(f"{API_URL}/workers", timeout=10)
        if r.status_code == 200:
            return parse_workers_payload(r.json())
        return []
    except Exception:
        return []


def get_queued_tasks():
    """Fetches queued and running tasks from `GET /tasks`."""
    try:
        r = requests.get(f"{API_URL}/tasks", timeout=10)
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, dict):
                return data
        return {"queued": {}, "total_queued": 0, "running": []}
    except Exception:
        return {"queued": {}, "total_queued": 0, "running": []}


def normalize_tasks_payload(result: dict) -> tuple:
    """Extracts total queued task count and normalized display rows from `/tasks` payload.

    Supports both `{"queued": {...}, "total_queued": N, "running": [...]}` and
    legacy `{"queued_tasks": [...]}` payloads.
    """
    if not isinstance(result, dict):
        return 0, []

    normalized_items = []
    computed_queued = 0

    queued_map = result.get("queued")
    if isinstance(queued_map, dict):
        for queue_name, entries in queued_map.items():
            if isinstance(entries, list):
                computed_queued += len(entries)
                for entry in entries:
                    if isinstance(entry, dict):
                        normalized_items.append(
                            {
                                "task_id": str(entry.get("id") or entry.get("task_id") or ""),
                                "state": str(entry.get("state") or f"QUEUED ({queue_name})"),
                                "worker": str(entry.get("worker") or queue_name),
                                "args": str(entry.get("args") or ""),
                            }
                        )
                    else:
                        normalized_items.append(
                            {
                                "task_id": str(entry),
                                "state": f"QUEUED ({queue_name})",
                                "worker": str(queue_name),
                                "args": "",
                            }
                        )
            elif isinstance(entries, int) and entries > 0:
                computed_queued += entries
                normalized_items.append(
                    {
                        "task_id": f"{queue_name} ({entries} queued)",
                        "state": "QUEUED",
                        "worker": str(queue_name),
                        "args": f"{entries} pending message(s)",
                    }
                )

    running_list = result.get("running")
    if isinstance(running_list, list):
        for entry in running_list:
            if isinstance(entry, dict):
                normalized_items.append(
                    {
                        "task_id": str(entry.get("id") or entry.get("task_id") or ""),
                        "state": str(entry.get("state") or "RUNNING"),
                        "worker": str(entry.get("worker") or ""),
                        "args": str(entry.get("args") or ""),
                    }
                )

    legacy_list = result.get("queued_tasks")
    if isinstance(legacy_list, list):
        computed_queued += len(legacy_list)
        for entry in legacy_list:
            if isinstance(entry, dict):
                normalized_items.append(
                    {
                        "task_id": str(entry.get("task_id") or entry.get("id") or ""),
                        "state": str(entry.get("state") or "QUEUED"),
                        "worker": str(entry.get("worker") or ""),
                        "args": str(entry.get("args") or ""),
                    }
                )

    total_queued = result.get("total_queued")
    if not isinstance(total_queued, int):
        total_queued = computed_queued

    return total_queued, normalized_items


def get_all_status():
    """Returns `(active_workers_count, total_queued_tasks_count)`."""
    workers = get_workers()
    tasks_payload = get_queued_tasks()
    total_queued, _ = normalize_tasks_payload(tasks_payload)
    return len(workers), total_queued


def refresh_workers_table():
    """Builds Dataframe rows for active cluster workers."""
    workers = get_workers()
    if not workers:
        return [["No workers available"]]
    return [[w] for w in workers]


def refresh_tasks_table():
    """Builds Dataframe rows for queued and running cluster tasks."""
    result = get_queued_tasks()
    _, tasks = normalize_tasks_payload(result)
    if not tasks:
        return [["No tasks in queue", "", "", ""]]
    rows = []
    for t in tasks:
        raw_id = t.get("task_id", "")
        raw_args = t.get("args", "")
        short_id = f"{raw_id[:16]}..." if len(raw_id) > 16 else raw_id
        short_args = f"{raw_args[:35]}..." if len(raw_args) > 35 else raw_args
        rows.append([short_id, t.get("state", ""), t.get("worker", ""), short_args])
    return rows


def start_training(config_file, mode, priority, worker_name):
    """Uploads a YAML training configuration to `POST /train`."""
    if config_file is None:
        return "⚠️ Please upload a YAML file first."
    try:
        with open(config_file.name, "rb") as f:
            files = {
                "config_file": (
                    os.path.basename(config_file.name),
                    f,
                    "application/x-yaml",
                )
            }
            data = {
                "mode": mode,
                "priority": priority if mode == "public" else "medium",
                "worker_name": worker_name if mode == "private" else "",
            }
            r = requests.post(f"{API_URL}/train", files=files, data=data, timeout=30)
        if r.status_code == 200:
            res = r.json()
            return f"""✅ <b>Study Queued Successfully!</b>

📋 <b>Study ID:</b> <code>{res["study_id"]}</code>
🔧 <b>Mode:</b> {res["mode"]}
🎯 <b>Worker/Queue:</b> {res["routing"]}

⏰ <b>Time:</b> {datetime.now().strftime("%H:%M:%S")}"""
        return f"❌ Error: {r.text}"
    except Exception as e:
        return f"❌ Connection Error: {str(e)}"


def check_status(study_id):
    """Queries study state from `GET /study/{study_id}` (with `/status/{study_id}` fallback)."""
    if not study_id:
        return "⚠️ Enter a Study ID"
    try:
        r = requests.get(f"{API_URL}/study/{study_id}", timeout=10)
        if r.status_code == 404:
            r = requests.get(f"{API_URL}/status/{study_id}", timeout=10)
        if r.status_code == 200:
            data = r.json()
            state = data.get("state", "UNKNOWN")
            state_emoji = {
                "PENDING": "⏳",
                "STARTED": "🔄",
                "RUNNING": "🔄",
                "SUCCESS": "✅",
                "COMPLETED": "✅",
                "CANCELLED": "🛑",
                "REVOKED": "🛑",
                "FAILURE": "❌",
                "RETRY": "🔁",
            }.get(state, "❓")
            return f"""<b>Status for:</b> <code>{study_id}</code>

{state_emoji} <b>State:</b> {state}

📦 <b>Result:</b>
<pre>{json.dumps(data.get("result", data), indent=2)}</pre>"""
        return f"❌ Error: {r.text}"
    except Exception as e:
        return f"❌ Error: {str(e)}"


def delete_task(task_id):
    """Revokes/deletes a queued task via `DELETE /tasks/{task_id}` (falling back to cancel)."""
    if not task_id:
        return "⚠️ Enter a Task ID"
    try:
        r = requests.delete(f"{API_URL}/tasks/{task_id}", timeout=15)
        if r.status_code == 404:
            return cancel_study(task_id)
        if r.status_code == 200:
            return f"✅ <b>Task Revoked</b><br>ID: <code>{task_id[:20]}...</code>"
        return f"❌ Error: {r.text}"
    except Exception as e:
        return f"❌ Error: {str(e)}"


def cancel_study(study_id):
    """Requests graceful cancellation via the supported `POST /study/{study_id}/cancel` endpoint."""
    if not study_id:
        return "⚠️ Enter a Study or Task ID"
    try:
        r = requests.post(f"{API_URL}/study/{study_id}/cancel", timeout=15)
        if r.status_code == 200:
            res = r.json() if r.content else {}
            status_msg = res.get("status", "Cancellation requested")
            return (
                f"✅ <b>Study Cancellation Requested</b><br>"
                f"ID: <code>{study_id}</code><br>"
                f"Status: {status_msg} (re-submit via New Study to change priority)."
            )
        return f"❌ Error: {r.text}"
    except Exception as e:
        return f"❌ Error: {str(e)}"


def requeue_task(task_id, new_priority="medium"):
    """Cancels an active study cleanly via `POST /study/{task_id}/cancel` for priority re-submission.

    Note: The FastAPI Gateway does not expose a `/tasks/{task_id}/requeue` route; tasks must be
    gracefully cancelled through `/study/{study_id}/cancel` before re-dispatching with `new_priority`.
    """
    if not task_id:
        return "⚠️ Enter a Task ID"
    result_html = cancel_study(task_id)
    if result_html.startswith("✅") and new_priority:
        return f"{result_html}<br>🔢 <b>Requested Priority for Re-dispatch:</b> {new_priority}"
    return result_html


def load_stats():
    """Returns `(workers_count, queued_tasks_count)` for dashboard initialization."""
    w, t = get_all_status()
    return w, t


def load_workers():
    """Returns active worker names for private dispatch dropdown initialization."""
    workers = get_workers()
    return workers if workers else []


css = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');

:root {
    --primary: #6366f1;
    --primary-dark: #4f46e5;
    --primary-light: #818cf8;
    --bg-dark: #0a0a0f;
    --bg-card: #12121a;
    --bg-card-hover: #1a1a25;
    --bg-input: #0d0d12;
    --text-main: #e4e4e7;
    --text-muted: #71717a;
    --text-dim: #52525b;
    --border: #27272a;
    --border-light: #3f3f46;
    --success: #10b981;
    --success-bg: rgba(16, 185, 129, 0.15);
    --danger: #ef4444;
    --danger-bg: rgba(239, 68, 68, 0.15);
    --warning: #f59e0b;
    --warning-bg: rgba(245, 158, 11, 0.15);
    --info: #3b82f6;
    --info-bg: rgba(59, 130, 246, 0.15);
}

* { font-family: 'Inter', sans-serif !important; }

body {
    background: var(--bg-dark) !important;
    color: var(--text-main) !important;
}

.gradio-container {
    max-width: 1600px !important;
    margin: 0 auto !important;
    padding: 20px !important;
}

body::before {
    content: '';
    position: fixed;
    top: 0; left: 0; right: 0; bottom: 0;
    background: 
        radial-gradient(circle at 20% 20%, rgba(99, 102, 241, 0.08) 0%, transparent 50%),
        radial-gradient(circle at 80% 80%, rgba(139, 92, 246, 0.06) 0%, transparent 50%);
    pointer-events: none;
    z-index: -1;
}

.header {
    background: linear-gradient(135deg, rgba(99, 102, 241, 0.2) 0%, rgba(139, 92, 246, 0.15) 100%);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 28px 32px;
    margin-bottom: 24px;
    backdrop-filter: blur(10px);
}

.header-title {
    font-size: 32px !important;
    font-weight: 700 !important;
    background: linear-gradient(135deg, #fff 0%, #a5b4fc 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin: 0 !important;
}

.header-subtitle {
    color: var(--text-muted) !important;
    margin: 8px 0 0 0 !important;
    font-size: 14px !important;
}

.stats-row {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 16px;
    margin-bottom: 24px;
}

.stat-card {
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px;
    transition: all 0.3s ease;
}

.stat-card:hover {
    border-color: var(--primary);
    transform: translateY(-2px);
    box-shadow: 0 8px 30px rgba(99, 102, 241, 0.15);
}

.stat-icon {
    width: 48px;
    height: 48px;
    border-radius: 12px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 24px;
    margin-bottom: 12px;
}

.stat-value {
    font-size: 32px;
    font-weight: 700;
    color: var(--text-main);
}

.stat-label {
    font-size: 13px;
    color: var(--text-muted);
    margin-top: 4px;
}

.tabs {
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 16px;
    overflow: hidden;
}

.tab-nav {
    background: var(--bg-input);
    border-bottom: 1px solid var(--border);
    padding: 8px;
    display: flex;
    gap: 4px;
}

.tab-nav button {
    background: transparent !important;
    color: var(--text-muted) !important;
    border: none !important;
    padding: 12px 20px !important;
    font-weight: 500 !important;
    font-size: 14px !important;
    border-radius: 8px !important;
    transition: all 0.2s ease !important;
}

.tab-nav button:hover {
    background: var(--bg-card-hover) !important;
    color: var(--text-main) !important;
}

.tab-nav button.selected {
    background: var(--primary) !important;
    color: white !important;
}

.tab-content {
    padding: 24px;
}

.dark input, .dark textarea, .dark select, .dark .dropdown {
    background: var(--bg-input) !important;
    border: 1px solid var(--border) !important;
    color: var(--text-main) !important;
    border-radius: 10px !important;
    padding: 12px 16px !important;
    font-size: 14px !important;
}

.dark input:focus, .dark textarea:focus, .dark select:focus {
    border-color: var(--primary) !important;
    box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.2) !important;
    outline: none !important;
}

.dark input::placeholder {
    color: var(--text-dim) !important;
}

.btn-primary {
    background: linear-gradient(135deg, var(--primary) 0%, var(--primary-dark) 100%);
    color: white;
    border: none;
    padding: 12px 24px;
    border-radius: 10px;
    font-weight: 600;
    cursor: pointer;
}

.btn-primary:hover {
    transform: translateY(-1px);
    box-shadow: 0 4px 20px rgba(99, 102, 241, 0.4);
}

.btn-secondary {
    background: var(--bg-card-hover);
    color: var(--text-main);
    border: 1px solid var(--border);
    padding: 12px 24px;
    border-radius: 10px;
    font-weight: 500;
    cursor: pointer;
}

.btn-secondary:hover {
    border-color: var(--primary);
    background: rgba(99, 102, 241, 0.1);
}

.dark .dataframe {
    background: var(--bg-card) !important;
    border: 1px solid var(--border) !important;
    border-radius: 12px !important;
}

.dark .dataframe th {
    background: var(--bg-input) !important;
    color: var(--text-muted) !important;
    font-weight: 600 !important;
    font-size: 12px !important;
    text-transform: uppercase !important;
    padding: 14px 16px !important;
}

.dark .dataframe td {
    background: var(--bg-card) !important;
    color: var(--text-main) !important;
    padding: 12px 16px !important;
}

.section-title {
    font-size: 18px;
    font-weight: 600;
    color: var(--text-main);
    margin-bottom: 16px;
    display: flex;
    align-items: center;
    gap: 10px;
}

.section-title::before {
    content: '';
    width: 4px;
    height: 20px;
    background: var(--primary);
    border-radius: 2px;
}

.footer {
    text-align: center;
    padding: 24px;
    color: var(--text-dim);
    font-size: 12px;
}
"""

def build_demo():  # pragma: no cover - UI layout declaration requiring Gradio runtime
    """Constructs the Gradio Blocks application interface."""
    with gr.Blocks(css=css) as blocks_demo:
        gr.HTML("""
            <div class="header">
                <h1 class="header-title">🚀 ML Cluster Control Panel</h1>
                <p class="header-subtitle">Manage training studies, monitor workers, and track progress in real-time</p>
            </div>
        """)

        # Dynamically loaded cluster statistics
        with gr.Row():
            gr.HTML("""
                <div class="stats-row" style="width: 100%;">
                    <div class="stat-card">
                        <div class="stat-icon" style="background: rgba(99, 102, 241, 0.15);">👥</div>
                        <div class="stat-value" id="workers-count">-</div>
                        <div class="stat-label">Active Workers</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-icon" style="background: rgba(245, 158, 11, 0.15);">📋</div>
                        <div class="stat-value" id="tasks-count">-</div>
                        <div class="stat-label">Queued Tasks</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-icon" style="background: rgba(16, 185, 129, 0.15);">✅</div>
                        <div class="stat-value">0</div>
                        <div class="stat-label">Completed Studies</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-icon" style="background: rgba(59, 130, 246, 0.15);">⚡</div>
                        <div class="stat-value">Online</div>
                        <div class="stat-label">System Status</div>
                    </div>
                </div>
            """)

        # Load statistics on startup
        blocks_demo.load(
            fn=load_stats, outputs=[gr.Number(visible=False), gr.Number(visible=False)]
        )

        with gr.Tabs():
            with gr.Tab("📊 Dashboard", id="dashboard"):
                with gr.Row():
                    gr.HTML("""
                        <div class="section-title">Quick Actions</div>
                        <div style="display: flex; gap: 12px; flex-wrap: wrap;">
                            <button class="btn-primary" onclick="document.querySelectorAll('.tab-nav button')[1].click()">➕ New Training Study</button>
                            <button class="btn-secondary" onclick="document.querySelectorAll('.tab-nav button')[2].click()">👥 View Workers</button>
                            <button class="btn-secondary" onclick="document.querySelectorAll('.tab-nav button')[3].click()">📋 Manage Tasks</button>
                        </div>
                    """)
                gr.HTML("""
                    <div class="section-title" style="margin-top: 24px;">Recent Activity</div>
                    <div style="background: var(--bg-card); border: 1px solid var(--border); border-radius: 12px; padding: 20px; color: var(--text-muted);">
                        <p>No recent activity. Launch a study to see results here.</p>
                    </div>
                """)

            with gr.Tab("👥 Workers", id="workers"):
                gr.HTML('<div class="section-title">Active Private Workers</div>')
                workers_table = gr.Dataframe(
                    headers=["Worker Name"], datatype=["str"], max_height=350
                )
                with gr.Row():
                    btn_refresh_workers = gr.Button(
                        "🔄 Refresh Workers", variant="secondary"
                    )

                # Refresh on initial load and button click
                blocks_demo.load(fn=refresh_workers_table, outputs=workers_table)
                btn_refresh_workers.click(fn=refresh_workers_table, outputs=workers_table)

            with gr.Tab("➕ New Study", id="new-study"):
                gr.HTML('<div class="section-title">Launch New Training Study</div>')

                # Hidden state storing available worker names
                workers_state = gr.State([])

                with gr.Row():
                    with gr.Column(scale=1):
                        yaml_input = gr.File(
                            label="📁 YAML Configuration", file_types=[".yaml", ".yml"]
                        )

                        mode_radio = gr.Radio(
                            choices=["public", "private"],
                            value="public",
                            label="Dispatch Mode",
                        )

                        priority_dropdown = gr.Dropdown(
                            choices=["high", "medium", "low"],
                            value="medium",
                            label="Priority (Public Mode)",
                            visible=True,
                        )

                        worker_dropdown = gr.Dropdown(
                            choices=[],  # Populated dynamically
                            label="Select Worker (Private Mode)",
                            visible=False,
                        )

                        btn_start = gr.Button(
                            "🚀 Launch Study", variant="primary", size="lg"
                        )

                    with gr.Column(scale=1):
                        gr.HTML('<div class="section-title">Response</div>')
                        output_start = gr.HTML()

                # Populate workers on startup
                blocks_demo.load(fn=load_workers, outputs=workers_state)

                def toggle_mode(mode, workers):
                    if mode == "public":
                        return gr.update(visible=True), gr.update(visible=False), workers
                    return (
                        gr.update(visible=False),
                        gr.update(visible=True, choices=workers if workers else []),
                        workers,
                    )

                mode_radio.change(
                    toggle_mode,
                    inputs=[mode_radio, workers_state],
                    outputs=[priority_dropdown, worker_dropdown, workers_state],
                )
                btn_start.click(
                    fn=start_training,
                    inputs=[yaml_input, mode_radio, priority_dropdown, worker_dropdown],
                    outputs=output_start,
                )

            with gr.Tab("🔍 Monitor", id="monitor"):
                gr.HTML('<div class="section-title">Check Study Status</div>')
                with gr.Row():
                    study_id_input = gr.Textbox(placeholder="Enter study ID...", scale=4)
                    btn_check_status = gr.Button("🔍 Check Status", variant="primary")
                status_output = gr.HTML()
                btn_check_status.click(
                    fn=check_status, inputs=study_id_input, outputs=status_output
                )

            with gr.Tab("📋 Tasks", id="tasks"):
                gr.HTML('<div class="section-title">Queued & Running Tasks</div>')
                tasks_table = gr.Dataframe(
                    headers=["Task ID", "State", "Worker", "Args"],
                    datatype=["str", "str", "str", "str"],
                    max_height=250,
                )
                with gr.Row():
                    btn_refresh_tasks = gr.Button("🔄 Refresh", variant="secondary")

                gr.HTML(
                    '<div class="section-title" style="margin-top: 24px;">Task & Study Actions</div>'
                )
                with gr.Row():
                    with gr.Column(scale=2):
                        task_id_input = gr.Textbox(placeholder="Study or Task ID...")
                    with gr.Column(scale=1):
                        new_priority = gr.Dropdown(
                            choices=["high", "medium", "low"],
                            value="medium",
                            label="Next Priority",
                        )
                    with gr.Column(scale=1):
                        btn_cancel = gr.Button("🛑 Cancel Study", variant="primary")
                    with gr.Column(scale=1):
                        btn_delete = gr.Button("🗑️ Revoke Task", variant="secondary")

                manage_output = gr.HTML()

                # Populate tasks table on startup
                blocks_demo.load(fn=refresh_tasks_table, outputs=tasks_table)
                btn_refresh_tasks.click(fn=refresh_tasks_table, outputs=tasks_table)
                btn_cancel.click(
                    fn=requeue_task,
                    inputs=[task_id_input, new_priority],
                    outputs=manage_output,
                )
                btn_delete.click(
                    fn=delete_task, inputs=task_id_input, outputs=manage_output
                )

        gr.HTML(f"""
            <div class="footer">
                ML Cluster Monitoring Panel v{VERSION} | Gradio • UI for NeuralForgeAI API
            </div>
        """)
    return blocks_demo


demo = build_demo() if gr is not None else None

if __name__ == "__main__" and demo is not None:  # pragma: no cover
    demo.launch(
        server_name="0.0.0.0", server_port=7860, inbrowser=True, show_error=True
    )
