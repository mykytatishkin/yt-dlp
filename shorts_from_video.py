import sys
import os
import json
import subprocess
import openai
import glob
import re
import shlex

# ---------- НАЛАШТУВАННЯ ----------
openai.api_key = os.getenv("OPENAI_API_KEY")  # або встав свій ключ сюди у лапках
# ---------- ОТРИМАННЯ АРГУМЕНТІВ ----------
if len(sys.argv) >= 3:
    links_file = sys.argv[1]
    id_yt_acc = sys.argv[2]
else:
    print("❌ Потрібно передати 2 параметри: links_file та id_yt_acc")
    exit(1)

base_dir = "/var/www/fastuser/data/www/aiyoutube.pbnbots.com/data/shorts_from_video"
os.makedirs(base_dir, exist_ok=True)

transcript_json = os.path.join(base_dir, f"transcript_{id_yt_acc}.json")
meta_json = os.path.join(base_dir, f"shorts_meta_{id_yt_acc}.json")
audio_path = os.path.join(base_dir, f"audio_{id_yt_acc}.wav")
video_path = os.path.join(base_dir, f"input_{id_yt_acc}.mp4")
output_folder = os.path.join(base_dir, f"shorts_{id_yt_acc}")
os.makedirs(output_folder, exist_ok=True)

model_gpt = "gpt-4o-mini"
MAX_SIZE = 25 * 1024 * 1024  # 25 МБ ліміт для whisper-1
# -------------------------------------

os.makedirs(output_folder, exist_ok=True)

# === 📜 БЛОК ДЛЯ ЗАВАНТАЖЕННЯ YOUTUBE ВІДЕО ===
# Перевіряємо, чи є файл із посиланнями
if not os.path.exists(links_file):
    print(f"❌ Не знайдено файл {links_file}")
    exit(1)

# Зчитуємо перше посилання
with open(links_file, "r", encoding="utf-8") as f:
    lines = [line.strip() for line in f if line.strip()]

if not lines:
    print("⚠️ Файл порожній — немає що завантажувати.")
    exit(0)

youtube_url = lines[0]
print(f"🎬 Завантажуємо відео з YouTube: {youtube_url}")

# Завантажуємо відео через yt-dlp
subprocess.run([
    "yt-dlp",
    "--cookies", "/var/www/fastuser/data/www/aiyoutube.pbnbots.com/yii/cookies.txt",
    "--extractor-args", "youtube:player_client=default",
    "-f", "bestvideo[height>=1080]+bestaudio/best",
    "--merge-output-format", "mp4",
    "-o", video_path,
    youtube_url
])

# Видаляємо перший рядок (щоб не повторювати)
#remaining = lines[1:]
#with open(links_file, "w", encoding="utf-8") as f:
#    f.write("\n".join(remaining) + ("\n" if remaining else ""))

print("✅ Відео завантажено та URL видалено зі списку.")

# 1️⃣ Витягуємо аудіо з відео
print("🎬 Витягуємо аудіо з відео...")
subprocess.run([
    "ffmpeg", "-y", "-i", video_path,
    "-vn", "-ac", "1", "-ar", "16000",
    "-acodec", "pcm_s16le", audio_path
], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# 2️⃣ Якщо аудіо >25 МБ — ділимо його на частини
if os.path.getsize(audio_path) > MAX_SIZE:
    print("📦 Аудіо завелике — розбиваємо на частини по 10 хв...")
    subprocess.run([
        "ffmpeg", "-i", audio_path, "-f", "segment",
        "-segment_time", "600", "-c", "copy", "part_%02d.wav"
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    audio_files = sorted(glob.glob("part_*.wav"))
else:
    audio_files = [audio_path]

# 3️⃣ Транскрибуємо всі частини
full_segments, all_text = [], []
for part in audio_files:
    print(f"🎧 Транскрибуємо {part} ...")
    resp = openai.audio.transcriptions.create(
        model="whisper-1",
        file=open(part, "rb"),
        response_format="verbose_json"
    )

    # 🧩 універсальна підтримка для старих/нових версій бібліотеки
    if hasattr(resp, "segments"):
        segments = resp.segments or []
    elif isinstance(resp, dict) and "segments" in resp:
        segments = resp["segments"]
    else:
        segments = []

    full_segments.extend(segments)

    # текст беремо або як s.text, або як s["text"] — залежно від формату
    for s in segments:
        if hasattr(s, "text"):
            all_text.append(s.text)
        elif isinstance(s, dict) and "text" in s:
            all_text.append(s["text"])


# 4️⃣ Зберігаємо транскрипцію
print("💾 Зберігаємо транскрипцію у transcript.json...")

# конвертуємо всі об’єкти TranscriptionSegment у словники
serializable_segments = []
for s in full_segments:
    if hasattr(s, "__dict__"):
        serializable_segments.append(s.__dict__)
    elif isinstance(s, dict):
        serializable_segments.append(s)
    else:
        try:
            serializable_segments.append(json.loads(str(s)))
        except Exception:
            serializable_segments.append({"text": str(s)})

with open(transcript_json, "w", encoding="utf-8") as f:
    json.dump(serializable_segments, f, ensure_ascii=False, indent=2)

full_text = "\n".join(all_text)
print(f"🧾 Транскрипція завершена. Текст довжиною: {len(full_text)} символів")


    
# 5️⃣ GPT-аналіз для пошуку цікавих моментів
print("🧠 Аналізуємо текст і шукаємо найцікавіші моменти...")
prompt = f"""
Ось транскрипція відео. Знайди 5 найцікавіших фрагментів тривалістю 10–20 секунд,
які містять кульмінацію, емоції, сміх або важливу інформацію.
Поверни українською мовою у форматі JSON масив:
[{{"start": "00:01:25", "end": "00:01:45", "summary": "опис сцени"}}, ...]
Текст:
{full_text[:18000]}
"""

gpt_response = openai.chat.completions.create(
    model=model_gpt,
    messages=[{"role": "user", "content": prompt}]
)

reply = gpt_response.choices[0].message.content.strip()

# 6️⃣ Парсимо таймкоди
import re
try:
    highlights = json.loads(reply)
except:
    json_text = re.search(r"\[.*\]", reply, re.S)
    highlights = json.loads(json_text.group(0)) if json_text else []

print(f"🔍 Знайдено {len(highlights)} фрагментів.")

print("📝 Генеруємо назви та коментарі для кожного фрагмента...")

meta_results = []
for i, h in enumerate(highlights, start=1):
    summary = h.get("summary", "")
    start = h.get("start", "")
    end = h.get("end", "")

    prompt_meta = f"""
    На основі короткого опису сцени:
    "{summary}"

    створи 2 тексти українською:
    1. Назву для YouTube Shorts (макс. 60 символів, яскраву, емоційну, без лапок, тематика квадроцикли/ATV)
    2. Короткий коментар (1–2 речення, щоб зацікавити глядача).
    Формат відповіді:
    {{
      "title": "...",
      "comment": "..."
    }}
    """

    gpt_meta = openai.chat.completions.create(
        model=model_gpt,
        messages=[{"role": "user", "content": prompt_meta}]
    )

    try:
        meta = json.loads(gpt_meta.choices[0].message.content.strip())
    except:
        meta = {"title": f"Short #{i}", "comment": summary[:80]}

    h["title"] = meta["title"]
    h["comment"] = meta["comment"]
    meta_results.append(h)

    print(f"🎬 {i}. {meta['title']}\n💬 {meta['comment']}\n")

# Зберігаємо метадані в окремий JSON
with open(meta_json, "w", encoding="utf-8") as f:
    json.dump(meta_results, f, ensure_ascii=False, indent=2)

# 7️⃣ Вирізаємо Shorts-фрагменти
import re
import shlex
import subprocess
import os

# --- helpers ---

def parse_ts(ts):
    """
    Приймає 'HH:MM:SS(.ms)' або число (секунди) та повертає float секунд.
    """
    if ts is None:
        return None
    if isinstance(ts, (int, float)):
        return float(ts)
    ts = str(ts).strip()
    if re.fullmatch(r"\d+(\.\d+)?", ts):
        return float(ts)
    parts = ts.split(":")
    parts = [float(p) for p in parts]
    if len(parts) == 3:
        h, m, s = parts
        return h*3600 + m*60 + s
    elif len(parts) == 2:
        m, s = parts
        return m*60 + s
    elif len(parts) == 1:
        return parts[0]
    return None

def sanitize_filename(text, maxlen=40):
    if not text:
        return ""
    text = text.strip().replace(" ", "_")
    text = re.sub(r"[^-\w\.]+", "", text, flags=re.U)
    return text[:maxlen] or ""

def ffprobe_duration(path):
    try:
        out = subprocess.check_output([
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=nokey=1:noprint_wrappers=1",
            path
        ], stderr=subprocess.STDOUT).decode().strip()
        return float(out)
    except Exception:
        return None

# --- main cut loop replacement ---

video_len = ffprobe_duration(video_path) or 10**9  # якщо не вдалось — "дуже довге"

min_len = 9.5     # мінімум ~10с
max_len = 22.0    # максимум ~20-22с

print(f"ℹ️ Довжина відео: ~{video_len:.2f} c")

created = 0
for i, h in enumerate(highlights, start=1):
    # підтримка dict та об’єктів із атрибутами
    start_val = getattr(h, "start", None) if not isinstance(h, dict) else h.get("start")
    end_val   = getattr(h, "end",   None) if not isinstance(h, dict) else h.get("end")
    summary   = getattr(h, "summary", None) if not isinstance(h, dict) else h.get("summary")

    start_sec = parse_ts(start_val)
    end_sec   = parse_ts(end_val)

    if start_sec is None or end_sec is None:
        print(f"⚠️ Пропускаю елемент #{i}: некоректні таймкоди start={start_val}, end={end_val}")
        continue

    # нормалізуємо межі
    if start_sec < 0: start_sec = 0.0
    if end_sec <= start_sec:
        end_sec = start_sec + min_len

    # обмежуємо тривалість
    duration = end_sec - start_sec
    if duration < min_len:
        end_sec = min(start_sec + min_len, video_len)
        duration = end_sec - start_sec
    if duration > max_len:
        end_sec = start_sec + max_len
        duration = max_len

    if start_sec >= video_len:
        print(f"⚠️ Пропуск #{i}: start {start_sec:.2f}s за межею відео ({video_len:.2f}s)")
        continue

    # === 7️⃣ Генерація двох відео для кожного фрагмента ===

    safe_title = sanitize_filename(summary)
    base_name = f"short_{i:02d}"

    # ================================
    # 1) ВЕРТИКАЛЬНИЙ ВАРІАНТ (1080×1920)
    # ================================
    out_file = os.path.join(output_folder, base_name + "_VERT.mp4")

    cmd_vertical = [
        "ffmpeg", "-y",
        "-ss", f"{start_sec:.3f}",
        "-i", video_path,
        "-t", f"{duration:.3f}",
        "-vf", (
            "scale=1080:1920:force_original_aspect_ratio=decrease,"
            "pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1"
        ),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-c:a", "aac", "-b:a", "128k",
        out_file
    ]

    proc_v = subprocess.run(cmd_vertical, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc_v.returncode != 0:
        print("❌ FFmpeg не створив вертикальне відео:")
        print(proc_v.stderr.decode(errors="ignore"))
    else:
        print(f"🎬 Вертикальне: {out_file}")


    # ================================
    # 2) ОРИГІНАЛЬНЕ ВІДЕО (без масштабування / кропу)
    # ================================
    original_file = os.path.join(output_folder, base_name + "_ORIG.mp4")

    cmd_original = [
        "ffmpeg", "-y",
        "-i", video_path,
        "-ss", f"{start_sec:.3f}",
        "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-c:a", "aac", "-b:a", "128k",
        original_file
    ]

    proc_o = subprocess.run(cmd_original, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    # Якщо copy не спрацює — перекодуємо
    if proc_o.returncode != 0 or not os.path.exists(original_file):
        print("⚠️ copy-мапа не вдалася, пробуємо перекодування...")

        cmd_original = [
            "ffmpeg", "-y",
            "-ss", f"{start_sec:.3f}",
            "-i", video_path,
            "-t", f"{duration:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-c:a", "aac", "-b:a", "128k",
            original_file
        ]
        subprocess.run(cmd_original, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        print(f"🎬 Оригінальне (перекодоване): {original_file}")
    else:
        print(f"🎬 Оригінальне (copy): {original_file}")


    # ================================
    # 3) ВЕРТИКАЛЬНЕ З РОЗМИТИМ ФОНОМ (1080×1920)
    # ================================
    vert_bg_file = os.path.join(output_folder, base_name + "_VERT_BG.mp4")

    cmd_vert_bg = [
        "ffmpeg", "-y",
        "-ss", f"{start_sec:.3f}",
        "-i", video_path,
        "-t", f"{duration:.3f}",
        "-filter_complex",
        (
            "[0:v]scale=4000:-1,boxblur=30:30[blur]; "
            "[blur]crop=1080:1920:(iw-1080)/2:(ih-1920)/2[bg]; "
            "[0:v]scale=1080:1920:force_original_aspect_ratio=decrease[fg]; "
            "[bg][fg]overlay=(W-w)/2:(H-h)/2"
        ),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        vert_bg_file
    ]

    proc_bg = subprocess.run(cmd_vert_bg, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    if proc_bg.returncode != 0 or not os.path.isfile(vert_bg_file):
        print("❌ FFmpeg не створив вертикальне відео з фоном:")
        print(proc_bg.stderr.decode(errors="ignore"))
    else:
        print(f"🎬 Вертикальне з фоном: {vert_bg_file}")

    # === 📸 Вибір обкладинки для цього Shorts ===

    thumb_dir = os.path.join(base_dir, f"thumbnails_{id_yt_acc}")
    os.makedirs(thumb_dir, exist_ok=True)

    # Беремо ОРИГІНАЛЬНЕ відео
    orig_video = os.path.join(output_folder, base_name + "_ORIG.mp4")

    if not os.path.exists(orig_video):
        print(f"❌ Оригінальне відео не знайдено: {orig_video}")
        continue

    # Витягуємо кадри з ОРИГІНАЛЬНОГО відео (1 кадр кожні 4 секунди)
    frames_tmp = os.path.join(thumb_dir, f"frames_{i:02d}")
    os.makedirs(frames_tmp, exist_ok=True)

    subprocess.run([
        "ffmpeg",
        "-i", orig_video,
        "-vf", "fps=1/4",
        os.path.join(frames_tmp, "frame_%04d.jpg")
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


    frames = sorted(glob.glob(os.path.join(frames_tmp, "frame_*.jpg")))
    if not frames:
        print("⚠️ Не вдалося витягти кадри для обкладинки.")
        continue

    import base64
    import shutil

    print(f"🔍 Аналізуємо {len(frames)} кадрів для вибору thumbnail...")

    best_frame = None
    best_score = -1

    for frame_path in frames:
        with open(frame_path, "rb") as img:
            b64 = base64.b64encode(img.read()).decode()

        resp = openai.chat.completions.create(
            model=model_gpt,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "Оціни цей кадр як можливу горизонтальну обкладинку для YouTube. "
                                    "Дай оцінку від 1 до 10. Відповідь строго JSON: {\"score\": число}"
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64}"}
                        }
                    ]
                }
            ]
        )

        try:
            score_data = json.loads(resp.choices[0].message.content)
            score = float(score_data.get("score", 0))
        except:
            score = 0

        print(f"📷 {os.path.basename(frame_path)} → score {score}")

        if score > best_score:
            best_score = score
            best_frame = frame_path


        # ---- Зберігаємо оригінальний горизонтальний thumbnail ----
        thumb_output = os.path.join(thumb_dir, f"short_{i:02d}_H.png")

        shutil.copy(best_frame, thumb_output)

        print(f"📸 Створено горизонтальний thumbnail: {thumb_output}")

        

print(f"🎉 Створено Shorts: {created} шт.  Папка: {output_folder}")
