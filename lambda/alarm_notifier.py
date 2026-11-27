"""Alarmas confirmadas por la S3 -> Discord. Solo recibe telemetria fisica de IoT."""
import json
import os
import time
import math
from datetime import datetime, timezone
from decimal import Decimal
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
import boto3
from botocore.exceptions import ClientError

NAMES = {"ambiente_atipico": "Ambiente atípico", "agitacion": "Agitación del MPU-6050", "ampolla_rota": "Predicción de ampolleta rota"}
CATEGORIES = {"ambiente_atipico": "Ambiente", "agitacion": "Movimiento", "ampolla_rota": "Ampolletas"}
LABELS = {"habitual": "Habitual", "atipico": "Atípico", "reposo": "Reposo", "movimiento_suave": "Movimiento suave",
          "agitacion": "Agitación", "uncertain": "Incierto", "Ampolla": "Ampolla", "Ampolla_rota": "Posible ampolleta rota",
          "sin_detecciones": "Sin detecciones"}
ALERT_COLOR = 0xE05252
RECOVERY_COLOR = 0x24A886
DEFAULT_DASHBOARD_URL = "http://ruta-salud-a3-023513628016-us-east-1.s3-website-us-east-1.amazonaws.com/actividad4/index.html"
COOLDOWN_MS = 300000
_table = None


def table():
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["ALARMS_TABLE"])
    return _table


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def webhook_url(value):
    url = urlsplit(value.strip())
    pieces = url.path.rstrip("/").split("/")
    if (url.scheme != "https" or url.netloc != "discord.com" or url.query or url.fragment or
            len(pieces) != 5 or pieces[:3] != ["", "api", "webhooks"] or
            not pieces[3].isdigit() or len(pieces[4]) < 30):
        raise ValueError("invalid_discord_webhook")
    return value.strip()


def send_discord(content):
    endpoint = webhook_url(os.environ["DISCORD_WEBHOOK_URL"])+"?"+urlencode({"wait": "true"})
    payload = {"username": "Ruta Salud · Taller 4", "allowed_mentions": {"parse": []}}
    if isinstance(content, str):
        payload["content"] = content
    else:
        payload.update({key: content[key] for key in ("content", "embeds") if key in content})
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(endpoint, data=body, headers={"Content-Type": "application/json", "User-Agent": "RutaSaludTaller4/1.0"}, method="POST")
    try:
        with build_opener(NoRedirect()).open(request, timeout=6) as response:
            result = json.load(response)
            if response.status == 200 and result.get("id"):
                return {"delivery_status": "sent", "message_id": str(result["id"]), "channel_id": str(result["channel_id"])}
            return {"delivery_status": "unknown"}
    except HTTPError as error:
        # Definitive rejection can be retried on a later real reading; no URL in logs.
        return {"delivery_status": "retryable" if error.code in {429, 500, 502, 503, 504} else "failed", "http_status": error.code}
    except (URLError, TimeoutError, OSError, ValueError):
        # The message might have reached Discord. Do not blindly send a duplicate.
        return {"delivery_status": "unknown"}


def decide(previous, alarm, published_ms, now_ms):
    """Returns a reason without sending. Unknown/stale data never clears an alarm."""
    if not alarm.get("data_valid"):
        return "invalid_data"
    if published_ms <= previous.get("observed_at_ms", previous.get("published_at_ms", 0)):
        return "duplicate_or_old"
    active = alarm["active"]
    episode = alarm["episode_id"]
    same_phase = previous.get("episode_id") == episode and previous.get("active") is active
    if same_phase and previous.get("delivery_status") in {"sent", "unknown", "pending", "failed"}:
        return "already_handled"
    if same_phase and previous.get("delivery_status") == "retryable":
        if previous.get("attempts", 0) >= 3 or now_ms-previous.get("attempted_at_ms", 0) < 60000:
            return "retry_limited"
    if active:
        if now_ms-previous.get("last_alert_at_ms", 0) < COOLDOWN_MS:
            return "cooldown"
        return "alert"
    if previous.get("alerted_episode") == episode:
        return "recovery"
    return "no_alert_to_recover"


def metric(value, suffix="", digits=1, percent=False):
    if value is None or isinstance(value, bool):
        return "Sin dato"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "Sin dato"
    if not math.isfinite(number):
        return "Sin dato"
    if percent:
        number *= 100
    return "**"+f"{number:.{digits}f}".replace(".", ",")+suffix+"**"


def prediction(data):
    return LABELS.get(data.get("label"), "Sin dato actual") if data.get("valid") is True else "Sin dato actual"


def message(alarm, event, action, *, preview=False):
    """Tarjeta visual; conserva separados el disparador y la prediccion actual."""
    name = alarm["name"]
    recovery = action == "recovery"
    phase = "✅ Recuperación" if recovery else "🚨 Alerta"
    title = f"{phase} · {CATEGORIES[name]}"
    descriptions = {
        "ambiente_atipico": ("Se confirmó el retorno al patrón ambiental aprendido." if recovery else
                             "Se confirmó un cambio respecto al ambiente aprendido."),
        "agitacion": ("La alarma se cerró tras confirmar el fin de la agitación." if recovery else
                       "Se confirmó agitación en varias ventanas del sensor."),
        "ampolla_rota": ("La alarma se cerró tras varias predicciones consecutivas de «Ampolla»." if recovery else
                          "El modelo señaló una posible ampolleta rota. Revisa la imagen para comprobarlo.")
    }
    fields = []

    def field(label, value, inline=True):
        fields.append({"name": label, "value": str(value), "inline": inline})

    if name == "ambiente_atipico":
        field("🌡️ Temperatura actual", metric(event.get("temperature"), " °C"))
        field("💧 Humedad actual", metric(event.get("humidity"), " %"))
        field("🧠 Modelo ahora", prediction(event.get("environment", {})))
        field("📈 Índice al activar", metric(alarm.get("trigger_value"), digits=2))
        samples = "lecturas"
    elif name == "agitacion":
        field("📳 Confianza al activar", metric(alarm.get("trigger_value"), " %", percent=True))
        field("🧭 Movimiento ahora", prediction(event.get("motion", {})))
        samples = "ventanas"
    else:
        field("📷 Confianza al activar", metric(alarm.get("trigger_value"), " %", percent=True))
        field("🔎 Predicción actual", prediction(event.get("image", {})))
        samples = "imágenes"
    required = alarm.get("required_samples")
    try:
        count = float(required) if not isinstance(required, bool) else float("nan")
    except (TypeError, ValueError):
        count = float("nan")
    confirmation = f"{int(count)} {samples} consecutivas" if math.isfinite(count) and count.is_integer() and count > 0 else "Sin dato de confirmación"
    field("🛡️ Confirmación", confirmation)
    field("📊 Seguimiento", "[Ver mediciones y alertas]("+os.environ.get("DASHBOARD_URL", DEFAULT_DASHBOARD_URL)+")", False)
    description = descriptions[name]
    if preview:
        title = "🧪 Vista previa · "+CATEGORIES[name]
        description = "**Prueba de diseño con datos reales; no es una alarma nueva.**\n\n"+description
    embed = {"author": {"name": "RUTA SALUD · Monitoreo IoT"}, "title": title,
             "description": description, "color": RECOVERY_COLOR if recovery else ALERT_COLOR,
             "fields": fields,
             "footer": {"text": "Demo académica · No determina la seguridad de medicamentos"}}
    published_ms = event.get("published_at_ms")
    if published_ms:
        embed["timestamp"] = datetime.fromtimestamp(float(published_ms)/1000, timezone.utc).isoformat().replace("+00:00", "Z")
    return {"embeds": [embed]}


def handle_read():
    from boto3.dynamodb.conditions import Key
    response = table().query(KeyConditionExpression=Key("device_id").eq("esp32_01") & Key("event_id").begins_with("event#"),
                             ScanIndexForward=False, Limit=50, ConsistentRead=True)
    return {"statusCode": 200, "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*", "Cache-Control": "no-store"},
            "body": json.dumps({"items": response.get("Items", [])}, default=lambda v: int(v) if isinstance(v, Decimal) and v%1 == 0 else float(v))}


def lambda_handler(event, context):
    if event.get("httpMethod") == "GET":
        return handle_read()
    now_ms = int(time.time()*1000)
    if (event.get("device_id") != "esp32_01" or event.get("schema_version") != 4 or
            event.get("alarms", {}).get("policy_version") != 1):
        return {"status": "ignored_schema"}
    published_ms = event.get("published_at_ms", 0)
    if not isinstance(published_ms, (int, float)) or not -15000 <= now_ms-published_ms < 120000:
        return {"status": "ignored_stale"}
    handled = []
    for alarm in event["alarms"].get("items", []):
        if alarm.get("name") not in NAMES or not isinstance(alarm.get("active"), bool) or not isinstance(alarm.get("episode_id"), str):
            continue
        key = {"device_id": "esp32_01", "event_id": "state#"+alarm["name"]}
        previous = table().get_item(Key=key, ConsistentRead=True).get("Item", {})
        action = decide(previous, alarm, published_ms, now_ms)
        if action not in {"alert", "recovery"}:
            if action not in {"duplicate_or_old", "invalid_data"}:
                table().update_item(Key=key, UpdateExpression="SET observed_at_ms = :new",
                                    ConditionExpression="attribute_not_exists(observed_at_ms) OR observed_at_ms < :new",
                                    ExpressionAttributeValues={":new": int(published_ms)})
            handled.append({"name": alarm["name"], "action": action})
            continue
        same_phase = previous.get("episode_id") == alarm["episode_id"] and previous.get("active") is alarm["active"]
        pending = key | {"name": alarm["name"], "episode_id": alarm["episode_id"], "active": alarm["active"],
                         "published_at_ms": int(published_ms), "observed_at_ms": int(published_ms), "attempted_at_ms": now_ms,
                         "attempts": int(previous.get("attempts", 0))+1 if same_phase else 1,
                         "delivery_status": "pending", "last_alert_at_ms": int(previous.get("last_alert_at_ms", 0)),
                         "alerted_episode": previous.get("alerted_episode", "")}
        try:
            table().put_item(Item=pending, ConditionExpression="attribute_not_exists(observed_at_ms) OR observed_at_ms = :old",
                             ExpressionAttributeValues={":old": previous.get("observed_at_ms", 0)})
        except ClientError as error:
            if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
                continue
            raise
        outcome = send_discord(message(alarm, event, action))
        pending.update(outcome)
        if outcome["delivery_status"] == "sent" and action == "alert":
            pending["last_alert_at_ms"] = now_ms
            pending["alerted_episode"] = alarm["episode_id"]
        table().put_item(Item=pending)
        record = pending | {"event_id": f"event#{now_ms:013d}#{alarm['name']}#{pending['attempts']}",
                            "action": action, "source_event_id": event["event_id"], "timestamp": now_ms//1000,
                            "expires_at": now_ms//1000+14*86400}
        table().put_item(Item=record)
        handled.append({"name": alarm["name"], "action": action, "delivery_status": outcome["delivery_status"]})
    return {"status": "processed", "alarms": handled}
