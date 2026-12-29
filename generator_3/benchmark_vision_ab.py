"""Compare opt-in neutral image-description variants; no image generation."""
import argparse
import json
import statistics
import tempfile
import time
import uuid
from pathlib import Path

import generate as G


VARIANTS = ('vision_detailed', 'vision_detailed_v2_3')
CATEGORIES = {'clothed_adult', 'landscape', 'object', 'interior', 'neutral_scene'}


def load_manifest(path):
    raw = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(raw, list) or not raw:
        raise ValueError('Manifest must be a nonempty array.')
    items = []
    for i, row in enumerate(raw):
        if not isinstance(row, dict) or row.get('confirmed_nonsexual') is not True or row.get('category') not in CATEGORIES:
            raise ValueError(f'Item {i + 1}: use an authorized neutral reference with an approved category.')
        p = (path.parent / row['path']).resolve()
        if not p.is_file():
            raise FileNotFoundError(p)
        items.append({'id': f'case_{i+1:02}', 'category': row['category'], 'path': p})
    return items


def run(items, repetitions, resume=None):
    out = resume or G.DATA / 'output' / 'benchmark_vision_ab' / (time.strftime('%Y%m%d_%H%M%S') + '_' + uuid.uuid4().hex[:6])
    if resume:
        results = [json.loads(line) for line in (out / 'results.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
        if not results or len({r['model'] for r in results}) != 1 or any(r['temperature'] != 0.4 for r in results):
            raise ValueError('Resume log has inconsistent model or temperature.')
        model = results[0]['model']
    else:
        model = G.pick_vision_model()
        out.mkdir(parents=True, exist_ok=False)
        results = []
    completed = {(r['case'], r['trial'], r['variant']) for r in results}
    expected = {(item['id'], trial, variant) for item in items for trial in range(1, repetitions+1) for variant in VARIANTS}
    if len(completed) != len(results) or not completed <= expected:
        raise ValueError('Resume log does not match the requested test matrix.')
    original_http = G.http
    def bounded_http(url, data=None, timeout=900):
        return original_http(url, data, timeout=min(timeout, 120))
    G.http = bounded_http  # benchmark process only; never change the GUI timeout
    with (out / 'results.jsonl').open('a' if resume else 'w', encoding='utf-8') as log:
        for item in items:
            for attempt in range(repetitions):
                # Alternate order to reduce warm-up/order bias.
                order = VARIANTS if attempt % 2 == 0 else VARIANTS[::-1]
                for variant in order:
                    if (item['id'], attempt + 1, variant) in completed:
                        continue
                    start = time.monotonic()
                    row = {'case': item['id'], 'category': item['category'], 'variant': variant,
                           'trial': attempt + 1, 'model': model, 'temperature': 0.4,
                           'status': 'ok', 'prompt': None, 'negative': None,
                           'wrong_details': None, 'invented_details': None, 'omitted_details': None}
                    try:
                        row['prompt'], row['negative'] = G.describe_image(item['path'], detailed=True,
                            return_blocks=True, variant=variant, vision_model=model)
                        row['words'] = len(row['prompt'].split())
                        row['negative_terms'] = len(row['negative'].split(','))
                    except (Exception, SystemExit) as exc:
                        message = str(exc)
                        row['status'] = ('refused' if 'Opis przerwany' in message else
                                         'truncated' if 'ucieta limitem' in message else
                                         'timeout' if isinstance(exc, TimeoutError) or 'timed out' in message.lower() else
                                         'format_error' if any(x in message for x in ('JSON', 'struktura', 'status lub typ', 'Pusty')) else 'other_error')
                        # Do not log unvalidated model output or retry a refusal.
                        row['error_type'] = type(exc).__name__
                    row['seconds'] = round(time.monotonic() - start, 3)
                    log.write(json.dumps(row, ensure_ascii=False) + '\n')
                    log.flush()
                    results.append(row)
                    print(item['id'], variant, attempt + 1, row['status'], row['seconds'], flush=True)
    report = {'model': model, 'temperature': 0.4, 'cases': len(items), 'repetitions': repetitions, 'variants': {}}
    for variant in VARIANTS:
        subset = [r for r in results if r['variant'] == variant]
        ok = [r['seconds'] for r in subset if r['status'] == 'ok']
        report['variants'][variant] = {'attempts': len(subset), 'successes': len(ok),
            'format_errors': sum(r['status'] == 'format_error' for r in subset),
            'refusals': sum(r['status'] == 'refused' for r in subset),
            'other_errors': sum(r['status'] == 'other_error' for r in subset),
            'timeouts': sum(r['status'] == 'timeout' for r in subset),
            'truncated': sum(r['status'] == 'truncated' for r in subset),
            'median_success_seconds': statistics.median(ok) if ok else None,
            'quality_assessed': False}
    report['note'] = 'Manual blinded review required for wrong, invented and omitted visible details. No automatic retries; all failures counted.'
    (out / 'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print('REPORT', out / 'report.json', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--manifest', type=Path, help='JSON array of explicitly approved neutral references')
    group.add_argument('--smoke', action='store_true', help='Single procedural neutral object fixture')
    parser.add_argument('--repetitions', type=int, default=3)
    parser.add_argument('--resume', type=Path, help='Existing result directory for the same manifest')
    args = parser.parse_args()
    if not 1 <= args.repetitions <= 10:
        parser.error('repetitions must be 1-10')
    if args.smoke:
        if args.resume:
            parser.error('--resume requires the original --manifest')
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'neutral.webp'
            im = Image.new('RGB', (512, 384), (230, 220, 200))
            draw = ImageDraw.Draw(im)
            draw.rectangle((0, 250, 512, 384), fill=(160, 125, 94))
            draw.ellipse((140, 80, 330, 270), fill=(45, 105, 185))
            draw.rectangle((350, 165, 420, 250), fill=(210, 85, 50))
            im.save(p, 'WEBP')
            run([{'id': 'smoke', 'category': 'neutral_scene', 'path': p}], args.repetitions)
    else:
        run(load_manifest(args.manifest.resolve()), args.repetitions, args.resume.resolve() if args.resume else None)


if __name__ == '__main__':
    main()
