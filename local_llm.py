import os
import re
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
import ollama
from dotenv import load_dotenv
import zipfile
import io
import mimetypes

load_dotenv()
BOT_TOKEN = os.getenv('BOT_TOKEN') or "8062158442:AAHPloEeEX59--xQmMjYNBDt8UMi226gbOI"
OLLAMA_HOST = os.getenv('OLLAMA_HOST') or "http://37.99.82.116:11434"

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN не указан в .env")
if not OLLAMA_HOST:
    raise ValueError("OLLAMA_HOST не указан в .env")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
ollama_client = ollama.Client(host=OLLAMA_HOST)

# Промпт для README
DEFAULT_PROMPT = (
    "Составь документацию для проекта в формате Markdown для файла README.md. "
    "Проект — Telegram-бот ReadmeGenBot для генерации документации проектов, таких как боты для загрузки видео и аудио с YouTube с использованием библиотек aiogram, yt-dlp, pytube, aiohttp и других. "
    "Игнорируй тестовые файлы (например, содержащие '_test' или из папки 'tests/'). "
    "Фокусируйся только на основных файлах проекта, описывающих функционал (например, main.py, app.py, config.py, requirements.txt). "
    "Если в проекте есть requirements.txt, извлеки зависимости и укажи их в разделе 'Установка зависимостей'. "
    "Обязательно включи следующие разделы:\n"
    "1. **О проекте**: опиши, что делает бот (генерация документации на основе ZIP-архива с кодом или загрузка видео/аудио с YouTube в формате MP4/M4A), его цели и функционал.\n"
    "2. **Установка зависимостей**: напиши команду `pip install -r requirements.txt`, если файл есть, и перечисли зависимости (например, aiogram, yt-dlp, ffmpeg-python). "
    "Укажи необходимость установки ffmpeg для обработки видео/аудио, если релевантно.\n"
    "3. **Запуск проекта**: напиши пошаговые инструкции: создание .env с BOT_TOKEN, запуск главного скрипта (например, `python main.py` или `python app.py`).\n"
    "4. **Структура проекта**: подробно опиши назначение основных файлов и папок (например, main.py — основной код бота, app.py — запуск бота, config.py — настройки, requirements.txt — зависимости).\n"
    "5. **Полезная информация**: добавь примеры использования (например, отправка ZIP-архива или URL видео в чат), ограничения (например, размер файла, необходимость ffmpeg), рекомендации.\n"
    "Пиши СТРОГО на русском языке, используя только кириллицу. "
    "Не используй английский язык, даже для технических терминов — переводи их на русский (например, 'функция' вместо 'function', 'библиотека' вместо 'library'). "
    "Анализируй код и requirements.txt для точного описания зависимостей и запуска."
)


class ProjectStates(StatesGroup):
    waiting_zip = State()
    waiting_generate = State()


# Inline-клавиатура для генерации README
generate_keyboard = InlineKeyboardMarkup(inline_keyboard=[
    [InlineKeyboardButton(text="📄 Сгенерировать README", callback_data="generate_readme")]
])


@dp.message(Command('start'))
async def start_handler(message: types.Message, state: FSMContext):
    print(f"[{message.date}] Получена команда /start от пользователя {message.from_user.id}")
    await message.answer(
        "👋 Привет! Я <b>ReadmeGenBot</b>! 🎉\n"
        "Я создам документацию для твоего проекта в формате README.md.\n"
        "Просто отправь ZIP-архив с проектом, и я подготовлю всё красиво! 📦\n"
        "<i>Тестовые файлы (с '_test' или в папке 'tests/') будут проигнорированы.</i>",
        parse_mode="HTML"
    )
    await state.set_state(ProjectStates.waiting_zip)


@dp.message(ProjectStates.waiting_zip, F.document.mime_type == 'application/zip')
async def zip_handler(message: types.Message, state: FSMContext):
    print(
        f"[{message.date}] Получен ZIP-файл от пользователя {message.from_user.id}, file_id: {message.document.file_id}")
    processing_message = await message.answer("⏳ Обрабатываю ZIP-архив...", parse_mode="HTML")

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
        await processing_message.edit_text(
            f"❌ Ошибка обработки ZIP-архива: {str(e)}",
            parse_mode="HTML"
        )
        return

    if not project_content:
        print(f"[{message.date}] В ZIP нет основных текстовых файлов для анализа. Пропущенные файлы: {skipped_files}")
        await processing_message.edit_text(
            f"❌ В ZIP-архиве нет основных текстовых файлов для анализа.\nПропущенные файлы: {', '.join(skipped_files)}",
            parse_mode="HTML"
        )
        return

    await state.update_data(project_content=project_content)
    await processing_message.edit_text(
        "✅ Файлы успешно обработаны! Нажми кнопку ниже, чтобы сгенерировать README.md.",
        parse_mode="HTML",
        reply_markup=generate_keyboard
    )
    await state.set_state(ProjectStates.waiting_generate)


@dp.callback_query(F.data == "generate_readme")
async def generate_handler(callback: types.CallbackQuery, state: FSMContext):
    print(f"[{callback.message.date}] Получена команда генерации README от пользователя {callback.from_user.id}")
    await callback.message.edit_text("⏳ Генерирую документацию...", parse_mode="HTML")

    data = await state.get_data()
    project_content = data['project_content']
    project_text = "\n\n".join([f"Файл: {name}\nСодержимое:\n{content}" for name, content in project_content.items()])
    print(f"[{callback.message.date}] Подготовлен текст проекта, длина: {len(project_text)} символов")
    full_prompt = f"{DEFAULT_PROMPT}\n\nПроект:\n{project_text}"
    print(f"[{callback.message.date}] Полный промпт для Ollama: {full_prompt[:500]}... (обрезано для лога)")

    try:
        print(f"[{callback.message.date}] Отправка запроса к Ollama на {OLLAMA_HOST}")
        response = ollama_client.chat(
            model='llama3:8b',
            messages=[{'role': 'user', 'content': full_prompt}]
        )
        result = response['message']['content']
        print(f"[{callback.message.date}] Получен ответ от Ollama, длина: {len(result)} символов")

        # Проверка на кириллицу
        if not re.search(r'[а-яА-Я]', result):
            print(f"[{callback.message.date}] Ответ не на русском, повторный запрос")
            full_prompt += "\n\nПовторяю: пиши СТРОГО на русском языке, без английских слов!"
            response = ollama_client.chat(
                model='llama3:8b',
                messages=[{'role': 'user', 'content': full_prompt}]
            )
            result = response['message']['content']
            print(f"[{callback.message.date}] Получен повторный ответ, длина: {len(result)} символов")

        # Сохраняем документацию в файл README.md
        doc_filename = "README.md"
        with open(doc_filename, "w", encoding="utf-8") as f:
            f.write(result)
        print(f"[{callback.message.date}] Файл {doc_filename} сохранён")

        # Отправляем файл
        with open(doc_filename, "rb") as f:
            await callback.message.edit_text(
                "✅ Документация готова! Отправляю README.md...",
                parse_mode="HTML"
            )
            await callback.message.answer_document(
                document=types.BufferedInputFile(f.read(), filename=doc_filename),
                caption="🎉 Вот твоя README-документация! 📄",
                parse_mode="HTML"
            )
        print(f"[{callback.message.date}] Файл {doc_filename} отправлен пользователю {callback.from_user.id}")

        # Удаляем временный файл
        os.remove(doc_filename)
        print(f"[{callback.message.date}] Временный файл {doc_filename} удалён")
    except Exception as e:
        print(f"[{callback.message.date}] Ошибка подключения к Ollama: {str(e)}")
        await callback.message.edit_text(
            f"❌ Ошибка генерации документации: {str(e)}",
            parse_mode="HTML"
        )
    await state.clear()


async def main():
    print("[START] Бот запущен")
    await dp.start_polling(bot)


if __name__ == '__main__':
    import asyncio

    asyncio.run(main())