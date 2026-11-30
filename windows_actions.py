"""Windows Core Audio and system media sessions; open targets never use a shell command."""
import asyncio,ctypes,os,sys,uuid
from pathlib import Path
from contextlib import contextmanager

class GUID(ctypes.Structure):
    _fields_=[('bytes',ctypes.c_ubyte*16)]
    @classmethod
    def parse(cls,value):return cls.from_buffer_copy(uuid.UUID(value).bytes_le)

@contextmanager
def endpoint():
    ole=ctypes.OleDLL('ole32');ptrs=[]
    ole.CoInitializeEx.argtypes=[ctypes.c_void_p,ctypes.c_uint];ole.CoInitializeEx.restype=ctypes.c_long
    initialized=ole.CoInitializeEx(None,2)
    if initialized<0 and initialized!=-2147417850:raise OSError(f'COM: {initialized}')
    def check(hr):
        if hr<0:raise OSError(f'Windows Audio HRESULT {hr:#x}')
    def call(ptr,index,args,*values):
        table=ctypes.cast(ptr,ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        fn=ctypes.WINFUNCTYPE(ctypes.c_long,ctypes.c_void_p,*args)(table[index])
        return fn(ptr,*values)
    try:
        enum=ctypes.c_void_p();cls=GUID.parse('bcde0395-e52f-467c-8e3d-c4579291692e');iid=GUID.parse('a95664d2-9614-4f35-a746-de8db63617e6')
        ole.CoCreateInstance.argtypes=[ctypes.POINTER(GUID),ctypes.c_void_p,ctypes.c_uint,ctypes.POINTER(GUID),ctypes.POINTER(ctypes.c_void_p)]
        ole.CoCreateInstance.restype=ctypes.c_long
        check(ole.CoCreateInstance(ctypes.byref(cls),None,23,ctypes.byref(iid),ctypes.byref(enum)));ptrs.append(enum)
        device=ctypes.c_void_p();check(call(enum,4,[ctypes.c_int,ctypes.c_int,ctypes.POINTER(ctypes.c_void_p)],0,1,ctypes.byref(device)));ptrs.append(device)
        volume=ctypes.c_void_p();iid=GUID.parse('5cdf2c82-841e-4546-9722-0cf74078229a')
        check(call(device,3,[ctypes.POINTER(GUID),ctypes.c_uint,ctypes.c_void_p,ctypes.POINTER(ctypes.c_void_p)],ctypes.byref(iid),23,None,ctypes.byref(volume)));ptrs.append(volume)
        yield lambda index,args,*values:check(call(volume,index,args,*values))
    finally:
        for ptr in reversed(ptrs):call(ptr,2,[])
        if initialized>=0:ole.CoUninitialize()

def audio(command):
    with endpoint() as call:
        value=ctypes.c_float();muted=ctypes.c_int()
        call(9,[ctypes.POINTER(ctypes.c_float)],ctypes.byref(value))
        op=command['op']
        if op=='volume_set':
            if type(command['value']) is not int or not 0<=command['value']<=100:raise ValueError('Неверная громкость')
            call(7,[ctypes.c_float,ctypes.c_void_p],command['value']/100,None)
        elif op=='volume_delta':
            if type(command['value']) is not int or not -100<=command['value']<=100:raise ValueError('Неверное изменение громкости')
            call(7,[ctypes.c_float,ctypes.c_void_p],max(0,min(1,value.value+command['value']/100)),None)
        elif op=='mute':call(14,[ctypes.c_int,ctypes.c_void_p],bool(command['value']),None)
        elif op!='volume_get':raise ValueError('Неизвестная команда звука')
        call(9,[ctypes.POINTER(ctypes.c_float)],ctypes.byref(value));call(15,[ctypes.POINTER(ctypes.c_int)],ctypes.byref(muted))
        return dict(percent=round(value.value*100),muted=bool(muted.value))

async def media(operation):
    dependencies=Path(__file__).resolve().parent/'action_deps'
    if str(dependencies) not in sys.path:sys.path.insert(0,str(dependencies))
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager
    manager=await GlobalSystemMediaTransportControlsSessionManager.request_async()
    session=manager.get_current_session()
    if session is None:raise RuntimeError('Нет активного медиаплеера, который доступен через управление Windows.')
    names={'pause':'try_pause_async','play':'try_play_async','next':'try_skip_next_async','previous':'try_skip_previous_async'}
    if operation not in names:raise ValueError('Неизвестная команда плеера')
    accepted=await getattr(session,names[operation])()
    if not accepted:raise RuntimeError('Медиаплеер не принял команду.')
    return session.source_app_user_model_id

class WindowsActions:
    def execute(self,command):
        op=command['op']
        if op in ('volume_set','volume_delta','volume_get','mute'):
            data=audio(command)
            return dict(status='verified',message=f"Громкость {data['percent']}%. "+('Звук выключен.' if data['muted'] else 'Звук включён.'))
        if op=='media':
            try:player=asyncio.run(asyncio.wait_for(media(command['value']),timeout=5))
            except (TimeoutError,asyncio.TimeoutError) as exc:
                from mita_actions import ActionUncertainError
                raise ActionUncertainError('Плеер не подтвердил выполнение вовремя. Результат неизвестен; автоматически повторять команду не буду.') from exc
            labels={'pause':'Пауза','play':'Продолжить воспроизведение','next':'Следующий трек','previous':'Предыдущий трек'}
            return dict(status='accepted',message=labels[command['value']]+': медиаплеер принял команду ('+player+').')
        if op=='open_url':
            from mita_actions import website
            target=website(command['target'])
        elif op=='open':
            kind=command['kind'];target=command['target']
            if kind=='site':
                from mita_actions import website
                target=website(target)
            else:
                p=Path(target).resolve(strict=True)
                if kind=='folder' and not p.is_dir():raise ValueError('Папка больше не доступна')
                if kind=='app' and (not p.is_file() or p.suffix.lower()!='.exe'):raise ValueError('Программа больше не доступна')
                if kind not in ('folder','app'):raise ValueError('Неизвестный тип объекта')
                target=str(p)
        else:raise ValueError('Неизвестное действие')
        os.startfile(target)
        return dict(status='dispatched',message='Передала Windows команду открытия: '+command.get('alias',target)+'.')
