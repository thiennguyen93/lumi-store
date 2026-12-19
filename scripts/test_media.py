"""Store media (`store-media/<id>/<slot>/`): the featured hero's cover, clip
and focus track, held to `store-media/slots.json`.

  python3 -m unittest discover -s scripts -p 'test_*.py'
"""

import json
import shutil
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish  # noqa: E402

ID = "dev.you.thing"
SLOTS = {
    "v2-discover-hero": {
        "kit": "v2",
        "cover": {"width": 1264, "height": 500, "maxBytes": 1048576},
        "preview": {"width": 858, "height": 500, "maxSeconds": 15, "maxBytes": 4194304},
    },
    "still-only": {"kit": "v9", "cover": {"width": 4, "height": 2, "maxBytes": 4096}},
}


def png(width: int, height: int) -> bytes:
    """A real, tiny PNG of that size."""
    raw = b"".join(b"\x00" + b"\x00\x00\x00" * width for _ in range(height))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", 8 + len(body)) + kind + body


def mp4(seconds: float, width: int, height: int) -> bytes:
    """The boxes `mp4_info` reads: ftyp, then moov with mvhd and a trak's tkhd."""
    timescale = 1000
    mvhd = b"\x00\x00\x00\x00" + b"\x00" * 8 + struct.pack(">II", timescale, int(seconds * timescale)) + b"\x00" * 80
    tkhd = b"\x00\x00\x00\x00" + b"\x00" * 72 + struct.pack(">II", width << 16, height << 16)
    return box(b"ftyp", b"isom\x00\x00\x02\x00isomiso2") + box(b"moov", box(b"mvhd", mvhd) + box(b"trak", box(b"tkhd", tkhd)))


FOCUS = json.dumps({"fps": 30, "step": 3, "points": [[0.5, 0.5], [0.6, 0.4]]}).encode()


class Media(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        patcher = mock.patch.object(publish, "media_dir", lambda: self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.dir)

    def put(self, slot: str, name: str, data: bytes):
        folder = self.dir / ID / slot
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)

    def refusal(self) -> str:
        with self.assertRaises(SystemExit) as caught:
            publish.media_of(ID, SLOTS)
        return str(caught.exception.code)

    def test_none_is_nothing(self):
        self.assertEqual(publish.media_of(ID, SLOTS), {})

    def test_a_full_slot_is_read(self):
        self.put("v2-discover-hero", "cover.png", png(1264, 500))
        self.put("v2-discover-hero", "preview.mp4", mp4(12, 858, 500))
        self.put("v2-discover-hero", "preview.focus.json", FOCUS)
        media = publish.media_of(ID, SLOTS)
        self.assertEqual(sorted(media["v2-discover-hero"]), ["cover", "focus", "preview"])
        self.assertEqual(media["v2-discover-hero"]["preview"][1], "mp4")

    def test_a_cover_alone_is_enough(self):
        self.put("still-only", "cover.png", png(4, 2))
        self.assertEqual(list(publish.media_of(ID, SLOTS)["still-only"]), ["cover"])

    def test_an_unknown_slot_is_refused(self):
        self.put("v3-somewhere", "cover.png", png(4, 2))
        self.assertIn("not a slot", self.refusal())

    def test_an_unknown_file_is_refused(self):
        self.put("still-only", "cover.png", png(4, 2))
        self.put("still-only", "notes.txt", b"hi")
        self.assertIn("is not one of", self.refusal())

    def test_a_cover_must_be_there(self):
        self.put("v2-discover-hero", "preview.mp4", mp4(12, 858, 500))
        self.assertIn("starts with its cover", self.refusal())

    def test_a_cover_of_the_wrong_size_is_refused(self):
        self.put("v2-discover-hero", "cover.png", png(1200, 500))
        self.assertIn("1200×500", self.refusal())

    def test_a_cover_must_be_what_it_is_named(self):
        self.put("still-only", "cover.jpg", png(4, 2))
        self.assertIn("not the JPG", self.refusal())

    def test_a_clip_of_the_wrong_size_or_length_is_refused(self):
        self.put("v2-discover-hero", "cover.png", png(1264, 500))
        self.put("v2-discover-hero", "preview.mp4", mp4(12, 1280, 720))
        self.assertIn("1280×720", self.refusal())
        self.put("v2-discover-hero", "preview.mp4", mp4(20, 858, 500))
        self.assertIn("runs 20.0 s", self.refusal())

    def test_something_else_named_mp4_is_refused(self):
        self.put("v2-discover-hero", "cover.png", png(1264, 500))
        self.put("v2-discover-hero", "preview.mp4", b"<html>not a video</html>")
        self.assertIn("not an MP4", self.refusal())

    def test_a_slot_without_clips_takes_none(self):
        self.put("still-only", "cover.png", png(4, 2))
        self.put("still-only", "preview.mp4", mp4(5, 4, 2))
        self.assertIn("takes no clip", self.refusal())

    def test_a_focus_track_goes_with_a_clip(self):
        self.put("v2-discover-hero", "cover.png", png(1264, 500))
        self.put("v2-discover-hero", "preview.focus.json", FOCUS)
        self.assertIn("goes with a preview", self.refusal())

    def test_a_focus_track_stays_inside_the_clip(self):
        self.put("v2-discover-hero", "cover.png", png(1264, 500))
        self.put("v2-discover-hero", "preview.mp4", mp4(12, 858, 500))
        for bad in (
            {"fps": 30, "step": 3, "points": [[1.4, 0.5]]},
            {"fps": 30, "step": 3, "points": [["0.5", 0.5]]},
            {"fps": 30, "step": 3, "points": [[0.5, 0.5]], "url": "https://example.com"},
            [[0.5, 0.5]],
        ):
            self.put("v2-discover-hero", "preview.focus.json", json.dumps(bad).encode())
            self.assertIn("focus track", self.refusal(), bad)

    def test_a_symlink_is_refused(self):
        self.put("still-only", "cover.png", png(4, 2))
        (self.dir / ID / "still-only" / "preview.mp4").symlink_to("/etc/hosts")
        self.assertIn("is not one of", self.refusal())


class Readers(unittest.TestCase):
    def test_png_and_mp4_sizes(self):
        self.assertEqual(publish.png_size(png(1264, 500)), (1264, 500))
        self.assertEqual(publish.mp4_info(mp4(12, 858, 500)), (12.0, 858, 500))
        self.assertIsNone(publish.png_size(b"GIF89a"))
        self.assertIsNone(publish.mp4_info(b"\x00" * 64))

    def test_the_real_clips_read_as_they_were_rendered(self):
        clip = publish.ROOT / "store-media" / "dev.thiennguyen.clipboard" / "v2-discover-hero" / "preview.mp4"
        if not clip.exists():
            self.skipTest("no store media checked out")
        seconds, width, height = publish.mp4_info(clip.read_bytes())
        self.assertEqual((width, height), (858, 500))
        self.assertAlmostEqual(seconds, 12, delta=0.1)


class TheStoresOwnMedia(unittest.TestCase):
    def test_every_listed_set_passes(self):
        slots = publish.media_slots()
        for folder in sorted(publish.media_dir().iterdir()):
            if folder.is_dir():
                media = publish.media_of(folder.name, slots)
                self.assertTrue(media, folder.name)


if __name__ == "__main__":
    unittest.main()
