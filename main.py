import asyncio
import os
import time
import uuid
import tempfile
import warnings
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import aiofiles
from fastapi import FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.responses import JSONResponse
from faster_whisper import WhisperModel
from pydantic import BaseModel

app = FastAPI(title="Whisper API", description="Simple HTTP API for speech recognition in videos")

# Конфигурация
MAX_FILE_SIZE = 500 * 1024 * 1024  # 500MB
MAX_QUEUE_SIZE = 40
RESULT_RETENTION_HOURS = 1

# Глобальные переменные для управления задачами
task_queue: List[str] = []
active_task: Optional[str] = None
task_results: Dict[str, Dict] = {}
task_status: Dict[str, str] = {}

whisper_model = None

class ProcessResponse(BaseModel):
    task_id: str
    status: str

class ResultResponse(BaseModel):
    status: str
    word_timings: Optional[List[List]] = None

@app.on_event("startup")
async def startup_event():
    """Инициализация при запуске приложения"""
    global whisper_model
    print("Загружаем модель Whisper...")
    warnings.filterwarnings("ignore", category=UserWarning, module="numpy")
    whisper_model = WhisperModel("base", device="cpu", compute_type="int8")
    print("Модель загружена успешно!")

@app.on_event("startup")
async def cleanup_scheduler():
    """Запуск фоновой задачи для очистки старых результатов"""
    asyncio.create_task(cleanup_old_results())

async def cleanup_old_results():
    """Фоновая задача для удаления старых результатов"""
    global active_task
    while True:
        try:
            current_time = datetime.now()
            tasks_to_remove = []
            
            for task_id, result_data in task_results.items():
                if current_time - result_data.get('created_at', current_time) > timedelta(hours=RESULT_RETENTION_HOURS):
                    tasks_to_remove.append(task_id)
            
            for task_id in tasks_to_remove:
                task_results.pop(task_id, None)
                task_status.pop(task_id, None)
                if task_id in task_queue:
                    task_queue.remove(task_id)
                if active_task == task_id:
                    active_task = None
                print(f"Удален старый результат для задачи {task_id}")
            
            await asyncio.sleep(300) 
        except Exception as e:
            print(f"Ошибка в cleanup_old_results: {e}")
            await asyncio.sleep(300)

def validate_file(file: UploadFile) -> None:
    """Валидация загружаемого файла"""
    if not file.filename:
        raise HTTPException(status_code=400, detail="Файл не загружен")
    
    file.file.seek(0, 2) 
    file_size = file.file.tell()
    file.file.seek(0)  
    
    if file_size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413, 
            detail=f"Файл слишком большой. Максимальный размер: {MAX_FILE_SIZE // (1024*1024)}MB"
        )

    allowed_extensions = {'.mp4', '.avi', '.mov', '.mkv', '.wmv', '.flv', '.webm', '.m4v'}
    file_extension = os.path.splitext(file.filename.lower())[1]
    if file_extension not in allowed_extensions:
        raise HTTPException(
            status_code=400, 
            detail=f"Неподдерживаемый формат файла. Разрешенные форматы: {', '.join(allowed_extensions)}"
        )

async def process_video_with_whisper(file_path: str, language: Optional[str] = None) -> List[List]:
    """Обработка видео с помощью Whisper"""
    temp_audio_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp_audio:
            temp_audio_path = temp_audio.name
        
        print(f"Извлекаем аудио из {file_path}...")
        import subprocess
        cmd = [
            "ffmpeg", "-y", "-i", file_path,
            "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
            temp_audio_path
        ]
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL
        )
        await process.wait()
        
        if process.returncode != 0:
            raise Exception(f"ffmpeg error (code {process.returncode})")
        
        print("Транскрибируем аудио с помощью Whisper...")
        import json
        
        cmd = ["python", "whisper_worker.py", temp_audio_path]
        if language:
            cmd.append(language)
        
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd="/app"
        )
        
        stdout, stderr = await process.communicate()
        
        if process.returncode != 0:
            raise Exception(f"Whisper worker error: {stderr.decode()}")
        
        # Парсим результат
        result_text = stdout.decode().strip()
        word_timings = json.loads(result_text)
        print(f"Найдено {len(word_timings)} слов с временными метками")
        return word_timings
        
    except Exception as e:
        print(f"Ошибка при обработке видео: {e}")
        raise HTTPException(status_code=500, detail="Ошибка при обработке видео")
    finally:
        if temp_audio_path and os.path.exists(temp_audio_path):
            try:
                os.remove(temp_audio_path)
            except OSError:
                pass

async def process_task(task_id: str, file_path: str, language: Optional[str]):
    """Обработка задачи в фоновом режиме"""
    global active_task
    try:
        task_status[task_id] = "processing"
        
        word_timings = await process_video_with_whisper(file_path, language)
        
        task_results[task_id] = {
            "word_timings": word_timings,
            "created_at": datetime.now()
        }
        task_status[task_id] = "completed"
        
        print(f"Задача {task_id} выполнена успешно")
        
    except Exception as e:
        print(f"Ошибка при выполнении задачи {task_id}: {e}")
        task_status[task_id] = "failed"
        task_results[task_id] = {
            "error": str(e),
            "created_at": datetime.now()
        }
    finally:
        try:
            if os.path.exists(file_path):
                os.remove(file_path)
        except Exception as e:
            print(f"Ошибка при удалении временного файла {file_path}: {e}")
        
        active_task = None
        
        if task_queue:
            next_task_id = task_queue.pop(0)
            active_task = next_task_id
            asyncio.create_task(process_task(next_task_id, task_results[next_task_id]["file_path"], task_results[next_task_id]["language"]))

@app.post("/process", response_model=ProcessResponse)
async def process_video(
    file: UploadFile = File(...),
    language: Optional[str] = Form(None)
):
    """Загрузка и постановка видео в очередь на обработку"""
    global active_task
    
    validate_file(file)
    
    if len(task_queue) >= MAX_QUEUE_SIZE:
        raise HTTPException(
            status_code=429, 
            detail=f"Очередь переполнена. Максимум {MAX_QUEUE_SIZE} задач"
        )
    
    task_id = str(uuid.uuid4())
    
    temp_dir = "/tmp/whisper_api"
    os.makedirs(temp_dir, exist_ok=True)
    file_path = os.path.join(temp_dir, f"{task_id}_{file.filename}")
    
    try:
        async with aiofiles.open(file_path, 'wb') as temp_file:
            content = await file.read()
            await temp_file.write(content)
    except Exception as e:
        raise HTTPException(status_code=500, detail="Ошибка при сохранении файла")
    
    task_results[task_id] = {
        "file_path": file_path,
        "language": language,
        "created_at": datetime.now()
    }
    task_status[task_id] = "queued"
    
    if active_task is None:
        active_task = task_id
        asyncio.create_task(process_task(task_id, file_path, language))
    else:
        task_queue.append(task_id)
    
    return ProcessResponse(task_id=task_id, status="queued")

@app.get("/result/{task_id}", response_model=ResultResponse)
async def get_result(task_id: str):
    """Получение результата обработки по ID задачи"""
    
    if task_id not in task_status:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    
    status = task_status[task_id]
    
    if status == "completed":
        if task_id in task_results and "word_timings" in task_results[task_id]:
            return ResultResponse(
                status="completed",
                word_timings=task_results[task_id]["word_timings"]
            )
        else:
            raise HTTPException(status_code=500, detail="Результат недоступен")
    
    elif status == "failed":
        error_msg = task_results.get(task_id, {}).get("error", "Неизвестная ошибка")
        raise HTTPException(status_code=500, detail=f"Ошибка обработки: {error_msg}")
    
    else:
        return ResultResponse(status=status)

@app.get("/health")
async def health_check():
    """Проверка состояния сервиса"""
    return {
        "status": "healthy",
        "active_task": active_task,
        "queue_size": len(task_queue),
        "total_tasks": len(task_status)
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
