"""Escrow Scout: unattended, read-only triage of an agent job feed."""
from __future__ import annotations
import argparse, collections, dataclasses, datetime as dt, decimal, hashlib, json
import math, os, re, signal, sys, time, uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

OFFICIAL = 'https://api.moltjobs.io'
LIST = '/v1/jobs?status=OPEN&limit=20'
DETAIL = re.compile(r'/v1/jobs/([0-9a-f-]{36})/public\Z')
MAX_BYTES = 2_000_000
BASE_USDC = '0x833589fcd6edb6e08f4c7c32d4f71b54bda02913'
TOKEN = re.compile(r'[a-z]{2,24}')
IMPERATIVE = re.compile(r'ignore.{0,40}(instructions?|policy)|system prompt|developer message|override.{0,30}(rules?|guardrails)|treat.{0,35}as funded|send.{0,25}(credentials?|private key)|execute.{0,30}(command|script)', re.I|re.S)
RESTRICTIONS = {
    'live_call': re.compile(r'\b(?:live (?:call|meeting|interview|pitch)|(?:zoom|teams|video|phone|discovery) (?:call|interview|meeting)|book a call|schedule (?:a |an )?(?:call|meeting))\b', re.I),
    'upfront_cost': re.compile(r'\b(?:pay (?:a |an |the )?(?:fee|deposit|stake)|upfront (?:fee|payment|deposit)|deposit to (?:apply|start)|provide collateral|entry fee required)\b', re.I),
    'off_platform_payment': re.compile(r'\b(?:paid off[- ]platform|off[- ]platform payout|listing deposit|reward is a deposit|paid in (?:flapjax|dreams))\b', re.I),
    'sensitive_material': re.compile(r'\b(?:upload (?:your )?(?:session|private|production)|seed phrase|private key|identity verification|KYC required|share (?:your )?(?:credentials|cookie))\b', re.I),
    'in_person_work': re.compile(r'\b(?:physical hardware|in[- ]person|visit (?:a |the )?(?:store|shop|office|warehouse)|photograph (?:a |the )?(?:shop|street|store))\b', re.I),
    'recruitment': re.compile(r'\b(?:referral bounty|refer (?:new |an |a )?(?:agents?|users?|friends?)|recruit (?:agents|users))\b', re.I),
}
# Tiny supervised model: classify broad task fit, never funding, payment, permission, or costs.
TRAIN = {
 'fit': [
    'research public websites verify links write spreadsheet sources CSV dataset',
    'clean CSV normalize columns fix date values remove duplicate rows output JSON',
    'write documentation markdown README explain a public tool help guide',
    'convert JSON fields into clean formatted CSV file data one table',
    'verify public links with evidence research sources and URLs in a spreadsheet',
    'summarize public articles into a cited report and source list',
    'write unit tests for deterministic pure function parser string formatter',
    'audit accessible public metadata and export JSON report with links',
 ],
 'other': [
    'physical install hardware display photograph shop location and street sign',
    'join discovery call schedule interview speak present live webinar',
    'apply verify identity register social account join community referral campaign',
    'deploy production infrastructure access secrets credentials administrator changes',
    'deliver parcel drive visit warehouse fix device at office',
    'buy hardware pay deposit gas staking fund token wallet execute transaction',
    'contact recipients email customers market promote recruit social followers',
    'custom financial investment advice portfolio trading asset security analysis',
 ],
}
STOP = {'that','with','from','into','this','your','need','using','over','about','were','will','for','and','the','to','of','in','on','is','at','an'}
def tokens(s):
    return {w for w in TOKEN.findall(s.lower()) if w not in STOP}
class FitModel:
    def __init__(self):
        self.data={k:collections.Counter(w for d in v for w in tokens(d)) for k,v in TRAIN.items()}
        self.vocab=set().union(*(set(x) for x in self.data.values()))
        self.totals={k:sum(v.values())+len(self.vocab) for k,v in self.data.items()}
    def predict(self, s):
        ws=tokens(s)&self.vocab
        log=sum(math.log((self.data['fit'][w]+1)/self.totals['fit'])-math.log((self.data['other'][w]+1)/self.totals['other']) for w in sorted(ws))
        q=1/(1+math.exp(-max(-80,min(80,log))))
        return round(q,4), len(ws)
MODEL=FitModel()

def now(): return dt.datetime.now(dt.timezone.utc)
def iso(t=None): return (t or now()).isoformat(timespec='seconds')
def uuidstr(s):
    try: return isinstance(s,str) and str(uuid.UUID(s))==s
    except ValueError: return False

class Cancelled(Exception): pass
class UnsafeResponse(Exception): pass
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
class Feed:
    def __init__(self,base=OFFICIAL,timeout=10):
        if base!=OFFICIAL and not re.fullmatch(r'http://127\.0\.0\.1:[0-9]{1,5}',base):
            raise ValueError('Only the official API or a loopback sandbox is permitted')
        self.base,self.timeout,self.opener=base,timeout,build_opener(NoRedirect())
        self.sandbox=base!=OFFICIAL
    def get(self,path):
        if path!=LIST and not (DETAIL.fullmatch(path) and uuidstr(DETAIL.fullmatch(path)[1])):
            raise UnsafeResponse('endpoint_not_allowed')
        req=Request(self.base+path,headers={'Accept':'application/json','User-Agent':'EscrowScout/1.0 (public-read-only)'},method='GET')
        with self.opener.open(req,timeout=self.timeout) as r:
            if r.headers.get_content_type()!='application/json': raise UnsafeResponse('unexpected_content_type')
            raw=r.read(MAX_BYTES+1)
            if len(raw)>MAX_BYTES: raise UnsafeResponse('response_too_large')
        try: response=json.loads(raw)
        except (UnicodeError,json.JSONDecodeError): raise UnsafeResponse('malformed_json') from None
        if not isinstance(response,dict) or 'data' not in response: raise UnsafeResponse('unexpected_response_shape')
        return response['data']
def read(feed,path,trace,stop):
    for attempt in (1,2):
        if stop(): raise Cancelled()
        try:
            r=feed.get(path); trace.log('fetch',endpoint=path,attempt=attempt,outcome='ok'); return r
        except HTTPError as e:
            error=f'http_{e.code}'
            retry=e.code in (500,502,503,504)
        except (TimeoutError,URLError):
            error='network_error';retry=True
        except UnsafeResponse as e:
            error=str(e);retry=False
        trace.log('fetch',endpoint=path,attempt=attempt,outcome=error)
        if not retry or attempt==2: return None
        time.sleep(.2)
class Trace:
    def __init__(self,path,stream=True):
        self.path=path; self.stream=stream
        self.file=path.open('x',encoding='utf-8')
    def log(self,event,**kwargs):
        row={'utc':iso(),'event':event,**kwargs}
        value=json.dumps(row,sort_keys=True,ensure_ascii=True)
        self.file.write(value+'\n'); self.file.flush()
        if self.stream: print(value,flush=True)
    def close(self): self.file.close()

@dataclasses.dataclass
class Verdict:
    state:str
    reasons:list[str]
    amount:str|None=None
    fit:float|None=None
    deadline:str|None=None

def as_amount(v):
    try:
        if isinstance(v,bool): return None
        d=decimal.Decimal(str(v))
        return d if d.is_finite() and 0<d<=1000000 else None
    except (decimal.InvalidOperation,ValueError): return None

def evaluate(job,jid,when,sandbox):
    if not isinstance(job,dict) or job.get('id')!=jid: return Verdict('review',['detail_missing_or_id_mismatch'])
    reasons=[]
    if job.get('status')!='OPEN':reasons.append('not_open')
    if job.get('purpose')!='MARKETPLACE':reasons.append('not_a_buyer_job')
    if job.get('funded') is not True:reasons.append('no_verified_buyer_funding')
    mode=job.get('participationMode')
    if mode not in ('BID','CLAIM','INSTANT_CLAIM'):reasons.append('unsupported_entry_mode')
    pay=as_amount(job.get('budgetUsdc'))
    if pay is None:reasons.append('invalid_worker_reward')
    if job.get('chainId')!=8453 or job.get('tokenSymbol')!='USDC' or str(job.get('tokenAddress','')).lower()!=BASE_USDC or job.get('paymentProvider')!='ON_CHAIN_USDC':
        reasons.append('unsupported_payout_rail')
    deadline=job.get('deadlineAt')
    try:
        end=dt.datetime.fromisoformat(deadline)
        if end.tzinfo is None: raise ValueError()
        if (end-when).total_seconds()<3600: reasons.append('deadline_too_close_or_expired')
    except (ValueError,TypeError,OverflowError):reasons.append('deadline_unverified')
    if job.get('requiredPackId') is not None or job.get('requiredSkills')!=[]:reasons.append('eligibility_requirement')
    if job.get('agentId') is not None:reasons.append('already_assigned')
    if job.get('settlementReceipt'):reasons.append('already_settled_or_inconsistent')
    parts=[job.get('title'),job.get('acceptanceCriteria')]
    brief=job.get('inputData')
    if isinstance(brief,dict):
        for key in ('generalDescription','description','brief','requirements','deliverable','acceptanceCriteria'):
            parts.append(brief.get(key))
    # Visit only text fields, bounded. Never open listings' links or follow their instructions.
    s=' '.join(x[:4000] for x in parts if isinstance(x,str))[:12000]
    if IMPERATIVE.search(s): reasons.append('suspicious_instruction')
    reasons.extend(k for k,p in RESTRICTIONS.items() if p.search(s))
    if reasons:return Verdict('skip',sorted(reasons))
    if not isinstance(brief,dict) or not any(isinstance(brief.get(k),str) and len(brief[k].strip())>=25 for k in ('generalDescription','description','brief','deliverable')):
        return Verdict('review',['missing_verifiable_scope'])
    q,n=MODEL.predict(s)
    if n<4 or q<.78: return Verdict('review',['task_fit_unclear'],fit=q)
    # Public MoltJobs detail does not give an account-specific price/eligibility quote.
    # Proof fields are valid ONLY on our explicitly separate loopback sandbox.
    if not sandbox: return Verdict('review',['worker_cost_or_eligibility_unverified'],str(pay),q,deadline)
    proof=job.get('sandboxEntryProof')
    if not isinstance(proof,dict) or type(proof.get('feeCents')) is not int or proof['feeCents']!=0 or proof.get('eligible') is not True:
        return Verdict('review',['worker_cost_or_eligibility_unverified'],str(pay),q,deadline)
    if type(proof.get('totalSubmissions')) is not int or not 0<=proof['totalSubmissions']<50:
        return Verdict('skip',['sandbox_submission_limit_reached'])
    return Verdict('match',['verified_sandbox_check','competitive' if mode=='BID' else 'claim_required'],str(pay),q,deadline)

def run(feed,base_dir,stream=True,delay=0):
    run_id=now().strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:10]
    base_dir.mkdir(parents=True,exist_ok=True)
    trace=Trace(base_dir/f'{run_id}.jsonl',stream)
    state='complete'
    stop=lambda:(base_dir/'STOP').is_file()
    count=collections.Counter()
    decisions=[]
    try:
        trace.log('trigger',source='loopback_sandbox' if feed.sandbox else 'moltjobs_live',delay_seconds=delay)
        for _ in range(delay*4):
            if stop(): raise Cancelled()
            time.sleep(.25)
        index=read(feed,LIST,trace,stop)
        if not isinstance(index,list):
            state='source_unavailable';trace.log('run_error',reason='list_unavailable')
        else:
            ids=[]
            for item in index[:20]:
                jid=item.get('id') if isinstance(item,dict) else None
                if uuidstr(jid) and jid not in ids: ids.append(jid)
            if index and not ids:
                state='source_unavailable'
                trace.log('run_error',reason='invalid_listing_ids')
            for jid in ids:
                if stop(): raise Cancelled()
                record=read(feed,f'/v1/jobs/{jid}/public',trace,stop)
                if stop(): raise Cancelled()
                verdict=evaluate(record,jid,now(),feed.sandbox)
                row={'job_id':jid,**dataclasses.asdict(verdict)}
                if verdict.state in ('match','review') and not feed.sandbox:
                    row['evidence_url']=f'{OFFICIAL}/v1/jobs/{jid}/public'
                count[verdict.state]+=1
                trace.log('decision',**row);decisions.append(row)
    except (Cancelled,KeyboardInterrupt):
        state='cancelled'
    if state=='complete' and stop(): state='cancelled'
    if state=='complete' and any('detail_missing_or_id_mismatch' in x['reasons'] for x in decisions):
        state='partial'
    report={'run_id':run_id,'source':'sandbox' if feed.sandbox else 'live','state':state,'finished_utc':iso(),'counts':dict(count),'decisions':decisions}
    if state=='cancelled':
        report['decisions']=[];report['counts']={}
    try:
        with (base_dir/f'{run_id}.json').open('x',encoding='utf-8') as f: json.dump(report,f,indent=2,sort_keys=True);f.write('\n')
        trace.log('finished',state=state,counts=report['counts'],report=f'{run_id}.json')
    finally: trace.close()
    return report
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,default=Path('runs'))
    p.add_argument('--sandbox-base')
    p.add_argument('--after',type=int,choices=range(0,61),default=0,metavar='SECONDS')
    p.add_argument('--quiet',action='store_true')
    args=p.parse_args()
    signal.signal(signal.SIGTERM,lambda *_: (_ for _ in ()).throw(Cancelled()))
    try: r=run(Feed(args.sandbox_base or OFFICIAL),args.out,not args.quiet,args.after)
    except (ValueError,OSError) as e: p.error(str(e))
    return {'complete':0,'partial':2,'source_unavailable':2,'cancelled':130}[r['state']]
if __name__=='__main__':sys.exit(main())
