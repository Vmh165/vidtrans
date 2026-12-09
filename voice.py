import asyncio
import os
import edge_tts
from moviepy.audio.io.AudioFileClip import AudioFileClip

import pipeline_state

DEFAULT_VOICE = "vi-VN-NamMinhNeural"
DEFAULT_RATE_PERCENT = 20
MIN_RATE_PERCENT = -50
MAX_RATE_PERCENT = 100


def format_rate(rate_percent: int) -> str:
    """Chuẩn hóa tốc độ đọc cho edge_tts (ví dụ: +20%, -10%, +0%)."""
    clamped = max(MIN_RATE_PERCENT, min(MAX_RATE_PERCENT, int(rate_percent)))
    return f"+{clamped}%" if clamped >= 0 else f"{clamped}%"


def validate_mp3_file(file_path: str, audio_clip_cls=None) -> tuple[bool, float, str]:
    """Kiểm tra file MP3 tồn tại, có dung lượng, giải mã được và có thời lượng hợp lệ."""
    if not file_path or not os.path.exists(file_path):
        return False, 0.0, "File không tồn tại"
    if os.path.getsize(file_path) <= 0:
        return False, 0.0, "File rỗng (0 byte)"

    clip_cls = audio_clip_cls or AudioFileClip
    clip = None
    try:
        clip = clip_cls(file_path)
        duration = float(getattr(clip, "duration", 0.0) or 0.0)
        if duration <= 0.0:
            return False, 0.0, "Thời lượng âm thanh <= 0s"
        clip.get_frame(0)
        return True, duration, ""
    except Exception as exc:
        return False, 0.0, f"Không giải mã được MP3: {exc}"
    finally:
        if clip is not None:
            try:
                clip.close()
            except Exception:
                pass


async def generate_voice_internal(
    input_file: str = "tiengviet.txt",
    output_folder: str = "voiceover_pro",
    voice: str = DEFAULT_VOICE,
    rate_percent: int = DEFAULT_RATE_PERCENT,
    max_retries: int = 5,
    skip_existing: bool = True,
    state: dict = None,
    save_state_callback=None,
    log_callback=None,
):
    """Sinh file MP3 cho từng dòng văn bản, chỉ giữ file cũ nếu khớp fingerprint."""
    rate_str = format_rate(rate_percent)
    os.makedirs(output_folder, exist_ok=True)

    if state is not None and isinstance(state.get("segments"), list):
        lines = [str(seg.get("translated", "")).strip() for seg in state["segments"]]
    else:
        with open(input_file, "r", encoding="utf-8") as f:
            lines = [line.rstrip("\r\n").strip() for line in f.readlines()]

    total = len(lines)
    succeeded = 0
    skipped_existing = 0
    failed_indices = []

    def emit(msg: str):
        if log_callback:
            log_callback(msg)
        else:
            print(msg)

    for i, text in enumerate(lines):
        idx = i + 1
        filename = os.path.join(output_folder, f"ms_cau_{idx}.mp3")
        seg_state = state["segments"][i] if (state and i < len(state.get("segments", []))) else None
        expected_fp = pipeline_state.compute_tts_fingerprint(text, voice, rate_percent)

        if not text:
            emit(f"❌ Câu {idx} rỗng, không thể tạo giọng đọc.")
            if seg_state is not None:
                seg_state["tts_status"] = "failed"
                seg_state["tts_fingerprint"] = ""
                seg_state["tts_error"] = "Văn bản dịch rỗng"
                seg_state["audio_duration"] = 0.0
                if save_state_callback:
                    save_state_callback()
            failed_indices.append(idx)
            continue

        # Chỉ giữ lại MP3 cũ khi cả file hợp lệ lẫn fingerprint (nội dung + giọng + tốc độ) đều khớp
        can_skip = False
        if skip_existing and os.path.exists(filename):
            if seg_state is not None:
                fp_match = (
                    seg_state.get("tts_status") == "ok"
                    and seg_state.get("tts_fingerprint") == expected_fp
                )
            else:
                fp_match = True

            if fp_match:
                is_valid, dur, _ = validate_mp3_file(filename)
                if is_valid:
                    can_skip = True
                    succeeded += 1
                    skipped_existing += 1
                    if seg_state is not None:
                        seg_state["tts_status"] = "ok"
                        seg_state["tts_fingerprint"] = expected_fp
                        seg_state["tts_error"] = ""
                        seg_state["audio_path"] = filename
                        seg_state["audio_duration"] = dur
                        if save_state_callback:
                            save_state_callback()
                    emit(f"⏭️ Giữ nguyên TTS câu {idx}/{total} khớp fingerprint ({dur:.2f}s)")
            elif seg_state is not None:
                emit(f"🔄 Câu {idx} đã thay đổi nội dung hoặc tốc độ, tạo lại MP3 mới...")

        if can_skip:
            continue

        last_err = ""
        for attempt in range(max_retries):
            try:
                communicate = edge_tts.Communicate(text, voice, rate=rate_str)
                await communicate.save(filename)
                is_valid, dur, err_msg = validate_mp3_file(filename)
                if is_valid:
                    succeeded += 1
                    if seg_state is not None:
                        seg_state["tts_status"] = "ok"
                        seg_state["tts_fingerprint"] = expected_fp
                        seg_state["tts_error"] = ""
                        seg_state["audio_path"] = filename
                        seg_state["audio_duration"] = dur
                        if save_state_callback:
                            save_state_callback()
                    emit(f"✅ TTS câu {idx}/{total} thành công ({rate_str}, {dur:.2f}s)")
                    break
                last_err = err_msg or "File MP3 không hợp lệ"
            except Exception as e:
                last_err = str(e)
            emit(f"⚠️ TTS câu {idx} thử lại {attempt + 1}/{max_retries}: {last_err}")
            await asyncio.sleep(1)
        else:
            emit(f"❌ TTS thất bại hoàn toàn câu {idx}: {last_err}")
            if os.path.exists(filename):
                try:
                    os.remove(filename)
                except Exception:
                    pass
            if seg_state is not None:
                seg_state["tts_status"] = "failed"
                seg_state["tts_fingerprint"] = ""
                seg_state["tts_error"] = last_err
                seg_state["audio_duration"] = 0.0
                if save_state_callback:
                    save_state_callback()
            failed_indices.append(idx)

    return {
        "total": total,
        "succeeded": succeeded,
        "skipped_existing": skipped_existing,
        "failed_indices": failed_indices,
    }


def run_voice_generation(
    input_file: str = "tiengviet.txt",
    output_folder: str = "voiceover_pro",
    voice: str = DEFAULT_VOICE,
    rate_percent: int = DEFAULT_RATE_PERCENT,
    max_retries: int = 5,
    skip_existing: bool = True,
    state: dict = None,
    save_state_callback=None,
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
                skip_existing=skip_existing,
                state=state,
                save_state_callback=save_state_callback,
                log_callback=log_callback,
            )
        )
    finally:
        loop.close()
