"""Validate private document content; never trust the client MIME type or extension."""
import io
import uuid
from pathlib import Path
from PIL import Image, UnidentifiedImageError
from django.core.files.base import ContentFile
from rest_framework.exceptions import ValidationError
from .private_files import save_private_file


def private_document(upload):
    if not upload or upload.size>10*1024*1024:
        raise ValidationError({'file':'Choose a PDF, PNG or JPEG file up to 10 MB.'})
    contents=upload.read()
    if contents.startswith(b'%PDF-'):
        try:
            from pypdf import PdfReader
            reader=PdfReader(io.BytesIO(contents))
            if reader.is_encrypted or not len(reader.pages): raise ValueError()
        except Exception:
            raise ValidationError({'file':'The PDF is unreadable or encrypted.'})
        extension,content_type='pdf','application/pdf'
    else:
        try:
            image=Image.open(io.BytesIO(contents))
            if image.format not in ['PNG','JPEG'] or image.width*image.height>16000000: raise ValueError()
            image.verify()
            image=Image.open(io.BytesIO(contents)).convert('RGB')
            output=io.BytesIO();image.save(output,'PNG');contents=output.getvalue()
        except (OSError,ValueError,UnidentifiedImageError,Image.DecompressionBombError):
            raise ValidationError({'file':'Only valid PDFs, PNGs and JPEGs are supported.'})
        extension,content_type='png','image/png'
    if len(contents)>10*1024*1024:
        raise ValidationError({'file':'The normalized image exceeds 10 MB. Upload a smaller image.'})
    return {'file':ContentFile(contents,name=uuid.uuid4().hex+'.'+extension),
            'original_name':Path(upload.name.replace('\\','/')).name[:200],
            'content_type':content_type,'size':len(contents)}


def stored_private_document(upload,folder):
    """Validate and register a new file for request rollback before metadata writes."""
    values=private_document(upload)
    content=values.pop('file')
    values['file']=save_private_file(folder+'/'+content.name,content)
    return values
