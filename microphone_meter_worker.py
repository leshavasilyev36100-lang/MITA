"""Dedicated calibration input. Emits levels only: no recording or recognition."""
import json,queue,sys
def main():
    try:
        import sounddevice as sd
        from audio_meter import sample_peak
        values=queue.Queue(maxsize=8)
        def callback(data,frames,info,status):
            event=dict(type='mic_level',peak=sample_peak(data))
            if status:event['warning']=str(status)
            try:values.put_nowait(event)
            except queue.Full:
                try:values.get_nowait()
                except queue.Empty:pass
                try:values.put_nowait(event)
                except queue.Full:pass
        with sd.InputStream(samplerate=16000,channels=1,dtype='int16',blocksize=4000,callback=callback):
            while True:
                event=values.get(timeout=3)
                print(json.dumps(event,ensure_ascii=False),flush=True)
    except Exception as exc:
        print(json.dumps(dict(type='mic_meter_error',text=str(exc)),ensure_ascii=False),flush=True)
        return 1
    return 0
if __name__=='__main__':sys.exit(main())
