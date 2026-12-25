import tempfile
import unittest
from pathlib import Path

import second_brain as sb

NEWEST_FIRST = "MODEL: <p>Red</p>\nUSER: <p>And a rose?</p>\nMODEL: <p>Blue</p>\nUSER: <p>What colour is the sky?</p>\n"
OLDEST_FIRST = "USER: <p>What colour is the sky?</p>\nMODEL: <p>Blue</p>\nUSER: <p>And a rose?</p>\nMODEL: <p>Red</p>\n"


class NotebookOrderTest(unittest.TestCase):
    def read(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Chat Session - test.html"
            path.write_text(text, encoding="utf-8")
            return sb.notebook_messages_from_html(path, "thread:test")

    def test_newest_first_is_turned_round(self):
        got = self.read(NEWEST_FIRST)
        self.assertEqual([m["content_text"] for m in got], ["What colour is the sky?", "Blue", "And a rose?", "Red"])
        self.assertEqual([m["message_index"] for m in got], [0, 1, 2, 3])

    def test_ids_still_point_to_the_place_in_the_file(self):
        got = self.read(NEWEST_FIRST)
        self.assertTrue(got[0]["source_link"].endswith("#message=3"))
        self.assertEqual(got[0]["external_message_id"].split(":")[1], "3")

    def test_oldest_first_is_left_alone(self):
        got = self.read(OLDEST_FIRST)
        self.assertEqual([m["content_text"] for m in got], ["What colour is the sky?", "Blue", "And a rose?", "Red"])
        self.assertTrue(got[0]["source_link"].endswith("#message=0"))

    def test_empty_file(self):
        self.assertEqual(self.read(""), [])


if __name__ == "__main__":
    unittest.main()
