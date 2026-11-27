"""Actualiza solo el codigo de la Lambda Discord y conserva configuracion, reglas y estado."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
from urllib.request import urlopen
import zipfile
from aws_session import ROOT, CLIENT_CONFIG, session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    outputs = json.loads((ROOT/"deploy/output.json").read_text(encoding="utf-8"))
    cloud = session(outputs["Region"])
    assert cloud.client("sts", config=CLIENT_CONFIG).get_caller_identity()["Account"] == outputs["AccountId"]
    functions = cloud.client("lambda", config=CLIENT_CONFIG)
    name = "ruta-salud-a4-discord"
    live = functions.get_function(FunctionName=name)
    assert live.get("Tags", {}).get("Project") == "RutaSaludTaller4"
    config = live["Configuration"]
    with urlopen(live["Code"]["Location"], timeout=20) as response:
        previous_zip = response.read()
    with zipfile.ZipFile(io.BytesIO(previous_zip)) as package:
        previous_source = package.read("alarm_notifier.py")
    source = (ROOT/"lambda/alarm_notifier.py").read_bytes()
    original = (ROOT/".secrets/discord-visual-before/alarm_notifier.py").read_bytes()
    assert previous_source in (original, source), "El codigo publicado cambio desde la copia local; revisar antes de sobrescribir."
    print("Actualizacion preparada: solo codigo de", name)
    if not args.apply:
        return
    folder = ROOT/".secrets/discord-visual-deployment"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(parents=True)
    (folder/"previous-function.zip").write_bytes(previous_zip)
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("alarm_notifier.py", source)
    code = archive.getvalue()
    expected_sha = base64.b64encode(hashlib.sha256(code).digest()).decode()
    functions.update_function_code(FunctionName=name, ZipFile=code, RevisionId=config["RevisionId"])
    functions.get_waiter("function_updated_v2").wait(FunctionName=name, WaiterConfig={"Delay": 2, "MaxAttempts": 30})
    final = functions.get_function_configuration(FunctionName=name)
    assert final["CodeSha256"] == expected_sha and final["LastUpdateStatus"] == "Successful"
    for field in ("Role", "Runtime", "Handler", "Environment", "Timeout", "MemorySize"):
        assert final.get(field) == config.get(field), field
    record = {"status": "deployed", "verified_at_utc": datetime.now(timezone.utc).isoformat(), "function": name,
              "source_sha256": hashlib.sha256(source).hexdigest(), "code_sha256_base64": expected_sha,
              "previous_code_sha256_base64": config["CodeSha256"], "configuration_preserved": True,
              "alarm_policy_unchanged": True, "backup_zip": str(folder/"previous-function.zip")}
    (folder/"verification.json").write_text(json.dumps(record, indent=2)+"\n", encoding="utf-8")
    (ROOT/".secrets/discord-visual-status.json").write_text(json.dumps(record, indent=2)+"\n", encoding="utf-8")
    print("Tarjetas visuales activas; hash publicado verificado y configuracion conservada.")


if __name__ == "__main__":
    main()
