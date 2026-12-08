from evidence_meta import annotate
import json,os,pty,select,shlex,shutil,struct,subprocess,tempfile,termios,threading,time,fcntl,sys,re
from pathlib import Path
sys.path.insert(0,str(Path('tests/pty').resolve())); from tmux_image_fixture import png_fixture
ROOT=Path(__file__).resolve().parents[2]; SOCK='pi-reattach2'; PH=chr(0x10eeee).encode()
def tm(*a): return subprocess.run(['tmux','-L',SOCK,*a],capture_output=True,text=True)
def attach():
 m,s=pty.openpty(); fcntl.ioctl(s,termios.TIOCSWINSZ,struct.pack('HHHH',76,100,1700,3344)); p=subprocess.Popen(['tmux','-L',SOCK,'attach-session','-t','main'],stdin=s,stdout=s,stderr=s,env={**os.environ,'TERM':'xterm-256color'}); os.close(s)
 b=bytearray(); st=threading.Event()
 def rd():
  while not st.is_set():
   try: ready=select.select([m],[],[],.1)[0]
   except OSError: return
   if ready:
    try: d=os.read(m,65536)
    except OSError:return
    if not d:return
    b.extend(d)
 threading.Thread(target=rd,daemon=True).start(); return m,p,b,st
def wait(b,n,t=20):
 end=time.time()+t
 while b.find(n)<0:
  if time.time()>end: raise AssertionError(bytes(b[-1000:]).decode(errors='replace'))
  time.sleep(.2)
def actions(raw):
 out=[]
 for m in re.finditer(rb'\x1b_G([^;\x1b]*)(?:;([^\x1b]*))?\x1b\\', raw):
  params=dict(x.split(b'=',1) for x in m.group(1).split(b',') if b'=' in x)
  out.append({'a':params.get(b'a',b'').decode(),'i':params.get(b'i',b'').decode(),'m':params.get(b'm',b'').decode()})
 return out
def cnt(b): return {'apc':b.count(b'\x1b_G'),'uploads':b.count(b'\x1b_Ga=t'),'placements':b.count(b'\x1b_Ga=p'),'ph':b.count(PH),'actions':actions(b)}
pi=shutil.which('pi'); tm('kill-server')
with tempfile.TemporaryDirectory() as d:
 w=Path(d); a=w/'agent'; a.mkdir(); (a/'settings.json').write_text(json.dumps({'terminal':{'showImages':True,'images':'auto'},'toolUi':{'enabled':True,'tools':{'read':{'enabled':True,'layout':'legacy'}},'images':{'enabled':True,'maxWidthCells':60,'maxHeightCells':20}}})); (w/'fixture.png').write_bytes(png_fixture(padding=7000))
 tm('new-session','-d','-s','main','bash','--noprofile','--norc'); time.sleep(.5)
 m,p,b,st=attach()
 try:
  pane=tm('list-panes','-t','main:','-F','#{pane_id}').stdout.splitlines()[0]
  cmd='cd '+shlex.quote(str(w))+' && '+shlex.join(['env','TERM_PROGRAM=ghostty','PI_HYPERLINKS=0','PI_TELEMETRY=0','PI_A07_IMAGE=fixture.png',pi,'--agent-dir',str(a),'--offline','--no-extensions','--no-mcp','--no-skills','--no-prompt-templates','--no-context-files','--no-session','-e',str(ROOT/'dist/index.js'),'-e',str(ROOT/'tests/pty/a07-image-provider.ts'),'--model','a07-image/local','--tools','read','--tui-mode','regular','Read the local fixture'])
  tm('set-option','-g','allow-passthrough','on'); tm('send-keys','-t',pane,cmd,'Enter'); wait(b,b'A07_PI_DONE'); tm('send-keys','-t',pane,'C-o'); wait(b,PH); print('first',cnt(b))
  tty=tm('list-clients','-F','#{client_tty}').stdout.splitlines()[0]; tm('detach-client','-t',tty); time.sleep(1); st.set(); p.wait(timeout=3); os.close(m)
  m2,p2,b2,st2=attach(); time.sleep(1)
  tm('send-keys','-t',pane,'C-o'); time.sleep(.3); tm('send-keys','-t',pane,'/refresh-images'); time.sleep(.3); tm('send-keys','-t',pane,'Enter'); time.sleep(.5); tm('send-keys','-t',pane,'C-o')
  end=time.time()+15
  while not (b2.count(b'\x1b_G')>0 and b2.count(PH)>0):
   if time.time()>end: print('second fail',cnt(b2)); raise SystemExit(1)
   time.sleep(.2)
  time.sleep(.5)
  first=cnt(b); second=cnt(b2)
  seq=second['actions']
  deletes=[a for a in seq if a['a']=='d']
  uploads=[a for a in seq if a['a']=='t']
  placements=[a for a in seq if a['a']=='p']
  assert len(deletes)==1 and len(uploads)==1 and len(placements)==1, second
  assert len([a for a in seq if a['m']=='1'])==2 and len([a for a in seq if a['m']=='0'])==1, second
  first_placement = next(a for a in first['actions'] if a['a']=='p')
  assert deletes[0]['i'] == first_placement['i'], second
  assert deletes[0]['i'] and uploads[0]['i'] and deletes[0]['i'] != uploads[0]['i'], second
  assert all(a['i'] == uploads[0]['i'] for a in placements), second
  assert seq.index(deletes[0]) < seq.index(uploads[0]) < seq.index(placements[0]), second
  print('second',second)
  (ROOT / 'docs/evidence/g2-reattach-manual.json').write_text(json.dumps(annotate({'first':first,'second':second},[]),ensure_ascii=False,indent=2)+'\n')
  st2.set(); p2.kill(); p2.wait(); os.close(m2)
 finally:
  tm('kill-server')
