"""Presentation only: the assistant owns the actual follow-up deadline."""
import math

def timer_text(active,microphone,ready,enabled,deadline,status,now):
    if not active:return 'Короткий диалог: разговор не запущен',False
    if not microphone:return 'Текстовый режим: имя «Мита» не требуется',False
    if not ready:return 'Короткий диалог: подготовка к разговору',False
    if not enabled:return 'Короткий диалог выключен — обращайся «Мита»',False
    if status in ('Формирую ответ','Создаю озвучку','Мита говорит'):
        return 'Отсчёт начнётся после окончания озвучки',False
    if status in ('Записываю речь','Распознаю речь'):
        return 'Принимаю фразу · новый отсчёт после ответа Миты',False
    remaining=max(0,math.ceil(deadline-now)) if deadline is not None else 0
    if remaining:return f'Можно без «Мита» · осталось {remaining} с',True
    return 'Фоновый режим · для обращения скажи «Мита»',False
