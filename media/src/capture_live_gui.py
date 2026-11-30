import sys, time
from playwright.sync_api import sync_playwright
url = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1500, 'height': 1100}, device_scale_factor=1.25)
    pg.goto('http://localhost:8601', wait_until='networkidle'); time.sleep(3)
    pg.get_by_text('Live stream (URL)').click(); time.sleep(2)
    pg.get_by_placeholder('https://www.youtube.com/watch?v=...  or  /@channel/live').fill(url)
    sl = pg.locator('[data-testid=stSlider]').last
    pg.keyboard.press('Tab')
    # set minutes slider to 2: focus thumb and press Home then Right
    thumb = pg.locator('[data-testid=stSlider]').last.locator('input[type=range]'); thumb.focus(); thumb.press('Home'); thumb.press('ArrowRight')
    time.sleep(1)
    pg.get_by_role('button', name='Start live check').click()
    pg.wait_for_selector('text=Chatters per 1,000 viewers', timeout=400000); time.sleep(6)
    pg.add_style_tag(content='header[data-testid=stHeader]{display:none!important}')
    pg.screenshot(path='shots2/live-gui-full.png', full_page=False)
    b.close()
