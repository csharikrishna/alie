"""Qualification schema and collector controls: synthetic evidence only."""
import pytest
from alie.common import ContractError,canonical,sha256_file,digest
from alie.m5_acceptance import assess_release,GATES
from alie.m5_checks import ALIASES,SECURITY_STATUSES,soak_payload
from alie import desktop_acceptance as desktop


def worker_record(tmp_path):
    def evidence(name,obj):
        p=tmp_path/name;p.write_bytes(canonical(obj));return {'path':name,'sha256':sha256_file(p)}
    gates={g:{'status':'passed','evidence':evidence(g+'.json',{'synthetic_fixture':g})} for g in GATES if g not in ('architect_qualification','switching')}
    security={'schema':1,'completed':True,'production_approved':False,'checks':[dict({'case':name,'passed':True},**({'status':min(statuses)} if statuses is not None else {})) for name,statuses in SECURITY_STATUSES.items()]}
    s={'schema':1,'mode':'LAB_ONLY','plan_id':'b'*64,'host_hash':'c'*64,'duration_target_s':28800,'elapsed_s':28800,'interval_s':300,'dual':False,'completed':True,'production_approved':False,'rows':[],'security':security,'identity':{'instance_id':'d'*32,'epoch':1},'error_type':None}
    for i in range(96):
        tool=bool(i%2);start=i*300;payload=soak_payload(ALIASES[0],tool)
        s['rows'].append({'case':i,'alias':ALIASES[0],'tool':tool,'request_hash':digest(payload),'started_s':start,'ended_s':start+1,'passed':True,'metrics':{'tool_calls':int(tool),'finish_reason':'tool_calls' if tool else 'stop','usage':{'prompt_tokens':10,'completion_tokens':2,'total_tokens':12},'elapsed_s':1,'first_payload_s':.1,'content_chars':2}})
    rec={'schema':2,'profile':'worker','release_id':'a'*64,'plan_id':'b'*64,'host_hash':'c'*64,'environment':'physical_windows_rtx3060','gates':gates,'soak':evidence('soak.json',s)}
    return rec,s


def test_worker_review_profile_does_not_require_architect(tmp_path):
    rec,s=worker_record(tmp_path);r=assess_release(tmp_path,rec)
    assert r['review_eligible'] and r['profile']=='worker' and not r['production_approved'] and not r['runtime_start_authorized']
    # Fixture values cannot authenticate measurements; operator review remains mandatory.
    assert r['operator_review_required']
    rec['environment']='simulated';assert not assess_release(tmp_path,rec)['review_eligible']


def test_worker_review_rejects_dual_mode_and_wrong_sequence(tmp_path):
    rec,s=worker_record(tmp_path);p=tmp_path/'soak.json'
    s['dual']=True;p.write_bytes(canonical(s));rec['soak']['sha256']=sha256_file(p)
    with pytest.raises(ContractError):assess_release(tmp_path,rec)
    s['dual']=False;s['rows'][0]['alias']=ALIASES[1];s['rows'][0]['request_hash']=digest(soak_payload(ALIASES[1],False));p.write_bytes(canonical(s));rec['soak']['sha256']=sha256_file(p)
    with pytest.raises(ContractError):assess_release(tmp_path,rec)


def test_worker_profile_cannot_omit_other_gates(tmp_path):
    rec,_=worker_record(tmp_path);del rec['gates']['windows_containment']
    with pytest.raises(ContractError):assess_release(tmp_path,rec)


def test_desktop_invalid_options_fail_before_output_creation(tmp_path):
    p=tmp_path/'report'
    with pytest.raises(ContractError):desktop.collect(8090,'unused',p,soak_seconds=-1)
    assert not p.exists()


def test_desktop_cli_accepts_24h_soak(tmp_path,monkeypatch):
    seen=[]
    monkeypatch.setenv('ALIE_LAB_KEY','fixture')
    def fake(*args):seen.append(args);return {'completed':False}
    monkeypatch.setattr(desktop,'collect',fake)
    assert desktop.main(['--output',str(tmp_path/'report'),'--isolated-lab','--soak-seconds','86400'])==1
    assert seen[0][4]==86400
