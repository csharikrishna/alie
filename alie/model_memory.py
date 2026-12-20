"""Read bounded GGUF metadata for diagnostic memory estimates, not admission."""
import struct, os, math, re
from pathlib import Path
from .common import ContractError,reject_link
from .profiles import integer

# GGUF v2/v3 primitive metadata values. Tensor payloads are never read.
FORMATS={0:'B',1:'b',2:'H',3:'h',4:'I',5:'i',6:'f',7:'?',10:'Q',11:'q',12:'d'}
MAX_HEADER=64*1024**2


# Reviewed GGML scalar and K-quant block layouts from bundled ggml.h / ggml-common.h.
# (elements per block, storage bytes). Unknown encodings are not guessed.
TENSOR_TYPES={0:(1,4),1:(1,2),2:(32,18),3:(32,20),6:(32,22),7:(32,24),8:(32,34),9:(32,36),10:(256,84),11:(256,110),12:(256,144),13:(256,176),14:(256,210),15:(256,292),24:(1,1),25:(1,2),26:(1,4),27:(1,8),28:(1,8),30:(1,2)}


def metadata(path, *, include_tensors=False):
    path=Path(path).absolute()
    for p in (path,*path.parents):reject_link(p)
    if not path.is_file() or path.stat().st_nlink!=1:raise ContractError('unaliased GGUF file required')
    initial=path.stat();length=initial.st_size
    with path.open('rb') as f:
        def read(n):
            if n<0 or f.tell()+n>min(length,MAX_HEADER):raise ContractError('GGUF metadata boundary exceeded')
            b=f.read(n)
            if len(b)!=n:raise ContractError('truncated GGUF')
            return b
        def skip(n):
            if n<0 or f.tell()+n>min(length,MAX_HEADER):raise ContractError('GGUF metadata boundary exceeded')
            f.seek(n,1)
        def val(fmt):return struct.unpack('<'+fmt,read(struct.calcsize('<'+fmt)))[0]
        def string(keep=False):
            n=val('Q')
            if keep:
                if n>4096:raise ContractError('GGUF metadata string too large')
                try:return read(n).decode('utf-8')
                except UnicodeError as e:raise ContractError('invalid GGUF metadata encoding') from e
            skip(n)
        if read(4)!=b'GGUF' or val('I') not in (2,3):raise ContractError('unsupported GGUF format')
        tensors=integer(val('Q'),1,1000000);count=integer(val('Q'),1,8192)
        out={};seen=set()
        for _ in range(count):
            k=string(True);t=val('I')
            if k in seen:raise ContractError('duplicate GGUF metadata key')
            seen.add(k)
            want=k in ('general.architecture','general.alignment') or k.endswith(('.block_count','.context_length','.embedding_length','.attention.head_count','.attention.head_count_kv','.attention.key_length','.attention.value_length'))
            if t in FORMATS:
                if want:out[k]=val(FORMATS[t])
                else:skip(struct.calcsize('<'+FORMATS[t]))
            elif t==8:
                s=string(want)
                if want:out[k]=s
            elif t==9:
                typ=val('I');n=integer(val('Q'),0,2000000)
                if want:raise ContractError('unsupported array-valued architecture metadata')
                if typ in FORMATS:skip(n*struct.calcsize('<'+FORMATS[typ]))
                elif typ==8:
                    for _ in range(n):string()
                else:raise ContractError('unsupported GGUF array type')
            else:raise ContractError('unsupported GGUF metadata type')
        inventory=None
        if include_tensors:
            integer(tensors,1,32768)
            alignment=integer(out.get('general.alignment',32),1,4096)
            if alignment & (alignment-1):raise ContractError('invalid tensor alignment')
            descriptors=[];names=set();groups={};non_layer=0
            for _ in range(tensors):
                name=string(True)
                if not name or name in names:raise ContractError('duplicate or empty GGUF tensor name')
                names.add(name)
                dims=[integer(val('Q'),1,2**31) for _ in range(integer(val('I'),1,4))]
                typ=val('I');offset=integer(val('Q'),0,length)
                if typ not in TENSOR_TYPES:raise ContractError('unsupported tensor storage type')
                block,size=TENSOR_TYPES[typ]
                if dims[0]%block or offset%alignment:raise ContractError('invalid quantized tensor row or alignment')
                size=math.prod(dims)//block*size
                if size>length:raise ContractError('tensor exceeds artifact')
                descriptors.append((offset,offset+size))
                layer=re.match(r'^blk\.([0-9]{1,4})\.',name)
                if layer:
                    index=int(layer.group(1));groups[index]=groups.get(index,0)+size
                else:non_layer+=size
            data_start=(f.tell()+alignment-1)//alignment*alignment
            end=0
            for begin,stop in sorted(descriptors):
                if begin<end or data_start+stop>length:raise ContractError('overlapping or truncated tensor payload')
                end=stop
            arch=out.get('general.architecture')
            layers=integer(out.get(str(arch)+'.block_count'),1,256)
            if set(groups)!=set(range(layers)):raise ContractError('incomplete repeating-layer tensor inventory')
            inventory={'tensor_payload_bytes':sum(groups.values())+non_layer,'layer_tensor_bytes':[groups[i] for i in range(layers)],'non_layer_tensor_bytes':non_layer,'tensor_data_offset':data_start,'alignment_bytes':alignment}
        def identity(st):return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_nlink)
        if identity(initial)!=identity(os.fstat(f.fileno())) or identity(initial)!=identity(path.stat()):raise ContractError('GGUF changed during inspection')
        return {'architecture_metadata':out,'artifact_bytes':length,'tensor_count':tensors,**({'tensor_inventory':inventory} if include_tensors else {})}


def estimate(data,context,kv='f16', *, gpu_layers=None):
    m=data['architecture_metadata'];arch=m.get('general.architecture')
    # Only reviewed dense attention architectures; MLA/MoE/hybrid not guessed.
    if arch not in ('qwen2','llama'):raise ContractError('unsupported memory-estimation architecture')
    def field(k):return m.get(arch+'.'+k)
    layers=integer(field('block_count'),1,256);heads=integer(field('attention.head_count'),1,256)
    kvheads=integer(field('attention.head_count_kv'),1,heads);embed=integer(field('embedding_length'),1,65536)
    if embed%heads:raise ContractError('non-integral default attention dimension')
    key=integer(embed//heads if field('attention.key_length') is None else field('attention.key_length'),1,4096)
    value=integer(embed//heads if field('attention.value_length') is None else field('attention.value_length'),1,4096)
    integer(context,1,integer(field('context_length'),1,2**20))
    if kv=='f16':payload=layers*context*kvheads*(key+value)*2
    elif kv=='q8_0':
        # GGML Q8_0 blocks: 32 values plus one FP16 scale. Per-row rounding
        # is conservative for this theoretical payload; backend padding unknown.
        payload=layers*context*kvheads*((key+31)//32+(value+31)//32)*34
    else:raise ContractError('unsupported KV estimate type')
    inventory=data.get('tensor_inventory')
    if gpu_layers is not None:
        integer(gpu_layers,0,layers)
        if inventory is None:raise ContractError('tensor inventory required for offload scenario')
    placement={}
    if inventory is not None:
        layer_bytes=inventory['layer_tensor_bytes']
        placement={'tensor_inventory':inventory,'offload_scenario':None}
        if gpu_layers is not None:
            # Only the last N repeating blocks in the hypothetical split.
            # Embedding/output weights, duplication and backend allocation remain unknown.
            gpu_bytes=sum(layer_bytes[layers-gpu_layers:])
            placement['offload_scenario']={'gpu_layers':gpu_layers,'gpu_repeating_tensor_payload_bytes':gpu_bytes,'cpu_repeating_tensor_payload_bytes':sum(layer_bytes)-gpu_bytes,'unassigned_non_layer_tensor_bytes':inventory['non_layer_tensor_bytes'],'classification':'hypothetical_repeating_layer_split_not_backend_placement'}
    return {**placement,'schema':1,'architecture':arch,'layers':layers,'kv_heads':kvheads,'key_dimension':key,'value_dimension':value,
            'context':context,'kv_type':kv,'kv_payload_estimated_bytes':payload,'artifact_bytes':integer(data['artifact_bytes'],1),
            'gpu_weight_bytes':None,'compute_buffer_bytes':None,'cuda_context_bytes':None,'runtime_padding_bytes':None,
            'admission_budget':None,'classification':'theoretical_payload_only','runtime_start_authorized':False}
