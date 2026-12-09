import customtkinter as ctk
from tkinter import filedialog, messagebox
import os
import threading
import whisper
from googletrans import Translator
import shutil
import voice
import ghepvid

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

class AppTranslator(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("AI Video Translator Pro - Auto Cleanup Edition")
        self.geometry("750x700") # Tăng chiều cao một chút để chứa thanh tiến trình
        self.minsize(600, 600)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=3)

        # 1. TIÊU ĐỀ
        self.header_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.header_frame.grid(row=0, column=0, pady=(20, 10), sticky="nsew")
        self.header = ctk.CTkLabel(self.header_frame, text="AI VIDEO TRANSLATOR", font=("Segoe UI", 24, "bold"))
        self.header.pack()
        self.sub_header = ctk.CTkLabel(self.header_frame, text="Dịch thuật, lồng tiếng & Tự động dọn dẹp rác", font=("Segoe UI", 13), text_color="gray")
        self.sub_header.pack()

        # 2. KHU VỰC ĐIỀU KHIỂN
        self.control_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.control_frame.grid(row=1, column=0, padx=40, pady=10, sticky="nsew")
        self.control_frame.columnconfigure(0, weight=1)
        self.control_frame.columnconfigure(1, weight=1)

        self.btn_select = ctk.CTkButton(
            self.control_frame, text="📁 CHỌN VIDEO GỐC", command=self.select_video,
            height=50, font=("Segoe UI", 14, "bold"), fg_color="#3498db", corner_radius=12
        )
        self.btn_select.grid(row=0, column=0, padx=10, sticky="ew")

        self.btn_start = ctk.CTkButton(
            self.control_frame, text="🚀 BẮT ĐẦU DỊCH", command=self.start_thread,
            state="disabled", height=50, font=("Segoe UI", 14, "bold"), fg_color="#555555", corner_radius=12
        )
        self.btn_start.grid(row=0, column=1, padx=10, sticky="ew")

        self.path_label = ctk.CTkLabel(self, text="Vui lòng chọn video để bắt đầu...", text_color="gray", font=("Segoe UI", 11))
        self.path_label.grid(row=2, column=0, pady=(0, 5))

        # --- THANH TIẾN TRÌNH & PHẦN TRĂM (%) ---
        self.progress_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.progress_frame.grid(row=3, column=0, padx=40, pady=(0, 10), sticky="ew")
        self.progress_frame.columnconfigure(0, weight=9)
        self.progress_frame.columnconfigure(1, weight=1)

        self.progress_bar = ctk.CTkProgressBar(self.progress_frame, orientation="horizontal", height=12, corner_radius=6)
        self.progress_bar.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.progress_bar.set(0) # Đặt về 0% ban đầu

        self.percent_label = ctk.CTkLabel(self.progress_frame, text="0%", font=("Segoe UI", 12, "bold"), text_color="#2ecc71")
        self.percent_label.grid(row=0, column=1, sticky="w")

        # 3. KHU VỰC NHẬT KÝ (LOG)
        self.log_frame = ctk.CTkFrame(self, corner_radius=15, fg_color="#2c3e50")
        self.log_frame.grid(row=4, column=0, padx=30, pady=10, sticky="nsew")
        self.grid_rowconfigure(4, weight=3) # Ép khung log co giãn tốt

        self.info_box = ctk.CTkTextbox(
            self.log_frame, fg_color="#1a252f", text_color="#ecf0f1", font=("Consolas", 12), border_width=0
        )
        self.info_box.pack(pady=15, padx=15, fill="both", expand=True)

        # 4. THANH TRẠNG THÁI & NÚT THOÁT
        self.bottom_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.bottom_frame.grid(row=5, column=0, pady=15, sticky="nsew")

        self.status_var = ctk.StringVar(value="Trạng thái: Sẵn sàng")
        self.status_label = ctk.CTkLabel(self.bottom_frame, textvariable=self.status_var, font=("Segoe UI", 12, "italic"))
        self.status_label.pack()

        self.btn_exit = ctk.CTkButton(
            self.bottom_frame, text="THOÁT CHƯƠNG TRÌNH", command=self.quit,
            fg_color="#e74c3c", hover_color="#c0392b", font=("Segoe UI", 13, "bold"), height=40, width=200
        )
        self.btn_exit.pack(pady=5)

    def update_progress(self, val, percent_text):
        """Hàm cập nhật giao diện an toàn từ Thread khác"""
        self.progress_bar.set(val)
        self.percent_label.configure(text=percent_text)

    def log(self, text):
        self.info_box.insert("end", f"> {text}\n")
        self.info_box.see("end")

    def select_video(self):
        path = filedialog.askopenfilename(filetypes=[("Video files", "*.mp4 *.avi *.mkv *.mov")])
        if path:
            self.selected_video = path
            self.path_label.configure(text=f"Đã nạp: {os.path.basename(path)}", text_color="white")
            self.btn_start.configure(state="normal", fg_color="#2ecc71")
            self.log(f"Đã chọn video: {os.path.basename(path)}")

    def cleanup(self):
        self.log("🧹 Đang dọn dẹp các file tạm...")
        for f in ["tiengviet.txt", "sub_vi.srt"]:
            if os.path.exists(f): os.remove(f)
        if os.path.exists("voiceover_pro"):
            shutil.rmtree("voiceover_pro")
        self.log("✅ Hệ thống đã sạch sẽ.")

    def start_thread(self):
        threading.Thread(target=self.full_process_logic, daemon=True).start()

    def full_process_logic(self):
        try:
            self.btn_start.configure(state="disabled")
            self.btn_select.configure(state="disabled")
            self.update_progress(0, "0%")
            
            # BƯỚC 1: KHỞI ĐỘNG WHISPER (10%)
            self.status_var.set("Trạng thái: Đang nạp mô hình AI...")
            self.log("Đang khởi động Whisper AI (Bản small)...")
            self.update_progress(0.1, "10%")
            model = whisper.load_model("small")
            
            # BƯỚC 2: NHẬN DIỆN (30%)
            self.status_var.set("Trạng thái: Đang phân tích âm thanh...")
            self.log("Mô hình đã nạp. Đang quét giọng nói video (Quá trình này chạy ngầm, xin đợi)...")
            self.update_progress(0.2, "20%")
            result = model.transcribe(self.selected_video, fp16=False, language="zh")
            segments = result['segments']
            total_seg = len(segments)
            self.update_progress(0.4, "40%")
            
            if total_seg == 0:
                raise Exception("Không tìm thấy giọng nói hoặc lời thoại nào trong video này!")

            # BƯỚC 3: DỊCH THUẬT SIÊU TỐC (ĐÃ SỬA: BATCHING ĐỂ TRÁNH TIMEOUT)
            self.status_var.set("Trạng thái: Đang dịch thuật văn bản...")
            self.log(f"Tìm thấy {total_seg} câu thoại. Tiến hành dịch siêu tốc sang Tiếng Việt...")
            translator = Translator()
            
            # Trích xuất toàn bộ danh sách chữ tiếng Trung cần dịch
            chinese_texts = [seg['text'] for seg in segments]
            
            # Gửi duy nhất 1 yêu cầu dịch cho toàn bộ danh sách
            translations = translator.translate(chinese_texts, src='zh-cn', dest='vi')
            
            # Ghi kết quả dịch mượt mà vào file và cập nhật tiến trình (40% -> 60%)
            with open("tiengviet.txt", "w", encoding="utf-8") as f:
                for idx, translated_item in enumerate(translations):
                    f.write(f"{translated_item.text}\n")
                    
                    # Cập nhật thanh tiến trình tăng dần đều theo từng câu thoại
                    progress_ratio = 0.4 + ((idx + 1) / total_seg) * 0.2
                    self.update_progress(progress_ratio, f"{int(progress_ratio * 100)}%")
            
            self.log("✅ Đã dịch xong toàn bộ văn bản siêu tốc.")

            # BƯỚC 4: TẠO GIỌNG ĐỌC AI (60% -> 80%)
            self.status_var.set("Trạng thái: Đang sinh giọng đọc thuyết minh...")
            self.log("Bắt đầu chuyển đổi văn bản sang giọng đọc Tiếng Việt...")
            self.update_progress(0.6, "60%")
            
            voice.run_voice_generation() 
            self.update_progress(0.8, "80%")

            # BƯỚC 5: GHÉP VIDEO & XUẤT THƯ MỤC (80% -> 95%)
            self.status_var.set("Trạng thái: Đang render video cuối cùng...")
            self.log("Đang thực hiện trộn âm thanh và xuất video (MoviePy đang xử lý)...")
            self.update_progress(0.85, "85%")
            raw_output = ghepvid.auto_voice_over(self.selected_video)

            self.status_var.set("Trạng thái: Đang lưu trữ kết quả...")
            self.update_progress(0.93, "93%")
            output_dir = "KET_QUA"
            if not os.path.exists(output_dir):
                os.makedirs(output_dir)
            
            final_dest = os.path.join(output_dir, os.path.basename(raw_output))
            if os.path.exists(final_dest): os.remove(final_dest)
            shutil.move(raw_output, final_dest)

            # BƯỚC 6: DỌN DẸP SẠCH SẼ (100%)
            self.cleanup()
            self.update_progress(1.0, "100%")
            
            self.status_var.set("Trạng thái: Hoàn thành xuất sắc!")
            self.log(f"✨ THÀNH CÔNG: Video nằm trong thư mục '{output_dir}'")
            messagebox.showinfo("Thành công", f"Video đã được dịch và lưu vào thư mục KET_QUA!")

        except Exception as e:
            self.log(f"❌ LỖI HỆ THỐNG: {str(e)}")
            messagebox.showerror("Lỗi thực thi", f"Phát sinh lỗi: {str(e)}")
            self.update_progress(0, "Lỗi!")
            self.status_var.set("Trạng thái: Bị lỗi dừng lại.")
        finally:
            self.btn_start.configure(state="normal")
            self.btn_select.configure(state="normal")

if __name__ == "__main__":
    app = AppTranslator()
    app.mainloop()