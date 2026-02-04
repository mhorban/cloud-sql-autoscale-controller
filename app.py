from flask import Flask, request
from google.cloud import firestore
from googleapiclient import discovery
import datetime, os


app = Flask(__name__)
db = firestore.Client()
SQL_ADMIN = discovery.build("sqladmin", "v1beta4")
CONFIGS = [
    {"cpu": 6, "ram": 39936},  # 40Gb
    {"cpu": 12, "ram": 79872},  # 80Gb
    {"cpu": 24, "ram": 159744},  # 160Gb
    {"cpu": 48, "ram": 319488},  # 320Gb
]


@app.post("/scale")
def scale():
    data = request.get_json()
    event = data["event_type"]
    avg_cpu = data["avg_cpu_load"]
    instance_name = os.getenv("INSTANCE_NAME")
    project_id = os.getenv("GCP_PROJECT")
    ref = db.collection("scale_state").document("last")
    state = ref.get().to_dict() or {}

    # check interval between deployments
    last = state.get("updated")
    if last and (datetime.datetime.utcnow() - last).total_seconds() < 600:
        return "Cooldown", 200

    instance = SQL_ADMIN.instances().get(
        project=project_id, instance=instance_name
    ).execute()
    current_tier = instance["settings"]["tier"]

    # choose cpu/memory config
    idx = next((i for i, cfg in enumerate(CONFIGS) if str(cfg["cpu"]) in current_tier), 0)
    if event == "scale-up" and idx < len(CONFIGS) - 1:
        next_cfg = CONFIGS[idx + 1]
    elif event == "scale-down" and idx > 0:
        next_cfg = CONFIGS[idx - 1]
    else:
        return "No action", 200

    SQL_ADMIN.instances().patch(
        project=project_id, instance=instance_name,
        body={"settings": {"tier": f"db-custom-{next_cfg['cpu']}-{next_cfg['ram']}"}}
    ).execute()

    ref.set({
        "updated": datetime.datetime.utcnow(),
        "avg_cpu_load": avg_cpu, "type": event, "new_cpu": next_cfg["cpu"],
    })

    return f"Scaled to {next_cfg}", 200

