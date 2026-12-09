import os
import whisper
from moviepy.video.io.VideoFileClip import VideoFileClip
from moviepy.video.VideoClip import ImageClip
from moviepy.video.compositing.concatenate import concatenate_videoclips
from moviepy.audio.io.AudioFileClip import AudioFileClip
from moviepy.audio.AudioClip import CompositeAudioClip
import moviepy.audio.fx.all as afx

import voice

DEFAULT_BG_VOLUME = 0.15
MIN_BG_VOLUME = 0.0
MAX_BG_VOLUME = 1.0

DEFAULT_VOICE_VOLUME = 1.0
MIN_VOICE_VOLUME = 0.1
MAX_VOICE_VOLUME = 2.0


class MissingAudioError(RuntimeError):
    """Lỗi khi còn phân đoạn chưa có file giọng đọc MP3 hợp lệ."""

    def __init__(self, message: str, missing_indices: list):
        super().__init__(message)
        self.missing_indices = missing_indices


class TimelineConflictError(RuntimeError):
    """Lỗi khi thời lượng TTS tràn hoặc làm dịch chuyển dây chuyền các câu sau."""

    def __init__(self, message: str, conflicts: list, analysis: dict = None):
        super().__init__(message)
        self.conflicts = conflicts
        self.analysis = analysis or {}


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


def build_srt_content(segments: list, translated_texts: list, actual_timings: list = None) -> str:
    """Tạo nội dung chuẩn SRT theo timestamp gốc hoặc đồng bộ theo timeline giọng đọc."""
    if len(segments) != len(translated_texts):
        raise ValueError(
            f"Số lượng segments ({len(segments)}) không khớp số câu dịch ({len(translated_texts)})."
        )
    if actual_timings is not None and len(actual_timings) != len(segments):
        raise ValueError("Số lượng actual_timings không khớp số lượng segments.")

    blocks = []
    prev_end = 0.0
    srt_index = 0

    for i, (seg, raw_text) in enumerate(zip(segments, translated_texts)):
        text = " ".join(str(raw_text).splitlines()).strip()
        if not text:
            continue

        if actual_timings is not None and actual_timings[i] is not None:
            timing = actual_timings[i]
            start = max(0.0, float(timing.get("actual_start", seg.get("start", 0.0))))
            end = float(timing.get("actual_end", seg.get("end", start + 0.5)))
        else:
            start = max(0.0, float(seg.get("start", 0.0)))
            end = float(seg.get("end", start + 0.5))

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


def write_srt_file(
    segments: list,
    translated_texts: list,
    output_srt_path: str,
    actual_timings: list = None,
) -> str:
    """Ghi file phụ đề .srt mã hóa UTF-8."""
    content = build_srt_content(segments, translated_texts, actual_timings=actual_timings)
    parent = os.path.dirname(os.path.abspath(output_srt_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(output_srt_path, "w", encoding="utf-8") as f:
        f.write(content)
    return output_srt_path


def analyze_timeline_conflicts(segments: list, durations: list, pause_seconds: float = 0.2) -> dict:
    """Phân tích timeline thực tế, phát hiện câu đọc tràn thời lượng, chồng lấn và dịch chuyển dây chuyền."""
    entries = []
    conflicts = []
    current_timeline = 0.0
    prev_orig_end = 0.0

    for i, (seg, dur) in enumerate(zip(segments, durations)):
        idx = i + 1
        orig_start = max(0.0, float(seg.get("start", 0.0)))
        orig_end = max(orig_start, float(seg.get("end", orig_start)))
        overlaps_prev = i > 0 and orig_start < (prev_orig_end - 0.05)

        if dur is not None and dur > 0:
            actual_start = max(orig_start, current_timeline)
            actual_end = actual_start + float(dur)
            shifted_seconds = max(0.0, actual_start - orig_start)

            next_start = (
                float(segments[i + 1].get("start", orig_end))
                if i + 1 < len(segments)
                else orig_end
            )
            allowed_end = max(orig_end, next_start)
            overflow_seconds = max(0.0, actual_end - allowed_end)

            entry = {
                "index": idx,
                "orig_start": orig_start,
                "orig_end": orig_end,
                "actual_start": actual_start,
                "actual_end": actual_end,
                "duration": float(dur),
                "shifted_seconds": round(shifted_seconds, 3),
                "overflow_seconds": round(overflow_seconds, 3),
                "overlaps_prev": overlaps_prev,
            }
            entries.append(entry)
            current_timeline = actual_end + pause_seconds

            if shifted_seconds > 0.05 or overflow_seconds > 0.5 or overlaps_prev:
                conflicts.append(entry)
        else:
            entry = {
                "index": idx,
                "orig_start": orig_start,
                "orig_end": orig_end,
                "actual_start": orig_start,
                "actual_end": orig_end,
                "duration": 0.0,
                "shifted_seconds": 0.0,
                "overflow_seconds": 0.0,
                "overlaps_prev": overlaps_prev,
            }
            entries.append(entry)
            current_timeline = max(current_timeline, orig_end)

        prev_orig_end = orig_end

    return {
        "entries": entries,
        "conflicts": conflicts,
        "has_conflicts": bool(conflicts),
    }


def compute_dynamic_timeline(segments: list, durations: list, pause_seconds: float = 0.2) -> list:
    """Tính mốc start_time thực tế cho từng đoạn voice để tránh đọc đè nhau."""
    analysis = analyze_timeline_conflicts(segments, durations, pause_seconds=pause_seconds)
    return [
        entry["actual_start"] if entry["duration"] > 0 else None
        for entry in analysis["entries"]
    ]


def validate_segments_audio(segments: list, audio_folder: str, audio_clip_cls=None) -> tuple[dict, list]:
    """Kiểm tra toàn bộ file MP3 của các segment trước khi ghép video."""
    valid_durations = {}
    invalid_details = []
    for i in range(len(segments)):
        idx = i + 1
        audio_path = os.path.join(audio_folder, f"ms_cau_{idx}.mp3")
        ok, dur, err = voice.validate_mp3_file(audio_path, audio_clip_cls=audio_clip_cls)
        if ok:
            valid_durations[idx] = dur
        else:
            invalid_details.append({"index": idx, "path": audio_path, "error": err})
    return valid_durations, invalid_details


def auto_voice_over(
    video_input_path: str,
    segments: list = None,
    audio_folder: str = "voiceover_pro",
    output_dir: str = None,
    bg_volume: float = DEFAULT_BG_VOLUME,
    voice_volume: float = DEFAULT_VOICE_VOLUME,
    allow_missing_audio: bool = False,
    allow_timeline_conflicts: bool = False,
    srt_output_path: str = None,
    translated_texts: list = None,
    sync_srt_to_voice: bool = True,
    log_callback=None,
):
    """Ghép giọng đọc tiếng Việt vào video gốc, kiểm tra tách biệt MP3 và timeline."""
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

    # Bước A: Kiểm tra tính hợp lệ của MP3 (tách biệt với timeline)
    valid_durations, invalid_details = validate_segments_audio(segments, audio_folder)
    if invalid_details and not allow_missing_audio:
        bad_indices = [d["index"] for d in invalid_details]
        raise MissingAudioError(
            f"Dừng xuất video: còn {len(bad_indices)} câu thiếu hoặc lỗi MP3 ({bad_indices}).",
            missing_indices=bad_indices,
        )

    # Bước B: Phân tích timeline & phát hiện tràn/chồng lấn/dịch chuyển dây chuyền
    ordered_durations = [valid_durations.get(i + 1) for i in range(len(segments))]
    timeline_analysis = analyze_timeline_conflicts(segments, ordered_durations)
    if timeline_analysis["has_conflicts"] and not allow_timeline_conflicts:
        conflict_indices = [c["index"] for c in timeline_analysis["conflicts"]]
        raise TimelineConflictError(
            f"Phát hiện {len(conflict_indices)} câu bị tràn thời lượng hoặc dịch chuyển timeline ({conflict_indices}).",
            conflicts=timeline_analysis["conflicts"],
            analysis=timeline_analysis,
        )

    emit("--- 2. Đang xử lý video & âm thanh... ---")
    video = None
    extended_video = None
    freeze_clip = None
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

        emit("--- 3. Đang khớp từng đoạn voice theo timeline đã xác định... ---")
        max_voice_end = 0.0

        for entry in timeline_analysis["entries"]:
            idx = entry["index"]
            audio_path = os.path.join(audio_folder, f"ms_cau_{idx}.mp3")

            if idx not in valid_durations:
                emit(f"⚠️ Bỏ qua câu {idx} theo xác nhận người dùng (MP3 không hợp lệ).")
                continue

            voice_clip = AudioFileClip(audio_path)
            if voice_volume != 1.0:
                voice_clip = voice_clip.fx(afx.volumex, voice_volume)

            start_time = entry["actual_start"]
            try:
                voice_clip = voice_clip.with_start(start_time)
            except AttributeError:
                voice_clip = voice_clip.set_start(start_time)

            opened_voice_clips.append(voice_clip)
            audio_clips.append(voice_clip)
            emit(
                f"✅ Khớp câu {idx}: Gốc {entry['orig_start']:.2f}s -> Phát {start_time:.2f}s (Dài {voice_clip.duration:.2f}s)"
            )
            max_voice_end = max(max_voice_end, start_time + voice_clip.duration)

        emit(f"--- 4. Đang xuất video: {video_output} ---")
        base_video_clip = video
        orig_duration = float(getattr(video, "duration", 0.0) or 0.0)

        if max_voice_end > orig_duration and orig_duration > 0:
            extra_sec = max_voice_end - orig_duration + 0.2
            emit(f"ℹ️ Kéo dài khung hình cuối thêm {extra_sec:.2f}s để không cắt giọng đọc.")
            last_frame = video.get_frame(max(0.0, orig_duration - 0.05))
            freeze_clip = ImageClip(last_frame).set_duration(extra_sec)
            extended_video = concatenate_videoclips([video, freeze_clip])
            base_video_clip = extended_video

        if audio_clips:
            final_audio = CompositeAudioClip(audio_clips)
            try:
                final_video = base_video_clip.with_audio(final_audio)
            except AttributeError:
                final_video = base_video_clip.set_audio(final_audio)
        else:
            emit("⚠️ Không có audio clip nào hợp lệ, xuất video không âm thanh.")
            final_video = base_video_clip

        target_duration = max(orig_duration, max_voice_end)
        if target_duration > 0:
            final_video = final_video.set_duration(target_duration)

        final_video.write_videofile(
            video_output,
            codec="libx264",
            audio_codec="aac" if audio_clips else None,
            audio=bool(audio_clips),
            temp_audiofile=temp_audio_path,
            remove_temp=True,
            logger=None,
        )

        if srt_output_path and translated_texts is not None:
            timings = timeline_analysis["entries"] if sync_srt_to_voice else None
            write_srt_file(segments, translated_texts, srt_output_path, actual_timings=timings)

        emit(f"✨ XUẤT VIDEO THÀNH CÔNG: {video_output}")
        return video_output
    finally:
        for clip in opened_voice_clips:
            try:
                clip.close()
            except Exception:
                pass
        for extra_clip in (final_audio, final_video, extended_video, freeze_clip, video):
            if extra_clip is not None:
                try:
                    extra_clip.close()
                except Exception:
                    pass
        if os.path.exists(temp_audio_path):
            try:
                os.remove(temp_audio_path)
            except Exception:
                pass
