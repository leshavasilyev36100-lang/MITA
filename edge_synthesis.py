"""Retry transient online synthesis failures; never reuse partial audio."""
import asyncio
from pathlib import Path
import aiohttp

async def save_edge_audio(text,path,attempts=3):
    import edge_tts
    from edge_tts.exceptions import NoAudioReceived
    path=Path(path);partial=path.with_name(path.name+'.part')
    clean=text.replace('*','').replace('#','').replace('<','').replace('>','').replace('&','и').strip()
    if not clean:raise ValueError('Нет текста для озвучки Edge TTS.')
    try:
        for attempt in range(1,attempts+1):
            try:
                partial.unlink(missing_ok=True)
                await edge_tts.Communicate(clean,'ru-RU-SvetlanaNeural',rate='+10%',pitch='+85Hz').save(str(partial))
                if not partial.exists() or not partial.stat().st_size:
                    raise NoAudioReceived('Empty audio file')
                partial.replace(path)
                return
            except (NoAudioReceived,aiohttp.ClientError,asyncio.TimeoutError) as exc:
                if attempt==attempts:
                    raise RuntimeError(f'Edge TTS не вернул аудио после {attempts} попыток. Проверь интернет или повтори запуск позже. Причина: {type(exc).__name__}: {exc}') from exc
                print(f'[Edge TTS] Аудио не получено ({type(exc).__name__}); повтор {attempt+1}/{attempts}…',flush=True)
                await asyncio.sleep(attempt)
    finally:
        partial.unlink(missing_ok=True)
