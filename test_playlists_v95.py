"""Run the real collector in an isolated import path with offline VOD fixtures."""
import subprocess
import sys
import unittest
from pathlib import Path


def run_scenario():
    import io
    import json
    import os
    from contextlib import redirect_stdout
    from types import ModuleType
    from unittest.mock import MagicMock,Mock,patch
    sys.path.insert(0,str(Path(__file__).resolve().parent/'Collector_V4'))
    import media_collect_v46 as media
    import review_session_v91 as session
    clock=Mock(return_value=0)
    wall=Mock(return_value=1000)
    cache=session.Metadata(clock,wall)
    plan=dict(video_id='abcdefghijk',duration=60,language='en')
    prefix='https://example.googlevideo.com/expire/5000/'
    fmt=dict(protocol='m3u8_native',url=prefix+'video?signature=PRIVATE')
    info={'formats':[dict(fmt,format_id='v',vcodec='avc1',acodec='none',height=360,width=640),
                     dict(fmt,format_id='a',vcodec='none',acodec='mp4a',url=prefix+'audio')]}
    ydl=MagicMock()
    ydl.extract_info.return_value=info
    ydl.__enter__.return_value=ydl
    lib=ModuleType('yt_dlp')
    lib.YoutubeDL=Mock(return_value=ydl)
    net=ModuleType('yt_dlp.networking')
    net.Request=lambda url,headers:url
    payload=('#EXTM3U\n#EXT-X-MAP:URI="init?expire=1300"\n'+''.join(
        f'#EXTINF:10,\nfragment_{i}?expire=5000\n' for i in range(6))+'#EXT-X-ENDLIST\n').encode()
    status=200
    def serve(url):
        response=MagicMock(status=status,url=url,headers={'Content-Length':str(len(payload))})
        response.read=io.BytesIO(payload).read
        response.__enter__.return_value=response
        return response
    ydl.urlopen.side_effect=serve
    log=io.StringIO()
    diagnostics=[]
    def page(current=plan):
        budget=media.sections.Budget(96*1024**2)
        with media.open_media(current,budget,cache=cache) as tracks:
            assert all(t.budget is budget for t in tracks.values())
            for track in tracks.values():
                assert len(track.select(17,23))==2
                try:track.select(0,60)
                except media.SectionError as exc:assert str(exc)=='whole_track_refused'
                else:raise AssertionError('whole track accepted')
        diagnostics.append(budget.diagnostics)
        return budget,tracks

    with redirect_stdout(log),patch.dict(sys.modules,{'yt_dlp':lib,'yt_dlp.networking':net}),patch.object(media.yt,'validate_info'):
        first,original=page()
        assert (first.requests,first.received)==(2,2*len(payload))
        path=os.environ['PATH']
        for i in range(13):
            clock.return_value+=10
            wall.return_value+=10
            current,tracks=page()
            assert current is not first and tracks['video'] is not original['video']
            assert tracks['audio'].refs==tuple(original['audio'].refs)
            assert tracks['video'].refs==tuple(original['video'].refs)
            assert current.requests==current.received==0 and current.diagnostics['playlists_reused']
        assert os.environ['PATH']==path
        assert ydl.urlopen.call_count==2 and ydl.extract_info.call_count==1
        # Expiry of the init map bounds both tracks. No sliding deadline on hits.
        clock.return_value=180
        wall.return_value=1180
        assert page()[0].requests==2
        assert ydl.extract_info.call_count==1
        assert page(plan|dict(language='de'))[0].requests==2
        assert ydl.extract_info.call_count==2
        # A refusal is terminal even when a subsequent track was available.
        status=403
        calls=ydl.urlopen.call_count
        try:page()
        except media.SectionError as exc:assert str(exc)=='http_403'
        else:raise AssertionError('refusal ignored')
        assert ydl.urlopen.call_count==calls+1
        assert cache.entry is cache.playlists is None
    assert 'PRIVATE' not in json.dumps(diagnostics)+log.getvalue()
    assert session.url_lifetime('https://example.invalid/?expire=bad',1000)==0
    assert session.url_lifetime('https://example.invalid/?expire=2000&expire=1700',1000)==580
    assert session.url_lifetime('https://example.invalid/',1000)==300


class PlaylistReuse(unittest.TestCase):
    def test_offline_collector(self):
        result=subprocess.run([sys.executable,'-I',str(Path(__file__).resolve())],
                              capture_output=True,text=True,timeout=25)
        self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__':
    run_scenario()
