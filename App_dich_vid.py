import json
import os
import shutil
import threading
import time
import urllib.parse
import urllib.request
import customtkinter as ctk
from tkinter import filedialog, messagebox
import whisper
from googletrans import Translator

import voice
import ghepvid
import pipeline_state

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in os.environ.get("PATH", ""):
    os.environ["PATH"] = APP_DIR + os.pathsep + os.environ.get("PATH", "")

WORK_ROOT = os.path.join(APP_DIR, "work")

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")


def filter_valid_segments(segments: list) -> list:
    """Lọc bỏ các đoạn rỗng từ Whisper để giữ đồng bộ chỉ số 1-1 xuyên suốt pipeline."""
    valid = []
    for seg in segments or []:
        text = " ".join(str(seg.get("text", "")).splitlines()).strip()
        if text:
            cleaned = dict(seg)
            cleaned["text"] = text
            valid.append(cleaned)
    return valid


def retry_uncertain_segments(
    video_path: str,
    model,
    state: dict,
    padding_seconds: float = 0.4,
    log_callback=None,
) -> int:
    """Nhận diện lại có chọn lọc các phân đoạn Whisper không chắc chắn bằng audio padding."""
    uncertain = [s for s in state.get("segments", []) if s.get("needs_review")]
    if not uncertain:
        return 0

    def emit(msg: str):
        if log_callback:
            log_callback(msg)

    emit(f"🔍 Phát hiện {len(uncertain)} đoạn không chắc chắn, đang kiểm tra lại có chọn lọc...")
    try:
        full_audio = whisper.load_audio(video_path)
    except Exception as exc:
        emit(f"⚠️ Không thể nạp audio để nhận diện lại: {exc}")
        return 0

    sr = 16000
    retried_ok = 0

    for seg in uncertain:
        idx = seg["index"]
        start_sample = max(0, int((float(seg["start"]) - padding_seconds) * sr))
        end_sample = min(len(full_audio), int((float(seg["end"]) + padding_seconds) * sr))
        if end_sample <= start_sample:
            continue

        audio_slice = full_audio[start_sample:end_sample]
        try:
            res = model.transcribe(
                audio_slice,
                fp16=False,
                language="zh",
                beam_size=5,
                best_of=5,
                condition_on_previous_text=True,
            )
            sub_segs = filter_valid_segments(res.get("segments", []))
            if not sub_segs:
                continue

            combined_text = " ".join(s["text"] for s in sub_segs).strip()
            avg_lp = sum(float(s.get("avg_logprob", -2.0)) for s in sub_segs) / len(sub_segs)

            if combined_text and avg_lp > float(seg.get("avg_logprob", -2.0)):
                if combined_text != seg.get("origin", ""):
                    seg["origin"] = combined_text
                    seg["origin_fingerprint"] = pipeline_state.compute_origin_fingerprint(
                        combined_text, seg["start"], seg["end"]
                    )
                    seg["translate_status"] = "pending"
                    seg["tts_status"] = "pending"
                    seg["tts_fingerprint"] = ""
                    seg["audio_duration"] = 0.0
                seg["avg_logprob"] = avg_lp
                seg["stt_status"] = "retried_ok"
                if (
                    avg_lp >= -1.0
                    and float(seg.get("no_speech_prob", 0.0)) <= 0.6
                    and float(seg.get("compression_ratio", 1.0)) <= 2.4
                ):
                    seg["needs_review"] = False
                retried_ok += 1
                emit(f"✅ Đã cải thiện nhận diện câu {idx}: '{combined_text}' (logprob={avg_lp:.2f})")
            else:
                emit(f"⚠️ Câu {idx} vẫn cần người dùng kiểm tra ({seg.get('review_reason', '')}).")
        except Exception as exc:
            emit(f"⚠️ Lỗi khi nhận diện lại câu {idx}: {exc}")

    return retried_ok


def _contains_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in str(text))


def _translate_via_google_gtx(text: str, src: str = "auto", dest: str = "vi") -> str:
    """Fallback miễn phí qua endpoint Google Translate gtx khi googletrans trả về nguyên văn tiếng Trung."""
    sl = "zh-CN" if src.lower() in ("zh-cn", "zh") else ("zh-TW" if src.lower() == "zh-tw" else "auto")
    q = urllib.parse.quote(text)
    url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl={sl}&tl={dest}&dt=t&q={q}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        if getattr(resp, "status", 200) != 200:
            raise RuntimeError(f"Google GTX HTTP {resp.status}")
        data = json.loads(resp.read().decode("utf-8"))
    if not isinstance(data, list) or not data or not isinstance(data[0], list):
        raise ValueError("Phản hồi Google GTX không đúng định dạng mong đợi")
    parts = [part[0] for part in data[0] if isinstance(part, list) and part and part[0]]
    return " ".join("".join(parts).splitlines()).strip()


def _translate_single(translator, text: str, src: str, dest: str, max_retries: int, retry_delay: float) -> str:
    last_error = None
    is_default_googletrans = isinstance(translator, Translator)

    for attempt in range(1, max_retries + 1):
        try:
            res = translator.translate(text, src=src, dest=dest)
            candidate = getattr(res, "text", None)
            if candidate is not None:
                normalized = " ".join(str(candidate).splitlines()).strip()
                if normalized and not (normalized == text and _contains_cjk(text)):
                    return normalized
            if is_default_googletrans:
                gtx_text = _translate_via_google_gtx(text, src=src, dest=dest)
                if gtx_text and not (gtx_text == text and _contains_cjk(text)):
                    return gtx_text
            last_error = ValueError("Kết quả dịch rỗng hoặc vẫn còn nguyên tiếng Trung chưa được dịch")
        except Exception as exc:
            if is_default_googletrans:
                try:
                    gtx_text = _translate_via_google_gtx(text, src=src, dest=dest)
                    if gtx_text and not (gtx_text == text and _contains_cjk(text)):
                        return gtx_text
                except Exception:
                    pass
            last_error = exc

        if attempt < max_retries:
            time.sleep(retry_delay * attempt)

    raise RuntimeError(str(last_error))


def translate_state_segments(
    state: dict,
    translator=None,
    src: str = "zh-cn",
    dest: str = "vi",
    max_retries: int = 3,
    retry_delay: float = 0.8,
    request_delay: float = 0.2,
    save_state_callback=None,
    progress_callback=None,
    log_callback=None,
) -> list:
    """Dịch có ngữ cảnh nhẹ cho câu ngắn, bảo toàn quan hệ 1-1 và hỗ trợ phục hồi các câu lỗi."""
    segs = state.get("segments", [])
    if not segs:
        raise ValueError("Không tìm thấy lời thoại tiếng Trung hợp lệ trong video.")

    if translator is None:
        translator = Translator()

    total = len(segs)

    def emit(msg: str):
        if log_callback:
            log_callback(msg)

    emit("STT | Nội dung tiếng Trung | Nội dung tiếng Việt | Trạng thái")
    emit("-" * 72)

    for i, seg in enumerate(segs):
        idx = seg["index"]
        origin_text = seg["origin"]

        if seg.get("translate_status") == "ok" and seg.get("translated", "").strip():
            emit(f"{idx} | {origin_text} | {seg['translated']} | GIỮ NGUYÊN (OK)")
            if progress_callback:
                progress_callback(idx, total)
            continue

        translated_text = ""
        # Thử dịch kèm ngữ cảnh câu trước/sau cho câu ngắn nếu giữ nguyên được cấu trúc 3 dòng và không còn CJK
        if len(origin_text) <= 6 and 0 < i < total - 1:
            ctx_input = f"{segs[i - 1]['origin']}\n{origin_text}\n{segs[i + 1]['origin']}"
            try:
                res = translator.translate(ctx_input, src=src, dest=dest)
                raw_ctx = getattr(res, "text", "") or ""
                ctx_lines = [ln.strip() for ln in str(raw_ctx).splitlines() if ln.strip()]
                if len(ctx_lines) == 3:
                    candidate_mid = " ".join(ctx_lines[1].splitlines()).strip()
                    if candidate_mid and not (candidate_mid == origin_text and _contains_cjk(origin_text)) and not _contains_cjk(candidate_mid):
                        translated_text = candidate_mid
            except Exception:
                translated_text = ""

        try:
            if not translated_text:
                translated_text = _translate_single(
                    translator, origin_text, src=src, dest=dest, max_retries=max_retries, retry_delay=retry_delay
                )
            seg["translated"] = translated_text
            seg["translate_status"] = "ok"
            seg["translate_error"] = ""
            if save_state_callback:
                save_state_callback()
            emit(f"{idx} | {origin_text} | {translated_text} | OK")
        except Exception as exc:
            seg["translate_status"] = "failed"
            seg["translate_error"] = str(exc)
            if save_state_callback:
                save_state_callback()
            emit(f"{idx} | {origin_text} | [LỖI] | THẤT BẠI ({exc})")
            raise RuntimeError(f"Dịch thất bại tại câu {idx}: '{origin_text}' ({exc})")

        if progress_callback:
            progress_callback(idx, total)

        if idx < total and request_delay > 0:
            time.sleep(request_delay)

    return segs


def translate_segments(
    segments: list,
    translator=None,
    src: str = "zh-cn",
    dest: str = "vi",
    max_retries: int = 3,
    retry_delay: float = 0.8,
    request_delay: float = 0.2,
    progress_callback=None,
    log_callback=None,
):
    """API tương thích ngược phục vụ dịch danh sách segments thuần."""
    valid_segments = filter_valid_segments(segments)
    if not valid_segments:
        raise ValueError("Không tìm thấy lời thoại tiếng Trung hợp lệ trong video.")

    temp_state = pipeline_state.create_initial_state("memory_video.mp4", ".", valid_segments)
    translate_state_segments(
        temp_state,
        translator=translator,
        src=src,
        dest=dest,
        max_retries=max_retries,
        retry_delay=retry_delay,
        request_delay=request_delay,
        progress_callback=progress_callback,
        log_callback=log_callback,
    )
    records = [
        {
            "stt": s["index"],
            "start": s["start"],
            "end": s["end"],
            "origin": s["origin"],
            "translated": s["translated"],
            "status": "OK",
        }
        for s in temp_state["segments"]
    ]
    return valid_segments, records


class AppTranslator(ctk.CTk):
    def __init__(self):
        super().__init__()

        self._is_closing = False
        self.is_processing = False
        self.selected_video = None
        self.output_dir = os.path.join(APP_DIR, "KET_QUA")

        self.title("AI Video Translator (VidTrans)")
        self.geometry("820x820")
        self.minsize(680, 700)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(5, weight=3)

        # 1. TIÊU ĐỀ
        self.header_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.header_frame.grid(row=0, column=0, pady=(14, 6), sticky="nsew")
        self.header = ctk.CTkLabel(self.header_frame, text="AI VIDEO TRANSLATOR", font=("Segoe UI", 24, "bold"))
        self.header.pack()
        self.sub_header = ctk.CTkLabel(
            self.header_frame,
            text="Dịch video tiếng Trung sang thuyết minh & phụ đề tiếng Việt (.srt) — Bảo toàn dữ liệu & Phục hồi lỗi",
            font=("Segoe UI", 12),
            text_color="gray",
        )
        self.sub_header.pack()

        # 2. KHU VỰC ĐIỀU KHIỂN CHÍNH
        self.control_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.control_frame.grid(row=1, column=0, padx=40, pady=6, sticky="nsew")
        self.control_frame.columnconfigure(0, weight=1)
        self.control_frame.columnconfigure(1, weight=1)
        self.control_frame.columnconfigure(2, weight=1)

        self.btn_select = ctk.CTkButton(
            self.control_frame,
            text="📁 CHỌN VIDEO GỐC",
            command=self.select_video,
            height=44,
            font=("Segoe UI", 13, "bold"),
            fg_color="#3498db",
            corner_radius=12,
        )
        self.btn_select.grid(row=0, column=0, padx=6, sticky="ew")

        self.btn_start = ctk.CTkButton(
            self.control_frame,
            text="🚀 BẮT ĐẦU / TIẾP TỤC",
            command=self.start_thread,
            state="disabled",
            height=44,
            font=("Segoe UI", 13, "bold"),
            fg_color="#555555",
            corner_radius=12,
        )
        self.btn_start.grid(row=0, column=1, padx=6, sticky="ew")

        self.btn_clean = ctk.CTkButton(
            self.control_frame,
            text="🧹 DỌN DỮ LIỆU TẠM",
            command=self.cleanup_selected_work,
            state="disabled",
            height=44,
            font=("Segoe UI", 13, "bold"),
            fg_color="#7f8c8d",
            corner_radius=12,
        )
        self.btn_clean.grid(row=0, column=2, padx=6, sticky="ew")

        self.path_label = ctk.CTkLabel(
            self,
            text="Vui lòng chọn video để bắt đầu...",
            text_color="gray",
            font=("Segoe UI", 11),
        )
        self.path_label.grid(row=2, column=0, pady=(0, 4))

        # 3. TÙY CHỈNH GIỌNG ĐỌC & ÂM THANH
        self.settings_frame = ctk.CTkFrame(self, corner_radius=12, fg_color="#233140")
        self.settings_frame.grid(row=3, column=0, padx=40, pady=6, sticky="ew")
        self.settings_frame.columnconfigure(1, weight=1)

        self.rate_var = ctk.IntVar(value=voice.DEFAULT_RATE_PERCENT)
        ctk.CTkLabel(self.settings_frame, text="Tốc độ giọng đọc:", font=("Segoe UI", 12)).grid(
            row=0, column=0, padx=(15, 10), pady=6, sticky="w"
        )
        self.rate_slider = ctk.CTkSlider(
            self.settings_frame,
            from_=voice.MIN_RATE_PERCENT,
            to=voice.MAX_RATE_PERCENT,
            number_of_steps=30,
            command=self._on_rate_change,
        )
        self.rate_slider.set(voice.DEFAULT_RATE_PERCENT)
        self.rate_slider.grid(row=0, column=1, padx=10, pady=6, sticky="ew")
        self.rate_value_label = ctk.CTkLabel(
            self.settings_frame, text=voice.format_rate(voice.DEFAULT_RATE_PERCENT), width=55, font=("Segoe UI", 12, "bold")
        )
        self.rate_value_label.grid(row=0, column=2, padx=(5, 15), pady=6)

        self.voice_vol_var = ctk.DoubleVar(value=ghepvid.DEFAULT_VOICE_VOLUME)
        ctk.CTkLabel(self.settings_frame, text="Âm lượng thuyết minh:", font=("Segoe UI", 12)).grid(
            row=1, column=0, padx=(15, 10), pady=6, sticky="w"
        )
        self.voice_vol_slider = ctk.CTkSlider(
            self.settings_frame,
            from_=ghepvid.MIN_VOICE_VOLUME,
            to=ghepvid.MAX_VOICE_VOLUME,
            number_of_steps=19,
            command=self._on_voice_vol_change,
        )
        self.voice_vol_slider.set(ghepvid.DEFAULT_VOICE_VOLUME)
        self.voice_vol_slider.grid(row=1, column=1, padx=10, pady=6, sticky="ew")
        self.voice_vol_label = ctk.CTkLabel(
            self.settings_frame, text=f"{int(ghepvid.DEFAULT_VOICE_VOLUME * 100)}%", width=55, font=("Segoe UI", 12, "bold")
        )
        self.voice_vol_label.grid(row=1, column=2, padx=(5, 15), pady=6)

        self.bg_vol_var = ctk.DoubleVar(value=ghepvid.DEFAULT_BG_VOLUME)
        ctk.CTkLabel(self.settings_frame, text="Âm lượng âm thanh gốc:", font=("Segoe UI", 12)).grid(
            row=2, column=0, padx=(15, 10), pady=6, sticky="w"
        )
        self.bg_vol_slider = ctk.CTkSlider(
            self.settings_frame,
            from_=ghepvid.MIN_BG_VOLUME,
            to=ghepvid.MAX_BG_VOLUME,
            number_of_steps=20,
            command=self._on_bg_vol_change,
        )
        self.bg_vol_slider.set(ghepvid.DEFAULT_BG_VOLUME)
        self.bg_vol_slider.grid(row=2, column=1, padx=10, pady=6, sticky="ew")
        self.bg_vol_label = ctk.CTkLabel(
            self.settings_frame, text=f"{int(ghepvid.DEFAULT_BG_VOLUME * 100)}%", width=55, font=("Segoe UI", 12, "bold")
        )
        self.bg_vol_label.grid(row=2, column=2, padx=(5, 15), pady=6)

        self.sync_srt_var = ctk.BooleanVar(value=True)
        self.sync_srt_checkbox = ctk.CTkCheckBox(
            self.settings_frame,
            text="Đồng bộ phụ đề SRT theo thời gian phát giọng đọc thực tế",
            variable=self.sync_srt_var,
            font=("Segoe UI", 12),
        )
        self.sync_srt_checkbox.grid(row=3, column=0, columnspan=3, padx=15, pady=(4, 10), sticky="w")

        # 4. THANH TIẾN TRÌNH
        self.progress_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.progress_frame.grid(row=4, column=0, padx=40, pady=(6, 6), sticky="ew")
        self.progress_frame.columnconfigure(0, weight=9)
        self.progress_frame.columnconfigure(1, weight=1)

        self.progress_bar = ctk.CTkProgressBar(self.progress_frame, orientation="horizontal", height=12, corner_radius=6)
        self.progress_bar.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.progress_bar.set(0)

        self.percent_label = ctk.CTkLabel(self.progress_frame, text="0%", font=("Segoe UI", 12, "bold"), text_color="#2ecc71")
        self.percent_label.grid(row=0, column=1, sticky="w")

        # 5. KHU VỰC NHẬT KÝ (LOG)
        self.log_frame = ctk.CTkFrame(self, corner_radius=15, fg_color="#2c3e50")
        self.log_frame.grid(row=5, column=0, padx=30, pady=8, sticky="nsew")

        self.info_box = ctk.CTkTextbox(
            self.log_frame, fg_color="#1a252f", text_color="#ecf0f1", font=("Consolas", 11), border_width=0
        )
        self.info_box.pack(pady=12, padx=12, fill="both", expand=True)

        # 6. TRẠNG THÁI, THƯ MỤC LƯU & NÚT THOÁT
        self.bottom_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.bottom_frame.grid(row=6, column=0, pady=(4, 14), sticky="nsew")

        self.status_var = ctk.StringVar(value="Trạng thái: Sẵn sàng")
        self.status_label = ctk.CTkLabel(self.bottom_frame, textvariable=self.status_var, font=("Segoe UI", 12, "italic"))
        self.status_label.pack()

        self.output_label = ctk.CTkLabel(
            self.bottom_frame,
            text=f"Thư mục lưu kết quả: {self.output_dir}",
            font=("Segoe UI", 11),
            text_color="#95a5a6",
        )
        self.output_label.pack(pady=(2, 6))

        self.btn_exit = ctk.CTkButton(
            self.bottom_frame,
            text="THOÁT CHƯƠNG TRÌNH",
            command=self.on_close,
            fg_color="#e74c3c",
            hover_color="#c0392b",
            font=("Segoe UI", 13, "bold"),
            height=38,
            width=200,
        )
        self.btn_exit.pack()

    def _on_rate_change(self, val):
        rate_int = int(round(float(val) / 5.0) * 5)
        self.rate_var.set(rate_int)
        self.rate_value_label.configure(text=voice.format_rate(rate_int))

    def _on_voice_vol_change(self, val):
        vol = round(float(val), 2)
        self.voice_vol_var.set(vol)
        self.voice_vol_label.configure(text=f"{int(round(vol * 100))}%")

    def _on_bg_vol_change(self, val):
        vol = round(float(val), 2)
        self.bg_vol_var.set(vol)
        self.bg_vol_label.configure(text=f"{int(round(vol * 100))}%")

    def on_close(self):
        self._is_closing = True
        self.destroy()

    def safe_ui(self, func, *args, **kwargs):
        if self._is_closing:
            return
        try:
            self.after(0, lambda: self._run_if_alive(func, *args, **kwargs))
        except Exception:
            pass

    def _run_if_alive(self, func, *args, **kwargs):
        if self._is_closing:
            return
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        func(*args, **kwargs)

    def ask_yesno_blocking(self, title: str, message: str) -> bool:
        """Hỏi xác nhận người dùng từ worker thread thông qua main thread."""
        if self._is_closing:
            return False
        event = threading.Event()
        result = [False]

        def _ask():
            try:
                if not self._is_closing and self.winfo_exists():
                    result[0] = messagebox.askyesno(title, message)
            finally:
                event.set()

        self.safe_ui(_ask)
        event.wait()
        return result[0]

    def update_progress(self, val: float, percent_text: str):
        self.safe_ui(self._apply_progress, val, percent_text)

    def _apply_progress(self, val: float, percent_text: str):
        self.progress_bar.set(val)
        self.percent_label.configure(text=percent_text)

    def log(self, text: str):
        self.safe_ui(self._apply_log, text)

    def _apply_log(self, text: str):
        self.info_box.insert("end", f"> {text}\n")
        self.info_box.see("end")

    def set_status(self, text: str):
        self.safe_ui(self.status_var.set, f"Trạng thái: {text}")

    def show_message(self, kind: str, title: str, message: str):
        if kind == "info":
            self.safe_ui(messagebox.showinfo, title, message)
        else:
            self.safe_ui(messagebox.showerror, title, message)

    def _set_controls_state(self, enabled: bool):
        state = "normal" if enabled else "disabled"
        self.btn_select.configure(state=state)
        if enabled and self.selected_video:
            self.btn_start.configure(state="normal", fg_color="#2ecc71")
            self.btn_clean.configure(state="normal", fg_color="#d35400")
        else:
            self.btn_start.configure(state="disabled", fg_color="#555555")
            self.btn_clean.configure(state="disabled", fg_color="#7f8c8d")
        self.rate_slider.configure(state=state)
        self.voice_vol_slider.configure(state=state)
        self.bg_vol_slider.configure(state=state)
        self.sync_srt_checkbox.configure(state=state)

    def select_video(self):
        if self.is_processing:
            return
        path = filedialog.askopenfilename(filetypes=[("Video files", "*.mp4 *.avi *.mkv *.mov")])
        if path:
            self.selected_video = path
            self.path_label.configure(text=f"Đã nạp: {os.path.basename(path)}", text_color="white")
            self._set_controls_state(True)
            work_dir = pipeline_state.get_video_work_dir(WORK_ROOT, path)
            state_path = os.path.join(work_dir, "state.json")
            if os.path.exists(state_path):
                self._apply_log(f"🔄 Phát hiện dữ liệu phiên trước cho video này tại: {work_dir}")
            else:
                self._apply_log(f"Đã chọn video: {path}")

    def cleanup_selected_work(self):
        """Chỉ xóa dữ liệu trung gian khi người dùng chủ động yêu cầu và xác nhận."""
        if self.is_processing or not self.selected_video:
            return
        work_dir = pipeline_state.get_video_work_dir(WORK_ROOT, self.selected_video)
        if not os.path.exists(work_dir):
            messagebox.showinfo("Thông báo", "Chưa có dữ liệu trung gian nào cho video này.")
            return
        confirmed = messagebox.askyesno(
            "Xác nhận xóa dữ liệu tạm",
            f"Bạn có chắc muốn xóa toàn bộ dữ liệu trung gian (tiengviet.txt, MP3, state.json) tại:\n{work_dir}?",
        )
        if confirmed:
            shutil.rmtree(work_dir)
            self._apply_log(f"🧹 Đã xóa dữ liệu trung gian theo yêu cầu: {work_dir}")

    def start_thread(self):
        if self.is_processing or not self.selected_video:
            return
        self.is_processing = True
        self._set_controls_state(False)
        rate_percent = self.rate_var.get()
        voice_volume = self.voice_vol_var.get()
        bg_volume = self.bg_vol_var.get()
        sync_srt = bool(self.sync_srt_var.get())
        video_path = self.selected_video

        threading.Thread(
            target=self.full_process_logic,
            args=(video_path, rate_percent, voice_volume, bg_volume, sync_srt),
            daemon=True,
        ).start()

    def _log_processing_report(self, report: dict):
        self.log("=" * 55)
        self.log("📊 BÁO CÁO XỬ LÝ:")
        self.log(f"- Tổng số segment Whisper: {report['total_segments']}")
        self.log(
            f"- Dịch: {report['translate_succeeded']}/{report['total_segments']} thành công"
            + (f" | Lỗi câu: {report['translate_failed_indices']}" if report["translate_failed_indices"] else "")
        )
        self.log(
            f"- TTS: {report['tts_succeeded']}/{report['total_segments']} thành công"
            + (f" | Lỗi câu: {report['tts_failed_indices']}" if report["tts_failed_indices"] else "")
        )
        if report["review_segments"]:
            review_idx = [r["index"] for r in report["review_segments"]]
            self.log(f"- Segment cần kiểm tra lại: {review_idx}")
        else:
            self.log("- Segment cần kiểm tra lại: Không có")
        self.log(f"- Xuất MP4: {'Thành công' if report['mp4_exported'] else 'Chưa xuất'} {report['mp4_path']}")
        self.log(f"- Xuất SRT: {'Thành công' if report['srt_exported'] else 'Chưa xuất'} {report['srt_path']}")
        self.log(f"- Dữ liệu trung gian (được bảo toàn): {report['work_dir']}")
        self.log("=" * 55)

    def full_process_logic(
        self,
        video_path: str,
        rate_percent: int,
        voice_volume: float,
        bg_volume: float,
        sync_srt: bool = True,
    ):
        work_dir = pipeline_state.get_video_work_dir(WORK_ROOT, video_path)
        os.makedirs(work_dir, exist_ok=True)
        state_path = os.path.join(work_dir, "state.json")
        temp_txt = os.path.join(work_dir, "tiengviet.txt")
        temp_voice_dir = os.path.join(work_dir, "voiceover_pro")

        state = pipeline_state.load_state(state_path)
        mp4_path = ""
        srt_dest = ""
        timeline_conflicts = []

        def save_now():
            if state is not None:
                pipeline_state.save_state(state, state_path)

        try:
            self.update_progress(0, "0%")

            # BƯỚC 1: NHẬN DẠNG WHISPER (HOẶC PHỤC HỒI TỪ STATE.JSON)
            if state is None or not state.get("segments"):
                self.set_status("Đang nhận dạng...")
                self.log("Đang khởi động Whisper AI (Bản small)...")
                self.update_progress(0.1, "10%")
                model = whisper.load_model("small")

                self.log("Đang phân tích âm thanh và trích xuất lời thoại tiếng Trung...")
                self.update_progress(0.2, "20%")
                result = model.transcribe(
                    video_path,
                    fp16=False,
                    language="zh",
                    condition_on_previous_text=False,
                )
                valid_segments = filter_valid_segments(result.get("segments", []))
                if not valid_segments:
                    raise ValueError("Không tìm thấy giọng nói hoặc lời thoại tiếng Trung hợp lệ trong video này!")

                state = pipeline_state.create_initial_state(video_path, work_dir, valid_segments)
                retry_uncertain_segments(video_path, model, state, log_callback=self.log)
                save_now()
            else:
                self.log(f"🔄 Phục hồi {len(state['segments'])} segment từ trạng thái đã lưu.")
                edited_count = pipeline_state.sync_manual_tiengviet_edits(state, temp_txt)
                if edited_count > 0:
                    self.log(f"✏️ Đã nhận {edited_count} câu chỉnh sửa từ tiengviet.txt, sẽ tạo lại MP3 tương ứng.")
                inv = pipeline_state.invalidate_stale_segments(state, voice.DEFAULT_VOICE, rate_percent)
                if inv["invalidated_translations"] or inv["invalidated_tts"]:
                    self.log(
                        f"🔄 Vô hiệu hóa dữ liệu cũ hết hiệu lực: dịch={inv['invalidated_translations']}, TTS={inv['invalidated_tts']}"
                    )
                save_now()

            self.update_progress(0.4, "40%")

            # BƯỚC 2: DỊCH THUẬT CÓ NGỮ CẢNH & BẢO TOÀN CÂU ĐÃ DỊCH
            self.set_status("Đang dịch...")
            self.log("Đang dịch và đối chiếu từng câu (giữ nguyên các câu đã thành công)...")

            def on_translate_progress(done_count, total_count):
                ratio = 0.4 + (done_count / total_count) * 0.2
                self.update_progress(ratio, f"{int(ratio * 100)}%")

            had_pending_trans = any(s.get("translate_status") != "ok" for s in state["segments"])
            translate_state_segments(
                state,
                src="zh-cn",
                dest="vi",
                save_state_callback=save_now,
                progress_callback=on_translate_progress,
                log_callback=self.log,
            )
            state["stage"] = "translated"
            save_now()

            translated_texts = [s["translated"] for s in state["segments"]]
            if not os.path.exists(temp_txt) or had_pending_trans:
                with open(temp_txt, "w", encoding="utf-8") as f:
                    for line in translated_texts:
                        f.write(f"{line}\n")

            # BƯỚC 3: TẠO GIỌNG ĐỌC (CHỈ CHẠY LẠI CÂU CHƯA ĐẠT HOẶC SAI FINGERPRINT)
            self.set_status("Đang tạo giọng đọc...")
            self.log(f"Đang sinh giọng đọc tiếng Việt (tốc độ {voice.format_rate(rate_percent)})...")
            self.update_progress(0.6, "60%")

            tts_summary = voice.run_voice_generation(
                input_file=temp_txt,
                output_folder=temp_voice_dir,
                rate_percent=rate_percent,
                skip_existing=True,
                state=state,
                save_state_callback=save_now,
                log_callback=self.log,
            )
            self.update_progress(0.8, "80%")

            # BƯỚC 4: KIỂM TRA CHẶN MẤT LỜI THUYẾT MINH TRƯỚC KHI XUẤT VIDEO
            allow_missing = False
            if tts_summary["failed_indices"]:
                failed_str = ", ".join(str(i) for i in tts_summary["failed_indices"])
                proceed = self.ask_yesno_blocking(
                    "Cảnh báo thiếu giọng đọc",
                    f"Có {len(tts_summary['failed_indices'])} câu chưa tạo được MP3 hợp lệ (câu: {failed_str}).\n\n"
                    "Nếu tiếp tục xuất ngay, các câu này sẽ bị mất lời thuyết minh trong video.\n"
                    "Chọn 'No' để dừng xuất và giữ nguyên dữ liệu để chạy lại sau.\n"
                    "Chọn 'Yes' nếu bạn vẫn muốn xuất bỏ qua các câu lỗi.",
                )
                if not proceed:
                    raise RuntimeError(
                        f"Đã dừng xuất video để tránh mất lời ở các câu: {tts_summary['failed_indices']}. "
                        "Bạn có thể bấm 'BẮT ĐẦU / TIẾP TỤC' để chỉ tạo lại các câu lỗi."
                    )
                allow_missing = True

            # BƯỚC 5: GHÉP VIDEO (KIỂM TRA XUNG ĐỘT TIMELINE) & XUẤT SRT
            self.set_status("Đang ghép video...")
            self.log("Đang kiểm tra timeline và trộn âm thanh xuất video MP4...")
            self.update_progress(0.85, "85%")

            os.makedirs(self.output_dir, exist_ok=True)
            base_name = os.path.splitext(os.path.basename(video_path))[0]
            srt_dest = os.path.join(self.output_dir, f"DICH_{base_name}.srt")
            whisper_segments = [
                {"start": s["start"], "end": s["end"], "text": s["origin"]}
                for s in state["segments"]
            ]

            allow_conflicts = False
            try:
                mp4_path = ghepvid.auto_voice_over(
                    video_path,
                    segments=whisper_segments,
                    audio_folder=temp_voice_dir,
                    output_dir=self.output_dir,
                    bg_volume=bg_volume,
                    voice_volume=voice_volume,
                    allow_missing_audio=allow_missing,
                    allow_timeline_conflicts=False,
                    srt_output_path=srt_dest,
                    translated_texts=translated_texts,
                    sync_srt_to_voice=sync_srt,
                    log_callback=self.log,
                )
            except ghepvid.TimelineConflictError as tc_err:
                timeline_conflicts = tc_err.conflicts
                conflict_desc = "\n".join(
                    f"- Câu {c['index']}: tràn {c['overflow_seconds']:.2f}s, trễ {c['shifted_seconds']:.2f}s"
                    for c in timeline_conflicts[:5]
                )
                proceed_conflict = self.ask_yesno_blocking(
                    "Cảnh báo xung đột thời gian (tràn / lệch dây chuyền)",
                    f"Phát hiện {len(timeline_conflicts)} câu có thời lượng đọc dài hơn khoảng trống hoặc bị đẩy trễ:\n"
                    f"{conflict_desc}\n\n"
                    "Khuyến nghị: Chọn 'No' để dừng và tăng thanh trượt Tốc độ giọng đọc hoặc rút gọn câu trong tiengviet.txt.\n"
                    "Chọn 'Yes' nếu bạn muốn tiếp tục xuất video với timeline dịch chuyển (SRT sẽ đồng bộ theo giọng đọc nếu đã bật).",
                )
                if not proceed_conflict:
                    raise RuntimeError(
                        f"Đã dừng xuất video do xung đột thời gian ở các câu {[c['index'] for c in timeline_conflicts]}. "
                        "Hãy tăng tốc độ giọng đọc hoặc rút gọn câu trong tiengviet.txt rồi bấm 'BẮT ĐẦU / TIẾP TỤC'."
                    )
                allow_conflicts = True
                mp4_path = ghepvid.auto_voice_over(
                    video_path,
                    segments=whisper_segments,
                    audio_folder=temp_voice_dir,
                    output_dir=self.output_dir,
                    bg_volume=bg_volume,
                    voice_volume=voice_volume,
                    allow_missing_audio=allow_missing,
                    allow_timeline_conflicts=True,
                    srt_output_path=srt_dest,
                    translated_texts=translated_texts,
                    sync_srt_to_voice=sync_srt,
                    log_callback=self.log,
                )

            self.set_status("Đang xuất kết quả...")
            self.update_progress(0.95, "95%")
            self.log(f"✅ Đã xuất phụ đề SRT: {srt_dest}")

            has_warnings = (
                allow_missing
                or allow_conflicts
                or any(s.get("needs_review") for s in state["segments"])
            )
            state["stage"] = "completed_with_warnings" if has_warnings else "completed"
            save_now()

            self.update_progress(1.0, "100%")
            self.set_status("Hoàn thành (có cảnh báo)" if has_warnings else "Hoàn thành!")
            self.show_message(
                "info",
                "Thành công",
                f"Đã xuất video và phụ đề SRT vào thư mục:\n{self.output_dir}\n\n"
                f"Trạng thái: {state['stage']}\nDữ liệu trung gian được giữ lại tại:\n{work_dir}",
            )

        except Exception as e:
            self.log(f"❌ DỪNG XỬ LÝ (Dữ liệu trung gian được bảo toàn): {e}")
            self.update_progress(0, "Dừng / Lỗi!")
            self.set_status("Thất bại.")
            self.show_message("error", "Thông báo xử lý", f"{e}\n\nDữ liệu trung gian vẫn được giữ an toàn.")
        finally:
            if state is not None:
                report = pipeline_state.build_processing_report(
                    state,
                    mp4_path=mp4_path,
                    srt_path=srt_dest,
                    timeline_conflicts=timeline_conflicts,
                )
                self._log_processing_report(report)
            self.is_processing = False
            self.safe_ui(self._set_controls_state, True)


if __name__ == "__main__":
    app = AppTranslator()
    app.mainloop()
