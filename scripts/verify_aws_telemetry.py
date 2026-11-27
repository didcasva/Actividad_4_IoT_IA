"""Compara publicaciones fisicas nuevas: S3 USB -> IoT -> DynamoDB -> API, sin insertar fixtures."""
import argparse
import csv
from datetime import datetime,timezone
from decimal import Decimal
import json
import math
from pathlib import Path
import time
from urllib.request import build_opener,ProxyHandler
from aws_session import ROOT,CLIENT_CONFIG,session
from sensor_serial import open_sensor_port
from verify_espnow import command

FIRMWARE="ruta-salud-sensors-v10-mcp-alarms-ampoule-r3-f32-espnow"


def require(value,message):
    if not value:raise RuntimeError(message)


def equivalent(a,b):
    if isinstance(a,dict):return isinstance(b,dict) and a.keys()==b.keys() and all(equivalent(a[k],b[k]) for k in a)
    if isinstance(a,list):return isinstance(b,list) and len(a)==len(b) and all(equivalent(x,y) for x,y in zip(a,b))
    if isinstance(a,bool) or a is None:return a is b
    if isinstance(a,(int,float,Decimal)):return isinstance(b,(int,float,Decimal)) and math.isclose(float(a),float(b),rel_tol=1e-7,abs_tol=1e-7)
    return a==b


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",default="COM4")
    parser.add_argument("--expected-firmware",default=FIRMWARE,
                        choices=[FIRMWARE,"ruta-salud-sensors-v8-mcp-alarms-espnow"])
    parser.add_argument("--samples",type=int,default=3)
    parser.add_argument("--timeout",type=int,default=150)
    parser.add_argument("--min-seconds",type=int,default=0,help="Ventana minima de observacion continua.")
    args=parser.parse_args()
    require(0 <= args.min_seconds < args.timeout,"Ventana minima invalida.")
    outputs=json.loads((ROOT/"deploy/output.json").read_text(encoding="utf-8"))
    aws=session(outputs["Region"])
    require(aws.client("sts",config=CLIENT_CONFIG).get_caller_identity()["Account"]==outputs["AccountId"],"Cuenta inesperada.")
    table=aws.resource("dynamodb",config=CLIENT_CONFIG).Table(outputs["TableName"])
    opener=build_opener(ProxyHandler({}))
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder=ROOT/".secrets/aws-verification"/stamp;folder.mkdir(parents=True)
    record=dict(started_at_utc=datetime.now(timezone.utc).isoformat(),status="running",observations=[],synthetic_data_published=False)
    try:
        with open_sensor_port(args.port) as port:
            command(port,"STREAM OFF");initial=command(port,"STATUS");record["initial_device"]=initial
            require(initial["firmware"]==args.expected_firmware,"Firmware inesperado.")
            first_sequence=initial["aws"]["last_sequence"]
            seen=set();started=time.monotonic();deadline=started+args.timeout
            while (len(record["observations"])<args.samples or time.monotonic()-started<args.min_seconds) and time.monotonic()<deadline:
                status=command(port,"AWS STATUS")
                require(status["ready"],"No arranco la tarea AWS.")
                if not status["mqtt_connected"]:
                    time.sleep(1);continue
                payload=command(port,"AWS LAST")
                if "event_id" not in payload or payload["event_id"] in seen or payload["telemetry_seq"]<=first_sequence:
                    time.sleep(.5);continue
                seen.add(payload["event_id"])
                require(payload["firmware"]==args.expected_firmware and payload["schema_version"]==4,"Schema o firmware distintos.")
                require(payload["boot_id"]==initial["boot_id"],"La S3 se reinicio.")
                require(abs(time.time()*1000-payload["published_at_ms"])<30000,"Reloj de publicacion fuera de tolerancia.")
                require(payload["environment"]["valid"] and payload["motion"]["valid"] and payload["imu"]["valid"],"Telemetria de sensores/modelos no valida.")
                require(payload["dht_read_id"]==payload["environment"]["source_read_id"],"Prediccion ambiental de otra lectura.")
                if not payload["image"]["valid"]:
                    print("Publicacion sin analisis reciente de camara; esperando una nueva.",flush=True);continue
                require(payload["image"]["radio_seq"]>0 and payload["image"]["frame_id"]>0 and payload["image"]["inference_us"]>0,"Imagen sin procedencia real.")
                key={"device_id":payload["device_id"],"timestamp":payload["timestamp"]}
                item=None
                for _ in range(16):
                    item=table.get_item(Key=key,ConsistentRead=True).get("Item")
                    if item and item.get("payload",{}).get("event_id")==payload["event_id"]:break
                    time.sleep(.5)
                require(item and equivalent(payload,item.get("payload")),"DynamoDB no coincide con el payload fisico completo.")
                api_row=None
                for _ in range(6):
                    with opener.open(outputs["ApiUrl"]+"/valuesensor?limit=20",timeout=20) as response:items=json.load(response)["items"]
                    api_row=next((r for r in items if r.get("event_id")==payload["event_id"]),None)
                    if api_row:break
                    time.sleep(.5)
                require(api_row and equivalent(payload,api_row),"La API no coincide con DynamoDB y el dispositivo.")
                record["observations"].append(dict(event_id=payload["event_id"],payload=payload,dynamodb_matched=True,api_matched=True))
                print(f"Publicacion {len(record['observations'])}: {payload['event_id']} · seis ejes y tres modelos coinciden en DynamoDB y API.",flush=True)
            record["observation_seconds"]=time.monotonic()-started
            record["minimum_observation_seconds"]=args.min_seconds
            require(len(record["observations"])>=args.samples,"Faltan publicaciones fisicas nuevas coincidentes.")
            require(record["observation_seconds"]>=args.min_seconds,"La observacion no completo la duracion requerida.")
            final=command(port,"STATUS");record["final_device"]=final
            require(final["boot_id"]==initial["boot_id"],"Reinicio durante la prueba.")
            for name in ("imu","dht"):
                for key in (("read_errors","init_errors") if name=="imu" else ("errors",)):
                    require(final[name][key]==initial[name][key],"Nuevo error de sensor durante AWS.")
            require(final["motion"]["heap_integrity"] and final["motion"]["errors"]==initial["motion"]["errors"],"Fallo del modelo o memoria.")
            for key in ("queue_drops","window_resets","stale_windows"):
                require(final["motion"][key]==initial["motion"][key],"Discontinuidad del modelo de movimiento.")
            for key in ("errors","build_errors","camera_errors"):
                require(final["aws"][key]==initial["aws"][key],"Nuevo error de red o camara durante la prueba.")
        record["status"]="passed"
        with (folder/"matched-real-telemetry.csv").open("w",newline="",encoding="utf-8") as file:
            writer=csv.writer(file);writer.writerow(["event_id","timestamp","temperature","humidity","environment","motion","image"])
            for o in record["observations"]:
                p=o["payload"];writer.writerow([p["event_id"],p["timestamp"],p["temperature"],p["humidity"],p["environment"]["label"],p["motion"]["label"],p["image"]["label"]])
        print("Verificacion completa con datos fisicos; no se insertaron muestras sinteticas.",flush=True)
    except Exception as error:
        record["status"]="failed";record["error"]=str(error);raise
    finally:
        record["finished_at_utc"]=datetime.now(timezone.utc).isoformat()
        target=folder/"verification.json";target.write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
        print("Registro:",target,flush=True)


if __name__=="__main__":main()
