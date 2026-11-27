"""Prepara el certificado ya autorizado para la S3; no crea claves ni modifica politicas AWS."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
import ssl
from urllib.parse import urlsplit
from ipaddress import ip_address
from aws_session import ROOT,CLIENT_CONFIG,session


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device-dir",type=Path,default=ROOT/".secrets/aws-device")
    parser.add_argument("--camera-url",default="http://192.168.20.157")
    args=parser.parse_args()
    camera=urlsplit(args.camera_url)
    assert camera.scheme=="http" and ip_address(camera.hostname).is_private and not camera.username and not camera.password,"Usar URL HTTP de la CAM en la red privada."
    outputs=json.loads((ROOT/"deploy/output.json").read_text(encoding="utf-8"))
    aws=session(outputs["Region"])
    assert aws.client("sts",config=CLIENT_CONFIG).get_caller_identity()["Account"]==outputs["AccountId"],"Cuenta inesperada."
    device=json.loads((args.device_dir/"device.json").read_text(encoding="utf-8"))
    assert device["AccountId"]==outputs["AccountId"] and device["ThingName"]==outputs["ThingName"],"Certificado de otra instalacion."
    iot=aws.client("iot",config=CLIENT_CONFIG)
    cert=iot.describe_certificate(certificateId=device["CertificateId"])["certificateDescription"]
    assert cert["status"]=="ACTIVE","Certificado inactivo."
    assert cert["certificatePem"].strip()==(args.device_dir/"certificate.pem.crt").read_text(encoding="ascii").strip(),"El certificado local no coincide."
    policies=iot.list_attached_policies(target=device["CertificateArn"])["policies"]
    assert any(p["policyName"]==outputs["PolicyName"] for p in policies),"Falta la politica existente autorizada."
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_cert_chain(args.device_dir/"certificate.pem.crt",args.device_dir/"private.pem.key")
    body='#pragma once\n#include <pgmspace.h>\n'
    values={"AWS_ENDPOINT":outputs["IotEndpoint"],"AWS_CLIENT_ID":outputs["ThingName"],"AWS_DEVICE_ID":outputs["DeviceId"],"AWS_DATA_TOPIC":outputs["DataTopic"],"CAMERA_BASE_URL":args.camera_url.rstrip('/')}
    for key,value in values.items():body+='static constexpr char '+key+'[] = '+json.dumps(value)+';\n'
    for key,name in [("AWS_ROOT_CA","AmazonRootCA1.pem"),("AWS_CLIENT_CERT","certificate.pem.crt"),("AWS_CLIENT_KEY","private.pem.key")]:
        body+='static const char '+key+'[] PROGMEM = R"PEM(\n'+(args.device_dir/name).read_text(encoding="ascii").strip()+'\n)PEM";\n'
    header=ROOT/"firmware/esp32s3_sensors/aws_device.h"
    if header.exists() and header.read_text(encoding="utf-8")==body:
        print("El certificado existente y la cabecera privada ya coinciden; no se modificaron.");return
    if header.exists():
        backup=ROOT/".secrets/aws-header-backups"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup.mkdir(parents=True);shutil.copy2(header,backup/header.name)
    header.write_text(body,encoding="utf-8")
    print("Cabecera privada preparada con el certificado existente; sin cambios de permisos AWS.")


if __name__=="__main__":main()
