import asyncio
import os
import shutil
import edge_tts

DEFAULT_VOICE = "vi-VN-NamMinhNeural"
DEFAULT_RATE_PERCENT = 20
MIN_RATE_PERCENT = -50
MAX_RATE_PERCENT = 100


def format_rate(rate_percent: int) -> str:
    """Chuẩn hóa tốc độ đọc cho edge_tts (ví dụ: +20%, -10%, +0%)."""
    clamped = max(MIN_RATE_PERCENT, min(MAX_RATE_PERCENT, int(rate_percent)))
    return f"+{clamped}%" if clamped >= 0 else f"{clamped}%"


async def generate_voice_internal(
    input_file: str = "tiengviet.txt",
    output_folder: str = "voiceover_pro",
    voice: str = DEFAULT_VOICE,
    rate_percent: int = DEFAULT_RATE_PERCENT,
    max_retries: int = 5,
    log_callback=None,
):
    """Sinh file MP3 cho từng dòng văn bản, giữ nguyên chỉ số 1-1 với danh sách câu."""
    rate_str = format_rate(rate_percent)

    # Dọn thư mục cũ để tránh sót file mp3 từ lần chạy trước bị lỗi
    if os.path.exists(output_folder):
        shutil.rmtree(output_folder)
    os.makedirs(output_folder, exist_ok=True)

    with open(input_file, "r", encoding="utf-8") as f:
        lines = [line.rstrip("\r\n").strip() for line in f.readlines()]

    total = len(lines)
    succeeded = 0
    failed_indices = []

    def emit(msg: str):
        if log_callback:
            log_callback(msg)
        else:
            print(msg)

    for i, text in enumerate(lines):
        idx = i + 1
        filename = os.path.join(output_folder, f"ms_cau_{idx}.mp3")

        if not text:
            emit(f"⚠️ Câu {idx} rỗng, tạo file trắng giữ đúng thứ tự.")
            with open(filename, "wb") as f:
                f.write(b"")
            failed_indices.append(idx)
            continue

        for attempt in range(max_retries):
            try:
                communicate = edge_tts.Communicate(text, voice, rate=rate_str)
                await communicate.save(filename)
                if os.path.exists(filename) and os.path.getsize(filename) > 0:
                    succeeded += 1
                    emit(f"✅ TTS câu {idx}/{total} thành công ({rate_str})")
                    break
            except Exception as e:
                emit(f"⚠️ TTS câu {idx} thử lại {attempt + 1}/{max_retries}: {e}")
                await asyncio.sleep(1)
        else:
            emit(f"❌ TTS thất bại hoàn toàn câu {idx}")
            with open(filename, "wb") as f:
                f.write(b"")
            failed_indices.append(idx)

    return {
        "total": total,
        "succeeded": succeeded,
        "failed_indices": failed_indices,
    }


def run_voice_generation(
    input_file: str = "tiengviet.txt",
    output_folder: str = "voiceover_pro",
    voice: str = DEFAULT_VOICE,
    rate_percent: int = DEFAULT_RATE_PERCENT,
    max_retries: int = 5,
    log_callback=None,
):
    """Chạy tạo giọng đọc đồng bộ từ worker thread."""
    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        return loop.run_until_complete(
            generate_voice_internal(
                input_file=input_file,
                output_folder=output_folder,
                voice=voice,
                rate_percent=rate_percent,
                max_retries=max_retries,
                log_callback=log_callback,
            )
        )
    finally:
        loop.close()
