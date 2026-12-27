import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import runtime
import xml.etree.ElementTree as xml

ROOT = Path(__file__).resolve().parents[1]

class TestDistribution(TestCase):
    def test_resources_required(self):
        with TemporaryDirectory() as temp:
            p = Path(temp)
            with mock.patch.object(runtime.sys, "platform", "win32"):
                (p / "tesseract.exe").touch()
                self.assertIsNone(runtime.bundled_engine(p))
                (p / "tessdata").mkdir()
                (p / "tessdata/eng.traineddata").touch()
                self.assertEqual(runtime.bundled_engine(p),str(p / "tesseract.exe"))
            with mock.patch.object(runtime.sys, "platform", "darwin"):
                (p / "tesseract").touch()
                self.assertEqual(runtime.bundled_engine(p),str(p / "tesseract"))

    def test_writable_config(self):
        with TemporaryDirectory() as temp:
            with mock.patch.object(runtime.sys,"platform","win32"),mock.patch.dict(os.environ,{"LOCALAPPDATA":temp}):
                data=runtime.data_dir(True)
                self.assertTrue(data.is_dir())
                self.assertEqual(data.parent,Path(temp))
            with mock.patch.object(runtime.sys,"platform","darwin"),mock.patch.object(Path,"home",return_value=Path(temp)):
                self.assertEqual(runtime.data_dir(True).parent,Path(temp)/"Library/Application Support")

    def test_android_manifest(self):
        node=xml.parse(ROOT/"android/app/src/main/AndroidManifest.xml").getroot()
        ns="{http://schemas.android.com/apk/res/android}"
        permissions={p.attrib[ns+"name"]:p for p in node.findall("uses-permission")}
        self.assertIn("android.permission.FOREGROUND_SERVICE_MEDIA_PROJECTION",permissions)
        self.assertEqual(permissions["android.permission.INTERNET"].attrib["{http://schemas.android.com/tools}node"],"remove")
        self.assertEqual(node.find("application/service").attrib[ns+"exported"],"false")

    def test_release_versions(self):
        self.assertIn("versionName '"+runtime.VERSION+"'",(ROOT/"android/app/build.gradle").read_text(encoding="utf-8"))
