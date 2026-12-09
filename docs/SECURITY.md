# Bảo mật (`SECURITY.md`)

## 1. Kết quả kiểm tra bảo mật mã nguồn

Đã quét toàn bộ file mã nguồn (`App_dich_vid.py`, `ghepvid.py`, `voice.py`, `main.py`, `utils.py`, `App_dich_vid.spec`):

- **API key / Token / Mật khẩu:** Không phát hiện secret nào được hardcode trong mã nguồn.
- **File `.env` / Credentials:** Không có file `.env` hay file chứa thông tin xác thực trong dự án.
- **Database / SQL Injection:** Dự án không sử dụng cơ sở dữ liệu.
- **Lệnh hệ thống / Command Injection:** Không sử dụng `os.system`, `subprocess`, `eval`, `exec` hay `pickle` trực tiếp trong mã nguồn dự án.

## 2. Rủi ro và điểm cần lưu ý

1. **Đầu vào file video & đường dẫn:**
   - `App_dich_vid.py` lấy đường dẫn qua `filedialog.askopenfilename`, sau đó truyền vào `ghepvid.auto_voice_over(video_input_path)`.
   - `ghepvid.py` lấy `base_name = os.path.basename(video_input_path).split('.')[0]` — nếu tên file có nhiều dấu chấm (ví dụ `video.v1.mp4`), tên đầu ra sẽ chỉ lấy phần trước dấu chấm đầu tiên (`DICH_video.mp4`). Khuyến nghị dùng `os.path.splitext(...)` trong các bản nâng cấp sau.
2. **Dịch vụ bên thứ ba không chính thức (`googletrans==3.1.0a0`):**
   - `googletrans` gọi endpoint web không chính thức của Google Translate, dễ bị rate-limit hoặc lỗi khi dịch chuỗi dài/chứa ký tự đặc biệt.
3. **File tạm ở thư mục làm việc (`CWD`):**
   - `tiengviet.txt`, `voiceover_pro/` và `temp-audio.m4a` được tạo trực tiếp tại thư mục làm việc hiện tại; nếu nhiều phiên chạy song song cùng thư mục sẽ ghi đè dữ liệu của nhau.
4. **Bảo vệ dữ liệu cá nhân & file dung lượng lớn trên Git:**
   - `.gitignore` đã cấu hình chặn `.env*`, `*.key`, `*.pem`, `credentials.json`, `.venv/`, `ttbt/` (video mẫu), `KET_QUA/` (video xuất ra), `ffmpeg.exe`, `ffprobe.exe`, `build/`, `dist/`.

## 3. Khuyến nghị bảo mật

- Tuyệt đối không commit video cá nhân (`ttbt/`, `KET_QUA/`), file `.env` hoặc API key (nếu sau này tích hợp OpenAI API / Gemini API / Google Cloud Translation).
- Nếu bổ sung tính năng dùng API key trong tương lai, hãy đọc từ biến môi trường qua `python-dotenv` và cung cấp file `.env.example` chỉ chứa tên biến.
