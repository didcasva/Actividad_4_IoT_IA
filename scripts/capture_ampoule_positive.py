"""Conserva fotos de una ampolleta confirmada por el operador para anotarlas.

No asigna cajas a partir de las predicciones y no sube ni entrena datos.
"""
import argparse
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True)
    parser.add_argument('--session', required=True)
    parser.add_argument('--split', choices=('training', 'testing'), required=True)
    parser.add_argument('--samples', type=int, default=3)
    parser.add_argument('--operator-confirmed-intact', action='store_true', required=True)
    args = parser.parse_args()
    if not 1 <= args.samples <= 20 or not args.session.replace('-', '').isalnum():
        parser.error('samples: 1-20; session: letras, numeros y guiones')
    if not args.url.startswith('http://'):
        parser.error('Se requiere la URL HTTP local de la CAM')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out = ROOT / '.secrets/ampoule-retraining-r1' / f'{args.session}-{stamp}'
    out.mkdir(parents=True)
    opener = build_opener(ProxyHandler({}))

    def fetch(route, method='GET'):
        request = Request(args.url.rstrip('/') + route, method=method,
                          data=b'' if method == 'POST' else None,
                          headers={'Cache-Control': 'no-store'})
        with opener.open(request, timeout=35) as response:
            raw = response.read()
            if response.headers.get('Content-Length'):
                assert len(raw) == int(response.headers['Content-Length'])
            return raw

    manifest = {'session': args.session, 'status': 'running', 'split': args.split,
                'operator_confirmed_intact': True, 'operator_expected': 'Ampolla',
                'independent_scene_count': 1, 'started_utc': stamp, 'samples': [],
                'uploaded': False, 'trained': False}
    manifest_path = out / 'session.json'
    try:
        manifest['initial_camera'] = json.loads(fetch('/status'))
        for i in range(2):
            raw = fetch('/capture')
            Image.open(BytesIO(raw)).verify()
            (out / f'warmup-{i}.jpg').write_bytes(raw)
        for i in range(args.samples):
            for _ in range(5):
                result = json.loads(fetch('/infer', 'POST'))
                seq = result['sequence']
                try:
                    jpeg = fetch(f'/inference/frame.jpg?seq={seq}')
                    bmp = fetch(f'/inference/input.bmp?seq={seq}')
                    break
                except HTTPError as error:
                    if error.code != 409:
                        raise
                    manifest.setdefault('expired_attempts', []).append(seq)
                    print(f'Captura {seq} sustituida; repitiendo', flush=True)
            else:
                raise RuntimeError('No se pudo conservar una referencia estable')
            assert result['valid'] and result['error'] == 0
            assert result['heap_intact'] and result['preprocess_buffers_intact']
            assert result['camera_boot_id'] == manifest['initial_camera']['boot_id']
            image = Image.open(BytesIO(jpeg)); image.load()
            assert image.size == (1600, 1200)
            model_input = Image.open(BytesIO(bmp)); model_input.load()
            assert model_input.size == (96, 96)
            assert all(r == g == b for r, g, b in model_input.convert('RGB').get_flattened_data())
            name = f'{args.session}-{i+1:02d}-seq{seq}'
            (out / f'{name}.jpg').write_bytes(jpeg)
            (out / f'{name}.bmp').write_bytes(bmp)
            model_input.convert('L').save(out / f'{name}.png')
            manifest['samples'].append({
                'name': name, 'result': result, 'expected_class': 'Ampolla',
                'jpeg_sha256': hashlib.sha256(jpeg).hexdigest(),
                'input_bmp_sha256': hashlib.sha256(bmp).hexdigest(),
                'png_sha256': hashlib.sha256((out / f'{name}.png').read_bytes()).hexdigest()})
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
            print(f'{name}: modelo v{result["model_version"]} {result["count"]} detecciones', flush=True)
        manifest['final_camera'] = json.loads(fetch('/status'))
        assert manifest['final_camera']['boot_id'] == manifest['initial_camera']['boot_id']
        assert manifest['final_camera']['frames_failed'] == manifest['initial_camera']['frames_failed']
        sheet = Image.new('RGB', (650, 315 * len(manifest['samples'])), 'white')
        draw = ImageDraw.Draw(sheet)
        for i, sample in enumerate(manifest['samples']):
            image = Image.open(out / (sample['name'] + '.jpg'))
            image.thumbnail((395, 290))
            sheet.paste(image, (0, i * 315 + 22))
            model_input = Image.open(out / (sample['name'] + '.png')).resize((240, 240))
            sheet.paste(model_input, (402, i * 315 + 22))
            draw.text((3, i * 315 + 3), sample['name'], fill='black')
        sheet.save(out / 'review.jpg')
        manifest['status'] = 'captured_pending_visual_review'
    except Exception as error:
        manifest['status'] = 'failed'
        manifest['error'] = str(error)
        raise
    finally:
        manifest['finished_utc'] = datetime.now(timezone.utc).isoformat()
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        print(f'Registro: {manifest_path}', flush=True)


if __name__ == '__main__':
    main()
