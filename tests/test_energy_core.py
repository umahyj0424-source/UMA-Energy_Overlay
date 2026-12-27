import unittest
from PIL import Image, ImageDraw
from energy_core import EnergyCounter, CapAwareCounter, EnergyOCR, parse_energy, warm_text_mask


class TestParse(unittest.TestCase):
    def test_auto(self):
        self.assertEqual(parse_energy("35/104"),(35,104))
        self.assertEqual(parse_energy("0/120"),(0,120))
        self.assertIsNone(parse_energy("35/104",100))
        for bad in ["35/1","35/06","35/1048","105/104","35 104","35/999"]:
            self.assertIsNone(parse_energy(bad),bad)

    def test_strict(self):
        self.assertEqual(parse_energy("71 / 100", 100), (71, 100))
        self.assertEqual(parse_energy("0/100\n", 100), (0, 100))
        self.assertEqual(parse_energy("119/120", 120), (119,120))
        for bad in ["71/10", "71/108", "171/100", "100", "71100", "abc71/100", "71/100 7", ""]:
            self.assertIsNone(parse_energy(bad, 100),bad)


class TestCounter(unittest.TestCase):
    def setUp(self):
        self.c=EnergyCounter(3)

    def accept(self, value):
        self.c.feed(value)
        self.c.feed(value)
        return self.c.feed(value)

    def test_accumulation_recovery_reset(self):
        self.assertEqual(self.accept(100).kind,"baseline")
        self.assertEqual(self.accept(71).spent,29)
        self.assertEqual(self.accept(90).kind,"recovered")
        self.assertEqual(self.accept(60).total,59)
        self.c.reset()
        self.assertEqual(self.accept(100).total,0)
        self.assertEqual(self.accept(82).total,18)

    def test_glitch(self):
        self.accept(100)
        self.c.feed(10)
        self.c.feed(10)
        self.c.feed(None)
        self.c.feed(10)
        self.accept(100)
        self.assertEqual(self.c.total,0)
        self.assertEqual(self.accept(75).total,25)

    def test_duplicate(self):
        self.accept(95)
        self.accept(75)
        for _ in range(10): self.c.feed(75)
        self.assertEqual(self.c.total,20)

    def test_gap_and_pause(self):
        self.accept(100)
        self.c.feed(None)
        self.c.feed(None)
        self.assertEqual(self.accept(60).total,40)
        self.c.rebase()
        self.assertEqual(self.accept(20).total,40)
        self.assertEqual(self.accept(10).total,50)

    def test_adjust(self):
        self.accept(100); self.accept(60)
        self.c.adjust(27)
        self.assertEqual(self.accept(60).total,27)
        self.assertEqual(self.accept(45).total,42)
        with self.assertRaises(ValueError): self.c.adjust(-1)


class TestCapAware(unittest.TestCase):
    def test_auto_limits(self):
        c=CapAwareCounter(1)
        self.assertEqual(c.feed_pair((35,104)).kind,"baseline")
        self.assertEqual(c.observed_max,104)
        self.assertEqual(c.feed_pair((15,104)).total,20)
        self.assertEqual(c.feed_pair((70,104)).kind,"recovered")
        self.assertEqual(c.feed_pair((50,108)).kind,"max_changed")
        self.assertEqual(c.total,20)
        self.assertEqual(c.observed_max,108)
        self.assertEqual(c.feed_pair((30,108)).total,40)

    def test_reset_preserves_observed_max_but_not_baseline(self):
        c=CapAwareCounter(1)
        c.feed_pair((35,104))
        c.feed_pair((10,104))
        c.reset()
        self.assertEqual(c.observed_max,104)
        self.assertEqual(c.feed_pair((100,104)).kind,"baseline")
        self.assertEqual(c.feed_pair((60,104)).total,40)


class TestMask(unittest.TestCase):
    def test_brown_on_bar(self):
        im=Image.new("RGB",(90,32),(115,115,115))
        draw=ImageDraw.Draw(im)
        draw.line((0,18,89,18),fill="white",width=3)
        draw.text((11,7),"35/104",fill=(133,100,76),stroke_width=1,stroke_fill="white")
        mask=warm_text_mask(im,4,1)
        self.assertIsNotNone(mask)
        self.assertEqual(mask.mode,"L")
        self.assertIn(0,mask.get_flattened_data() if hasattr(mask,"get_flattened_data") else mask.getdata())
        self.assertIsNone(warm_text_mask(Image.new("RGB",(90,32),"gray"),4,1))



class TestOCR(unittest.TestCase):
    def test_auto_votes(self):
        ocr=EnergyOCR("mock")
        im=Image.new("RGB",(55,18),"green")
        outcomes=iter(["35/104","35/104"])
        ocr._read=lambda _:next(outcomes,"")
        self.assertEqual(ocr.read(im,None)[0],(35,104))

    def test_votes(self):
        ocr=EnergyOCR("mock")
        im=Image.new("RGB",(55,18),"green")
        outcomes=iter(["71/100","71/100"])
        ocr._read=lambda _:next(outcomes,"")
        self.assertEqual(ocr.read(im,100)[0],(71,100))
        outcomes=iter(["71/100","72/100","—"])
        ocr._read=lambda _:next(outcomes,"")
        self.assertIsNone(ocr.read(im,100)[0])
        outcomes=iter(["71/108","71/10","71/100"])
        ocr._read=lambda _:next(outcomes,"")
        self.assertIsNone(ocr.read(im,100)[0])

if __name__=="__main__":
    unittest.main()
