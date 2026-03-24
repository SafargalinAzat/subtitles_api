# Subtitles API

Простой HTTP API для распознавания слов в видео с временными метками.

## Возможности

- Загрузка видеофайлов (до 500MB)
- Распознавание речи с помощью Faster-Whisper (оптимизированная версия)
- Модель large-v3 для максимальной точности
- Извлечение аудио из видео через ffmpeg
- VAD фильтр для улучшения качества
- Получение слов с временными метками
- Очередь задач (максимум 1 активная, до 10 в очереди)
- Автоматическая очистка результатов через 1 час

## API Endpoints

### POST /process
Загрузка и постановка видео в очередь на обработку.

**Параметры:**
- `file`: видеофайл (multipart/form-data)
- `language`: язык (опционально, например "ru", "en")

**Ответ:**
```json
{
    "task_id": "abc123",
    "status": "queued"
}
```

### GET /result/{task_id}
Получение результата обработки.

**Ответ (готово):**
```json
{
    "status": "completed",
    "word_timings": [
        [1.234, 1.456, "Привет"],
        [1.456, 1.678, "как"],
        [1.678, 1.890, "дела"]
    ]
}
```

**Ответ (в процессе):**
```json
{
    "status": "processing"
}
```

### GET /health
Проверка состояния сервиса.

## Примеры использования

### 1. Загрузка видео с помощью curl

```bash
# Загрузка видео на русском языке
curl -X POST "http://localhost:8000/process" \
  -F "file=@video.mp4" \
  -F "language=ru"

# Ответ:
# {"task_id":"c5981739-5580-4a0d-9d86-0435548f0800","status":"queued"}
```

### 2. Проверка статуса задачи

```bash
# Получение результата по task_id
curl "http://localhost:8000/result/c5981739-5580-4a0d-9d86-0435548f0800"

# Ответ (готово):
# {
#   "status": "completed",
#   "word_timings": [
#     [0.0, 0.3, "Морти,"],
#     [0.34, 0.44, "ты"],
#     [0.44, 0.64, "вообще"],
#     [0.64, 0.98, "понимаешь,"],
#     [1.04, 1.18, "зачем"]
#   ]
# }
```

### 3. Использование с Python

```python
import requests
import time

# Загрузка видео
with open('video.mp4', 'rb') as f:
    files = {'file': f}
    data = {'language': 'ru'}
    response = requests.post('http://localhost:8000/process', files=files, data=data)
    
task_id = response.json()['task_id']
print(f"Task ID: {task_id}")

# Ожидание завершения
while True:
    result = requests.get(f'http://localhost:8000/result/{task_id}')
    data = result.json()
    
    if data['status'] == 'completed':
        print("Обработка завершена!")
        for start, end, word in data['word_timings']:
            print(f"{start:.2f}s - {end:.2f}s: {word}")
        break
    elif data['status'] == 'failed':
        print("Ошибка обработки")
        break
    else:
        print("Обработка в процессе...")
        time.sleep(5)
```

### 4. Использование с JavaScript/Node.js

```javascript
const FormData = require('form-data');
const fs = require('fs');
const axios = require('axios');

async function processVideo(videoPath, language = 'ru') {
    // Загрузка видео
    const form = new FormData();
    form.append('file', fs.createReadStream(videoPath));
    form.append('language', language);
    
    const uploadResponse = await axios.post('http://localhost:8000/process', form, {
        headers: form.getHeaders()
    });
    
    const taskId = uploadResponse.data.task_id;
    console.log(`Task ID: ${taskId}`);
    
    // Ожидание завершения
    while (true) {
        const result = await axios.get(`http://localhost:8000/result/${taskId}`);
        const data = result.data;
        
        if (data.status === 'completed') {
            console.log('Обработка завершена!');
            data.word_timings.forEach(([start, end, word]) => {
                console.log(`${start.toFixed(2)}s - ${end.toFixed(2)}s: ${word}`);
            });
            break;
        } else if (data.status === 'failed') {
            console.log('Ошибка обработки');
            break;
        } else {
            console.log('Обработка в процессе...');
            await new Promise(resolve => setTimeout(resolve, 5000));
        }
    }
}

// Использование
processVideo('./video.mp4', 'ru');
```

### 5. Проверка состояния сервиса

```bash
curl http://localhost:8000/health

# Ответ:
# {
#   "status": "healthy",
#   "active_task": null,
#   "queue_size": 0,
#   "total_tasks": 0
# }
```

## Запуск

### С помощью Docker Compose (рекомендуется)

```bash
docker-compose up --build
```

### Локальный запуск

```bash
pip install -r requirements.txt
python main.py
```

## Поддерживаемые форматы

- MP4, AVI, MOV, MKV, WMV, FLV, WebM, M4V

## Ограничения

- Максимальный размер файла: 500MB
- Максимум 1 активная задача одновременно
- Очередь до 10 задач
- Результаты хранятся 1 час

## Коды ошибок

- 400: Файл не загружен или неподдерживаемый формат
- 413: Файл слишком большой
- 429: Очередь переполнена
- 500: Ошибка обработки
