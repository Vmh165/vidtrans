# Tổng quan dự án (`PROJECT_OVERVIEW.md`)

## 1. Mục tiêu

`dichvid` là phần mềm desktop chạy trên Windows giúp tự động hóa quy trình dịch và lồng tiếng video từ tiếng Trung (`zh`) sang tiếng Việt (`vi`) với giao diện đồ họa đơn giản, phù hợp cho người dùng cuối không rành dòng lệnh.

## 2. Các thành phần chính

1. **Giao diện & Điều phối (`App_dich_vid.py`):**
   - Lớp `AppTranslator` kế thừa `customtkinter.CTk`.
   - Cung cấp UI chọn video, hiển thị thanh tiến trình, log xử lý và chạy pipeline trong một `threading.Thread` nền (`daemon=True`).
2. **Nhận diện giọng nói (`whisper`):**
   - Sử dụng `openai-whisper` (model `small` trong app chính, `tiny` trong `main.py`) để chuyển lời nói tiếng Trung thành các đoạn văn bản có mốc thời gian (`segments` với `start`, `end`, `text`).
3. **Dịch thuật (`googletrans` / `utils.py`):**
   - App chính dùng `googletrans.Translator().translate(..., src='zh-cn', dest='vi')` theo batch để dịch toàn bộ danh sách câu thoại.
   - Module `utils.py` chứa hàm dự phòng dịch offline qua `argostranslate` (Trung → Anh → Việt), nhưng chưa được tích hợp vào `App_dich_vid.py` và chưa có thư viện `argostranslate` trong `.venv`.
4. **Tổng hợp giọng nói (`voice.py`):**
   - Sử dụng `edge_tts` (bất đồng bộ `asyncio`) để đọc file `tiengviet.txt` và xuất từng câu thành `voiceover_pro/ms_cau_<stt>.mp3`.
5. **Ghép video & âm thanh (`ghepvid.py`):**
   - Sử dụng `moviepy` để hạ âm lượng audio gốc xuống `0.15`, chèn từng đoạn `ms_cau_<stt>.mp3` theo thuật toán dòng thời gian động (tránh chồng lấn lời thoại), và xuất file `.mp4` (`libx264` + `aac`).
6. **Đóng gói (`App_dich_vid.spec`):**
   - File cấu hình PyInstaller gom `App_dich_vid.py`, `ghepvid.py`, `voice.py` cùng các tài nguyên của `customtkinter`, `whisper`, `imageio` thành ứng dụng Windows độc lập.
