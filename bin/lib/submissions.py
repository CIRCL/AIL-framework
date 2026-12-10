"""User submissions, durable receipts and analysis results."""
import fcntl
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import pymupdf
from redis.exceptions import ConnectionError as RedisConnectionError, RedisError, TimeoutError as RedisTimeoutError, WatchError
from PIL import Image, UnidentifiedImageError

##################################
# Import Project packages
##################################
from lib import image_similarity, pdfa
from lib.ConfigLoader import ConfigLoader
from lib.ail_queues import UNTRACKED_MODULES, get_processed_obj, submission_progress_ttl, timeout_queue_obj, update_submission_progress
from lib.objects import Images, Items, Ocrs, PDFs, ail_objects

config = ConfigLoader()
db = config.get_db_conn('Kvrocks_DB')
cache = config.get_redis_conn('Redis_Cache')
UPLOAD_DIR = Path(os.environ['AIL_FLASK']) / 'submitted'
TEXT_LIMIT = min(config.get_config_int('SubmissionWorker', 'TEXT_MAX_SIZE'), config.get_config_int('SubmissionWorker', 'FILE_MAX_SIZE'))
FILE_LIMIT = config.get_config_int('SubmissionWorker', 'FILE_MAX_SIZE')
PDF_LIMIT = min(FILE_LIMIT, PDFs.PDF_MAX_SIZE) if PDFs.PDF_MAX_SIZE > 0 else FILE_LIMIT
IMAGE_LIMIT = min(FILE_LIMIT, 5_000_000)
IMAGE_FORMATS = {'.png': 'PNG', '.jpg': 'JPEG', '.jpeg': 'JPEG', '.webp': 'WEBP'}
TEXT_FORMATS = {'.' + ext.strip().lower().lstrip('.') for ext in config.get_config_str('SubmissionWorker', 'FILE_ALLOWED_EXTENSIONS').split(',') if ext.strip()}
TEXT_FORMATS.difference_update(IMAGE_FORMATS, {'.pdf', '.gz', '.zip', '.tar.gz'})
PAGE_SIZE = 25
FINDINGS_CACHE_TTL = 5
SIMILARITY_CACHE_TTL = 60
SUMMARY = ('owner', 'created', 'kind', 'name', 'status', 'root')
logger = logging.getLogger(__name__)
config = None


def get_pending_ids():
    return db.smembers('submitted:uuid')


def classify(text, upload):
    if bool(text.strip()) == bool(upload and upload.filename):
        raise ValueError('Paste text or choose one file.')
    if upload and upload.filename:
        name = Path(upload.filename.replace('\\', '/')).name[:255]
        ext = Path(name).suffix.lower()
        if ext == '.pdf':
            kind, limit = 'pdf', PDF_LIMIT
        elif ext in IMAGE_FORMATS:
            kind, limit = 'image', IMAGE_LIMIT
        elif ext in TEXT_FORMATS:
            kind, limit = 'text', TEXT_LIMIT
        else:
            raise ValueError('Choose a supported file type.')
        content = upload.stream.read(limit + 1)
    else:
        kind, limit = 'text', TEXT_LIMIT
        content = text.encode('utf-8')
        name = ' '.join(text.split())[:80]
    if not content or len(content) > limit:
        raise ValueError(f'The {kind} input must be between 1 and {limit:,} bytes.')
    if kind == 'text':
        try:
            decoded = content.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise ValueError('Choose a UTF-8 text file.') from None
        if not decoded.strip() or '\x00' in decoded:
            raise ValueError('The file must contain readable UTF-8 text.')
    elif kind == 'image':
        try:
            with Image.open(BytesIO(content)) as image:
                if image.format != IMAGE_FORMATS[ext] or image.width * image.height > 25_000_000 or getattr(image, 'is_animated', False):
                    raise ValueError('Choose a still image up to 25 megapixels matching its file extension.')
                image.verify()
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError):
            raise ValueError('The uploaded image could not be read.') from None
    elif b'%PDF-' not in content[:1024]:
        raise ValueError('The uploaded file does not have a PDF header.')
    return kind, name, content


def create(owner, text, upload):
    kind, name, content = classify(text, upload)
    job_id = str(uuid.uuid4())
    created = time.time_ns() // 1_000_000
    record = {'owner': owner, 'created': created, 'kind': kind, 'name': name, 'status': 'Queued'}
    if kind != 'text':
        record['digest'] = sha256(content).hexdigest()
        obj = Images.Image(record['digest']) if kind == 'image' else PDFs.PDF(record['digest'])
        if obj.exists():
            record['known'] = 1
            record['root'] = obj.get_global_id()
    UPLOAD_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = UPLOAD_DIR / job_id
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as staged:
        staged.write(content)
    with db.pipeline() as pipe:
        pipe.hset(f'submit:job:{job_id}', mapping=record)
        pipe.zadd(f'submit:user:{owner}', {job_id: created})
        pipe.zadd('submit:all', {job_id: created})
        pipe.sadd('submitted:uuid', job_id)
        pipe.execute()
    return job_id


def history(owner, page):
    index = f'submit:user:{owner}' if owner is not None else 'submit:all'
    start = (page - 1) * PAGE_SIZE
    ids = db.zrevrange(index, start, start + PAGE_SIZE)
    with db.pipeline(transaction=False) as pipe:
        for job_id in ids[:PAGE_SIZE]:
            pipe.hmget(f'submit:job:{job_id}', SUMMARY)
        rows = [dict(zip(SUMMARY, fields), uuid=job_id) for job_id, fields in zip(ids, pipe.execute())]
    return rows, len(ids) > PAGE_SIZE


def _extracted_object(root):
    if root.type == 'image':
        return Ocrs.Ocr(root.id)
    if root.type == 'pdf':
        item_id = root.get_markdown_id()
        if item_id:
            return Items.Item(item_id)
    return None


def _claim_binary(job_id, job):
    """Serialize analysis of identical uploads and reuse a previous successful result."""
    cache_key = f"submit:analysis:{job['kind']}:{job['digest']}"
    # Workers share the staging directory. Hold this lock only while choosing the analysis owner.
    with (UPLOAD_DIR / '.analysis.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = cache.get(cache_key)
        if previous == job_id:
            return None
        if previous:
            prior = db.hgetall(f'submit:job:{previous}')
            if prior.get('status') in {'Queued', 'Analyzing'}:
                return prior
            if prior.get('status') == 'Ready':
                root = ail_objects.get_obj_from_global_id(prior['root'])
                if root.exists():
                    if root.type == 'image' or prior.get('note'):
                        return prior
                    item = _extracted_object(root)
                    if item and item.exists():
                        return prior
        cache.setex(cache_key, timeout_queue_obj, job_id)
        return None


def _dispatch(job_id, job, staged, queue, prior):
    key = f'submit:job:{job_id}'
    date = datetime.fromtimestamp(int(job['created']) / 1000, timezone.utc).strftime('%Y%m%d')
    kind = job['kind']
    if kind == 'text':
        item = Items.Item(f'submitted/{date[:4]}/{date[4:6]}/{date[6:]}/submitted_{job_id}.gz')
        item.create(staged.read())
        item.add_tag('infoleak:submission="manual"')
        db.hset(key, 'root', item.get_global_id())
        queue.send_message(item.get_global_id(), 'submitted')
        return
    if kind == 'image':
        obj = Images.create(staged.read(), size_limit=IMAGE_LIMIT)
        obj.add(date, None)
        db.hset(key, 'root', obj.get_global_id())
        if prior:
            update_submission_progress(job_id, 'checked:OcrExtractor', 1)
        else:
            queue.send_message(obj.get_global_id(), 'submitted')
        return

    obj = PDFs.PDF(job['digest'])
    if not obj.exists():
        obj.create(pdfa.convert_to_pdfa(staged.name, PDF_LIMIT))
    obj.add(date, None)
    db.hset(key, 'root', obj.get_global_id())
    if prior:
        if 'note' in prior:
            db.hset(key, 'note', prior['note'])
        return
    with pymupdf.open(obj.get_filepath()) as document:
        if not any(page.get_text().strip() for page in document):
            db.hset(key, 'note', 'No embedded text found.')
            return
    item_id = obj.get_markdown_id()
    if not item_id or not Items.Item(item_id).exists():
        item_id = obj.extract_markdown(date)
    item = Items.Item(item_id)
    queue.send_message(item.get_global_id(), 'submitted')


def _finish(job_id, error=None):
    key = f'submit:job:{job_id}'
    while True:
        with db.pipeline() as pipe:
            try:
                # Another dispatcher may have closed the receipt, or a worker
                # may have recorded the final error since our progress snapshot.
                pipe.watch(key)
                job = pipe.hgetall(key)
                if job.get('status') not in {'Queued', 'Analyzing'}:
                    return
                failed = any(field.startswith('error:') for field in job)
                pipe.multi()
                if error and (error[0] != 'OCR' or not failed):
                    field, message = error
                    pipe.hsetnx(key, f'error:{field}', message)
                pipe.hset(key, 'status', 'Failed' if failed or error else 'Ready')
                pipe.srem('submitted:uuid', job_id)
                pipe.execute()
                break
            except WatchError:
                continue
    cache.delete(f'submit:progress:{job_id}')
    (UPLOAD_DIR / job_id).unlink(missing_ok=True)


def _tracked_work(progress):
    for field, value in progress.items():
        if field.startswith('work:'):
            work = json.loads(value)
            if work[1] not in UNTRACKED_MODULES:
                yield field, work


def _unfinished_modules(job_id, progress):
    pending = set()
    for field, (_, module, state, *worker) in _tracked_work(progress):
        if state == 'Running' and worker:
            try:
                os.kill(worker[-1], 0)  # The PID is also last in older cached steps.
            except ProcessLookupError:
                if cache.hget(f'submit:progress:{job_id}', field) == progress[field]:
                    db.hsetnx(f'submit:job:{job_id}', f'error:{module}', 'The worker stopped during analysis.')
                    update_submission_progress(job_id, remove=field)
                # Include any children sent since this snapshot on the next poll.
            except PermissionError:
                pass  # The worker is alive under another account.
        pending.add(module)
    return pending


def _object_activity(job):
    """Best-effort live activity for known objects after per-submission cache loss."""
    if not job.get('root'):
        return set()
    objects = {job['root']}
    extracted = _extracted_object(ail_objects.get_obj_from_global_id(job['root']))
    if extracted:
        objects.add(extracted.get_global_id())
    active = set()
    for gid in objects:
        steps = get_processed_obj(gid)
        for field, state in (('queues', 'Queued'), ('modules', 'Running')):
            for entry in steps[field]:
                module = entry.rsplit(':', 1)[0]
                if module not in UNTRACKED_MODULES:
                    active.add((gid, module, state))
    return active


def _poll_analysis(job_id, job):
    progress = cache.hgetall(f'submit:progress:{job_id}')
    if 'updated' not in progress:
        # Object queues show remaining work but cannot prove which steps succeeded.
        if time.time() - int(job['created']) / 1000 < timeout_queue_obj and _object_activity(job):
            return
        _finish(job_id, ('Processing', 'Submission tracking was interrupted. The analysis outcome could not be verified.'))
        return
    error = None
    last_activity = float(progress.get('last_activity', progress['updated']))
    if 'dispatched' not in progress:
        if time.time() - last_activity < timeout_queue_obj:
            return  # The dispatcher may still publish more work.
        error = ('Import', 'Timed out preparing the submission.')
    else:
        work = _unfinished_modules(job_id, progress)
        if work:
            if time.time() - last_activity < timeout_queue_obj:
                return
            error = ('Processing', 'Timed out waiting for ' + ', '.join(sorted(work)))
        elif job['kind'] == 'image' and 'checked:OcrExtractor' not in progress:
            error = ('OCR', 'The OCR module did not process this image.')
    _finish(job_id, error)


def process(job_id, queue):
    """Called by SubmissionWorker independently of the browser."""
    key = f'submit:job:{job_id}'
    path = UPLOAD_DIR / job_id
    try:
        staged = path.open('rb')
    except FileNotFoundError:
        job = db.hgetall(key)
        if not job:
            return False  # A pending legacy import
        if job['status'] == 'Analyzing':
            _poll_analysis(job_id, job)
        elif job['status'] == 'Queued':
            _finish(job_id, ('Import', 'The staged upload is unavailable.'))
        return True
    with staged:
        try:
            fcntl.flock(staged, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        job = db.hgetall(key)
        if not job:
            return False
        if not path.exists() or job['status'] in {'Ready', 'Failed'}:
            return True
        if job['status'] == 'Analyzing':
            initialized, dispatched = cache.hmget(f'submit:progress:{job_id}', 'updated', 'dispatched')
            if initialized and dispatched:
                path.unlink(missing_ok=True)
                return True
            # A previous dispatcher exited while holding the file lock.
            db.hset(key, 'error:Import', 'Import was interrupted. Submit the input again to retry.')
        else:
            prior = _claim_binary(job_id, job) if job.get('digest') else None
            if prior and prior['status'] != 'Ready':
                return True
            progress_key = f'submit:progress:{job_id}'
            cache.hset(progress_key, 'updated', time.time())
            cache.expire(progress_key, submission_progress_ttl)
            db.hset(key, 'status', 'Analyzing')
            queue.submission_id = job_id
            try:
                _dispatch(job_id, job, staged, queue, prior)
            except Exception as err:
                logger.exception('Unable to prepare submission %s', job_id)
                db.hset(key, 'error:Import', str(err) if isinstance(err, ValueError) else 'Unable to analyze the uploaded content.')
            finally:
                queue.submission_id = None
        update_submission_progress(job_id, 'dispatched', 1)
        path.unlink(missing_ok=True)
    return True


def _similar_image_ids(obj):
    radius = image_similarity.PHASH_HAMMING_DISTANCE
    key = f'submit:similar:{obj.id}:{radius}'
    try:
        cached = cache.get(key)
    except RedisError:
        cached = None
    if cached is not None:
        return json.loads(cached)

    phash = image_similarity.get_fingerprint(obj.id, image_similarity.PHASH)
    if not phash:
        with Image.open(obj.get_filepath()) as image:
            phash = image_similarity.calculate_phash(image)
    matches = [image_id for image_id in image_similarity.search_phash(phash, radius) if image_id != obj.id]
    try:
        cache.setex(key, SIMILARITY_CACHE_TTL, json.dumps(matches))
    except RedisError:
        pass  # The search results are still available to this request.
    return matches


def _object_findings(obj, live):
    root = obj.get_global_id()
    key = f'submit:findings:{root}'
    if live:
        try:
            cached = cache.get(key)
        except RedisError:
            cached = None
        if cached is not None:
            return json.loads(cached)

    root_exists = obj.exists()
    sources = [obj] if root_exists else []
    related = set()
    tags = set()
    extracted = _extracted_object(obj)
    if extracted and extracted.exists():
        sources.append(extracted)
        related.add(extracted.get_global_id())
    for source in sources:
        tags.update(source.get_tags())
        related.update(source.get_childrens())
        for kind, members in source.get_correlations().items():
            related.update(f'{kind}:{member}' for member in members)
    text = ''
    if sources and sources[-1].type in {'item', 'ocr'}:
        text = (sources[-1].get_content() or '')[:4000]
    findings = {'tags': sorted(tags), 'related': sorted(related - {root}), 'text': text,
                'root_exists': root_exists, 'has_ocr': bool(sources and sources[-1].type == 'ocr')}
    if live:
        try:
            cache.setex(key, FINDINGS_CACHE_TTL, json.dumps(findings))
        except RedisError:
            pass  # The current request can still use the findings.
    return findings


def result(job_id, owner, is_admin):
    job = db.hgetall(f'submit:job:{job_id}')
    if not job or (not is_admin and job['owner'] != owner):
        return None
    data = {field: job.get(field) for field in SUMMARY}
    data.update(uuid=job_id, activity=[], errors=[], tags=[], objects=[], similar=None, text='', note=job.get('note'), known=bool(job.get('known')))
    for field, value in job.items():
        if field.startswith('error:'):
            data['errors'].append(f'{field[6:]}: {value}')
    if data['status'] == 'Analyzing':
        try:
            progress = cache.hgetall(f'submit:progress:{job_id}')
        except (RedisConnectionError, RedisTimeoutError):
            progress = {}
        if 'updated' in progress:
            data['activity_scope'] = 'submission'
            data['activity'] = sorted({tuple(work[:3]) for _, work in _tracked_work(progress)})
        else:
            data['activity_scope'] = 'object'
            try:
                data['activity'] = sorted(_object_activity(job))
            except (RedisConnectionError, RedisTimeoutError):
                pass  # The receipt and its results are still available.
    root = job.get('root')
    if not root:
        return data
    obj = ail_objects.get_obj_from_global_id(root)
    findings = _object_findings(obj, live=job['status'] in {'Queued', 'Analyzing'})
    if findings['root_exists']:
        data['root_url'] = obj.get_link(flask_context=True)
        if obj.type == 'image' and data['status'] == 'Ready' and not findings['has_ocr']:
            data['note'] = 'No text detected in the image.'
    else:
        data['note'] = 'The original object is no longer available.'
    data['tags'] = findings['tags']
    data['text'] = findings['text']
    for gid in findings['related']:
        linked = ail_objects.get_obj_from_global_id(gid)
        data['objects'].append({'type': linked.type, 'id': linked.id, 'url': linked.get_link(flask_context=True)})
    if obj.type == 'image' and data.get('root_url') and job['status'] in {'Ready', 'Failed'}:
        try:
            matches = _similar_image_ids(obj)
        except (OSError, ValueError, RedisError, Image.DecompressionBombError):
            logger.exception('Image similarity lookup failed for submission %s', job_id)
            data['errors'].append('Similar images are temporarily unavailable.')
        else:
            data['similar'] = [{'id': image_id, 'url': Images.Image(image_id).get_link(flask_context=True)} for image_id in matches]
    return data
