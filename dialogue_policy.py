"""Follow-up window anchored to playback completion, never ASR completion."""
import math,time

class DialogueWindow:
    def __init__(self,enabled=True,seconds=30,clock=None):
        self.enabled=bool(enabled);self.seconds=int(seconds);self.clock=clock or time.monotonic;self.last_reply=None
    def after_reply(self):self.last_reply=self.clock() if self.enabled else None
    def remaining(self):
        if not self.enabled or self.last_reply is None:return 0
        return max(0,math.ceil(self.last_reply+self.seconds-self.clock()))
    def accepts(self,speech_started):
        return bool(self.enabled and self.last_reply is not None and speech_started is not None and self.last_reply<=speech_started<=self.last_reply+self.seconds)
    def configure(self,enabled,seconds):
        if bool(enabled)==self.enabled and int(seconds)==self.seconds:return
        if not enabled or not self.remaining():self.last_reply=None
        self.enabled=bool(enabled);self.seconds=int(seconds)
