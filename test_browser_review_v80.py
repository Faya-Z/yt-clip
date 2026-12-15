"""Optional local Chromium acceptance test for human review; no live provider calls."""
import os,socket,threading,time
from pathlib import Path
from unittest.mock import Mock
import uvicorn
from playwright.sync_api import sync_playwright
import web_app as w
import test_review_v73 as fixtures


def main():
    fixtures.ContextTests.setUpClass();root=fixtures.ContextTests.root
    account=Mock();account.status.return_value=dict(status='connected',detail='Synthetic browser test',saved=True,checked=int(time.time()))
    controller=w.Controller(root,account=account)
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1',0));sock.listen(128);host='127.0.0.1:'+str(sock.getsockname()[1]);server=uvicorn.Server(uvicorn.Config(w.create_app(controller,host,'browser-test'),log_level='warning',access_log=False,proxy_headers=False));thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
        try:
            for _ in range(100):
                if server.started:break
                time.sleep(.05)
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage','--disable-gpu'],timeout=10000)
                page=browser.new_page(viewport={'width':1440,'height':1100});page.set_default_timeout(10000);errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto('http://'+host);page.get_by_role('button',name='View',exact=True).click()
                panel=page.locator('.human-review');panel.locator('summary').first.click();panel.get_by_role('button',name='Load retained context').click();panel.locator('.v3-stage video').wait_for()
                panel.get_by_text('Editorial notes & exact timing',exact=True).click();panel.get_by_label('Start (s relative to proposal)',exact=True).fill('-1');panel.get_by_label('End (s relative to proposal)',exact=True).fill('11');panel.get_by_label('Caption choice',exact=True).select_option('Caption 2');assert panel.get_by_label('TikTok caption',exact=True).input_value()=='Caption 2';panel.get_by_role('button',name='Play selected cut').click();page.wait_for_function('document.querySelector(".v3-stage video").currentTime >= 2')
                panel.locator('.v3-headline').wait_for();assert panel.locator('.v3-headline').get_attribute('src').startswith('data:image/png;base64,');panel.get_by_text('Advanced settings',exact=True).click();panel.get_by_role('button',name='Approve cut & caption').click();panel.get_by_text('Saved · approved',exact=True).wait_for();assert panel.locator('summary').first.inner_text()=='Edit & approve · approved'
                panel.get_by_text('Advanced settings',exact=True).click();panel.get_by_role('button',name='Render approved local export').click();panel.get_by_text('Advanced settings',exact=True).click();panel.get_by_role('link',name='Save approved local export').wait_for(timeout=25000)
                screenshot=os.environ.get('STREAMCUT_REVIEW_SCREENSHOT')
                if screenshot:page.screenshot(path=screenshot,full_page=True)
                page.reload();page.get_by_role('button',name='View',exact=True).click();panel.locator('summary').first.click();assert panel.get_by_label('Start (s relative to proposal)',exact=True).input_value()=='-1';assert panel.get_by_label('TikTok caption',exact=True).input_value()=='Caption 2';panel.get_by_text('Advanced settings',exact=True).click();panel.get_by_role('link',name='Save approved local export').wait_for();assert not errors,errors
                f=page.locator('details').filter(has=page.get_by_text('Rate clip & captions',exact=True));f.locator('summary').click();f.locator('select').nth(0).select_option('Excellent');f.locator('select').nth(2).select_option('usable');f.locator('select').nth(3).select_option('not_usable');f.get_by_role('button',name='Save feedback').click();page.get_by_text('Rate clip & captions · saved',exact=True).wait_for();assert not errors,errors;browser.close();print('PASS: Chromium V3 stage, feedback, context playback, two-sided extension, caption selection, approval, actual local export, reload persistence.')
        finally:
            controller.close();server.should_exit=True;thread.join(10);fixtures.ContextTests.tearDownClass()
if __name__=='__main__':main()
