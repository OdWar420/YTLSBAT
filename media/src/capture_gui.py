import sys, time
from playwright.sync_api import sync_playwright
D=sys.argv[1]
def load(pg):
    pg.goto('http://localhost:8599', wait_until='networkidle')
    pg.wait_for_selector('input[type=file]', state='attached', timeout=60000)
    pg.locator('input[type=file]').nth(1).set_input_files(f'{D}/authors.csv'); time.sleep(4)
    pg.locator('input[type=file]').nth(0).set_input_files(f'{D}/chat.csv')
    pg.wait_for_selector('text=Word Cloud', timeout=120000); time.sleep(6)
    # hide the Streamlit toolbar/log box for clean shots
    pg.add_style_tag(content='header[data-testid=stHeader]{display:none!important} [data-testid=stCode]{display:none!important}')
def set_susp(pg, v):
    inp=pg.locator('[data-testid=stSidebar] input[type=number]').last
    inp.fill(str(v)); inp.press('Enter'); time.sleep(6)
with sync_playwright() as p:
    b=p.chromium.launch()
    ctx=b.new_context(viewport={'width':1640,'height':900}, device_scale_factor=1.25, color_scheme='dark')
    pg=ctx.new_page(); load(pg)
    iv=pg.locator('[data-testid=stSidebar] input[type=number]').first; iv.fill('300'); iv.press('Enter'); time.sleep(6)
    set_susp(pg, 3)
    charts=pg.locator('[data-testid=stPlotlyChart]')
    print('charts', charts.count(), 'dfs', pg.locator('[data-testid=stDataFrame]').count())
    charts.nth(0).scroll_into_view_if_needed(); time.sleep(2); charts.nth(0).screenshot(path='shots/activity.png')
    if charts.count()>1:
        charts.nth(1).scroll_into_view_if_needed(); time.sleep(2); charts.nth(1).screenshot(path='shots/overlay.png')
    dfs=pg.locator('[data-testid=stDataFrame]')
    dfs.nth(0).scroll_into_view_if_needed(); time.sleep(2); dfs.nth(0).screenshot(path='shots/top.png')
    dfs.last.scroll_into_view_if_needed(); time.sleep(2); dfs.last.screenshot(path='shots/authors.png')
    img=pg.locator('[data-testid=stImage]').first
    img.scroll_into_view_if_needed(); time.sleep(2); img.screenshot(path='shots/wordcloud.png')
    pg.locator('[data-testid=stSidebar]').screenshot(path='shots/sidebar.png')
    ctx.close(); b.close()
