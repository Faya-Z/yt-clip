"""Optional browser smoke test (requires Playwright and Chromium), no cloud calls."""
import json,os,socket,subprocess,tempfile,threading,time
from pathlib import Path
from playwright.sync_api import sync_playwright
import uvicorn
from unittest.mock import Mock
import web_app as w
from test_web_app import fixture_job,fixture_bundle,VID

def main():
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);job=fixture_job(root);media=job/'page_001/previews/c0000.mp4';media.unlink()
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-t','3','-c:v','libx264','-pix_fmt','yuv420p','-movflags','+faststart',str(media)],check=True,timeout=30)
        bundle=fixture_bundle(root/'test.zip')
        (root/'job_runner.py').write_text('import sys,time,pathlib\nassert input()=="YES"\np=pathlib.Path(sys.argv[sys.argv.index("--pause-file")+1])\nprint("Synthetic browser test started",flush=True)\nwhile not p.exists():time.sleep(.05)\nprint("Checkpoint saved",flush=True)\nsys.exit(2)\n')
        account=Mock();account.status.return_value=dict(status="connected",detail="Test fixture",model="gpt-6.3-astra",checked=int(time.time()),saved=True)
        c=w.Controller(root,account=account)
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
            sock.bind(('127.0.0.1',0));sock.listen(128);host=f'127.0.0.1:{sock.getsockname()[1]}';url='http://'+host
            app=w.create_app(c,host,'browser-test');server=uvicorn.Server(uvicorn.Config(app,log_level='warning',access_log=False,proxy_headers=False));c.shutdown=lambda:setattr(server,'should_exit',True)
            th=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);th.start()
            try:
                for _ in range(100):
                    if server.started:break
                    time.sleep(.05)
                with sync_playwright() as p:
                    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);ctx=browser.new_context(viewport={'width':1440,'height':1000},permissions=['clipboard-read','clipboard-write']);page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.goto(url,wait_until='networkidle');page.wait_for_selector('.job-row');assert page.title()=='StreamCut · Studio'
                    page.screenshot(path='/mnt/data/streamcut_v62_workspace.png',full_page=True)
                    page.get_by_role('button',name='View',exact=True).click();page.wait_for_selector('video');assert page.locator('.caption-option').count()==5;assert page.locator('.clip-body h3').inner_text()=='<b>literal title</b>'
                    page.wait_for_function('document.querySelector("video").readyState >= 1',timeout=10000);page.locator('video').evaluate('(v)=>v.currentTime=1.2');page.wait_for_function('document.querySelector("video").currentTime >= 1');page.get_by_role('button',name='Copy ★').click();page.get_by_role('button',name='Copied').wait_for();assert page.evaluate('navigator.clipboard.readText()')=='first 😭'
                    page.screenshot(path='/mnt/data/streamcut_v62_review.png',full_page=True)
                    page.get_by_role('button',name='Workspace',exact=False).click();page.locator('#import-file').set_input_files(str(bundle));page.wait_for_function('document.querySelector("#source").value === "test.zip"');page.locator('#start').click();assert 'Confirm media permission' in page.locator('#notice').inner_text();page.locator('#consent').check();page.locator('#start').click();page.wait_for_function('document.querySelector("#active-status").textContent === "RUNNING"');page.locator('#pause').click();page.wait_for_function('document.querySelector("#active-status").textContent === "STOPPED"',timeout=10000);page.get_by_role('button',name='Activity',exact=False).click();page.wait_for_function('document.querySelector("#log").textContent.includes("Checkpoint saved")');assert not errors,errors
                    # A refreshed tab rediscovers the persisted job without repeating a run.
                    page.reload(wait_until='networkidle');page.wait_for_selector('.job-row');assert page.locator('.job-row').count()==1
                    browser.close();print('PASS: Chromium workspace, job list, video seek, literal text, clipboard, ZIP import, consent, start, pause, activity, reload.')
            finally:
                c.close();server.should_exit=True;th.join(10)
if __name__=='__main__':main()
