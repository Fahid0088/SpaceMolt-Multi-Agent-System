"""Registration guards only: no real account is created by these tests."""
import unittest
from unittest.mock import patch,MagicMock

from examples.pilot_setup import registration,APIClient,APIError,main


class PilotSetupTests(unittest.TestCase):
    def test_placeholder_is_blocked_before_prompt_and_network(self):
        with patch('examples.pilot_setup.getpass.getpass') as prompt,patch('examples.pilot_setup.APIClient') as client:
            with self.assertRaisesRegex(SystemExit,'placeholder'):
                registration('AI26-Gxx-A','nebula')
            prompt.assert_not_called()
            client.assert_not_called()

    def test_username_taken_retains_typed_code(self):
        response=MagicMock(status_code=400,ok=False)
        response.json.return_value={'error':{'code':'username_taken'}}
        with self.assertRaises(APIError) as caught:
            APIClient._parse(response)
        self.assertEqual(caught.exception.code,'username_taken')

    def test_taken_username_has_clear_message_without_retry(self):
        with patch('sys.argv',['pilot_setup.py','register','--username','AI26-G01-A']),patch('examples.pilot_setup.registration',side_effect=APIError(400,'username_taken')) as register:
            with self.assertRaisesRegex(SystemExit,'already registered'):
                main()
            register.assert_called_once()


if __name__=='__main__':
    unittest.main()
