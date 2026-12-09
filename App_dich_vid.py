import os
import shutil
import threading
import time
import customtkinter as ctk
from tkinter import filedialog, messagebox
import whisper
from googletrans import Translator

import voice
import ghepvid

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in os.environ.get("PATH", ""):
    os.environ["PATH"] = APP_DIR + os.pathsep + os.environ.get("PATH", "")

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
    """Dịch độc lập từng phân đoạn tiếng Trung sang tiếng Việt với retry và đối chiếu 1-1."""
    valid_segments = filter_valid_segments(segments)
    if not valid_segments:
        raise ValueError("Không tìm thấy lời thoại tiếng Trung hợp lệ trong video.")

    if translator is None:
        translator = Translator()

    records = []
    total = len(valid_segments)

    def emit(msg: str):
        if log_callback:
            log_callback(msg)

    emit("STT | Nội dung tiếng Trung | Nội dung tiếng Việt | Trạng thái")
    emit("-" * 72)

    for idx, seg in enumerate(valid_segments, start=1):
        origin_text = seg["text"]
        translated_text = ""
        last_error = None

        for attempt in range(1, max_retries + 1):
            try:
                res = translator.translate(origin_text, src=src, dest=dest)
                candidate = getattr(res, "text", None)
                if candidate is not None:
                    normalized = " ".join(str(candidate).splitlines()).strip()
                    if normalized:
                        translated_text = normalized
                        break
                last_error = ValueError("Kết quả dịch rỗng hoặc không hợp lệ")
            except Exception as exc:
                last_error = exc

            if attempt < max_retries:
                time.sleep(retry_delay * attempt)

        if not translated_text:
            emit(f"{idx} | {origin_text} | [LỖI] | THẤT BẠI ({last_error})")
            raise RuntimeError(f"Dịch thất bại tại câu {idx}: '{origin_text}' ({last_error})")

        records.append({
            "stt": idx,
            "start": float(seg.get("start", 0.0)),
            "end": float(seg.get("end", 0.0)),
            "origin": origin_text,
            "translated": translated_text,
            "status": "OK",
        })
        emit(f"{idx} | {origin_text} | {translated_text} | OK")

        if progress_callback:
            progress_callback(idx, total)

        if idx < total and request_delay > 0:
            time.sleep(request_delay)

    return valid_segments, records


class AppTranslator(ctk.CTk):
    def __init__(self):
        super().__init__()

        self._is_closing = False
        self.is_processing = False
        self.selected_video = None
        self.output_dir = os.path.join(APP_DIR, "KET_QUA")

        self.title("AI Video Translator (VidTrans)")
        self.geometry("800x780")
        self.minsize(650, 680)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(5, weight=3)

        # 1. TIÊU ĐỀ
        self.header_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.header_frame.grid(row=0, column=0, pady=(16, 8), sticky="nsew")
        self.header = ctk.CTkLabel(self.header_frame, text="AI VIDEO TRANSLATOR", font=("Segoe UI", 24, "bold"))
        self.header.pack()
        self.sub_header = ctk.CTkLabel(
            self.header_frame,
            text="Dịch video tiếng Trung sang thuyết minh & phụ đề tiếng Việt (.srt)",
            font=("Segoe UI", 13),
            text_color="gray",
        )
        self.sub_header.pack()

        # 2. KHU VỰC ĐIỀU KHIỂN CHÍNH
        self.control_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.control_frame.grid(row=1, column=0, padx=40, pady=8, sticky="nsew")
        self.control_frame.columnconfigure(0, weight=1)
        self.control_frame.columnconfigure(1, weight=1)

        self.btn_select = ctk.CTkButton(
            self.control_frame,
            text="📁 CHỌN VIDEO GỐC",
            command=self.select_video,
            height=46,
            font=("Segoe UI", 14, "bold"),
            fg_color="#3498db",
            corner_radius=12,
        )
        self.btn_select.grid(row=0, column=0, padx=10, sticky="ew")

        self.btn_start = ctk.CTkButton(
            self.control_frame,
            text="🚀 BẮT ĐẦU DỊCH",
            command=self.start_thread,
            state="disabled",
            height=46,
            font=("Segoe UI", 14, "bold"),
            fg_color="#555555",
            corner_radius=12,
        )
        self.btn_start.grid(row=0, column=1, padx=10, sticky="ew")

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

        # Tốc độ giọng đọc (-50% đến +100%)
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

        # Âm lượng giọng thuyết minh (10% đến 200%)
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

        # Âm lượng âm thanh gốc (0% đến 100%)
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
        """Đưa mọi thao tác cập nhật giao diện về main thread an toàn."""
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
        else:
            self.btn_start.configure(state="disabled", fg_color="#555555")
        self.rate_slider.configure(state=state)
        self.voice_vol_slider.configure(state=state)
        self.bg_vol_slider.configure(state=state)

    def select_video(self):
        if self.is_processing:
            return
        path = filedialog.askopenfilename(filetypes=[("Video files", "*.mp4 *.avi *.mkv *.mov")])
        if path:
            self.selected_video = path
            self.path_label.configure(text=f"Đã nạp: {os.path.basename(path)}", text_color="white")
            self.btn_start.configure(state="normal", fg_color="#2ecc71")
            self._apply_log(f"Đã chọn video: {path}")

    def cleanup_temp(self, temp_txt: str, temp_voice_dir: str):
        self.log("🧹 Đang dọn dẹp các file tạm...")
        if os.path.exists(temp_txt):
            os.remove(temp_txt)
        if os.path.exists(temp_voice_dir):
            shutil.rmtree(temp_voice_dir)
        self.log("✅ Hệ thống đã sạch sẽ.")

    def start_thread(self):
        if self.is_processing or not self.selected_video:
            return
        self.is_processing = True
        self._set_controls_state(False)
        rate_percent = self.rate_var.get()
        voice_volume = self.voice_vol_var.get()
        bg_volume = self.bg_vol_var.get()
        video_path = self.selected_video

        threading.Thread(
            target=self.full_process_logic,
            args=(video_path, rate_percent, voice_volume, bg_volume),
            daemon=True,
        ).start()

    def full_process_logic(self, video_path: str, rate_percent: int, voice_volume: float, bg_volume: float):
        temp_txt = os.path.join(APP_DIR, "tiengviet.txt")
        temp_voice_dir = os.path.join(APP_DIR, "voiceover_pro")

        try:
            self.update_progress(0, "0%")

            # BƯỚC 1: KHỞI ĐỘNG & NHẬN DẠNG WHISPER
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
            raw_segments = result.get("segments", [])
            valid_segments = filter_valid_segments(raw_segments)
            total_seg = len(valid_segments)
            self.update_progress(0.4, "40%")

            if total_seg == 0:
                raise ValueError("Không tìm thấy giọng nói hoặc lời thoại tiếng Trung hợp lệ trong video này!")

            # BƯỚC 2: DỊCH THUẬT ĐỘC LẬP & ĐỐI CHIẾU 1-1
            self.set_status("Đang dịch...")
            self.log(f"Tìm thấy {total_seg} câu thoại hợp lệ. Đang dịch từng câu sang tiếng Việt...")

            def on_translate_progress(done_count, total_count):
                ratio = 0.4 + (done_count / total_count) * 0.2
                self.update_progress(ratio, f"{int(ratio * 100)}%")

            valid_segments, records = translate_segments(
                valid_segments,
                src="zh-cn",
                dest="vi",
                progress_callback=on_translate_progress,
                log_callback=self.log,
            )

            translated_texts = [rec["translated"] for rec in records]
            with open(temp_txt, "w", encoding="utf-8") as f:
                for line in translated_texts:
                    f.write(f"{line}\n")

            self.log("✅ Đã dịch xong và xác nhận khớp 1-1 toàn bộ câu thoại.")

            # BƯỚC 3: TẠO GIỌNG ĐỌC AI
            self.set_status("Đang tạo giọng đọc...")
            self.log(f"Đang sinh giọng đọc tiếng Việt (tốc độ {voice.format_rate(rate_percent)})...")
            self.update_progress(0.6, "60%")

            tts_summary = voice.run_voice_generation(
                input_file=temp_txt,
                output_folder=temp_voice_dir,
                rate_percent=rate_percent,
                log_callback=self.log,
            )
            if tts_summary["succeeded"] == 0:
                raise RuntimeError("Không tạo được file giọng đọc tiếng Việt nào (kiểm tra kết nối mạng).")
            if tts_summary["failed_indices"]:
                self.log(f"⚠️ Một số câu tạo giọng đọc thất bại: {tts_summary['failed_indices']}")

            self.update_progress(0.8, "80%")

            # BƯỚC 4: GHÉP VIDEO (TÁI SỬ DỤNG SEGMENTS) & XUẤT SRT
            self.set_status("Đang ghép video...")
            self.log("Đang trộn âm thanh và xuất video MP4 (tái sử dụng timestamp Whisper)...")
            self.update_progress(0.85, "85%")

            os.makedirs(self.output_dir, exist_ok=True)
            base_name = os.path.splitext(os.path.basename(video_path))[0]
            srt_dest = os.path.join(self.output_dir, f"DICH_{base_name}.srt")

            raw_output = ghepvid.auto_voice_over(
                video_path,
                segments=valid_segments,
                audio_folder=temp_voice_dir,
                output_dir=self.output_dir,
                bg_volume=bg_volume,
                voice_volume=voice_volume,
                log_callback=self.log,
            )

            self.set_status("Đang xuất kết quả...")
            self.update_progress(0.95, "95%")
            ghepvid.write_srt_file(valid_segments, translated_texts, srt_dest)
            self.log(f"✅ Đã xuất phụ đề SRT: {srt_dest}")

            self.update_progress(1.0, "100%")
            self.set_status("Hoàn thành!")
            self.log(f"✨ THÀNH CÔNG:\n  - Video: {raw_output}\n  - Phụ đề: {srt_dest}")
            self.show_message(
                "info",
                "Thành công",
                f"Đã xuất video và phụ đề SRT vào thư mục:\n{self.output_dir}",
            )

        except Exception as e:
            self.log(f"❌ LỖI HỆ THỐNG: {e}")
            self.update_progress(0, "Lỗi!")
            self.set_status("Thất bại.")
            self.show_message("error", "Lỗi thực thi", f"Phát sinh lỗi: {e}")
        finally:
            try:
                self.cleanup_temp(temp_txt, temp_voice_dir)
            except Exception:
                pass
            self.is_processing = False
            self.safe_ui(self._set_controls_state, True)


if __name__ == "__main__":
    app = AppTranslator()
    app.mainloop()
