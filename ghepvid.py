import os
import whisper
from moviepy.video.io.VideoFileClip import VideoFileClip
from moviepy.audio.io.AudioFileClip import AudioFileClip
from moviepy.audio.AudioClip import CompositeAudioClip
import moviepy.audio.fx.all as afx

DEFAULT_BG_VOLUME = 0.15
MIN_BG_VOLUME = 0.0
MAX_BG_VOLUME = 1.0

DEFAULT_VOICE_VOLUME = 1.0
MIN_VOICE_VOLUME = 0.1
MAX_VOICE_VOLUME = 2.0


def clamp_float(value: float, min_val: float, max_val: float) -> float:
    return max(min_val, min(max_val, float(value)))


def format_srt_timestamp(seconds: float) -> str:
    """Chuyển đổi số giây sang định dạng timestamp chuẩn SRT: HH:MM:SS,mmm."""
    total_ms = max(0, int(round(float(seconds) * 1000)))
    hours = total_ms // 3_600_000
    remainder = total_ms % 3_600_000
    minutes = remainder // 60_000
    remainder %= 60_000
    secs = remainder // 1000
    millis = remainder % 1000
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def build_srt_content(segments: list, translated_texts: list) -> str:
    """Tạo nội dung chuẩn SRT từ danh sách segments của Whisper và bản dịch tương ứng."""
    if len(segments) != len(translated_texts):
        raise ValueError(
            f"Số lượng segments ({len(segments)}) không khớp số câu dịch ({len(translated_texts)})."
        )

    blocks = []
    prev_end = 0.0
    srt_index = 0

    for seg, raw_text in zip(segments, translated_texts):
        text = " ".join(str(raw_text).splitlines()).strip()
        if not text:
            continue

        start = max(0.0, float(seg.get("start", 0.0)))
        end = float(seg.get("end", start + 0.5))

        # Đảm bảo thứ tự thời gian hợp lệ, không lùi trước phụ đề liền trước
        if start < prev_end:
            start = prev_end
        if end <= start:
            end = start + 0.5
        prev_end = end

        srt_index += 1
        blocks.append(
            f"{srt_index}\n"
            f"{format_srt_timestamp(start)} --> {format_srt_timestamp(end)}\n"
            f"{text}\n"
        )

    return "\n".join(blocks)


def write_srt_file(segments: list, translated_texts: list, output_srt_path: str) -> str:
    """Ghi file phụ đề .srt mã hóa UTF-8."""
    content = build_srt_content(segments, translated_texts)
    parent = os.path.dirname(os.path.abspath(output_srt_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(output_srt_path, "w", encoding="utf-8") as f:
        f.write(content)
    return output_srt_path


def compute_dynamic_timeline(segments: list, durations: list, pause_seconds: float = 0.2) -> list:
    """Tính mốc start_time thực tế cho từng đoạn voice để tránh đọc đè nhau."""
    timeline = []
    current_timeline = 0.0

    for seg, dur in zip(segments, durations):
        seg_start = float(seg.get("start", 0.0))
        seg_end = float(seg.get("end", seg_start))
        if dur is not None and dur > 0:
            start_time = max(seg_start, current_timeline)
            timeline.append(start_time)
            current_timeline = start_time + float(dur) + pause_seconds
        else:
            timeline.append(None)
            current_timeline = max(current_timeline, seg_end)

    return timeline


def auto_voice_over(
    video_input_path: str,
    segments: list = None,
    audio_folder: str = "voiceover_pro",
    output_dir: str = None,
    bg_volume: float = DEFAULT_BG_VOLUME,
    voice_volume: float = DEFAULT_VOICE_VOLUME,
    log_callback=None,
):
    """Ghép giọng đọc tiếng Việt vào video gốc, tái sử dụng segments nếu đã có."""
    def emit(msg: str):
        if log_callback:
            log_callback(msg)
        else:
            print(msg)

    if not os.path.exists(video_input_path):
        raise FileNotFoundError(f"Không tìm thấy file video: {video_input_path}")

    current_dir = os.path.dirname(os.path.abspath(__file__))
    if current_dir not in os.environ.get("PATH", ""):
        os.environ["PATH"] = current_dir + os.pathsep + os.environ.get("PATH", "")

    bg_volume = clamp_float(bg_volume, MIN_BG_VOLUME, MAX_BG_VOLUME)
    voice_volume = clamp_float(voice_volume, MIN_VOICE_VOLUME, MAX_VOICE_VOLUME)

    base_name = os.path.splitext(os.path.basename(video_input_path))[0]
    target_dir = output_dir if output_dir else current_dir
    os.makedirs(target_dir, exist_ok=True)
    video_output = os.path.join(target_dir, f"DICH_{base_name}.mp4")
    temp_audio_path = os.path.join(target_dir, f"temp-audio-{base_name}.m4a")

    if segments is None:
        emit(f"--- 1. Đang lấy mốc thời gian từ Whisper cho: {video_input_path} ---")
        model = whisper.load_model("small")
        result = model.transcribe(
            video_input_path,
            fp16=False,
            language="zh",
            condition_on_previous_text=False,
        )
        segments = result.get("segments", [])
    else:
        emit(f"--- 1. Tái sử dụng {len(segments)} mốc thời gian từ Whisper ---")

    if not segments:
        raise ValueError("Không có phân đoạn lời thoại (segments) hợp lệ để ghép video.")

    emit("--- 2. Đang xử lý video & âm thanh... ---")
    video = None
    final_audio = None
    final_video = None
    opened_voice_clips = []

    try:
        video = VideoFileClip(video_input_path)
        audio_clips = []

        if video.audio is not None and bg_volume > 0.0:
            emit(f"--- Giảm âm lượng âm thanh gốc còn {int(bg_volume * 100)}% ---")
            original_audio = video.audio.fx(afx.volumex, bg_volume)
            audio_clips.append(original_audio)
        elif video.audio is None:
            emit("ℹ️ Video gốc không có luồng âm thanh.")

        emit("--- 3. Đang khớp từng đoạn voice theo dòng thời gian động... ---")
        current_timeline = 0.0

        for i, seg in enumerate(segments):
            idx = i + 1
            audio_path = os.path.join(audio_folder, f"ms_cau_{idx}.mp3")
            seg_start = float(seg.get("start", 0.0))
            seg_end = float(seg.get("end", seg_start))

            if os.path.exists(audio_path) and os.path.getsize(audio_path) > 0:
                try:
                    voice_clip = AudioFileClip(audio_path)
                    if not voice_clip.duration or voice_clip.duration <= 0:
                        voice_clip.close()
                        emit(f"⏩ Bỏ qua câu {idx} do thời lượng audio = 0s")
                        current_timeline = max(current_timeline, seg_end)
                        continue

                    if voice_volume != 1.0:
                        voice_clip = voice_clip.fx(afx.volumex, voice_volume)

                    start_time = max(seg_start, current_timeline)
                    try:
                        voice_clip = voice_clip.with_start(start_time)
                    except AttributeError:
                        voice_clip = voice_clip.set_start(start_time)

                    opened_voice_clips.append(voice_clip)
                    audio_clips.append(voice_clip)
                    emit(
                        f"✅ Khớp câu {idx}: Gốc {seg_start:.2f}s -> Phát {start_time:.2f}s (Dài {voice_clip.duration:.2f}s)"
                    )
                    current_timeline = start_time + voice_clip.duration + 0.2
                except Exception as e:
                    emit(f"⏩ Bỏ qua câu {idx} do lỗi đọc audio: {e}")
                    current_timeline = max(current_timeline, seg_end)
            else:
                emit(f"⏩ Thiếu hoặc trống file audio câu {idx}")
                current_timeline = max(current_timeline, seg_end)

        emit(f"--- 4. Đang xuất video: {video_output} ---")
        if audio_clips:
            final_audio = CompositeAudioClip(audio_clips)
            try:
                final_video = video.with_audio(final_audio)
            except AttributeError:
                final_video = video.set_audio(final_audio)
        else:
            emit("⚠️ Không có audio clip nào hợp lệ, xuất video không âm thanh.")
            final_video = video

        if video.duration and video.duration > 0:
            final_video = final_video.set_duration(video.duration)

        final_video.write_videofile(
            video_output,
            codec="libx264",
            audio_codec="aac" if audio_clips else None,
            audio=bool(audio_clips),
            temp_audiofile=temp_audio_path,
            remove_temp=True,
            logger=None,
        )

        emit(f"✨ XUẤT VIDEO THÀNH CÔNG: {video_output}")
        return video_output
    finally:
        for clip in opened_voice_clips:
            try:
                clip.close()
            except Exception:
                pass
        if final_audio is not None:
            try:
                final_audio.close()
            except Exception:
                pass
        if final_video is not None and final_video is not video:
            try:
                final_video.close()
            except Exception:
                pass
        if video is not None:
            try:
                video.close()
            except Exception:
                pass
        if os.path.exists(temp_audio_path):
            try:
                os.remove(temp_audio_path)
            except Exception:
                pass
