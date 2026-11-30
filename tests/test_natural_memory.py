import sys,tempfile,unittest,json
from pathlib import Path
sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parents[1]))
from mita_memory import MemoryStore,personality_prompt,conversation_messages
from conversation_style import conversational_reply

class NaturalMemoryTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.path=Path(self.folder.name)/'test.sqlite3';self.m=MemoryStore(self.path)
    def values(self):return {(r['subject'],r['topic']):r['value'] for r in self.m.facts()}
    def test_exact_user_phrase_and_character_separated(self):
        text='Да, Мит, мне комфортно, на ней хорошо. Какой у тебя любимый цвет? У меня любимый бирюзовый.'
        self.m.capture_user_text(text,'real-example')
        self.m.capture_character(text,'Мой любимый цвет — светло-голубой.','real-example')
        self.assertEqual(self.values()[('user','favorite_color')],'бирюзовый')
        self.assertEqual(self.values()[('mita','favorite_color')],'светло-голубой')
        restarted=MemoryStore(self.path);self.assertIn('бирюзовый',restarted.context())
    def test_previous_turn_disambiguates_ellipsis(self):
        self.m.capture_user_text('У меня любимый бирюзовый.','s',context='Какой твой любимый цвет?')
        self.assertEqual(self.values()[('user','favorite_color')],'бирюзовый')
    def test_explicit_alternative_and_correction(self):
        self.m.capture_user_text('У меня любимый цвет — бирюзовый.','s')
        self.m.capture_user_text('Мой любимый цвет — оранжевый.','s')
        self.assertEqual(self.values()[('user','favorite_color')],'оранжевый')
    def test_question_quote_hypothesis_and_other_subject_not_facts(self):
        for text in ('Какой у меня любимый цвет?','Если у меня любимый цвет красный, то что?',
                     'Например, у меня любимый цвет красный.','Мой друг сказал: у меня любимый цвет красный.',
                     'Какой твой любимый цвет? У меня любимый фильм Матрица.',
                     'Какой твой любимый цвет? У меня любимый не бирюзовый.'):
            self.m.capture_user_text(text,'s')
        self.assertFalse(self.m.facts())
    def test_clothing_real_phrase(self):
        self.m.capture_user_text('Слушай, ну я не фанат рубашек, но джинсы, да, джинсы хорошие, очень хорошие что-','s')
        self.assertEqual(self.values()[('user','clothing_dislikes')],'рубашек')
    def test_prompt_has_behavior_and_no_laughter(self):
        prompt=personality_prompt(self.m)
        for text in ('Не заканчивай каждый ответ вопросом','собственное мнение','Не изображай смех','не факты биографии'):
            self.assertIn(text,prompt)
    def test_daily_scene_is_stable_and_separate_from_facts(self):
        first=self.m.character_scene('2026-11-15')
        self.assertEqual(first,MemoryStore(self.path).character_scene('2026-11-15'))
        second=self.m.character_scene('2026-11-16')
        self.assertNotEqual(first['outfit'],second['outfit'])
        self.assertFalse(self.m.facts());self.assertEqual(second['source_kind'],'fictional_daily_scene')
    def test_ollama_gets_one_system_block_with_current_facts(self):
        self.m.capture_user_text('Мой любимый цвет — бирюзовый.','s')
        messages=conversation_messages(self.m,'Какой мой цвет?',[])
        self.assertEqual([m['role'] for m in messages],['system','user'])
        self.assertIn('У пользователя: любимый цвет — бирюзовый',messages[0]['content'])
    def test_interview_endings_and_useful_clarification(self):
        self.assertEqual(conversational_reply('[soft] Я в пижаме. А ты в чём дома ходишь?','Во что одета?'),'[soft] Я в пижаме.')
        self.assertEqual(conversational_reply('Мне нравится дождь. Может, у тебя есть такие моменты?','Хватит меня расспрашивать, расскажи сама.'),'Мне нравится дождь.')
        self.assertEqual(conversational_reply('Какой файл нужно открыть?','Открой файл'),'Какой файл нужно открыть?')
        self.assertEqual(conversational_reply('Нужно уточнение. Какой именно файл открыть?','Открой файл'),'Нужно уточнение. Какой именно файл открыть?')

if __name__=='__main__':unittest.main(verbosity=2)
