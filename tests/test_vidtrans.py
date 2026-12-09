import asyncio
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import App_dich_vid
import ghepvid
import voice


class FakeTranslator:
    """Translator giả lập để kiểm thử dịch độc lập từng câu và xử lý lỗi mạng."""

    def __init__(self, mapping=None, fail_on=None):
        self.mapping = mapping or {}
        self.fail_on = set(fail_on or [])
        self.calls = []

    def translate(self, text, src="zh-cn", dest="vi"):
        self.calls.append(text)
        if text in self.fail_on:
            raise ConnectionError("Simulated network error")
        return SimpleNamespace(text=self.mapping.get(text, f"VI:{text}"))


class TestTranslationAndPipeline(unittest.TestCase):
    def test_distinct_chinese_sentences_translate_independently(self):
        segments = [
            {"start": 0.0, "end": 1.5, "text": "你好"},
            {"start": 1.6, "end": 3.0, "text": "今天天气很好"},
            {"start": 3.2, "end": 4.5, "text": "电风扇"},
        ]
        fake = FakeTranslator({
            "你好": "Xin chào",
            "今天天气很好": "Hôm nay thời tiết rất đẹp",
            "电风扇": "Quạt điện",
        })
        valid_segs, records = App_dich_vid.translate_segments(
            segments, translator=fake, retry_delay=0.0
        )
        self.assertEqual(len(valid_segs), 3)
        self.assertEqual([r["translated"] for r in records], [
            "Xin chào",
            "Hôm nay thời tiết rất đẹp",
            "Quạt điện",
        ])
        self.assertEqual(fake.calls, ["你好", "今天天气很好", "电风扇"])

    def test_legitimate_identical_translations_preserved(self):
        segments = [
            {"start": 0.0, "end": 1.0, "text": "谢谢"},
            {"start": 1.2, "end": 2.0, "text": "谢谢"},
        ]
        fake = FakeTranslator({"谢谢": "Cảm ơn"})
        _, records = App_dich_vid.translate_segments(
            segments, translator=fake, retry_delay=0.0
        )
        self.assertEqual([r["translated"] for r in records], ["Cảm ơn", "Cảm ơn"])

    def test_translation_network_error_raises_instead_of_fallback_word(self):
        segments = [
            {"start": 0.0, "end": 1.0, "text": "你好"},
            {"start": 1.2, "end": 2.0, "text": "坏了"},
        ]
        fake = FakeTranslator({"你好": "Xin chào"}, fail_on={"坏了"})
        with self.assertRaises(RuntimeError) as ctx:
            App_dich_vid.translate_segments(
                segments, translator=fake, max_retries=2, retry_delay=0.0
            )
        self.assertIn("câu 2", str(ctx.exception))

    def test_empty_whisper_segments_raises(self):
        with self.assertRaises(ValueError):
            App_dich_vid.translate_segments([], translator=FakeTranslator(), retry_delay=0.0)
        with self.assertRaises(ValueError):
            App_dich_vid.translate_segments(
                [{"start": 0.0, "end": 1.0, "text": "   \n "}],
                translator=FakeTranslator(),
                retry_delay=0.0,
            )

    def test_newline_in_translation_is_normalized(self):
        segments = [{"start": 0.0, "end": 1.0, "text": "第一句"}]
        fake = FakeTranslator({"第一句": "Câu một\nDòng hai"})
        _, records = App_dich_vid.translate_segments(
            segments, translator=fake, retry_delay=0.0
        )
        self.assertEqual(records[0]["translated"], "Câu một Dòng hai")


class TestSRTAndTimeline(unittest.TestCase):
    def test_format_srt_timestamp(self):
        self.assertEqual(ghepvid.format_srt_timestamp(0), "00:00:00,000")
        self.assertEqual(ghepvid.format_srt_timestamp(65.432), "00:01:05,432")
        self.assertEqual(ghepvid.format_srt_timestamp(3661.005), "01:01:01,005")

    def test_write_srt_utf8_with_vietnamese_path_and_multi_dot(self):
        segments = [
            {"start": 0.5, "end": 2.0, "text": "A"},
            {"start": 1.8, "end": 3.5, "text": "B"},  # overlap test -> clamped
        ]
        texts = ["Xin chào các bạn", "Chúc một ngày tốt lành"]
        with tempfile.TemporaryDirectory() as tmp:
            sub_dir = os.path.join(tmp, "thư mục tiếng việt")
            srt_path = os.path.join(sub_dir, "DICH_video.test.v2.srt")
            ghepvid.write_srt_file(segments, texts, srt_path)
            self.assertTrue(os.path.exists(srt_path))
            with open(srt_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("1\n00:00:00,500 --> 00:00:02,000\nXin chào các bạn", content)
            self.assertIn("2\n00:00:02,000 --> 00:00:03,500\nChúc một ngày tốt lành", content)

    def test_dynamic_timeline_prevents_overlap(self):
        segments = [
            {"start": 0.5, "end": 1.5},
            {"start": 1.8, "end": 2.5},
            {"start": 10.0, "end": 11.0},
        ]
        durations = [2.0, 1.0, None]
        timeline = ghepvid.compute_dynamic_timeline(segments, durations, pause_seconds=0.2)
        self.assertAlmostEqual(timeline[0], 0.5)
        self.assertAlmostEqual(timeline[1], 2.7)  # 0.5 + 2.0 + 0.2
        self.assertIsNone(timeline[2])


class TestVoiceAndGhepVidEdgeCases(unittest.TestCase):
    def test_voice_rate_clamping(self):
        self.assertEqual(voice.format_rate(-100), "-50%")
        self.assertEqual(voice.format_rate(20), "+20%")
        self.assertEqual(voice.format_rate(200), "+100%")

    def test_tts_partial_failure_creates_zero_byte_placeholder_and_continues(self):
        with tempfile.TemporaryDirectory() as tmp:
            txt_path = os.path.join(tmp, "tiengviet.txt")
            out_dir = os.path.join(tmp, "voiceover_pro")
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write("Câu một\nCâu hai lỗi\n")

            class FakeCommunicate:
                def __init__(self, text, v, rate="+20%"):
                    self.text = text

                async def save(self, filename):
                    if "lỗi" in self.text:
                        raise RuntimeError("TTS fail")
                    with open(filename, "wb") as fp:
                        fp.write(b"FAKE_MP3_DATA")

            with patch.object(voice.edge_tts, "Communicate", FakeCommunicate):
                with patch.object(voice.asyncio, "sleep", new=AsyncMock()):
                    summary = voice.run_voice_generation(
                        input_file=txt_path,
                        output_folder=out_dir,
                        max_retries=2,
                    )
            self.assertEqual(summary["total"], 2)
            self.assertEqual(summary["succeeded"], 1)
            self.assertEqual(summary["failed_indices"], [2])
            self.assertGreater(os.path.getsize(os.path.join(out_dir, "ms_cau_1.mp3")), 0)
            self.assertEqual(os.path.getsize(os.path.join(out_dir, "ms_cau_2.mp3")), 0)

    def test_auto_voice_over_no_original_audio_and_multi_dot_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            video_dir = os.path.join(tmp, "thư mục có dấu")
            os.makedirs(video_dir, exist_ok=True)
            video_path = os.path.join(video_dir, "clip.sample.v1.mp4")
            with open(video_path, "wb") as f:
                f.write(b"fake_video")

            audio_dir = os.path.join(tmp, "voiceover_pro")
            os.makedirs(audio_dir, exist_ok=True)
            out_dir = os.path.join(tmp, "KET_QUA")

            mock_video = MagicMock()
            mock_video.audio = None
            mock_video.duration = 5.0
            mock_video.set_duration.return_value = mock_video

            with patch.object(ghepvid, "VideoFileClip", return_value=mock_video):
                out_path = ghepvid.auto_voice_over(
                    video_path,
                    segments=[{"start": 0.0, "end": 1.0, "text": "你好"}],
                    audio_folder=audio_dir,
                    output_dir=out_dir,
                )

            self.assertEqual(os.path.basename(out_path), "DICH_clip.sample.v1.mp4")
            mock_video.write_videofile.assert_called_once()
            mock_video.close.assert_called()


if __name__ == "__main__":
    unittest.main()
