"""Record a real sandbox process and render its timed console events to MP4.
Optional demo tooling: Pillow and ffmpeg. The agent itself uses only Python.
"""
from __future__ import annotations
import json,os,signal,subprocess,sys,tempfile,threading,time
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from sandbox import make_server

def record(out,kill=False):
    with make_server(lag=2.0 if kill else .20,retry_once=not kill) as s:
        thread=threading.Thread(target=s.serve_forever,daemon=True);thread.start()
        cmd=[sys.executable,str(ROOT/'scout.py'),'--after','3' if not kill else '0','--sandbox-base',f'http://127.0.0.1:{s.server_port}','--out',str(out)]
        lines=[];started=time.monotonic()
        with subprocess.Popen(cmd,stdout=subprocess.PIPE,text=True) as proc:
            timer=None
            if kill:
                timer=threading.Timer(1.1,lambda:proc.send_signal(signal.SIGTERM));timer.start()
            for line in proc.stdout:lines.append((time.monotonic()-started,json.loads(line)))
            status=proc.wait(timeout=4)
            if timer: timer.cancel()
        s.shutdown();thread.join()
    assert status==(130 if kill else 0)
    return lines,status

def summary(e):
    if e['event']=='trigger':return ('#8fe9bc',f"TRIGGER   {e['source']}   delay={e['delay_seconds']}s")
    if e['event']=='fetch':
        endpoint='open-job index' if '?' in e['endpoint'] else 'job '+e['endpoint'].split('/')[-2][:8]
        return ('#f8c37a' if e['outcome']!='ok' else '#a0b8c8',f"GET       {endpoint:<17} attempt {e['attempt']}   {e['outcome']}")
    if e['event']=='decision':
        return ({'match':'#8fe9bc','skip':'#ffb4a7','review':'#f8c37a'}[e['state']],f"{e['state'].upper():<9} {e['job_id'][:8]}   {' / '.join(e['reasons'])}")
    if e['event']=='finished':
        stats='  '.join(f'{k}={v}' for k,v in sorted(e['counts'].items()))
        return ('#8fe9bc',f"FINISH    {e['state']}   {stats}")
    return ('#a0b8c8',e['event'])

def render(events,kill,output):
    white='#f1f6f8'; sub='#a0b8c8'; bg='#0b1420'
    sans='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'; mono='/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf'
    fs=ImageFont.truetype(sans,22); fm=ImageFont.truetype(mono,16); big=ImageFont.truetype(sans,54)
    W,H,FPS=1280,720,18
    proc=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',str(FPS),
                            '-i','-','-c:v','libx264','-preset','fast','-pix_fmt','yuv420p','-movflags','+faststart',str(output)],stdin=subprocess.PIPE)
    segments=[('cover',6),('run',events[-1][0]+8),('stop',kill[-1][0]+5),('exit',6)]
    for scene,seconds in segments:
        for frame in range(int(seconds*FPS)):
            t=frame/FPS
            im=Image.new('RGB',(W,H),bg);d=ImageDraw.Draw(im)
            d.line((57,94,1222,94),fill='#2c4659',width=2)
            d.text((60,49),'ESCROW SCOUT  /  AGENTWARE',font=fs,fill='#8fe9bc')
            if scene=='cover':
                d.text((60,185),'An open job is not a funded job.',font=big,fill=white)
                for i,s in enumerate(('Read the public index. Verify each original job detail.',
                  'Reject fake payouts, paid entry and out-of-scope work.',
                  'Leave a timestamped report without bidding or spending.',
                  'Next: a live recording against a labeled localhost sandbox.')):
                    d.text((65,290+i*49),s,font=fs,fill=sub)
            elif scene in ('run','stop'):
                rows=events if scene=='run' else kill
                heading='Unattended sandbox run' if scene=='run' else 'Kill switch test'
                d.text((60,112),heading,font=big,fill=white)
                d.text((63,188),'Real subprocess output, condensed for readability  •  Time since trigger: '+f'{min(t,rows[-1][0]):.1f}s',font=fs,fill=sub)
                if scene=='stop':d.text((63,224),'SIGTERM sent while the slow request is in flight.',font=fs,fill='#f8c37a')
                shown=[e for tm,e in rows if tm<=t]
                if len(shown)>15:shown=shown[-15:]
                for i,e in enumerate(shown):
                    color,s=summary(e);d.text((62,278+i*23),s,font=fm,fill=color)
                if t>=rows[-1][0]+.2:
                    d.text((63,641),'Report and audit trace written locally.' if scene=='run' else 'Exit 130. No decisions published.',font=fs,fill='#8fe9bc')
            else:
                d.text((60,170),'The agent knows when to stop.',font=big,fill=white)
                for i,s in enumerate(('No API keys. No wallet. No submissions.',
                  'An unverified listing never becomes a match.',
                  'Live market adapter: MoltJobs public GET endpoints.',
                  'Sandbox data is synthetic. No payout was received.')):
                    d.text((65,285+i*49),s,font=fs,fill=sub)
            proc.stdin.write(im.tobytes())
    proc.stdin.close();assert proc.wait()==0
if __name__=='__main__':
    output=Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as d:
        base=Path(d)
        e,st=record(base/'demo');k,ks=record(base/'stop',True)
        assert e[-1][1]['counts']=={'match':1,'skip':7,'review':2}
        for name,rows in [('demo',e),('stop',k)]:
            target=ROOT/f'sandbox-{name}.jsonl'
            if not target.exists():target.write_text(''.join(json.dumps(x,sort_keys=True)+'\n' for _,x in rows))
        render(e,k,output)
        print(output.name,len(e),len(k),st,ks)
