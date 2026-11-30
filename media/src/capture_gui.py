import time
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={'width': 1500, 'height': 1000}, device_scale_factor=1.25, color_scheme='dark')
    pg = ctx.new_page()
    pg.goto('http://localhost:8600', wait_until='networkidle'); time.sleep(3)
    # 5-minute interval for readable charts
    iv = pg.locator('[data-testid=stSidebar] input[type=number]').first; iv.fill('300'); iv.press('Enter'); time.sleep(3)
    pg.get_by_placeholder('https://www.youtube.com/watch?v=...').first.fill('https://www.youtube.com/watch?v=DEMOREPLAY1')
    pg.get_by_role('button', name='Analyze').click()
    pg.wait_for_selector('text=Bot-like share', timeout=120000); time.sleep(6)
    pg.add_style_tag(content='header[data-testid=stHeader]{display:none!important}')
    main = pg.locator('[data-testid=stMain]')
    pg.screenshot(path='shots2/gui-overview.png')
    for name, fn in (('Accounts', 'gui-accounts'), ('Acting together', 'gui-acting-together'), ('Messages', 'gui-messages')):
        pg.get_by_role('tab', name=name).click(); time.sleep(5)
        pg.screenshot(path=f'shots2/{fn}.png')
    # chart crops
    pg.get_by_role('tab', name='Overview').click(); time.sleep(4)
    pg.locator('[data-testid=stPlotlyChart]').first.screenshot(path='shots2/chart-activity.png')
    pg.get_by_role('tab', name='Accounts').click(); time.sleep(4)
    pg.locator('[data-testid=stDataFrame]').first.screenshot(path='shots2/table-accounts.png')
    pg.locator('[data-testid=stPlotlyChart]').nth(1).screenshot(path='shots2/chart-organic.png') if pg.locator('[data-testid=stPlotlyChart]').count() > 1 else None
    b.close()
