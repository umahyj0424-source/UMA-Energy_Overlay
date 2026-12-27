"""Observe changes in the user-selected date label, without Korean OCR."""
from __future__ import annotations
from PIL import Image, ImageChops


def turn_mask(image):
    rgb=image.convert("RGB")
    if rgb.width<20 or rgb.height<8:
        return None
    # Dark warm text on the semi-transparent pale date strip.
    pixels=rgb.get_flattened_data() if hasattr(rgb,"get_flattened_data") else rgb.getdata()
    data=bytes(255 if (100*(r-g)>8*r and 100*(g-b)>4*r and 100*(r-b)>16*r and r<245 and g*100>=52*r and b*100>=28*r) else 0 for r,g,b in pixels)
    count=data.count(255)
    # Reject blank/covered areas (for the common fixed text ROI).
    if not .018<=count/len(data)<=.48:
        return None
    mask=Image.frombytes("L",rgb.size,data)
    bbox=mask.getbbox()
    if bbox is None or bbox[2]-bbox[0]<rgb.width*.25:
        return None
    return mask


def mask_distance(a,b):
    if a.size!=b.size:return 1.0
    changed=ImageChops.difference(a,b).histogram()[255]
    union=ImageChops.lighter(a,b).histogram()[255]
    return changed/max(1,union)


class TurnTracker:
    """Relative visible label changes, never a claim of absolute game turn ID."""
    def __init__(self,tolerance=.09,stable=2):
        self.tolerance=tolerance
        self.stable=stable
        self.clear()

    def clear(self):
        self.baseline=None
        self.candidate=None
        self.streak=0
        self.count=0

    def observe_mask(self,mask):
        if mask is None:
            self.candidate=None
            self.streak=0
            return None
        if self.baseline is not None and mask_distance(mask,self.baseline)<=self.tolerance:
            self.candidate=None
            self.streak=0
            return self.count
        if self.candidate is not None and mask_distance(mask,self.candidate)<=self.tolerance:
            self.streak+=1
        else:
            self.candidate=mask
            self.streak=1
        if self.streak<self.stable:
            return None
        if self.baseline is not None:
            self.count+=1
        self.baseline=mask
        self.candidate=None
        self.streak=0
        return self.count

    def observe(self,image):
        return self.observe_mask(turn_mask(image) if image is not None else None)
