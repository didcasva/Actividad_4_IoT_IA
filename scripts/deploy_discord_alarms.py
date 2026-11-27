"""Prepara alarmas Discord en AWS sin cambiar la regla/tabla de mediciones existentes."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import time
from urllib.request import Request, build_opener, ProxyHandler
from urllib.parse import urlencode
import zipfile
from botocore.exceptions import ClientError
from aws_session import ROOT, CLIENT_CONFIG, session

NAME = "ruta-salud-a4-discord"
TABLE = "ruta-salud-a4-alarms"
RULE = "RutaSaludActividad4Alarmas"
TAGS = {"Project": "RutaSaludTaller4", "Component": "DiscordAlarms"}


def module():
    spec = importlib.util.spec_from_file_location("alarm_notifier", ROOT/"lambda/alarm_notifier.py")
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def missing(error):
    return error.response["Error"]["Code"] in {"ResourceNotFoundException", "ResourceNotFound"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--send-test", action="store_true", help="Enviar una prueba al canal designado por el usuario.")
    args = parser.parse_args()
    if args.send_test and not args.apply:
        parser.error("--send-test requiere --apply y un canal autorizado por el usuario.")
    outputs = json.loads((ROOT/"deploy/output.json").read_text(encoding="utf-8"))
    cloud = session(outputs["Region"])
    assert cloud.client("sts", config=CLIENT_CONFIG).get_caller_identity()["Account"] == outputs["AccountId"]
    notifier = module()
    private_path = ROOT/".secrets/discord-webhook.txt"
    try:
        webhook = notifier.webhook_url(private_path.read_text(encoding="utf-8-sig").strip())
    except (OSError, ValueError):
        raise SystemExit("Falta guardar la URL del webhook en .secrets/discord-webhook.txt. No se hicieron cambios en AWS.") from None
    # Metadata read only. Never print/persist the returned webhook token.
    try:
        with build_opener(ProxyHandler({}), notifier.NoRedirect()).open(Request(webhook, headers={"User-Agent": "RutaSaludTaller4/1.0"}), timeout=10) as response:
            metadata = json.load(response)
        assert metadata.get("type") == 1 and metadata.get("channel_id")
    except Exception:
        raise SystemExit("No se pudo validar el webhook. URL y token omitidos; no se hicieron cambios en AWS.") from None
    print("Webhook entrante valido; canal:", metadata["channel_id"], "· token omitido.")
    if not args.apply:
        print("Plan: tabla de alarmas, Lambda Discord, regla IoT adicional y GET /alarms. Sin aplicar.")
        return
    ddb = cloud.client("dynamodb", config=CLIENT_CONFIG)
    functions = cloud.client("lambda", config=CLIENT_CONFIG)
    iot = cloud.client("iot", config=CLIENT_CONFIG)
    api = cloud.client("apigateway", config=CLIENT_CONFIG)
    record = {"started_at_utc": datetime.now(timezone.utc).isoformat(), "account": outputs["AccountId"],
              "region": outputs["Region"], "table": TABLE, "function": NAME, "rule": RULE,
              "channel_id": metadata["channel_id"], "status": "applying"}
    status_path = ROOT/".secrets/discord-deployment.json"
    status_path.write_text(json.dumps(record, indent=2)+"\n", encoding="utf-8")
    try:
        description = ddb.describe_table(TableName=TABLE)["Table"]
        assert ddb.list_tags_of_resource(ResourceArn=description["TableArn"])["Tags"] == [{"Key": k, "Value": v} for k,v in TAGS.items()] or {
            x["Key"]: x["Value"] for x in ddb.list_tags_of_resource(ResourceArn=description["TableArn"])["Tags"]} == TAGS
    except ClientError as error:
        if not missing(error):
            raise
        ddb.create_table(TableName=TABLE, BillingMode="PAY_PER_REQUEST",
                         AttributeDefinitions=[{"AttributeName": "device_id", "AttributeType": "S"}, {"AttributeName": "event_id", "AttributeType": "S"}],
                         KeySchema=[{"AttributeName": "device_id", "KeyType": "HASH"}, {"AttributeName": "event_id", "KeyType": "RANGE"}],
                         Tags=[{"Key": k, "Value": v} for k,v in TAGS.items()])
        ddb.get_waiter("table_exists").wait(TableName=TABLE, WaiterConfig={"Delay": 2, "MaxAttempts": 20})
    ttl = ddb.describe_time_to_live(TableName=TABLE)["TimeToLiveDescription"]["TimeToLiveStatus"]
    if ttl == "DISABLED":
        ddb.update_time_to_live(TableName=TABLE, TimeToLiveSpecification={"Enabled": True, "AttributeName": "expires_at"})
    role = functions.get_function_configuration(FunctionName=outputs["FunctionName"])["Role"]
    archive = io.BytesIO()
    source = (ROOT/"lambda/alarm_notifier.py").read_bytes()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("alarm_notifier.py", source)
    config = dict(FunctionName=NAME, Runtime="python3.12", Role=role, Handler="alarm_notifier.lambda_handler", Timeout=12, MemorySize=128,
                  Environment={"Variables": {"ALARMS_TABLE": TABLE, "DISCORD_WEBHOOK_URL": webhook}})
    try:
        existing = functions.get_function(FunctionName=NAME)
        assert existing.get("Tags", {}).get("Project") == TAGS["Project"], "Funcion existente fuera de este proyecto."
        functions.update_function_code(FunctionName=NAME, ZipFile=archive.getvalue())
        functions.get_waiter("function_updated_v2").wait(FunctionName=NAME, WaiterConfig={"Delay": 2, "MaxAttempts": 30})
        functions.update_function_configuration(**config)
        functions.get_waiter("function_updated_v2").wait(FunctionName=NAME, WaiterConfig={"Delay": 2, "MaxAttempts": 30})
    except ClientError as error:
        if not missing(error):
            raise
        functions.create_function(**config, Code={"ZipFile": archive.getvalue()}, Tags=TAGS)
        functions.get_waiter("function_active_v2").wait(FunctionName=NAME, WaiterConfig={"Delay": 2, "MaxAttempts": 30})
    functions.put_function_concurrency(FunctionName=NAME, ReservedConcurrentExecutions=1)
    functions.put_function_event_invoke_config(FunctionName=NAME, MaximumEventAgeInSeconds=120, MaximumRetryAttempts=0)
    arn = f"arn:aws:lambda:{outputs['Region']}:{outputs['AccountId']}:function:{NAME}"
    def permit(sid, principal, source_arn):
        try:
            functions.add_permission(FunctionName=NAME, StatementId=sid, Action="lambda:InvokeFunction", Principal=principal, SourceArn=source_arn, SourceAccount=outputs["AccountId"])
        except ClientError as error:
            if error.response["Error"]["Code"] != "ResourceConflictException":
                raise
    permit("IoTActividad4", "iot.amazonaws.com", f"arn:aws:iot:{outputs['Region']}:{outputs['AccountId']}:rule/{RULE}")
    rule = {"sql": f"SELECT * FROM '{outputs['DataTopic']}' WHERE schema_version = 4 AND alarms.policy_version = 1",
            "description": "Alarmas confirmadas por modelos en ESP32-S3, notificacion Discord",
            "awsIotSqlVersion": "2016-03-23", "ruleDisabled": False, "actions": [{"lambda": {"functionArn": arn}}]}
    existing_rules = {r["ruleName"] for page in iot.get_paginator("list_topic_rules").paginate() for r in page["rules"]}
    if RULE in existing_rules:
        iot.replace_topic_rule(ruleName=RULE, topicRulePayload=rule)
    else:
        iot.create_topic_rule(ruleName=RULE, topicRulePayload=rule, tags=urlencode(TAGS))
    api_id = outputs["ApiUrl"].split("//", 1)[1].split(".", 1)[0]
    resources = api.get_resources(restApiId=api_id, limit=500)["items"]
    root = next(x for x in resources if x["path"] == "/")
    route = next((x for x in resources if x["path"] == "/alarms"), None)
    if route is None:
        route = api.create_resource(restApiId=api_id, parentId=root["id"], pathPart="alarms")
    if "GET" not in route.get("resourceMethods", {}):
        api.put_method(restApiId=api_id, resourceId=route["id"], httpMethod="GET", authorizationType="NONE", apiKeyRequired=False)
    api.put_integration(restApiId=api_id, resourceId=route["id"], httpMethod="GET", type="AWS_PROXY", integrationHttpMethod="POST",
                        uri=f"arn:aws:apigateway:{outputs['Region']}:lambda:path/2015-03-31/functions/{arn}/invocations")
    permit("ApiAlarmasActividad4", "apigateway.amazonaws.com", f"arn:aws:execute-api:{outputs['Region']}:{outputs['AccountId']}:{api_id}/*/GET/alarms")
    deployment = api.create_deployment(restApiId=api_id, stageName="prod", description="Actividad 4: solo agrega GET /alarms")
    record.update(status="deployed", function_arn=arn, alarms_url=outputs["ApiUrl"]+"/alarms",
                  source_sha256=hashlib.sha256(source).hexdigest(), api_deployment=deployment["id"],
                  test_message_sent=False, finished_at_utc=datetime.now(timezone.utc).isoformat())
    if args.send_test:
        import os
        os.environ["DISCORD_WEBHOOK_URL"] = webhook
        result = notifier.send_discord("**PRUEBA DE CONEXIÓN · Ruta Salud · Taller 4**\nEl canal quedó configurado para recibir alertas de los modelos de la ESP32-S3. Esta prueba no representa una alarma ni una lectura del sensor.")
        record["test_delivery"] = result
        record["test_message_sent"] = result["delivery_status"] == "sent"
    status_path.write_text(json.dumps(record, indent=2)+"\n", encoding="utf-8")
    public = ROOT/"deploy/alarms-output.json"
    public.write_text(json.dumps({"TableName": TABLE, "FunctionName": NAME, "RuleName": RULE, "AlarmsUrl": record["alarms_url"]}, indent=2)+"\n", encoding="utf-8")
    print("Alarmas desplegadas. API:", record["alarms_url"])
    print("Notificacion de prueba confirmada:", record["test_message_sent"])


if __name__ == "__main__":
    main()
