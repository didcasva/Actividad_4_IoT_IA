"""Carga la sesion temporal autorizada sin imprimir claves ni tokens."""
import configparser
from pathlib import Path
import boto3
from botocore.config import Config

ROOT = Path(__file__).resolve().parents[1]
CLIENT_CONFIG = Config(connect_timeout=10, read_timeout=20, retries={"max_attempts":3,"mode":"standard"})


def session(region="us-east-1"):
    path = ROOT/".secrets/aws-credentials"
    if not path.exists():
        return boto3.Session(region_name=region)
    parser = configparser.ConfigParser()
    parser.read(path,encoding="utf-8-sig")
    section = parser["default"]
    return boto3.Session(region_name=region,aws_access_key_id=section["aws_access_key_id"].strip(),
                         aws_secret_access_key=section["aws_secret_access_key"].strip(),
                         aws_session_token=section.get("aws_session_token","").strip() or None)
