"""Remove habitual interview endings, preserving complete reply sentences."""
import re

def wants_to_end(text):
    return bool(re.search(r'(?:^|[,.!]\s*)(?:(?:ну|ладно|всё|все|мита)\s*[,! ]\s*)*(?:пока|до свидания|до встречи|увидимся|на сегодня (?:всё|все)|закончим(?: на сегодня)?|отбой|заверши(?: разговор)?|заканчивай(?: разговор)?)[.! ]*$',text,re.I))

def conversational_reply(reply,user_text,previous_replies=()):
    sentences=re.split(r'(?<=[.!?])\s+',reply.strip())
    explicitly_declined=bool(re.search(r'хватит.*(?:вопрос|расспраш)|не (?:задавай|спрашивай)|расскажи.*сам[ао]',user_text,re.I))
    repeated=bool(previous_replies and '?' in previous_replies[-1])
    generic=r'^(?:а\s+)?(?:ты\b|тебе\b|у тебя\b|как тебе\b|что думаешь\b|какие (?:у тебя )?планы\b|может,?\s+(?:у тебя|ты|тебе)\b|хочешь\b)'
    while len(sentences)>1 and sentences[-1].endswith('?'):
        question=re.sub(r'^\[(?:neutral|happy|soft|sad)\]\s*','',sentences[-1],flags=re.I)
        if not (explicitly_declined or repeated or re.search(generic,question,re.I)):break
        sentences.pop()
    return ' '.join(sentences)
