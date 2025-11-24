# Автоматическое обновление YouTube Cookies

Этот скрипт автоматически получает YouTube cookies из браузера и сохраняет их в формате, необходимом для `yt-dlp`.

## Установка

### Вариант 1: browser-cookie3 (рекомендуется - самый быстрый)

```bash
pip install browser-cookie3
```

### Вариант 2: Playwright

```bash
pip install playwright
playwright install chromium
```

### Вариант 3: Selenium

```bash
pip install selenium
# Также нужен ChromeDriver или GeckoDriver
```

## Использование

### Ручной запуск

```bash
python3 update_youtube_cookies.py
```

### Автоматический запуск каждый день через cron

1. Откройте crontab:
```bash
crontab -e
```

2. Добавьте строку для запуска каждый день в 3:00 утра:
```bash
0 3 * * * /usr/bin/python3 /Users/mykytatishkin/Documents/GitHub/yt-dlp/update_youtube_cookies.py >> /var/log/youtube_cookies_update.log 2>&1
```

Или если на сервере (судя по пути в скрипте):
```bash
0 3 * * * /usr/bin/python3 /var/www/fastuser/data/www/aiyoutube.pbnbots.com/scripts/update_youtube_cookies.py >> /var/log/youtube_cookies_update.log 2>&1
```

3. Сохраните и выйдите из редактора.

### Альтернатива: systemd timer (для Linux серверов)

Создайте файл `/etc/systemd/system/youtube-cookies-update.service`:

```ini
[Unit]
Description=Update YouTube Cookies
After=network.target

[Service]
Type=oneshot
User=www-data
ExecStart=/usr/bin/python3 /var/www/fastuser/data/www/aiyoutube.pbnbots.com/scripts/update_youtube_cookies.py
```

И файл `/etc/systemd/system/youtube-cookies-update.timer`:

```ini
[Unit]
Description=Update YouTube Cookies Daily
Requires=youtube-cookies-update.service

[Timer]
OnCalendar=daily
OnCalendar=03:00
Persistent=true

[Install]
WantedBy=timers.target
```

Затем активируйте:
```bash
sudo systemctl enable youtube-cookies-update.timer
sudo systemctl start youtube-cookies-update.timer
```

## Как это работает

Скрипт пробует три метода получения cookies:

1. **browser-cookie3** - читает cookies напрямую из базы данных браузера (Chrome, Firefox, Safari, Edge, Opera)
2. **Playwright** - автоматизирует браузер для получения cookies
3. **Selenium** - классический метод автоматизации браузера

Скрипт автоматически выберет первый доступный метод.

## Важные замечания

1. **Вы должны быть залогинены в YouTube** в браузере, из которого читаются cookies
2. **Путь к cookies** настраивается в переменной `COOKIES_PATH` в начале скрипта
3. **Права доступа**: убедитесь, что скрипт имеет права на запись в директорию с cookies
4. **Безопасность**: cookies содержат ваши учетные данные, храните скрипт в безопасном месте

## Проверка работы

После запуска проверьте файл cookies:
```bash
cat /var/www/fastuser/data/www/aiyoutube.pbnbots.com/yii/cookies.txt
```

Должны быть строки вида:
```
# Netscape HTTP Cookie File
.youtube.com	TRUE	/	TRUE	1735689600	VISITOR_INFO1_LIVE	...
```

## Устранение проблем

### Cookies не найдены
- Убедитесь, что вы залогинены в YouTube в браузере
- Попробуйте открыть YouTube вручную и залогиниться
- Проверьте, что браузер не в режиме инкогнито

### Ошибка доступа к базе данных браузера
- На macOS может потребоваться разрешение на доступ к файлам браузера
- На Linux убедитесь, что у пользователя есть доступ к `~/.config/google-chrome/` или аналогичным директориям

### Selenium/Playwright не работает
- Убедитесь, что установлены драйверы браузера
- Для Playwright: `playwright install chromium`
- Для Selenium: установите ChromeDriver или GeckoDriver

