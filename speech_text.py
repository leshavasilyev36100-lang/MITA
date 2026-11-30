"""Remove generated laughter before it reaches the chat, memory, or TTS."""
import re

_LAUGH_WORD = re.compile(
    r'(?<!\w)(?:[аa][- ]?)?(?:[хxh][аaеeиi][- ]?){1,}(?!\w)|'
    r'(?<!\w)(?:lol|lmao|rofl)(?!\w)', re.I)
_ACTION = r'(?:смех|смешок|сме[её]|хихик|хохоч|chuckl|laugh|giggl)'
_LAUGH_ACTION = re.compile(
    r'\[[^\]\n]*' + _ACTION + r'[^\]\n]*\]|'
    r'\([^\)\n]*' + _ACTION + r'[^\)\n]*\)|'
    r'\*[^*\n]*' + _ACTION + r'[^*\n]*\*', re.I)

def remove_laughter(text):
    text = _LAUGH_ACTION.sub('', text)
    text = _LAUGH_WORD.sub('', text)
    text = re.sub(r'(^|[.!?…])\s*[,;:!?]+', r'\1 ', text)
    text = re.sub(r',\s*,', ',', text)
    text = re.sub(r'\s+([,.!?;:])', r'\1', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip().lstrip(',.!?;:…—- ').strip()
