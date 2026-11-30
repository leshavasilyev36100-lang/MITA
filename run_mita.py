import asyncio
import os
import edge_tts
from rvc_python.infer import RVCInference

# --- НАСТРОЙКА ОКРУЖЕНИЯ НА ДИСКЕ G ---
BASE_DIR = str(__import__('pathlib').Path(__file__).resolve().parent)
TEMP_DIR = os.path.join(BASE_DIR, "temp")
MODELS_DIR = os.path.join(BASE_DIR, "models")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")

# Автоматически создаем рабочие папки
for folder in [TEMP_DIR, MODELS_DIR, OUTPUT_DIR]:
    os.makedirs(folder, exist_ok=True)

# Перенаправляем кэш и временные файлы
os.environ["TEMP"] = TEMP_DIR
os.environ["TMP"] = TEMP_DIR
os.environ["HF_HOME"] = os.path.join(TEMP_DIR, "cache", "hf")
os.environ["TORCH_HOME"] = os.path.join(TEMP_DIR, "cache", "torch")

# Пути к файлам
RAW_AUDIO = os.path.join(TEMP_DIR, "tts_raw.wav")
FINAL_AUDIO = os.path.join(OUTPUT_DIR, "mita_final.wav")

MODEL_PATH = os.path.join(MODELS_DIR, "Mita.pth")
INDEX_PATH = os.path.join(MODELS_DIR, "Mita.index")

TEXT = "Привет! Как твои дела? Я очень рада тебя видеть!"


async def generate_speech():
    """1. Генерация базовой речи через Edge-TTS"""
    print("[1/2] Генерируем базовый голос через Edge-TTS...")
    communicate = edge_tts.Communicate(
        TEXT, 
        "ru-RU-SvetlanaNeural", 
        rate="+10%", 
        pitch="+85Hz"
    )
    await communicate.save(RAW_AUDIO)
    print(f"-> Сырой файл сохранен в: {RAW_AUDIO}")


def convert_voice():
    """2. Преобразование тембра в Миту через RVC"""
    print("[2/2] Применяем нейросеть RVC (Миту)...")
    
    rvc = RVCInference(device="cuda:0")
    rvc.load_model(MODEL_PATH)
    
    # Подключаем индекс
    if os.path.exists(INDEX_PATH):
        try:
            rvc.set_index(INDEX_PATH)
        except AttributeError:
            rvc.index_path = INDEX_PATH
            
    # ЗАПУСК БЕЗ ИМЕННЫХ ПАРАМЕТРОВ
    rvc.infer_file(RAW_AUDIO, FINAL_AUDIO)
    
    print(f"-> Готово! Итоговая реплика сохранена в: {FINAL_AUDIO}")


async def main():
    await generate_speech()
    convert_voice()

if __name__ == "__main__":
    asyncio.run(main())
