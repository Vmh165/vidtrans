import hashlib
import json
import os
from datetime import datetime


def get_video_work_dir(base_work_root: str, video_path: str) -> str:
    """Tạo đường dẫn thư mục làm việc ổn định theo tên và kích thước/đường dẫn video."""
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
            "start": float(seg.get("start", 0.0)),
            "end": float(seg.get("end", 0.0)),
            "origin": text,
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


def build_processing_report(state: dict, mp4_path: str = "", srt_path: str = "") -> dict:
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
        "total_segments": total,
        "translate_succeeded": trans_ok,
        "translate_failed_indices": trans_fail,
        "tts_succeeded": tts_ok,
        "tts_failed_indices": tts_fail,
        "review_segments": review_list,
        "mp4_exported": bool(mp4_path and os.path.exists(mp4_path)),
        "mp4_path": mp4_path,
        "srt_exported": bool(srt_path and os.path.exists(srt_path)),
        "srt_path": srt_path,
        "work_dir": state.get("work_dir", ""),
    }
