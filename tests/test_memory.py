import sys,unittest,tempfile,json
from pathlib import Path
sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parents[1]))
from mita_memory import MemoryStore,personality_prompt
WORK=Path(__file__).resolve().parent

class Tests(unittest.TestCase):
    def setUp(self):
        self.folder=Path(tempfile.mkdtemp(prefix='memory_test_',dir=WORK));self.db=self.folder/'memory.sqlite3';self.store=MemoryStore(self.db)
    def test_edit_and_restart(self):
        old=self.store.put_fact('user','name','Илья','user_statement','Меня зовут Илья','session1')
        new=self.store.put_fact('user','name','Никита','manual','Правка в редакторе','session2')
        restarted=MemoryStore(self.db)
        self.assertEqual([r['value'] for r in restarted.facts()],['Никита'])
        self.assertEqual(restarted.get_fact(new)['supersedes'],old)
        self.assertEqual(restarted.get_fact(old)['status'],'superseded')
        self.assertNotIn('Илья',restarted.context())
        self.assertEqual(restarted.put_fact('user','name','Никита'),new)
    def test_grounding_and_questions(self):
        base=dict(subject='user',key='favorite_music',value='джаз',evidence='Я люблю джаз',**{'from':'user'})
        self.assertEqual(len(self.store.apply_updates([base],'Я люблю джаз.','Хорошо.','s')['accepted']),1)
        self.assertTrue(self.store.apply_updates([dict(base,evidence='Я люблю рок')],'Я люблю джаз.','Я люблю рок.','s')['rejected'])
        self.assertTrue(self.store.apply_updates([dict(base,**{'from':'reply'})],'Привет','Я люблю джаз.','s')['rejected'])
        self.assertTrue(self.store.apply_updates([dict(base,evidence='я люблю')],'Какую музыку я люблю?','Джаз.','s')['rejected'])
        self.assertTrue(self.store.apply_updates([dict(base,key='password')],'Я люблю джаз.','Хорошо.','s')['rejected'])
    def test_character_continuity_and_forgetting(self):
        first=dict(subject='mita',key='favorite_color',value='синий',evidence='Мне нравится синий',**{'from':'reply'})
        self.assertTrue(self.store.apply_updates([first],'Выбери цвет','Мне нравится синий.','s')['accepted'])
        self.assertTrue(self.store.apply_updates([dict(first,value='красный',evidence='Мне нравится красный')],'Привет','Мне нравится красный.','s')['rejected'])
        self.store.forget(self.store.facts()[0]['id'])
        self.assertTrue(self.store.apply_updates([first],'Привет','Мне нравится синий.','s')['rejected'])
        self.assertFalse(self.store.facts())
    def test_old_archive_cannot_restore_corrected_or_forgotten_fact(self):
        id=self.store.put_fact('user','name','Илья','user_statement','Меня зовут Илья')
        self.store.record('Меня зовут Илья.','Привет, Илья.','old')
        self.store.set_summary('old','Пользователя зовут Илья.')
        self.store.put_fact('user','name','Никита','user_statement','Меня зовут Никита')
        self.assertEqual(self.store.fallback('Илья'),[])
        self.assertNotIn('Илья',self.store.context())
        self.store.forget(self.store.facts()[0]['id'])
        self.assertNotIn('Никита',self.store.context())
    def test_legacy_import_is_idempotent_and_not_a_fact(self):
        class Collection:
            def get(self,**kw):return dict(ids=['old1','old2'],documents=['Пользователь сказал: Привет | Мита ответила: Привет','старый текст'])
        c=Collection();self.assertEqual(self.store.import_legacy(c),2);self.assertEqual(self.store.import_legacy(c),0)
        self.assertEqual(self.store.stats()['episodes'],2);self.assertEqual(self.store.stats()['facts'],0)
        self.assertTrue(all(r['occurred_at'] is None for r in self.store.episodes()))
    def test_persona_persistence(self):
        self.store.set_persona('Любопытная, с собственным мнением','Героиня нашей истории')
        restarted=MemoryStore(self.db)
        self.assertIn('Любопытная',personality_prompt(restarted));self.assertEqual(restarted.persona()['name'],'Мита')
    def test_explicit_declarations_without_model_extraction(self):
        self.store.capture_user_text('Мита, запомни: меня зовут Илья. Я люблю инструментальный джаз.','s')
        facts={r['topic']:r['value'] for r in self.store.facts()}
        self.assertEqual(facts['name'],'Илья');self.assertEqual(facts['favorite_music'],'инструментальный джаз')
        self.store.capture_user_text('Я ошибся с именем: меня зовут Никита.','s2')
        self.assertEqual(next(r['value'] for r in self.store.facts() if r['topic']=='name'),'Никита')
        self.store.capture_user_text('Как меня зовут? Если меня зовут Вася, что тогда?','s2')
        self.assertEqual(next(r['value'] for r in self.store.facts() if r['topic']=='name'),'Никита')
    def test_character_choice_keeps_its_value(self):
        self.store.capture_character('Выбери свой любимый цвет.','Мой любимый цвет — синий.','s')
        self.assertEqual(self.store.facts()[0]['value'],'синий')
        self.store.capture_character('Какой твой любимый цвет?','Мой любимый цвет — красный.','s2')
        self.assertEqual(self.store.facts()[0]['value'],'синий')
    def test_chroma_failure_preserves_sqlite_and_reports_degraded_state(self):
        from assistant import MitaAssistant
        class GUI:
            def __init__(self):self.errors=[];self.states=[]
            def add_message(self,name,text):self.errors.append((name,text))
            def memory_status(self,data):self.states.append(data)
        class Unavailable:
            def count(self):return 1
            def query(self,**kwargs):raise RuntimeError('test index unavailable')
            def add(self,**kwargs):raise RuntimeError('test index unavailable')
        self.store.put_fact('user','favorite_music','джаз')
        self.store.record('Я люблю джаз.','Запомнила.','s')
        a=MitaAssistant.__new__(MitaAssistant);a.memory=self.store;a.memory_collection=Unavailable();a.chroma_error='';a.gui=GUI();a.session_id='s'
        self.assertIn('джаз',a.recall_memories('джаз'))
        a.remember_interaction('Привет','Привет')
        self.assertEqual(self.store.stats()['episodes'],2)
        self.assertEqual(self.store.stats()['facts'],1)
        self.assertFalse(a.gui.states[-1]['chroma_ok']);self.assertTrue(a.gui.errors)
    def test_quoted_examples_and_material_are_not_personal_identity_or_music(self):
        self.store.capture_user_text('Я люблю фразу: меня зовут Вася. Я люблю металлические детали.','s')
        self.assertFalse(self.store.facts())

if __name__=='__main__':unittest.main(verbosity=2)
