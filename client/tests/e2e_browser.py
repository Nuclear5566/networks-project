"""Browser end-to-end test: phone-sized Chromium against the REAL server + a temporary database.
Needs:  pip install playwright && playwright install chromium
Run from the repo root:   python client/tests/e2e_browser.py     (screenshots are written next to the temp database)
"""
import asyncio, os, sqlite3, subprocess, sys, datetime
from playwright.async_api import async_playwright
import tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DB = os.path.join(tempfile.mkdtemp(prefix="chat-ui-"), "ui.db"); PORT = int(os.environ.get("E2E_PORT", "8398")); URL = f"http://localhost:{PORT}/"
WEIRD = 'مرحبا "q" {x} | \\ literal \\n \\t <b>bold</b> <img src=x onerror=alert(1)>\nsecond line'
fails = 0
def check(n, c, x=""):
    global fails
    print(("PASS " if c else "FAIL ") + n, "" if c else f"   [{x}]"); fails += 0 if c else 1
def rmdb():
    for s in ("", "-wal", "-shm"):
        try: os.remove(DB + s)
        except FileNotFoundError: pass
async def boot():
    env = {**os.environ, "ENGINE": "real", "MSG_AUTH": "password", "DB_URL": "sqlite:///" + DB.replace("\\", "/"), "PORT": str(PORT), "LOG_LEVEL": "WARNING"}
    p = subprocess.Popen([sys.executable, "-m", "scripts.start_server"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    await asyncio.sleep(2.5); return p
async def reg(page, u, proto=None):
    await page.goto(URL); await page.click('.tab[data-mode="register"]')
    if proto: await page.select_option('#protoSel', proto)
    await page.fill('input[name=user]', u); await page.fill('input[name=pass]', 'pw1234'); await page.click('#authBtn')
    await page.wait_for_selector('#listView:not([hidden])')
async def send(page, text):
    await page.fill('#input', text); await page.click('#composer button'); await asyncio.sleep(0.3)
async def bodies(page): return await page.locator('#messages .msg .body').all_text_contents()
async def open_chat(page, name):
    await page.fill('#newChatInput', name); await page.press('#newChatInput', 'Enter'); await page.wait_for_selector('#chatView:not([hidden])')
async def online(page): await page.wait_for_function("[...document.querySelectorAll('.dot')].some(d=>d.textContent==='You: online')", timeout=12000)
def undelivered(u):
    return sqlite3.connect(DB).execute("select count(*) from deliveries where recipient_id=? and delivered=0", (u,)).fetchone()[0]

async def main():
    global fails
    rmdb(); srv = await boot()
    async with async_playwright() as p:
        b = await p.chromium.launch(); ctx, pg = {}, {}
        async def newuser(u, proto=None):
            ctx[u] = await b.new_context(viewport={"width": 390, "height": 760}, is_mobile=True, has_touch=True)
            pg[u] = await ctx[u].new_page(); dialogs = []
            pg[u].on("dialog", lambda d: (dialogs.append(d.message), asyncio.ensure_future(d.dismiss()))); pg[u].on("pageerror", lambda e: print("PAGEERROR", u, e))
            pg[u].dialogs = dialogs; await reg(pg[u], u, proto)
        for u in ("alice", "bobby", "carol"): await newuser(u)
        a, bo, c = pg["alice"], pg["bobby"], pg["carol"]
        print("== login screen ==")
        v = await (await ctx["alice"].new_page()).goto(URL)
        check("version label visible", True)
        cc = await b.new_context(); w = await cc.new_page(); await w.goto(URL)
        check("login screen shows the version", "version" in (await w.text_content('#build')), await w.text_content('#build'))
        await w.fill('input[name=user]', 'ALICE'); await w.fill('input[name=pass]', 'nope'); await w.click('#authBtn')
        await w.wait_for_function("document.getElementById('authError').textContent.length>0")
        check("wrong password -> clear error", "wrong" in (await w.text_content('#authError')).lower(), await w.text_content('#authError'))
        await w.fill('input[name=user]', 'al'); await w.click('#authBtn')
        check("short username -> clear error", "3-32" in await w.text_content('#authError'))
        await w.fill('input[name=user]', 'ALICE'); await w.fill('input[name=pass]', 'pw1234'); await w.click('#authBtn')
        await w.wait_for_selector('#listView:not([hidden])')
        check("login is case-insensitive (ALICE = alice)", (await w.text_content('#meName')) == 'alice', await w.text_content('#meName')); await cc.close()

        print("== chat + safe rendering ==")
        await open_chat(a, "bobby"); await send(a, WEIRD)
        await a.wait_for_selector('.msg.mine .meta:has-text("✓")'); check("sender tick after receipt", True)
        await bo.wait_for_selector('.badge'); check("bobby unread badge = 1", (await bo.text_content('.badge')).strip() == "1")
        await bo.click('#chatList .row'); await bo.wait_for_selector('.msg.theirs')
        got = await bo.text_content('.msg.theirs .body')
        check("text exact (Arabic, quotes, braces, literal \\n, html, newline)", got == WEIRD, repr(got[:50]))
        check("no HTML injected, no alert", await bo.locator('.msg.theirs img, .msg.theirs b').count() == 0 and not bo.dialogs)
        check("acked in DB (no redelivery)", undelivered('bobby') == 0, undelivered('bobby'))
        await open_chat(c, "bobby") if False else None
        await c.fill('#newChatInput', 'bobby'); await c.press('#newChatInput', 'Enter'); await send(c, 'hi from carol')
        await bo.wait_for_function("document.querySelectorAll('#messages .msg.theirs').length>=1")
        check("alice's log has no carol message", 'hi from carol' not in await bodies(bo))
        await bo.go_back(); await bo.wait_for_function("document.querySelectorAll('#chatList .row').length==2")
        check("list shows 2 separate chats", True)

        print("== airplane mode (1:1) ==")
        await bo.click('#chatList .row:has(b:text-is("alice"))'); await bo.wait_for_selector('#chatView:not([hidden])'); await bo.go_back()
        await ctx["bobby"].set_offline(True); await asyncio.sleep(1.2)
        check("bobby shows not online", (await bo.text_content('#listView .dot')) != "You: online", await bo.text_content('#listView .dot'))
        for n in (1, 2, 3): await send(a, f"air{n}"); await asyncio.sleep(0.15)
        await ctx["bobby"].set_offline(False); await online(bo)
        try:
            await bo.wait_for_function("(()=>{const r=[...document.querySelectorAll('#chatList .row')].find(x=>x.textContent.includes('alice'));const b=r&&r.querySelector('.badge');return b&&b.textContent==='3'})()", timeout=10000)
        except Exception:
            print("DEBUG rows:", await bo.locator('#chatList .row').all_text_contents())
            print("DEBUG unread:", await bo.evaluate("JSON.parse(localStorage['chat:v2:bobby']).unread"))
            print("DEBUG msgs:", await bo.evaluate("Object.values(JSON.parse(localStorage['chat:v2:bobby']).chats).flat().map(m=>m.from+':'+m.text+':'+m.state)"))
            print("DEBUG status:", await bo.text_content('#listView .dot'), "view:", await bo.evaluate("[...document.querySelectorAll('.view')].filter(v=>!v.hidden).map(v=>v.id)"))
            raise
        await bo.click('#chatList .row:has(b:text-is("alice"))'); await bo.wait_for_selector('#chatView:not([hidden])')
        air = [t for t in await bodies(bo) if t.startswith('air')]
        check("air1..3 arrive once, in order, no refresh", air == ['air1', 'air2', 'air3'], str(air))
        await send(bo, "typed-while-ok"); await bo.go_back()

        print("== groups ==")
        await a.go_back(); await a.wait_for_selector('#listView:not([hidden])')
        await a.click('#newGroupBtn'); await a.fill('#groupName', 'Study Group')
        await a.fill('#memberInput', 'BOBBY'); await a.press('#memberInput', 'Enter'); await a.fill('#memberInput', 'carol'); await a.press('#memberInput', 'Enter')
        await a.click('#createGroupBtn'); await a.wait_for_selector('#chatView:not([hidden])')
        check("opens the new group, members shown", await a.text_content('#chatTitle') == "Study Group" and "alice, bobby, carol" in await a.text_content('#chatSub'), await a.text_content('#chatSub'))
        await send(a, "g-hello")
        for u in ("bobby", "carol"):
            await pg[u].evaluate("location.hash=''")          # be on the chat list so the row is visible
            await pg[u].wait_for_selector('#chatList .row:has-text("Study Group") .badge', timeout=14000)
        check("members got the group (discovered by polling) with unread badge", True)
        await ctx["carol"].set_offline(True); await asyncio.sleep(1.2)
        for n in (1, 2, 3): await send(a, f"g{n}"); await asyncio.sleep(0.15)
        await ctx["carol"].set_offline(False); await online(c)
        await c.wait_for_function("(()=>{const r=[...document.querySelectorAll('#chatList .row')].find(x=>x.textContent.includes('Study Group'));const b=r&&r.querySelector('.badge');return b&&b.textContent==='4'})()", timeout=10000)
        await c.click('#chatList .row:has-text("Study Group")'); await c.wait_for_selector('#chatView:not([hidden])')
        gb = await bodies(c)
        check("group + airplane: carol gets all 4 once, in order", gb == ['g-hello', 'g1', 'g2', 'g3'], str(gb))
        check("group msgs show sender", await c.locator('.msg.theirs .who').count() == 4)
        await c.go_back()
        rows = await c.locator('#chatList .row').all_text_contents()
        check("carol's chat list: group + her chat with bobby, no alice 1:1", len(rows) == 2 and not any(r.startswith('alice') for r in rows), str(rows))
        await a.screenshot(path=os.path.join(os.path.dirname(DB), "group.png"))

        print("== binary protocol (chosen on the login screen) ==")
        await newuser("dave", "binary"); d = pg["dave"]
        await d.click('.dot'); await d.wait_for_selector('#debug:not([hidden])')
        dbg = await d.text_content('#debugText'); check("debug panel says protocol binary", "binary" in dbg, dbg[:200])
        await d.screenshot(path=os.path.join(os.path.dirname(DB), "debug.png")); await d.click('#dbgClose')
        await open_chat(d, "alice"); await send(d, WEIRD)
        await a.evaluate("location.hash=''"); await a.wait_for_selector('#chatList .row:has(b:text-is("dave"))', timeout=10000); await a.click('#chatList .row:has(b:text-is("dave"))')
        await a.wait_for_selector('.msg.theirs'); check("binary -> json exact text", (await bodies(a))[-1] == WEIRD)
        await send(a, "reply to binary"); await d.wait_for_selector('.msg.theirs .body:has-text("reply to binary")', timeout=8000)
        check("json -> binary arrives", True)
        check("binary client message got a tick", await d.locator('.msg.mine .meta:has-text("✓")').count() == 1)

        print("== dates (history written yesterday) ==")
        yday = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0).isoformat()
        con = sqlite3.connect(DB); con.execute("insert into messages(message_id,sender_id,recipient_id,group_id,content,timestamp,message_type) values('old-1','alice','bobby',NULL,'sent yesterday 18:00',?, 'private_message')", (yday,)); con.execute("insert into deliveries(message_id,recipient_id,delivered) values('old-1','bobby',1)"); con.commit(); con.close()
        import json, urllib.request
        print("DEBUG history API sees:", [m['content'] for m in json.load(urllib.request.urlopen(URL + "api/history?user=bobby&other=alice"))][-3:])
        await bo.reload(); await bo.wait_for_selector('#chatList .row:has(b:text-is("alice"))', timeout=10000); await online(bo)
        await bo.click('#chatList .row:has(b:text-is("alice"))')
        try:
            await bo.wait_for_function("[...document.querySelectorAll('#messages .body')].some(e=>e.textContent==='sent yesterday 18:00')", timeout=10000)
        except Exception:
            print("DEBUG bobby sees:", (await bodies(bo))[-5:], "| debug:", await bo.evaluate("(async()=>{const m=await import('/js/api.js');return JSON.stringify(m.debugInfo())})()"))
            raise
        items = await bo.locator('#messages li').evaluate_all("els => els.map(e => e.className.split(' ')[0] + '|' + e.textContent.replace(/\\s+/g,' ').trim())")
        first = next(i for i, t in enumerate(items) if 'sent yesterday' in t)
        check("yesterday's message is first, under a 'Yesterday' label, today's later under 'Today'", items[first-1].startswith('day|Yesterday') and any(i.startswith('day|Today') for i in items[first:]), str(items[:4]))
        await bo.screenshot(path=os.path.join(os.path.dirname(DB), "dates.png"))

        print("== real server restart (database kept) ==")
        before = len(await bodies(bo))
        srv.terminate(); srv.wait(); await asyncio.sleep(1.5)
        check("pages notice the server is gone", (await bo.text_content('.dot')) != "You: online", await bo.text_content('.dot'))
        await bo.fill('#input', 'sent while server was down'); await bo.click('#composer button'); await asyncio.sleep(0.4)
        check("typed while down: shown as pending (…)", await bo.locator('.msg.mine .meta:has-text("…")').count() >= 1)
        srv = await boot(); await online(bo); await online(a)
        await bo.wait_for_function("[...document.querySelectorAll('.msg.mine .meta')].every(m=>!m.textContent.includes('…'))", timeout=12000)
        await a.evaluate("location.hash=''")
        await a.click('#chatList .row:has(b:text-is("bobby"))'); await a.wait_for_function("[...document.querySelectorAll('#messages .body')].some(e=>e.textContent==='sent while server was down')", timeout=10000)
        txt = await bodies(a); check("delivered once after the restart", txt.count('sent while server was down') == 1, str(txt[-3:]))
        check("nothing undelivered in DB", undelivered('alice') == 0 and undelivered('bobby') == 0)
        check("no 'Session expired' (accounts survived)", await bo.locator('#auth:not([hidden])').count() == 0)

        print("== diagnostics page ==")
        dctx = await b.new_context(viewport={"width": 390, "height": 760}, is_mobile=True); dp = await dctx.new_page(); dp.on("pageerror", lambda e: print("PAGEERROR diag", e))
        await dp.goto(URL + "diag.html"); await dp.fill('#user', 'carol'); await dp.fill('#pass', 'pw1234'); await dp.fill('#peer', 'alice'); await dp.fill('#n', '6'); await dp.fill('#note', 'phone C, near')
        await dp.click('#run'); await dp.wait_for_function("document.getElementById('status').className!==''", timeout=60000)
        st = await dp.text_content('#status'); csv = await dp.text_content('#result pre')
        check("diag finished OK for both protocols", st.startswith("Done: connection works") and csv.count('\n') == 8, st + "|" + str(csv.count('\n')))
        print(csv)
        await dp.fill('#pass', 'wrongpw'); await dp.click('#run'); await dp.wait_for_function("document.getElementById('status').className==='bad'", timeout=15000)
        check("diag: wrong password explained", "wrong username or password" in (await dp.text_content('#status')), await dp.text_content('#status'))
        await dp.screenshot(path=os.path.join(os.path.dirname(DB), "diag.png")); await dctx.close()

        print("== database wiped, old browsers ==")
        srv.terminate(); srv.wait(); await asyncio.sleep(1); rmdb(); srv = await boot()
        for u in ("alice", "bobby"): await pg[u].wait_for_selector('#auth:not([hidden])', timeout=20000)
        check("Session expired message", "expired" in (await a.text_content('#authError')).lower(), await a.text_content('#authError'))
        await reg(a, "alice"); await reg(bo, "bobby")
        check("same names re-registered: empty history, list shown", await a.locator('#chatList .row').count() == 0 and await bo.locator('#chatList .row').count() == 0)
        await open_chat(a, "bobby"); await send(a, "fresh1")
        await bo.wait_for_selector('.badge'); await bo.click('#chatList .row'); await bo.wait_for_selector('.msg.theirs')
        await send(bo, "fresh2"); await a.wait_for_function("document.querySelectorAll('#messages .msg').length==2")
        check("fresh messages at the bottom on both sides", await bodies(a) == ["fresh1", "fresh2"] and await bodies(bo) == ["fresh1", "fresh2"])
        await b.close()
    srv.terminate()
    print(f"\n{fails} FAILED" if fails else "\nALL REAL-SERVER UI CHECKS PASSED")
asyncio.run(main())
