"""Mocked API browser interactions; native browser/server remains a Windows test."""
import time, os
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parent;html=(root/'web/index.html').read_text().replace('<script defer src="/assets/app.js"></script>','').replace('<link rel="stylesheet" href="/assets/style.css">','')
vid='IkhjzYsvCmw'
def clip(id):return {'page':'page_001','file':id+'.mp4','title':'Synthetic '+id,'start':10,'end':45,'media':{'width':640,'height':360},'url':'data:video/mp4;base64,','captions':['Caption '+str(i) for i in range(5)],'review_enabled':True,'subtitle_tracks':[{'track':'primary'}],'context_available':True,'approved_hd':[],'exports':[],'boundary_audit':{'flags':['Technical boundary note']}}
clips=[clip('c0002'),clip('c0003')];job=dict(id=vid,status='previews_ready',clips=2,saved_batches=20,total_batches=20,attempts=21,settings={},reason='');state=dict(active=None,jobs=[job],account=dict(status='connected',detail='Fixture',saved=True,checked=1),logs=[],cursor=0,hd_authorized=False);requests=[]
def dispatch(path,body):
 if path.startswith('/api/state'):return state
 if path=='/api/downloads':return {'folder':r'C:\Users\Tester\Downloads\StreamCut','items':[{'job_id':vid,'name':'test.mp4','bytes':1024,'updated':12345}],'total':1}
 if path.startswith('/api/downloads/'):requests.append(('delivery',path,body));return {'folder':r'C:\Users\Tester\Downloads\StreamCut','path':r'C:\Users\Tester\Downloads\StreamCut\test.mp4'}
 if path=='/api/jobs/'+vid:return dict(job,clips=clips)
 if path.endswith('/presentation-preview'):return {'layout':{'width':360,'height':640,'video_x':0,'video_y':205,'video_width':360,'video_height':202,'headline_above':True,'subtitle_below':True,'subtitle_y':440},'image':'data:image/png;base64,','font':'Impact','cues':[],'overlay':{'warnings':[]}}
 if path.endswith('/approve-export'):
  requests.append(('one',body));clips[0]['review']=body['review'];state['hd_authorized']=True;state['active']=dict(job_id=vid,page='page_001',clip_id='c0002',kind='export',started=1,running=True,phase='preparing_source',progress=dict(percent=42,speed=1.2,eta=17,elapsed=10),total=0);return state['active']
 if path.endswith('/bulk-export'):
  requests.append(('bulk',body));state['active']=dict(job_id=vid,page='page_001',clip_id='c0002',kind='export',started=3,running=True,phase='rendering',progress=dict(percent=30),bulk_total=len(body['items']),bulk_index=1,bulk_results=[],total=0);return state['active']
 return {}
def main():
 with sync_playwright() as p:
  browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage','--disable-gpu'],timeout=10000)
  page=browser.new_page(viewport={'width':1400,'height':1050});page.set_default_timeout(8000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept());page.set_content(html,wait_until='domcontentloaded');page.add_style_tag(content=(root/'web/style.css').read_text());page.expose_function('fixtureFetch',dispatch);page.evaluate("() => {window.open=(url)=>{window.openedExport=url;};window.fetch=async (path,opt={})=>{const d=await fixtureFetch(path,opt.body?JSON.parse(opt.body):null);return {ok:true,json:async()=>d}}}")
  page.add_script_tag(content=(root/'web/app.js').read_text());page.get_by_role('button',name='View',exact=True).click();panel=page.locator('.human-review').first;panel.locator('summary').first.click();page.get_by_role('button',name='Approve & export · 1080p',exact=True).wait_for()
  assert not panel.get_by_label('Start (s relative to proposal)',exact=True).is_visible()
  assert not panel.get_by_label('TikTok caption',exact=True).is_visible()
  assert panel.get_by_label('Subtitle size (1080p scale)',exact=True).count()==0
  assert panel.get_by_role('button',name='Approve cut & caption',exact=True).count()==0
  assert page.get_by_text('HD export · framing, text & subtitles',exact=True).count()==0
  assert not panel.get_by_text('Technical boundary note',exact=True).is_visible()
  print(panel.inner_text()); print('OPEN',panel.get_attribute('open')); print('select',panel.locator('.caption-field select').is_visible()); print('label count',panel.locator('.caption-field select').count());assert panel.locator('.caption-field select').is_visible();page.wait_for_function('document.querySelector(".human-review").classList.contains("v3-active")');print(page.locator('.human-review').first.get_attribute('class'));print(page.locator('.clip-card').first.locator(':scope>video').evaluate('(x)=>getComputedStyle(x).display'))
  assert not page.locator('.clip-card').first.locator(':scope>video').is_visible()
  assert not page.locator('.bulk-choice').first.is_visible()
  panel.locator('.caption-field select').select_option('Caption 2');panel.get_by_role('button',name='Approve & export · 1080p',exact=True).click();page.get_by_text('Preparing HD source · 42%',exact=False).wait_for()
  assert requests[0][1]['review']['caption']=='Caption 2'
  assert requests[0][1]['review']['style']=='v3'
  assert requests[0][1]['review']['subtitles']=='primary'
  assert requests[0][1]['consent'] is True
  clips[0]['approved_hd']=[{'resolution':1080,'sha256':'a'*64,'url':'/approved-hd/example'}];state['active'].update(running=False,phase='complete',progress={'percent':100},exit_code=0,ended=2,output='Exports/test.mp4',output_bytes=1024,download_path='test.mp4');panel.get_by_role('button',name='Open exported video',exact=True).wait_for();panel.get_by_role('button',name='Open exported video',exact=True).click()
  assert page.evaluate('window.openedExport')=='/approved-hd/example'
  assert len(requests)==1
  panel.locator('.caption-field select').select_option('Caption 3');panel.get_by_role('button',name='Update export · 1080p',exact=True).wait_for()
  assert not panel.get_by_role('button',name='Open download folder').is_visible()
  page.get_by_role('button',name='Select clips',exact=True).click();page.locator('.bulk-choice input').nth(0).check();page.locator('.bulk-choice input').nth(1).check();page.get_by_role('button',name='Approve & export selected (2)',exact=True).click();page.get_by_text('Exporting 1 of 2',exact=False).wait_for()
  assert requests[-1][0]=='bulk'
  assert len(requests[-1][1]['items'])==2
  assert requests[-1][1]['items'][0]['review']['caption']=='Caption 3'
  state['active'].update(running=False,phase='complete',progress={'percent':100},exit_code=0,ended=4,bulk_results=[dict(page='page_001',clip_id='c0002',status='complete',download_path='clip1.mp4'),dict(page='page_001',clip_id='c0003',status='complete',download_path='clip2.mp4')]);page.get_by_text('2 of 2 saved to folder',exact=True).wait_for();page.locator('#bulk-folder').click();assert requests[-1][1]=='/api/downloads/open'
  page.locator('.nav[data-tab=exports]').click();page.locator('#download-folder').wait_for();page.get_by_text('test.mp4',exact=True).wait_for();page.get_by_role('button',name='Save to folder',exact=True).click();page.get_by_text('Saved:',exact=False).wait_for();page.locator('.nav[data-tab=storage]').click();page.locator('#destination').wait_for();page.wait_for_function('document.getElementById("destination").value.length>0');page.get_by_role('button',name='Use default',exact=True).click();page.get_by_text('Download folder saved.',exact=True).wait_for();assert not errors,errors
  browser.close();print('PASS: in-memory Chromium; defaults hidden, caption dropdown, source-preparation progress, ready opens without POST, changed caption updates, explicit bulk selection. Mocked API.')

if __name__=='__main__': main()
