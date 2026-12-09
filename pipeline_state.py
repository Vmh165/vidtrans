import hashlib
import json
import os
from datetime import datetime


def compute_origin_fingerprint(origin: str, start: float, end: float) -> str:
    """Tạo mã băm cho nội dung gốc và mốc thời gian của segment."""
    payload = f"{str(origin).strip()}|{float(start):.3f}|{float(end):.3f}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def compute_tts_fingerprint(translated: str, voice_name: str, rate_percent: int) -> str:
    """Tạo mã băm cho bản dịch, giọng đọc và tốc độ để phát hiện MP3 cũ hết hiệu lực."""
    payload = f"{str(translated).strip()}|{voice_name}|{int(rate_percent)}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def get_video_work_dir(base_work_root: str, video_path: str) -> str:
    """Tạo đường dẫn thư mục làm việc ổn định theo tên và đường dẫn video."""
    abs_path = os.path.abspath(video_path)
    base_name = os.path.splitext(os.path.basename(abs_path))[0]
    safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in base_name)[:40] or "video"
    short_hash = hashlib.sha1(abs_path.encode("utf-8")).hexdigest()[:10]
    return os.path.join(base_work_root, f"{safe_name}_{short_hash}")


def create_initial_state(video_path: str, work_dir: str, segments: list) -> dict:
    """Khởi tạo cấu trúc trạng thái theo dõi từng segment xuyên suốt pipeline."""
    seg_records = []
    for idx, seg in enumerate(segments, start=1):
        text = " ".join(str(seg.get("text", "")).splitlines()).strip()
        start = float(seg.get("start", 0.0))
        end = float(seg.get("end", 0.0))
        avg_logprob = float(seg.get("avg_logprob", 0.0))
        no_speech_prob = float(seg.get("no_speech_prob", 0.0))
        compression_ratio = float(seg.get("compression_ratio", 1.0))

        needs_review = False
        reasons = []
        if avg_logprob < -1.0:
            needs_review = True
            reasons.append(f"avg_logprob={avg_logprob:.2f}")
        if no_speech_prob > 0.6:
            needs_review = True
            reasons.append(f"no_speech_prob={no_speech_prob:.2f}")
        if compression_ratio > 2.4:
            needs_review = True
            reasons.append(f"compression_ratio={compression_ratio:.2f}")

        seg_records.append({
            "index": idx,
            "start": start,
            "end": end,
            "origin": text,
            "origin_fingerprint": compute_origin_fingerprint(text, start, end),
            "avg_logprob": avg_logprob,
            "no_speech_prob": no_speech_prob,
            "compression_ratio": compression_ratio,
            "needs_review": needs_review,
            "review_reason": ", ".join(reasons),
            "stt_status": "needs_review" if needs_review else "ok",
            "translated": "",
            "translate_status": "pending",
            "translate_error": "",
            "tts_status": "pending",
            "tts_fingerprint": "",
            "tts_error": "",
            "audio_path": os.path.join(work_dir, "voiceover_pro", f"ms_cau_{idx}.mp3"),
            "audio_duration": 0.0,
        })

    return {
        "video_path": os.path.abspath(video_path),
        "work_dir": os.path.abspath(work_dir),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "stage": "stt_done",
        "segments": seg_records,
    }


def sync_manual_tiengviet_edits(state: dict, txt_path: str) -> int:
    """Bảo toàn chỉnh sửa thủ công trong tiengviet.txt và vô hiệu hóa MP3 của câu bị sửa."""
    segs = state.get("segments", [])
    if not segs or not txt_path or not os.path.exists(txt_path):
        return 0

    with open(txt_path, "r", encoding="utf-8") as f:
        lines = [line.rstrip("\r\n").strip() for line in f.readlines()]

    if len(lines) != len(segs):
        return 0

    updated = 0
    for seg, new_text in zip(segs, lines):
        old_text = str(seg.get("translated", "")).strip()
        if new_text and old_text and new_text != old_text:
            seg["translated"] = new_text
            seg["translate_status"] = "ok"
            seg["translate_error"] = ""
            seg["tts_status"] = "pending"
            seg["tts_fingerprint"] = ""
            seg["audio_duration"] = 0.0
            updated += 1
    return updated


def invalidate_stale_segments(state: dict, voice_name: str, rate_percent: int) -> dict:
    """Kiểm tra tính nhất quán giữa state.json, nội dung câu, tốc độ đọc và file MP3."""
    invalidated_trans = []
    invalidated_tts = []

    for seg in state.get("segments", []):
        idx = seg.get("index", 0)
        origin = seg.get("origin", "")
        start = float(seg.get("start", 0.0))
        end = float(seg.get("end", 0.0))
        expected_origin_fp = compute_origin_fingerprint(origin, start, end)

        if seg.get("origin_fingerprint") != expected_origin_fp:
            seg["origin_fingerprint"] = expected_origin_fp
            if seg.get("translate_status") == "ok":
                seg["translate_status"] = "pending"
                invalidated_trans.append(idx)
            seg["tts_status"] = "pending"
            seg["tts_fingerprint"] = ""
            seg["audio_duration"] = 0.0
            invalidated_tts.append(idx)
            continue

        translated = str(seg.get("translated", "")).strip()
        if seg.get("translate_status") == "ok" and not translated:
            seg["translate_status"] = "pending"
            seg["tts_status"] = "pending"
            seg["tts_fingerprint"] = ""
            invalidated_trans.append(idx)
            invalidated_tts.append(idx)
            continue

        expected_tts_fp = compute_tts_fingerprint(translated, voice_name, rate_percent)
        audio_path = seg.get("audio_path", "")
        file_ok = bool(audio_path and os.path.exists(audio_path) and os.path.getsize(audio_path) > 0)

        if seg.get("tts_status") == "ok":
            if seg.get("tts_fingerprint") != expected_tts_fp or not file_ok:
                seg["tts_status"] = "pending"
                seg["tts_fingerprint"] = ""
                seg["audio_duration"] = 0.0
                invalidated_tts.append(idx)
        else:
            seg["tts_fingerprint"] = ""

    return {
        "invalidated_translations": invalidated_trans,
        "invalidated_tts": invalidated_tts,
    }


def save_state(state: dict, state_path: str) -> str:
    """Lưu trạng thái an toàn bằng ghi file tạm rồi os.replace để tránh hỏng khi đóng đột ngột."""
    state["updated_at"] = datetime.now().isoformat(timespec="seconds")
    parent = os.path.dirname(os.path.abspath(state_path))
    os.makedirs(parent, exist_ok=True)
    tmp_path = f"{state_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, state_path)
    return state_path


def load_state(state_path: str) -> dict | None:
    """Đọc trạng thái đã lưu nếu tồn tại và hợp lệ."""
    if not os.path.exists(state_path):
        return None
    try:
        with open(state_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("segments"), list):
            return data
    except Exception:
        return None
    return None


def build_processing_report(
    state: dict,
    mp4_path: str = "",
    srt_path: str = "",
    timeline_conflicts: list = None,
) -> dict:
    """Tổng hợp báo cáo xử lý sau mỗi lần chạy."""
    segs = state.get("segments", [])
    total = len(segs)
    trans_ok = sum(1 for s in segs if s.get("translate_status") == "ok")
    trans_fail = [s["index"] for s in segs if s.get("translate_status") != "ok"]
    tts_ok = sum(1 for s in segs if s.get("tts_status") == "ok")
    tts_fail = [s["index"] for s in segs if s.get("tts_status") != "ok"]
    review_list = [
        {"index": s["index"], "origin": s.get("origin", ""), "reason": s.get("review_reason", "")}
        for s in segs
        if s.get("needs_review")
    ]
    return {
        "stage": state.get("stage", ""),
        "total_segments": total,
        "translate_succeeded": trans_ok,
        "translate_failed_indices": trans_fail,
        "tts_succeeded": tts_ok,
        "tts_failed_indices": tts_fail,
        "review_segments": review_list,
        "timeline_conflicts": timeline_conflicts or [],
        "mp4_exported": bool(mp4_path and os.path.exists(mp4_path)),
        "mp4_path": mp4_path,
        "srt_exported": bool(srt_path and os.path.exists(srt_path)),
        "srt_path": srt_path,
        "work_dir": state.get("work_dir", ""),
    }
