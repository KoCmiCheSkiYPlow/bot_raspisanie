import asyncio
import aiohttp
import time
import io
import textwrap
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont
from pilmoji import Pilmoji
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, BufferedInputFile, InputMediaPhoto
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramBadRequest
import re
import datetime

# ==========================================
# НАСТРОЙКИ БОТА
# ==========================================
# Вставь сюда токен, который выдал @BotFather
BOT_TOKEN = "8965365430:AAFWiMusIRORfVvDqRw3gSsw771nXA94NHw"

# Твои данные по умолчанию (группа 6201, подгруппа 2)
MY_GROUP_ID = "531023227" 
MY_SUBGROUP = 2

# ID преподавателей для быстрого поиска
TEACHERS = {
    "novikov": {"name": "Новиков А.О. (Электроника и схемотехника)", "id": "60876001"},
    "chigarina": {"name": "Чуркина Е.И. (Базы данных)", "id": "61449001"},
    "tsareva": {"name": "Царёва А.В. (Иностранный язык)", "id": "449411001"},
    "fedotov": {"name": "Федотов А.В. (Основы военной подготовки)", "id": "1604773098"},
    "ivkina": {"name": "Ивкина М.В. (Иностранный язык)", "id": "65034001"},
    "bezglasny": {"name": "Безгласный С.П. (Теория вероятностей и случайных процессов)", "id": "99494897"},
    "yakutkina": {"name": "Якуткина Г.Н. (Теория вероятностей и случайных процессов)", "id": "131088129"},
    "ledkova": {"name": "Ледкова Т.А. (Вычислительная математика)", "id": "264945621"},
    "muravieva": {"name": "Муравьева Е.В. (Теория формальных языков и грамматик)", "id": "64166001"},
    "zabolotnov": {"name": "Заболотнов Ю.М. (Вычислительная математика)", "id": "66449001"},
    "litvinov": {"name": "Литвинов В.Г. (Теория формальных языков и грамматик)", "id": "291489289"}
}

DAYS_OF_WEEK = {
    1: "Понедельник", 2: "Вторник", 3: "Среда",
    4: "Четверг", 5: "Пятница", 6: "Суббота"
}

# ==========================================
# КЭШИРОВАНИЕ РАСПИСАНИЯ
# ==========================================
SCHEDULE_CACHE = {}
CACHE_TTL = 7200  # 2 часа в секундах

# ==========================================
# ЛОГИКА ПАРСИНГА САЙТА
# ==========================================
async def fetch_schedule(target_id, is_staff=False, week=None):
    """
    Скачивает и парсит расписание по ID преподавателя или группы.
    Возвращает: schedule, week_text, dates, week_num
    """
    param = "staffId" if is_staff else "groupId"
    url = f"https://ssau.ru/rasp?{param}={target_id}"
    if week is not None:
        url += f"&selectedWeek={week}"
        
    cache_key = url
    current_time = time.time()
    
    # Проверяем кэш
    if cache_key in SCHEDULE_CACHE:
        cached_data, timestamp = SCHEDULE_CACHE[cache_key]
        if current_time - timestamp < CACHE_TTL:
            return cached_data
            
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            html_text = await response.text()
            
    soup = BeautifulSoup(html_text, 'html.parser')
    
    schedule = {i: [] for i in range(1, 7)}
    items_container = soup.find('div', class_='schedule__items')
    
    week_tag = soup.find('span', class_='week-nav-current_week')
    week_text = week_tag.text.strip() if week_tag else "Текущая неделя"
    
    week_num_match = re.search(r'\d+', week_text)
    week_num = int(week_num_match.group()) if week_num_match else None
    
    dates = {}
    
    if not items_container:
        return schedule, week_text, dates, week_num
        
    divs = items_container.find_all('div', recursive=False)
    for i in range(1, min(7, len(divs))):
        dates[i] = divs[i].text.strip().replace("\n", " ")
        
    row_divs = divs[7:] # Пропускаем первые 7 элементов (это заголовки дней недели)
    
    # Идем шагом в 7 элементов (1 блок времени + 6 дней недели)
    for i in range(0, len(row_divs), 7):
        chunk = row_divs[i:i+7]
        if len(chunk) < 7:
            break
            
        # Достаем время
        lesson_num = (i // 7) + 1
        time_divs = chunk[0].find_all('div', class_='schedule__time-item')
        time_str = " - ".join([t.text.strip() for t in time_divs]) if time_divs else "Неизвестное время"
        time_str = f"{time_str} ({lesson_num} пара)"
        
        # Достаем пары по дням недели
        for day_idx in range(1, 7):
            cell = chunk[day_idx]
            lesson_divs = cell.find_all('div', class_='schedule__lesson')
            
            if lesson_divs:
                types = []
                disciplines = []
                places = []
                groups_texts = []
                
                for lesson_div in lesson_divs:
                    type_chip = lesson_div.find('div', class_='schedule__lesson-type-chip')
                    disc_div = lesson_div.find('div', class_='schedule__discipline')
                    place_div = lesson_div.find('div', class_='schedule__place')
                    groups = [g.text.strip() for g in lesson_div.find_all('a', class_='schedule__group')]
                    
                    # Проверяем подгруппы
                    subgroup_div = lesson_div.find('div', class_='schedule__groups')
                    subg_text = ""
                    if subgroup_div and "Подгруппы" in subgroup_div.text:
                        match = re.search(r'Подгруппы:\s*(\d+)', subgroup_div.text)
                        if match:
                            subg_text = f"[{match.group(1)}п] "
                            
                    # Достаем преподавателя (для расписания группы)
                    teacher_a = lesson_div.find('a', href=re.compile(r'staffId='))
                    teacher_name = f" ({teacher_a.text.strip()})" if teacher_a else ""
                    
                    disc_text = (disc_div.text.strip() if disc_div else "")
                    if subg_text or teacher_name:
                        disc_text = f"{subg_text}{disc_text}{teacher_name}"
                        
                    types.append(type_chip.text.strip() if type_chip else "")
                    disciplines.append(disc_text)
                    places.append(place_div.text.strip() if place_div else "")
                    groups_texts.append(" ".join(groups))
                
                schedule[day_idx].append({
                    'time': time_str,
                    'type': " / ".join(list(dict.fromkeys(types))),
                    'discipline': "\n".join(disciplines),
                    'place': " / ".join(list(dict.fromkeys(places))),
                    'groups_text': "\n".join(filter(None, groups_texts))
                })
            else:
                schedule[day_idx].append(None) # Пустая пара
                
    result = (schedule, week_text, dates, week_num)
    SCHEDULE_CACHE[cache_key] = (result, current_time)
    
    return result

# ==========================================
# ГЕНЕРАЦИЯ КАРТИНКИ
# ==========================================
def render_compare_image(t_schedule, m_schedule, teacher_name, week_text, dates):
    """Отрисовывает расписание преподавателя и группы в две колонки."""
    def load_font(names, size):
        for name in names:
            try:
                return ImageFont.truetype(name, size)
            except IOError:
                continue
        return ImageFont.load_default()

    SCALE = 2
    
    font = load_font([
        "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf", "arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/ttf-dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        "/usr/share/fonts/truetype/ubuntu/Ubuntu-R.ttf"
    ], 16 * SCALE)
    
    font_bold = load_font([
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf", "arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf"
    ], 18 * SCALE)
    
    font_title = load_font([
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf", "arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf"
    ], 26 * SCALE)

    header_h = 100 * SCALE
    day_h = 50 * SCALE
    lesson_h = 120 * SCALE
    
    today_str = datetime.datetime.now().strftime("%d.%m.%Y")
    
    # Считаем высоту
    total_height = header_h
    has_lessons = False
    max_lessons_by_day = {}
    
    for day in range(1, 7):
        t_day = t_schedule.get(day, [])
        m_day = m_schedule.get(day, [])
        
        # Если у преподавателя вообще нет пар, игнорируем этот день
        if not any(les is not None for les in t_day):
            max_lessons_by_day[day] = []
            continue
            
        t_max = max((i for i, les in enumerate(t_day) if les is not None), default=-1)
        m_max = max((i for i, les in enumerate(m_day) if les is not None), default=-1)
        
        max_lessons = max(t_max, m_max) + 1
        
        valid_indices = []
        for i in range(max_lessons):
            t_les = t_day[i] if i < len(t_day) else None
            m_les = m_day[i] if i < len(m_day) else None
            if t_les is not None or m_les is not None:
                valid_indices.append(i)
                
        max_lessons_by_day[day] = valid_indices
        
        if valid_indices:
            total_height += day_h + len(valid_indices) * lesson_h
            has_lessons = True
            
    if not has_lessons:
        total_height += 100 * SCALE
    
    total_height += 20 * SCALE
    width = 1200 * SCALE
    col_w = (width - 60 * SCALE) // 2
    
    img = Image.new('RGB', (width, total_height), color="#1E1E2E")
    draw = ImageDraw.Draw(img)
    
    with Pilmoji(img) as pilmoji:
        date_range = f" ({dates[1].split()[-1]} - {dates[6].split()[-1]})" if 1 in dates and 6 in dates else ""
        pilmoji.text((20 * SCALE, 20 * SCALE), f"🗓 {teacher_name} vs Группа 6201 | {week_text}{date_range}", font=font_title, fill="#A6E3A1")
        
        # Заголовки колонок
        pilmoji.text((20 * SCALE, 60 * SCALE), f"👨‍🏫 {teacher_name}", font=font_bold, fill="#F38BA8")
        pilmoji.text(((20 * SCALE) + col_w + (20 * SCALE), 60 * SCALE), "🎓 Группа 6201", font=font_bold, fill="#89B4FA")
        
        if not has_lessons:
            pilmoji.text((20 * SCALE, header_h + 20 * SCALE), "Нет пар на этой неделе", font=font_title, fill="#A6ADC8")
            
        y = header_h
        for day in range(1, 7):
            valid_indices = max_lessons_by_day.get(day, [])
            
            if not valid_indices:
                continue
                
            t_day = t_schedule.get(day, [])
            m_day = m_schedule.get(day, [])
                
            is_today = (today_str in dates.get(day, ""))
            
            if is_today:
                pilmoji.text((20 * SCALE, y), DAYS_OF_WEEK[day] + " (Сегодня)", font=font_bold, fill="#A6E3A1")
            else:
                pilmoji.text((20 * SCALE, y), DAYS_OF_WEEK[day], font=font_bold, fill="#F9E2AF")
            y += day_h
            
            for i in valid_indices:
                t_les = t_day[i] if i < len(t_day) else None
                m_les = m_day[i] if i < len(m_day) else None
                
                is_match = False
                if t_les and "6201-090301D" in t_les.get('groups_text', ''):
                    is_match = True

                if is_match:
                    outline_color = "#F38BA8"
                    outline_width = 3
                elif is_today:
                    outline_color = "#A6E3A1"
                    outline_width = 2
                else:
                    outline_color = None
                    outline_width = 0
                
                # Левая колонка (Преподаватель)
                x_left = 20 * SCALE
                if t_les:
                    if outline_color:
                        draw.rounded_rectangle([(x_left, y), (x_left+col_w, y+lesson_h-(10*SCALE))], radius=10*SCALE, fill="#313244", outline=outline_color, width=outline_width*SCALE)
                    else:
                        draw.rounded_rectangle([(x_left, y), (x_left+col_w, y+lesson_h-(10*SCALE))], radius=10*SCALE, fill="#313244")
                    pilmoji.text((x_left+(20*SCALE), y+(10*SCALE)), f"⏰ {t_les['time']}", font=font_bold, fill="#89B4FA")
                    pilmoji.text((x_left+(260*SCALE), y+(10*SCALE)), f"📍 {t_les['place']} | {t_les['type']}", font=font_bold, fill="#CDD6F4")
                    g_text_raw = t_les['groups_text'][:150] + "..." if len(t_les['groups_text']) > 150 else t_les['groups_text']
                    g_text = "\n".join([textwrap.fill(line, width=55) for line in g_text_raw.split('\n')])
                    pilmoji.text((x_left+(20*SCALE), y+(40*SCALE)), f"👥 {g_text}", font=font, fill="#A6ADC8")
                else:
                    empty_outline = outline_color if outline_color else "#313244"
                    draw.rounded_rectangle([(x_left, y), (x_left+col_w, y+lesson_h-(10*SCALE))], radius=10*SCALE, fill="#181825", outline=empty_outline, width=(outline_width if outline_width else 2)*SCALE)
                    pilmoji.text((x_left+(20*SCALE), y+(25*SCALE)), "Окно (нет пары)", font=font, fill="#585B70")
                
                # Правая колонка (Группа)
                x_right = (20 * SCALE) + col_w + (20 * SCALE)
                if m_les:
                    if outline_color:
                        draw.rounded_rectangle([(x_right, y), (x_right+col_w, y+lesson_h-(10*SCALE))], radius=10*SCALE, fill="#313244", outline=outline_color, width=outline_width*SCALE)
                    else:
                        draw.rounded_rectangle([(x_right, y), (x_right+col_w, y+lesson_h-(10*SCALE))], radius=10*SCALE, fill="#313244")
                    pilmoji.text((x_right+(20*SCALE), y+(10*SCALE)), f"⏰ {m_les['time']}", font=font_bold, fill="#89B4FA")
                    pilmoji.text((x_right+(260*SCALE), y+(10*SCALE)), f"📍 {m_les['place']} | {m_les['type']}", font=font_bold, fill="#CDD6F4")
                    d_text_raw = m_les['discipline'][:150] + "..." if len(m_les['discipline']) > 150 else m_les['discipline']
                    d_text = "\n".join([textwrap.fill(line, width=55) for line in d_text_raw.split('\n')])
                    pilmoji.text((x_right+(20*SCALE), y+(40*SCALE)), f"📚 {d_text}", font=font, fill="#A6ADC8")
                else:
                    empty_outline = outline_color if outline_color else "#313244"
                    draw.rounded_rectangle([(x_right, y), (x_right+col_w, y+lesson_h-(10*SCALE))], radius=10*SCALE, fill="#181825", outline=empty_outline, width=(outline_width if outline_width else 2)*SCALE)
                    pilmoji.text((x_right+(20*SCALE), y+(25*SCALE)), "Окно (нет пары)", font=font, fill="#585B70")
                
                y += lesson_h
                
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer

# ==========================================
# ИНТЕРФЕЙС БОТА (AIOGRAM)
# ==========================================
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher()

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    buttons = []
    for key, data in TEACHERS.items():
        buttons.append([InlineKeyboardButton(text=f"👨‍🏫 {data['name']}", callback_data=f"comp_{key}_none")])
    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
    
    await message.answer(
        "Привет! Я бот для работы с расписанием 🎓\n"
        "Выбери преподавателя, чтобы сравнить расписание:",
        reply_markup=keyboard
    )

@dp.callback_query(lambda c: c.data == "start_menu")
async def process_start_menu(callback_query: types.CallbackQuery):
    buttons = []
    for key, data in TEACHERS.items():
        buttons.append([InlineKeyboardButton(text=f"👨‍🏫 {data['name']}", callback_data=f"comp_{key}_none")])
    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
    
    # Удаляем картинку и отправляем текстовое меню
    await callback_query.message.delete()
    await bot.send_message(
        callback_query.message.chat.id,
        "Выбери преподавателя, чтобы сравнить расписание:",
        reply_markup=keyboard
    )

@dp.callback_query(lambda c: c.data.startswith("comp_"))
async def process_compare_schedule(callback_query: types.CallbackQuery):
    parts = callback_query.data.split("_")
    teacher_key = parts[1]
    week_str = parts[2]
    
    teacher_data = TEACHERS.get(teacher_key)
    if not teacher_data:
        await callback_query.answer("Преподаватель не найден!")
        return
        
    target_teacher = teacher_data["name"]
    staff_id = teacher_data["id"]
    
    week_param = None if week_str == "none" else int(week_str)
    
    loading_msg = None
    if week_str == "none":
        await callback_query.answer("Загружаю расписание... ⏳")
        loading_msg = await bot.send_message(
            callback_query.message.chat.id,
            f"⚖️ Скачиваю расписание <b>{target_teacher}</b> и <b>Группы 6201</b>..."
        )
    else:
        # Для пагинации просто даем ответ, чтобы убрать часики на кнопке
        await callback_query.answer("Обновляю расписание... ⏳")
    
    # Скачиваем два расписания (асинхронно из кэша или с сайта)
    teacher_schedule, week_text, dates, current_week_num = await fetch_schedule(staff_id, is_staff=True, week=week_param)
    my_schedule, _, _, _ = await fetch_schedule(MY_GROUP_ID, is_staff=False, week=week_param)
    
    # Генерируем картинку
    image_buffer = await asyncio.to_thread(render_compare_image, teacher_schedule, my_schedule, target_teacher, week_text, dates)
    photo = BufferedInputFile(image_buffer.read(), filename="compare.png")
    
    # Создаем навигационную клавиатуру
    if current_week_num is None:
        current_week_num = 39 # fallback
        
    prev_w = current_week_num - 1
    next_w = current_week_num + 1
    
    nav_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⬅️ Пред.", callback_data=f"comp_{teacher_key}_{prev_w}"),
            InlineKeyboardButton(text="🔄 Обновить", callback_data=f"comp_{teacher_key}_{current_week_num}"),
            InlineKeyboardButton(text="След. ➡️", callback_data=f"comp_{teacher_key}_{next_w}")
        ],
        [InlineKeyboardButton(text="🏠 На главную", callback_data="start_menu")]
    ])
    
    if week_str == "none":
        # Если это первый запрос с главного меню, отправляем новую картинку и удаляем сообщение загрузки
        if loading_msg:
            await loading_msg.delete()
        await bot.send_photo(
            chat_id=callback_query.message.chat.id,
            photo=photo,
            caption=f"✅ <b>Сравнение расписания: {target_teacher} и Группа 6201</b>",
            reply_markup=nav_keyboard
        )
    else:
        # Если это пагинация, редактируем текущую медиа-сообщение
        try:
            media = InputMediaPhoto(type='photo', media=photo, caption=f"✅ <b>Сравнение расписания: {target_teacher} и Группа 6201</b>", parse_mode="HTML")
            await callback_query.message.edit_media(media=media, reply_markup=nav_keyboard)
        except TelegramBadRequest as e:
            if "message is not modified" in str(e):
                pass
            else:
                raise

# Запуск бота
async def main():
    print("Удаление вебхука (если он был)...")
    await bot.delete_webhook(drop_pending_updates=True)
    print("Бот успешно запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())