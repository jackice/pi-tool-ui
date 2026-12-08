#!/usr/bin/env python3
"""I05: real tmux read -> /tree and session switch cleanup."""
import json, os, pty, select, shlex, shutil, struct, subprocess, tempfile, termios, threading, time, fcntl
from pathlib import Path
from tmux_image_fixture import png_fixture
ROOT=Path(__file__).resolve().parents[2]; SOCK='pi-i05-tree'; PH=chr(0x10eeee).encode()
def tm(*a): return subprocess.run(['tmux','-L',SOCK,*a],capture_output=True,text=True)
def count(b): return {'apc':b.count(b'\x1b_G'),'deletes':b.count(b'\x1b_Ga=d'),'uploads':b.count(b'\x1b_Ga=t'),'placements':b.count(b'\x1b_Ga=p'),'ph':b.count(PH)}
def main():
 pi=shutil.which('pi'); assert pi; tm('kill-server')
 with tempfile.TemporaryDirectory(prefix='pi-i05-tree-') as d:
  w=Path(d); a=w/'agent'; a.mkdir(); sessions=w/'sessions'; log=w/'events.jsonl'
  (a/'settings.json').write_text(json.dumps({'terminal':{'showImages':True,'images':'auto'},'toolUi':{'enabled':True,'tools':{'read':{'enabled':True,'layout':'legacy'}},'images':{'enabled':True,'maxWidthCells':60,'maxHeightCells':20}}})); (w/'fixture.png').write_bytes(png_fixture(padding=7000))
  tm('new-session','-d','-s','main','bash','--noprofile','--norc'); time.sleep(.5)
  m,s=pty.openpty(); fcntl.ioctl(s,termios.TIOCSWINSZ,struct.pack('HHHH',76,100,1700,3344)); c=subprocess.Popen(['tmux','-L',SOCK,'attach-session','-t','main'],stdin=s,stdout=s,stderr=s,env={**os.environ,'TERM':'xterm-256color'}); os.close(s)
  b=bytearray(); stop=threading.Event()
  def rd():
   while not stop.is_set():
    try: ready=select.select([m],[],[],.1)[0]
    except OSError:return
    if ready:
     try:x=os.read(m,65536)
     except OSError:return
     if not x:return
     b.extend(x)
  threading.Thread(target=rd,daemon=True).start()
  try:
   time.sleep(1); pane=tm('list-panes','-t','main:','-F','#{pane_id}').stdout.splitlines()[0]
   cmd='cd '+shlex.quote(str(w))+' && '+shlex.join(['env','TERM_PROGRAM=ghostty','PI_HYPERLINKS=0','PI_TELEMETRY=0','PI_A07_IMAGE=fixture.png','I05_LOG='+str(log),pi,'--agent-dir',str(a),'--offline','--no-extensions','--no-mcp','--no-skills','--no-prompt-templates','--no-context-files','--session-dir',str(sessions),'-e',str(ROOT/'dist/index.js'),'-e',str(ROOT/'tests/pty/i05-control.ts'),'-e',str(ROOT/'tests/pty/a07-image-provider.ts'),'--model','a07-image/local','--tools','read','--tui-mode','regular','Read the local fixture'])
   tm('set-option','-g','allow-passthrough','on'); tm('send-keys','-t',pane,cmd,'Enter')
   end=time.time()+30
   while b.find(b'A07_PI_DONE')<0:
    if time.time()>end: raise AssertionError('no done')
    time.sleep(.2)
   tm('send-keys','-t',pane,'C-o'); end=time.time()+15
   while b.find(PH)<0:
    if time.time()>end: raise AssertionError('no ph')
    time.sleep(.2)
   first=count(bytes(b)); mark=len(b)
   # tree target: log entries, choose first user/message entry
   tm('send-keys','-t',pane,'/i05-entries'); time.sleep(.3); tm('send-keys','-t',pane,'Enter'); time.sleep(1)
   events=[json.loads(x) for x in log.read_text().splitlines() if x.strip()] if log.exists() else []
   entries=next((e['entries'] for e in events if e.get('event')=='entries'), [])
   target=next((e['id'] for e in entries if e.get('type')=='message'), None)
   assert target, events[-5:]
   phase=os.environ.get('I05_PHASE','tree')
   if phase=='tree':
    tm('send-keys','-t',pane,'/i05-tree '+target); time.sleep(.3); tm('send-keys','-t',pane,'Enter'); time.sleep(2)
    result=count(bytes(b[mark:]))
   else:
    start=next((e for e in events if e.get('event')=='session_start' and e.get('file')), None)
    assert start, events[-5:]
    src=Path(start['file']); dst=w/'switch.jsonl'; shutil.copyfile(src,dst)
    tm('send-keys','-t',pane,'/i05-switch '+str(dst)); time.sleep(.3); tm('send-keys','-t',pane,'Enter'); time.sleep(2)
    result=count(bytes(b[mark:]))
   report={'phase':phase,'first':first,'result':result,'target':target,'scope':'G3 (post-G2)','deferred':[]}
   assert first['uploads']>0 and first['ph']>0, report
   assert result['deletes']>=1, report
   (ROOT/f'docs/evidence/g3-i05-{phase}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
   print(json.dumps(report,ensure_ascii=False,indent=2))
  finally:
   stop.set(); c.kill(); c.wait(); os.close(m); tm('kill-server')
if __name__=='__main__': main()
