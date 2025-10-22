import os
import re
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
import ollama
from dotenv import load_dotenv
import zipfile
import io
import mimetypes

load_dotenv()
bot = Bot(token=os.getenv('BOT_TOKEN'))
dp = Dispatcher(storage=MemoryStorage())

# Настройка Ollama
OLLAMA_HOST = os.getenv('OLLAMA_HOST')
ollama_client = ollama.Client(host=OLLAMA_HOST)

# Промпт для README
DEFAULT_PROMPT = (
    "Составь документацию для проекта в формате Markdown для файла README.md. "
    "Проект — Название проекта"
    "Игнорируй тестовые файлы (например, содержащие '_test' или из папки 'tests/'). "
    "Фокусируйся только на основных файлах проекта, описывающих функционал. "
    "Если в проекте есть requirements.txt, извлеки зависимости и укажи их в разделе 'Установка зависимостей'. "
    "Обязательно включи следующие разделы:\n"
    "1. **О проекте**: опиши, что делает бот, его цели и функционал. "
    "Укажи, что бот использует.\n"
    "2. **Установка зависимостей**: напиши команду `pip install -r requirements.txt`, если файл есть, и перечисли зависимости (например, aiogram, yt-dlp, ffmpeg-python). "
    "Укажи необходимость установки ffmpeg для обработки видео/аудио.\n"
    "3. **Запуск проекта**: напиши пошаговые инструкции.\n"
    "4. **Структура проекта**: подробно опиши назначение основных файлов и папок.\n"
    "5. **Полезная информация**: добавь примеры использования, ограничения, рекомендации.\n"
    "Пиши СТРОГО на русском языке, используя только кириллицу. "
    "Не используй английский язык, даже для технических терминов — переводи их на русский (например, 'функция' вместо 'function', 'библиотека' вместо 'library'). "
    "Анализируй код и requirements.txt для точного описания зависимостей и запуска."
)


class ProjectStates(StatesGroup):
    waiting_zip = State()


@dp.message(Command('start'))
async def start_handler(message: types.Message, state: FSMContext):
    print(f"[{message.date}] Получена команда /start от пользователя {message.from_user.id}")
    await message.answer(
        "Привет! Я бот для создания README-документации. Отправь ZIP-архив с проектом, и я сгенерирую README.md с инструкциями по запуску, описанием проекта и полезной информацией. Тестовые файлы будут проигнорированы.")
    await state.set_state(ProjectStates.waiting_zip)


@dp.message(ProjectStates.waiting_zip, F.document.mime_type == 'application/zip')
async def zip_handler(message: types.Message, state: FSMContext):
    print(
        f"[{message.date}] Получен ZIP-файл от пользователя {message.from_user.id}, file_id: {message.document.file_id}")
    file = await bot.get_file(message.document.file_id)
    file_content = await bot.download_file(file.file_path)
    print(f"[{message.date}] Файл загружен, размер: {len(file_content.getvalue())} байт")

    # Извлечение ZIP
    project_content = {}
    skipped_files = []
    try:
        with zipfile.ZipFile(io.BytesIO(file_content.read())) as zip_ref:
            file_list = zip_ref.namelist()
            print(f"[{message.date}] Список файлов в ZIP: {file_list}")
            for file_name in file_list:
                # Игнорируем тестовые файлы
                if 'tests/' in file_name.lower() or '_test' in file_name.lower():
                    print(f"[{message.date}] Пропущен тестовый файл: {file_name}")
                    skipped_files.append(file_name)
                    continue
                mime_type, _ = mimetypes.guess_type(file_name)
                if mime_type and ('text' in mime_type or file_name.endswith(('.py', '.js', '.md', '.txt'))):
                    with zip_ref.open(file_name) as file:
                        try:
                            content = file.read().decode('utf-8')
                            project_content[file_name] = content
                            print(f"[{message.date}] Извлечён файл: {file_name}, размер: {len(content)} символов")
                        except UnicodeDecodeError:
                            print(f"[{message.date}] Пропущен файл {file_name}: не удалось декодировать")
                            skipped_files.append(file_name)
                            continue
                else:
                    print(f"[{message.date}] Пропущен файл {file_name}: неподдерживаемый тип {mime_type}")
                    skipped_files.append(file_name)
    except Exception as e:
        print(f"[{message.date}] Ошибка обработки ZIP: {str(e)}")
        await message.answer(f"Ошибка обработки ZIP-архива: {str(e)}")
        return

    if not project_content:
        print(f"[{message.date}] В ZIP нет основных текстовых файлов для анализа. Пропущенные файлы: {skipped_files}")
        await message.answer(
            f"В ZIP-архиве нет основных текстовых файлов для анализа. Пропущенные файлы: {skipped_files}")
        return

    # Формируем текст для анализа
    project_text = "\n\n".join([f"Файл: {name}\nСодержимое:\n{content}" for name, content in project_content.items()])
    print(f"[{message.date}] Подготовлен текст проекта, длина: {len(project_text)} символов")
    full_prompt = f"{DEFAULT_PROMPT}\n\nПроект:\n{project_text}"
    print(f"[{message.date}] Полный промпт для Ollama: {full_prompt[:500]}... (обрезано для лога)")

    try:
        # Запрос к Ollama
        print(f"[{message.date}] Отправка запроса к Ollama на {OLLAMA_HOST}")
        response = ollama_client.chat(
            model='llama3:8b',
            messages=[{'role': 'user', 'content': full_prompt}]
        )
        result = response['message']['content']
        print(f"[{message.date}] Получен ответ от Ollama, длина: {len(result)} символов")

        # Проверка на кириллицу
        if not re.search(r'[а-яА-Я]', result):
            print(f"[{message.date}] Ответ не на русском, повторный запрос")
            full_prompt += "\n\nПовторяю: пиши СТРОГО на русском языке, без английских слов!"
            response = ollama_client.chat(
                model='llama3:8b',
                messages=[{'role': 'user', 'content': full_prompt}]
            )
            result = response['message']['content']
            print(f"[{message.date}] Получен повторный ответ, длина: {len(result)} символов")

        # Сохраняем документацию в файл README.md
        doc_filename = "README.md"
        with open(doc_filename, "w", encoding="utf-8") as f:
            f.write(result)
        print(f"[{message.date}] Файл {doc_filename} сохранён")

        # Отправляем файл
        with open(doc_filename, "rb") as f:
            await message.answer_document(
                document=types.BufferedInputFile(f.read(), filename=doc_filename),
                caption="Вот README-документация для твоего проекта!"
            )
        print(f"[{message.date}] Файл {doc_filename} отправлен пользователю {message.from_user.id}")

        # Удаляем временный файл
        os.remove(doc_filename)
        print(f"[{message.date}] Временный файл {doc_filename} удалён")
    except Exception as e:
        print(f"[{message.date}] Ошибка подключения к Ollama: {str(e)}")
        await message.answer(f"Ошибка подключения к Ollama: {str(e)}")
    await state.clear()


async def main():
    print("[START] Бот запущен")
    await dp.start_polling(bot)


if __name__ == '__main__':
    import asyncio

    asyncio.run(main())