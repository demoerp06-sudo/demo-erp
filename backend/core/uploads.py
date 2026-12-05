"""multer.diskStorage replacement: save under UPLOAD_ROOT/<sub>/<prefix><ms>-<rand><ext>; returns (filename, '/uploads/...' url)."""
import os
import random
import time
from django.conf import settings


def save_upload(f, sub='', prefix=''):
    d = settings.UPLOAD_ROOT / sub
    d.mkdir(parents=True, exist_ok=True)
    ext = os.path.splitext(f.name)[1]
    name = f'{prefix}{int(time.time() * 1000)}-{random.randint(0, 10**9)}{ext}'
    with open(d / name, 'wb') as out:
        for chunk in f.chunks():
            out.write(chunk)
    return name, f'/uploads/{sub + "/" if sub else ""}{name}'
