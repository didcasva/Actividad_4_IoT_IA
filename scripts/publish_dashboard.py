"""Publica solo los siete assets de la actividad 4 bajo su prefijo existente en S3."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import mimetypes
from pathlib import Path
from botocore.exceptions import ClientError
from aws_session import ROOT,CLIENT_CONFIG,session

ASSETS=("index.html","style.css","config.js","data.js","app.js","static/chart.umd.min.js","static/Chart.LICENSE.md")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    outputs=json.loads((ROOT/"deploy/output.json").read_text(encoding="utf-8"))
    aws=session(outputs["Region"])
    assert aws.client("sts",config=CLIENT_CONFIG).get_caller_identity()["Account"]==outputs["AccountId"],"Cuenta inesperada."
    prefix=outputs["DashboardPrefix"]
    assert prefix=="actividad4/","Revisar prefijo antes de publicar."
    s3=aws.client("s3",config=CLIENT_CONFIG)
    inventory=[]
    for name in ASSETS:
        path=ROOT/"dashboard"/name
        raw=path.read_bytes()
        inventory.append(dict(name=name,key=prefix+name,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
    print(json.dumps({"files":inventory,"url":outputs["DashboardUrl"],"applied":False},indent=2),flush=True)
    if not args.apply:return
    backup=ROOT/".secrets/dashboard-backups"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup.mkdir(parents=True)
    for item in inventory:
        name,key=item["name"],item["key"]
        try:
            current=s3.get_object(Bucket=outputs["BucketName"],Key=key)
        except ClientError as error:
            if error.response["Error"]["Code"] not in ("NoSuchKey","404"):raise
        else:
            path=backup/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(current["Body"].read())
        content_type={".js":"application/javascript",".css":"text/css",".html":"text/html",".md":"text/markdown"}.get(Path(name).suffix,mimetypes.guess_type(name)[0] or "application/octet-stream")
        s3.put_object(Bucket=outputs["BucketName"],Key=key,Body=(ROOT/"dashboard"/name).read_bytes(),ContentType=content_type+"; charset=utf-8",CacheControl="no-cache")
        stored=s3.get_object(Bucket=outputs["BucketName"],Key=key)["Body"].read()
        assert hashlib.sha256(stored).hexdigest()==item["sha256"],"El asset almacenado no coincide."
    record=dict(published_at_utc=datetime.now(timezone.utc).isoformat(),url=outputs["DashboardUrl"],files=inventory,backup=str(backup),scope=prefix)
    (ROOT/".secrets/dashboard-deployment.json").write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
    print("Dashboard publicado y siete hashes verificados:",outputs["DashboardUrl"],flush=True)


if __name__=="__main__":main()
