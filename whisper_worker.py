"""
Отдельный процесс для обработки видео с помощью Whisper
"""

import sys
import os
import tempfile
import warnings
import subprocess
from faster_whisper import WhisperModel

def process_video(file_path: str, language: str = None) -> list:
    """Обработка видео в отдельном процессе"""
    try:
        warnings.filterwarnings("ignore", category=UserWarning, module="numpy")
        
        model = WhisperModel("base", device="cpu", compute_type="int8")
        
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp_audio:
            temp_audio_path = temp_audio.name
        
        cmd = [
            "ffmpeg", "-y", "-i", file_path,
            "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
            temp_audio_path
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        segments, info = model.transcribe(
            temp_audio_path,
            language=language,
            vad_filter=True,
            word_timestamps=True
        )
        

        word_timings = []
        for seg in segments:
            if hasattr(seg, 'words') and seg.words:
                for word in seg.words:
                    word_timings.append([
                        round(word.start, 3),
                        round(word.end, 3),
                        word.word.strip()
                    ])
        
        try:
            os.remove(temp_audio_path)
        except OSError:
            pass
        
        return word_timings
        
    except Exception as e:
        print(f"Ошибка при обработке видео: {e}", flush=True)
        raise

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Использование: python whisper_worker.py <file_path> [language]")
        sys.exit(1)
    
    file_path = sys.argv[1]
    language = sys.argv[2] if len(sys.argv) > 2 else None
    
    try:
        result = process_video(file_path, language)
        import json
        print(json.dumps(result))
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
