"""Bounded one-axis worker trial recipes, not automatically qualified settings."""
from .common import ContractError, digest
from .profiles import exact, integer, Profile


def validate_worker_settings(settings):
    exact(settings, ('schema','gpu_layers','threads','batch','ubatch','kv','flash'))
    integer(settings['schema'],1,1)
    integer(settings['gpu_layers'],0,99)
    integer(settings['threads'],1,64)
    integer(settings['batch'],128,2048)
    integer(settings['ubatch'],64,settings['batch'])
    if settings['batch']%64 or settings['ubatch']%64 or settings['kv'] not in ('q8_0','f16') or settings['flash'] not in ('auto','on'):
        raise ContractError('unsupported worker tuning setting')
    return dict(settings)


def candidates(logical_cpus, axis, *, light=False, anchor_settings=None):
    threads=min(integer(logical_cpus,1,1024),8)
    anchor={'schema':1,'gpu_layers':99,'threads':threads,'batch':512,'ubatch':256,'kv':'q8_0','flash':'auto'}
    choices={'gpu_layers':[99,24,16,8], 'threads':sorted({threads,max(1,threads//2),min(logical_cpus,16)}),
             'batch':[512,1024,2048], 'ubatch':[256,128,512], 'kv':['q8_0','f16'], 'flash':['auto','on']}
    if light:
        from .hardware_profiles import light_settings
        anchor=light_settings(logical_cpus)
        choices={'gpu_layers':[16,8,4,0,24,28], 'threads':sorted({anchor['threads'],max(1,anchor['threads']//2),min(logical_cpus,8)}), 'batch':[128,256,512], 'ubatch':[64,128]}
    if axis not in choices:raise ContractError('unsupported tuning axis')
    if anchor_settings is not None:
        anchor=validate_worker_settings(anchor_settings)
        if anchor['threads']>logical_cpus:raise ContractError('anchor threads exceed host capacity')
        if light:
            from .hardware_profiles import LIGHT_RECORD, validate_recipe
            manifest=dict(zip(('model_source','model_revision','quantization','model_files'),(LIGHT_RECORD[k] for k in ('source','revision','quantization','files'))))
            validate_recipe(manifest,2048,anchor)
    rows=[anchor]
    for value in choices[axis]:
        if value==anchor[axis]:continue
        row=dict(anchor,**{axis:value})
        # Do not create incompatible batch/microbatch combinations when
        # advancing from a previous independently reviewed round.
        if row['ubatch']>row['batch']:continue
        rows.append(validate_worker_settings(row))
    return [validate_worker_settings(r) for r in rows]


def make_plan(manifest, host_hash, logical_cpus, axis, reviewed_peaks, output=None, *, context=None, anchor_settings=None):
    from .lab_deploy import trial_profile, PIN
    if manifest.get('runtime_commit')!=PIN:raise ContractError('worker tuning requires reviewed baseline runtime')
    from .calibration import plan
    from .hardware_profiles import light_manifest,LIGHT_CONTEXTS
    light=light_manifest(manifest)
    if context is None:context=2048 if light else 8192
    if context not in (LIGHT_CONTEXTS if light else (8192,)):raise ContractError('unsupported tuning context')
    if output is None:output=1024 if (not light or context>=8192) else 512
    integer(output,1,1024 if (light and context>=8192) else (512 if light else 4096))
    options={'light':True} if light else {}
    if anchor_settings is not None:options['anchor_settings']=anchor_settings
    rows=candidates(logical_cpus,axis,**options)
    if not isinstance(reviewed_peaks,dict) or set(reviewed_peaks)!={digest(s) for s in rows}:
        raise ContractError('reviewed resource ceilings required for every tuning recipe digest')
    profiles=[];settings={}
    for recipe in rows:
        p=Profile.parse(trial_profile(manifest,context,recipe,None,host_hash,reviewed_peaks[digest(recipe)],output))
        if any(p.peak(phase)[k]<=0 for phase in ('cold','warm','decode') for k in ('ram','vram','commit')):raise ContractError('positive reviewed resource ceilings required')
        profiles.append(p.record);settings[p.id]=recipe
    baseline=Profile.parse(profiles[0]).id
    plan(profiles,baseline)
    return {'profiles':profiles,'baseline':baseline,'worker_settings':settings}
