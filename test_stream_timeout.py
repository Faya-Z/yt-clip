import unittest
from unittest.mock import Mock,patch
from contextlib import nullcontext
import cloud_editor as cloud


class StreamTimeout(unittest.TestCase):
    def test_interrupted_stream(self):
        def interrupted():
            yield b'data: {"type":"response.output_text.delta","delta":"partial"}\n'
            yield b'\n'
            raise TimeoutError()
        usage=Mock()
        with patch.object(cloud,'http',return_value=nullcontext(interrupted())) as call:
            with self.assertRaisesRegex(cloud.CloudError,'Resume the saved job'):
                cloud.respond(Mock(),'model',[{'type':'input_text','text':'test'}],'test',usage_observer=usage)
            call.assert_called_once()
            self.assertEqual(call.call_args.kwargs['timeout'],300)
            usage.assert_not_called()

    def test_complete_stream(self):
        stream=['data: {"type":"response.output_text.delta","delta":"ok"}','','data: {"type":"response.completed","response":{"status":"completed"}}','']
        with patch.object(cloud,'http',return_value=nullcontext(stream)):
            self.assertEqual(cloud.respond(Mock(),'model',[{'type':'input_text','text':'test'}],'test'),'ok')
