#!/usr/bin/env python3
"""Draw the iPhone startup images from the start screen itself, so both always match.

iPhone shows a picture only for its exact screen size. The logo sits where the page puts it: centred below the
status bar. Run after changing the start logo; needs Playwright and Chromium (BLINQ_BROWSER).
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# width, height (CSS px), pixel ratio, status bar height
SCREENS = ((375, 667, 2, 20), (414, 736, 3, 20), (375, 812, 3, 44), (390, 844, 3, 47), (393, 852, 3, 59),
           (402, 874, 3, 62), (414, 896, 2, 48), (414, 896, 3, 44), (420, 912, 3, 68), (428, 926, 3, 47),
           (430, 932, 3, 59), (440, 956, 3, 62))


def links():
    return ''.join(f'  <link rel="apple-touch-startup-image" media="(device-width:{w}px) and (device-height:{h}px) and '
                   f'(-webkit-device-pixel-ratio:{r}) and (orientation:portrait)" href="/assets/start/{w}x{h}-{r}.png?v=1" />\n'
                   for w, h, r, _ in SCREENS)


def main():
    from io import BytesIO
    from PIL import Image
    from playwright.sync_api import sync_playwright
    sys.path.insert(0, str(ROOT / 'tests'))
    from browser_startup_sequence import ORIGIN, STATE, route_request
    out = ROOT / 'web/assets/start'
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('BLINQ_BROWSER'))
        for w, h, r, bar in SCREENS:
            page = browser.new_page(viewport=dict(width=w, height=h - bar), device_scale_factor=r)
            page.route('**/*', route_request)
            page.goto(ORIGIN + '/index.html?lang=sk', wait_until='networkidle')
            page.evaluate(STATE, 0)
            page.evaluate("document.querySelector('.boot-logo').style.translate='0 3.5px'")
            shot = Image.open(BytesIO(page.screenshot())).convert('RGB')
            image = Image.new('RGB', (w * r, h * r), (3, 19, 20))
            image.paste(shot, (0, bar * r))
            image.quantize(128, dither=Image.Dither.NONE).save(out / f'{w}x{h}-{r}.png', optimize=True)
            page.close()
        browser.close()


if __name__ == '__main__':
    main()
