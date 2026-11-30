"""Opt-in PCM streaming for the existing Qwen/RVC workers."""
import pathlib,json,time,threading,collections,uuid,math,os
import numpy as np
import soundfile as sf
BASE=pathlib.Path(__file__).resolve().parent
DEFAULTS=dict(enabled=False,prefill_seconds=6.0,lookahead_seconds=.64,pitch=0)
def settings(path=None):
    path=pathlib.Path(path) if path else BASE/'qwen_streaming.json'
    data=dict(DEFAULTS)
    if path.exists():data.update(json.loads(path.read_text('utf-8-sig')))
    if type(data['enabled']) is not bool:raise ValueError('Streaming enabled must be a boolean')
    for key,lo,hi in [('prefill_seconds',1.,12.),('lookahead_seconds',.32,1.28)]:
        value=data[key]
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not lo<=value<=hi:raise ValueError('Invalid '+key)
    if type(data['pitch']) is not int or not -12<=data['pitch']<=12:raise ValueError('Invalid stream pitch')
    return data
def save_settings(data,path=None):
    path=pathlib.Path(path) if path else BASE/'qwen_streaming.json'
    current=settings(path);current.update(data)
    if type(current['enabled']) is not bool:raise ValueError('Invalid enabled value')
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(current,indent=2),'utf-8');os.replace(tmp,path)

class OverlapJoiner:
    """Blend the same time interval from two RVC calls; never overlap distinct words."""
    def __init__(self,rate,seconds=.08):
        self.size=round(rate*seconds);self.pending=np.empty(0,dtype='float32')
    def push(self,piece,left):
        piece=np.asarray(piece,dtype='float32');left=np.asarray(left,dtype='float32')
        if len(self.pending):
            n=len(self.pending)
            if len(left)<n:raise ValueError('Missing converted overlap')
            fade=np.linspace(0.,1.,n,dtype='float32')
            prefix=self.pending*(1.-fade)+left[-n:]*fade
        else:prefix=np.empty(0,dtype='float32')
        hold=min(self.size,len(piece));self.pending=piece[-hold:].copy() if hold else np.empty(0,dtype='float32')
        return np.concatenate([prefix,piece[:-hold] if hold else piece])
    def finish(self):
        tail=self.pending;self.pending=np.empty(0,dtype='float32');return tail

class PCMPlayer:
    def __init__(self,rate,prefill_seconds,stop,on_start,stream_factory=None,gain=1.):
        import sounddevice as sd
        self.sd=sd;self.rate=rate;self.prefill=round(rate*prefill_seconds);self.stop=stop;self.on_start=on_start
        self.factory=stream_factory or sd.OutputStream;self.gain=gain;self.stream=None
        self.chunks=collections.deque();self.offset=0;self.buffered=0;self.total=0;self.underrun=0
        self.producer_done=False;self.done=threading.Event();self.lock=threading.Lock()
    def push(self,a):
        with self.lock:self.chunks.append(np.asarray(a,dtype='float32'));self.buffered+=len(a);self.total+=len(a)
        self.maybe_start()
    def maybe_start(self):
        if self.stream is not None or self.stop():return
        with self.lock:ready=self.buffered>=self.prefill or (self.producer_done and self.buffered>0)
        if ready:
            self.stream=self.factory(samplerate=self.rate,channels=1,dtype='float32',callback=self.callback,finished_callback=self.done.set)
            self.stream.start();self.on_start()
    def callback(self,out,frames,time_info,status):
        if self.stop():raise self.sd.CallbackAbort
        out.fill(0);written=0
        with self.lock:
            while written<frames and self.chunks:
                a=self.chunks[0];count=min(frames-written,len(a)-self.offset)
                out[written:written+count,0]=a[self.offset:self.offset+count]*self.gain
                self.offset+=count;written+=count;self.buffered-=count
                if self.offset==len(a):self.chunks.popleft();self.offset=0
            finished=self.producer_done and self.buffered==0
            if not finished:self.underrun+=frames-written
        if finished:raise self.sd.CallbackStop
    def finish(self):
        self.producer_done=True;self.maybe_start()
        if self.stream is None:return
        while not self.done.wait(.05):
            if self.stop():self.stream.abort();break
    def close(self):
        if self.stream is not None:self.stream.close()

def speak(engine,text,instruction,stop,on_start,config=None,player_factory=PCMPlayer):
    from speech_text import remove_laughter
    text=remove_laughter(text) or 'Угу.'
    cfg=config or settings();folder=BASE/'output/qwen_streams'/uuid.uuid4().hex;folder.mkdir(parents=True)
    manifest=folder/'events.jsonl';finished=threading.Event();result={};errors=[];seen=0;player=None;context=np.empty(0,dtype='float32')
    started=time.perf_counter();first=None;rows=[];joiner=None
    def started_audio():
        nonlocal first
        first=time.perf_counter()-started;on_start()
    def generate():
        try:result.update(engine.qwen.call(dict(op='stream',text=text,instruct=instruction,directory=str(folder),lookahead_seconds=cfg['lookahead_seconds'])))
        except Exception as exc:errors.append(exc)
        finally:finished.set()
    thread=threading.Thread(target=generate,daemon=True);thread.start()
    try:
        while not finished.is_set() or (manifest.exists() and seen<len(manifest.read_text('utf-8').splitlines())):
            if stop():(folder/'cancel').touch();return False
            if errors:raise errors[0]
            lines=manifest.read_text('utf-8').splitlines() if manifest.exists() else []
            for line in lines[seen:]:
                try:event=json.loads(line)
                except ValueError:
                    if finished.is_set():raise
                    break
                seen+=1
                if stop():(folder/'cancel').touch();return False
                a,sr=sf.read(event['file'],dtype='float32');left=context[-round(sr*.4):]
                source=np.concatenate([left,a,np.zeros(round(sr*.4),dtype='float32')]);path=folder/f'input_{seen}.wav';output=folder/f'mita_{seen}.wav';sf.write(path,source,sr)
                r=engine.rvc.call(dict(op='rvc',audio=str(path),output=str(output),pitch=cfg['pitch']))
                b,rate=sf.read(output,dtype='float32');start=round(len(left)/sr*rate);count=round(len(a)/sr*rate);piece=b[start:start+count]
                if len(piece)!=count or not np.isfinite(piece).all():raise ValueError('Invalid converted stream chunk')
                if player is None:
                    player=player_factory(rate,cfg['prefill_seconds'],stop,started_audio);joiner=OverlapJoiner(rate)
                elif rate!=player.rate:raise ValueError('Stream sample rate changed')
                piece=joiner.push(piece,b[:start])
                sf.write(output,piece,rate);context=np.concatenate([left,a])[-round(sr*.4):]
                player.push(piece);rows.append(dict(file=str(output),ready=time.perf_counter()-started,seconds=len(piece)/rate,rvc_seconds=r['seconds']))
            if not finished.is_set():finished.wait(.025)
        if errors:raise errors[0]
        if not rows:raise RuntimeError('Qwen stream returned no audio')
        tail=joiner.finish()
        if len(tail):
            sf.write(folder/'mita_tail.wav',tail,player.rate);player.push(tail)
        generated=time.perf_counter()-started
        player.finish()
        engine.last_timings=dict(mode='streaming',overlap_seconds=.08,total_seconds=generated,first_audio_seconds=first,audio_seconds=player.total/player.rate,underrun_seconds=player.underrun/player.rate,chunks=len(rows),chunk_timings=rows,qwen=result.get('result',{}),directory=str(folder))
        (folder/'report.json').write_text(json.dumps(engine.last_timings,ensure_ascii=False,indent=2),'utf-8')
        return not stop()
    finally:
        if not finished.is_set():
            (folder/'cancel').touch();thread.join(timeout=10)
            if thread.is_alive():engine.qwen.close();thread.join(timeout=3)
        if player:player.close()
