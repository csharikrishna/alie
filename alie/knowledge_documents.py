"""Read-only text extraction in the bounded knowledge subprocess. No OCR or macros."""
import io
import zipfile
from pathlib import Path
from .common import ContractError, portable_parts
from .knowledge_store import MAX_TEXT, text

SUPPORTED={'.pdf','.docx','.xlsx','.pptx'}
RAW_LIMIT=2*1024**2


def office_check(raw):
    from defusedxml.ElementTree import fromstring
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=z.infolist();seen=set();total=0
        if not 1<=len(infos)<=2048:raise ContractError('Office archive member limit')
        for entry in infos:
            name=entry.filename.rstrip('/')
            portable_parts(name)
            import stat
            mode=stat.S_IFMT(entry.external_attr >> 16) if entry.create_system==3 else 0
            if mode not in (0,stat.S_IFREG,stat.S_IFDIR) or (mode==stat.S_IFDIR and not entry.is_dir()):raise ContractError('unsupported Office archive member type')
            if name.casefold() in seen:raise ContractError('duplicate Office archive member')
            seen.add(name.casefold());total+=entry.file_size
            if entry.flag_bits&1 or entry.file_size>8*1024**2 or total>32*1024**2:raise ContractError('Office expansion or encryption limit')
            if any(x in name.lower() for x in ('vbaproject','/embeddings/','/externallinks/','activex')):raise ContractError('active or embedded Office content unsupported')
            if name.lower().endswith('.rels'):
                root=fromstring(z.read(entry))
                if any(e.get('TargetMode','').lower()=='external' for e in root):raise ContractError('external Office relationship rejected')


def parse_document(suffix,raw):
    if suffix not in SUPPORTED or not isinstance(raw,bytes) or not 0<len(raw)<=RAW_LIMIT:raise ContractError('unsupported document or raw size limit')
    if suffix!='.pdf':office_check(raw)
    parts=[];size=0;has_text=False
    def add(value,*,label=False):
        nonlocal size,has_text
        value=str(value)
        if not label and value.strip():has_text=True
        size+=len(value.encode('utf-8'))+1
        if size>MAX_TEXT:raise ContractError('extracted document exceeds limit')
        parts.append(value)
    stream=io.BytesIO(raw)
    if suffix=='.pdf':
        from pypdf import PdfReader
        reader=PdfReader(stream,strict=True)
        if reader.is_encrypted or len(reader.pages)>120:raise ContractError('encrypted PDF or page limit')
        for i,page in enumerate(reader.pages,1):
            contents=page.get_contents()
            if contents is not None and len(contents.get_data())>4*1024**2:raise ContractError('PDF page content limit')
            value=page.extract_text() or ''
            if value.strip():add(f'[Page {i}]\n{value}')
        parser='pypdf-pages-v1'
    elif suffix=='.docx':
        from docx import Document
        d=Document(stream)
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        for item in d.iter_inner_content():
            if isinstance(item,Paragraph):add(item.text)
            elif isinstance(item,Table):
                for row in item.rows:
                    cells=[c.text for c in row.cells]
                    if any(c.strip() for c in cells):add(' | '.join(cells))
        parser='python-docx-body-v1'
    elif suffix=='.xlsx':
        from openpyxl import load_workbook
        w=load_workbook(stream,read_only=True,data_only=False,keep_links=False)
        try:
            if len(w.worksheets)>32:raise ContractError('spreadsheet sheet limit')
            for sheet in w.worksheets:
                if not sheet.max_row or not sheet.max_column or sheet.max_row>2000 or sheet.max_column>100 or sheet.max_row*sheet.max_column>50000:raise ContractError('spreadsheet range limit')
                add(f'[Sheet {sheet.title}]',label=True)
                for i,row in enumerate(sheet.iter_rows(values_only=True),1):
                    if any(v is not None and str(v).strip() for v in row):add(f'{i}: '+' | '.join('' if v is None else str(v) for v in row))
        finally:w.close()
        parser='openpyxl-cells-formulas-as-text-v1'
    else:
        from pptx import Presentation
        p=Presentation(stream)
        if len(p.slides)>120:raise ContractError('slide limit')
        for i,slide in enumerate(p.slides,1):
            add(f'[Slide {i}]',label=True)
            for shape in slide.shapes:
                if shape.has_text_frame:add(shape.text)
                if shape.has_table:
                    for row in shape.table.rows:
                        cells=[c.text for c in row.cells]
                        if any(c.strip() for c in cells):add(' | '.join(cells))
        parser='python-pptx-slide-text-v1'
    body='\n'.join(parts)
    # Page/slide labels are not evidence of extracted text.
    if not has_text:raise ContractError('no extractable document text')
    return {'body':text(body,MAX_TEXT,'extracted document'),'parser':parser,'limitations':'Extracted text only; no OCR, images, formula evaluation or full layout fidelity. Citation lines refer to extracted text.'}


def ingest_document(store,root,name,worker):
    import base64
    from .knowledge_repository import approved_path, reject_credentials
    p=approved_path(root,name)
    if p.suffix.lower() not in SUPPORTED:raise ContractError('unsupported binary document')
    with p.open('rb') as f:raw=f.read(RAW_LIMIT+1)
    if len(raw)>RAW_LIMIT:raise ContractError('raw document limit')
    reject_credentials(raw)
    result=worker({'op':'parse-document','suffix':p.suffix.lower(),'raw':base64.b64encode(raw).decode('ascii')},60)
    reject_credentials(result['body'])
    return {**store.ingest('document',name,p.name,result['body'],result['parser'],raw),'limitations':result['limitations']}


def limit_parser_process():
    """Hard per-process memory ceiling for binary parsing; fail if unsupported.

    Windows nested-job policy may reject assignment. Do not bypass on such hosts.
    The returned handle must stay alive for the entire parse. This is not an OS
    filesystem/network sandbox, and hostile documents are not qualified.
    """
    import sys
    ceiling=768*1024**2
    if sys.platform=='win32':
        import win32api,win32job
        job=win32job.CreateJobObject(None,'')
        try:
            info=win32job.QueryInformationJobObject(job,win32job.JobObjectExtendedLimitInformation)
            info['BasicLimitInformation']['LimitFlags']=win32job.JOB_OBJECT_LIMIT_PROCESS_MEMORY|win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            info['BasicLimitInformation']['ActiveProcessLimit']=1
            info['ProcessMemoryLimit']=ceiling
            win32job.SetInformationJobObject(job,win32job.JobObjectExtendedLimitInformation,info)
            win32job.AssignProcessToJobObject(job,win32api.GetCurrentProcess())
            if not win32job.IsProcessInJob(win32api.GetCurrentProcess(),job):raise ContractError('parser containment unavailable')
            return job
        except BaseException:
            job.Close();raise
    if sys.platform.startswith('linux'):
        import resource
        soft,hard=resource.getrlimit(resource.RLIMIT_AS)
        cap=min(ceiling,hard) if hard!=resource.RLIM_INFINITY else ceiling
        if soft!=resource.RLIM_INFINITY:cap=min(cap,soft)
        resource.setrlimit(resource.RLIMIT_AS,(cap,cap))
        from .parser_isolation import restrict_linux_parser
        restrict_linux_parser()
        return None
    raise ContractError('binary parser containment unsupported on this OS')
