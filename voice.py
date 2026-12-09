import asyncio
import edge_tts
import os

async def generate_voice_internal():
    INPUT_FILE = "tiengviet.txt"
    OUTPUT_FOLDER = "voiceover_pro"
    VOICE = "vi-VN-NamMinhNeural" 

    if not os.path.exists(OUTPUT_FOLDER): os.mkdir(OUTPUT_FOLDER)
    with open(INPUT_FILE, "r", encoding="utf-8") as f:
        lines = [line.strip() for line in f.readlines() if line.strip()]

    for i, text in enumerate(lines):
        filename = f"{OUTPUT_FOLDER}/ms_cau_{i+1}.mp3"
        
        # Thử lại tối đa 5 lần nếu lỗi mạng
        for attempt in range(5):
            try:
                communicate = edge_tts.Communicate(text, VOICE, rate="+20%")
                await communicate.save(filename)
                if os.path.getsize(filename) > 0: # Kiểm tra file có dữ liệu không
                    print(f"✅ Thành công câu {i+1}")
                    break
            except Exception as e:
                print(f"⚠️ Thử lại lần {attempt+1} cho câu {i+1}...")
                await asyncio.sleep(1) # Đợi 1 giây trước khi thử lại
        else:
            print(f"❌ Thất bại hoàn toàn câu {i+1}")
            # Tạo một file trắng để MoviePy không bị crash
            with open(filename, 'wb') as f: f.write(b'') 

def run_voice_generation():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(generate_voice_internal())
    loop.close()