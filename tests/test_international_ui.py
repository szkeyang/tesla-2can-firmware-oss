"""Offline checks for bilingual resources and the on-device page selector."""
import gzip
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build_dashboard as build


class InternationalUI(unittest.TestCase):
    def test_pages(self):
        source = build.SOURCE.read_text(encoding="utf-8")
        strings = json.loads((ROOT / "tools/dashboard.en.json").read_text(encoding="utf-8"))
        en = build.english_page(source, strings)
        header = build.HEADER.read_text(encoding="utf-8")
        for symbol, page in (("INDEX_HTML_GZ", source), ("INDEX_HTML_EN_GZ", en)):
            data = header.split(symbol + "[] PROGMEM = {", 1)[1].split("};", 1)[0]
            payload = bytes(int(v, 16) for v in re.findall(r"0x(..)", data))
            self.assertLess(len(payload), build.MAX_EMBEDDED_GZIP_BYTES)
            self.assertEqual(gzip.decompress(payload).decode(), build.minify_dashboard(page))
        self.assertIn('<html lang="en">', en)
        self.assertIn('Select your vehicle.', en)
        self.assertIn('Cabin heating', en)
        self.assertIn('Firmware update', en)
        self.assertNotRegex(build.minify_dashboard(en).replace("中文", ""), build.HAN)
        # Commands, endpoints and DOM bindings must be identical in both languages.
        for pattern in (r"/api/[\w/-]+", r'\bid="[^"]*"', r'data-[\w-]+="[^"]*"'):
            self.assertEqual(re.findall(pattern, source), re.findall(pattern, en))
        bms = header.split('BMS_PAGE_EN_HTML[] PROGMEM = R"HTML(')[1].split(')HTML";')[0]
        self.assertIn('Battery health', bms)
        self.assertNotRegex(bms, build.HAN)
        with self.assertRaises(ValueError):
            build.english_page("<div>缺少翻译</div>", strings)

    def test_language_priority(self):
        web = (ROOT / "web_api.h").read_text()
        start = web.index("static bool useEnglishUi()")
        selector = web[start:web.index("\n}", start) + 2]
        fixture = r'''
#include <algorithm>
#include <cassert>
#include <cctype>
#include <string>
struct String : std::string {
  using std::string::string;
  using std::string::operator=;
  int indexOf(const char* s) const { return find(s) == npos ? -1 : (int)find(s); }
  bool startsWith(const char* s) const { return find(s) == 0; }
  void toLowerCase() { std::transform(begin(), end(), begin(), ::tolower); }
  void trim() { erase(0, find_first_not_of(" ")); }
  void replace(const char*, const char*) { erase(std::remove(begin(), end(), ' '), end()); }
};
struct {
  String language, cookies, query;
  String arg(const String &key) { assert(key == "ui"); return query; }
  String header(const String &name) { return name == "Cookie" ? cookies : language; }
} server;
'''
        cases = r'''
int main() {
  assert(useEnglishUi());
  server.language = "zh-Hant-TW,zh;q=0.9,en;q=0.8";
  assert(!useEnglishUi());
  server.cookies = "other_t2can_ui=en; unrelated=1";
  assert(!useEnglishUi());
  server.cookies = "x=1; t2can_ui=en; other=1";
  assert(useEnglishUi());
  server.query = "auto";
  assert(!useEnglishUi());
  server.query = "zh";
  assert(!useEnglishUi());
  server.query = "";
  server.language = "fr-FR,zh;q=0.8";
  server.cookies = "";
  assert(useEnglishUi());
  server.cookies = "t2can_ui=zh";
  assert(!useEnglishUi());
  server.query = "en";
  assert(useEnglishUi());
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            exe = str(Path(tmp) / "ui")
            subprocess.run(["c++", "-std=c++17", "-x", "c++", "-", "-o", exe],
                           input=fixture + selector + cases, text=True, check=True)
            subprocess.run([exe], check=True)


if __name__ == "__main__":
    unittest.main()
