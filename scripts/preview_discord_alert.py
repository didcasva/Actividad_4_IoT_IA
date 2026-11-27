"""Publica una vista previa visual al canal autorizado, con la ultima telemetria real."""
from datetime import datetime, timezone
import json
import os
from urllib.request import Request, build_opener, ProxyHandler
from aws_session import ROOT
from deploy_discord_alarms import module


def main():
    outputs = json.loads((ROOT/"deploy/output.json").read_text(encoding="utf-8"))
    notifier = module()
    opener = build_opener(ProxyHandler({}), notifier.NoRedirect())
    with opener.open(outputs["ApiUrl"]+"/valuesensor?limit=1", timeout=15) as response:
        event = json.load(response)["items"][0]
    assert event["device_id"] == outputs["DeviceId"] and event["schema_version"] == 4
    age = datetime.now(timezone.utc).timestamp()*1000-event["published_at_ms"]
    assert -15000 <= age <= 60000, "La ultima lectura no es reciente; no se enviara una vista previa con datos vencidos."
    alarm = next(a for a in event["alarms"]["items"] if a["name"] == "ambiente_atipico")
    payload = notifier.message(alarm, event, "alert", preview=True)
    webhook = notifier.webhook_url((ROOT/".secrets/discord-webhook.txt").read_text(encoding="utf-8-sig"))
    with opener.open(Request(webhook, headers={"User-Agent": "RutaSaludTaller4/1.0"}), timeout=10) as response:
        metadata = json.load(response)
    expected = json.loads((ROOT/".secrets/discord-deployment.json").read_text(encoding="utf-8"))["channel_id"]
    assert metadata["channel_id"] == expected, "El webhook corresponde a otro canal."
    folder = ROOT/".secrets/discord-visual-preview"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(parents=True)
    (folder/"payload.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    (folder/"source-telemetry.json").write_text(json.dumps(event, indent=2)+"\n", encoding="utf-8")
    os.environ["DISCORD_WEBHOOK_URL"] = webhook
    result = notifier.send_discord(payload)
    record = {"delivery": result, "source_event_id": event["event_id"], "synthetic_telemetry_published": False,
              "alarm_state_changed": False, "automatic_notifications_deployed": False}
    if result["delivery_status"] == "sent":
        with opener.open(Request(webhook+"/messages/"+result["message_id"], headers={"User-Agent": "RutaSaludTaller4/1.0"}), timeout=10) as response:
            message = json.load(response)
        assert message["channel_id"] == expected
        for field in ("title", "description", "color", "fields", "footer"):
            assert message["embeds"][0][field] == payload["embeds"][0][field], field
        assert not message["mention_everyone"] and not message["mentions"]
        (folder/"discord-message.json").write_text(json.dumps(message, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        record["read_back_verified"] = True
    (folder/"delivery.json").write_text(json.dumps(record, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({"delivery_status": result["delivery_status"], "message_id": result.get("message_id"), "evidence": str(folder),
                      "temperature": event["temperature"], "humidity": event["humidity"]}))


if __name__ == "__main__":
    main()
