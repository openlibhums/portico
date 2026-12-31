from contextlib import ExitStack
from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from plugins.portico.models import Delivered
from utils.testing import helpers


@override_settings(
    PORTICO_FTP_SERVER="example.org",
    PORTICO_FTP_SERVER_KEY="",
    PORTICO_FTP_USERNAME="",
    PORTICO_FTP_PASSWORD="",
)
class PorticoDeliveryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        helpers.create_press()
        cls.journal, cls.other_journal = helpers.create_journals()
        cls.issue = helpers.create_issue(cls.journal, 1, 1)
        cls.article = helpers.create_article(cls.journal)

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        directory = stack.enter_context(TemporaryDirectory())
        stack.enter_context(self.settings(BASE_DIR=directory))
        self.ssh = stack.enter_context(patch("paramiko.SSHClient"))
        self.sftp = self.ssh.return_value.open_sftp.return_value

    def test_empty_issue_is_retried_after_an_article_is_added(self):
        call_command("batch_send_to_portico")
        self.ssh.assert_not_called()
        self.assertFalse(Delivered.objects.exists())

        self.issue.articles.add(self.article)
        call_command("batch_send_to_portico")
        call_command("batch_send_to_portico")
        self.sftp.put.assert_called_once()
        self.assertEqual(Delivered.objects.get().issue, self.issue)

    def test_direct_send_of_empty_issue(self):
        with self.assertRaisesMessage(CommandError, "no articles"):
            call_command("send_to_portico", self.issue.pk)
        self.ssh.assert_not_called()

    def test_failed_transfer_is_not_recorded(self):
        self.issue.articles.add(self.article)
        self.sftp.put.side_effect = OSError("upload failed")
        with self.assertRaisesMessage(OSError, "upload failed"):
            call_command("batch_send_to_portico")
        self.assertFalse(Delivered.objects.exists())

    @override_settings(PORTICO_CONTINUOUS_JOURNALS=["TST"])
    def test_continuous_journal_waits_for_its_next_published_issue(self):
        self.issue.articles.add(self.article)
        next_issue = helpers.create_issue(self.journal, 1, 2)
        next_issue.date = timezone.now() + timedelta(days=1)
        next_issue.save()
        other = helpers.create_issue(self.other_journal, 1, 2)
        other.date = self.issue.date + timedelta(days=1)
        other.save()
        call_command("batch_send_to_portico")
        self.ssh.assert_not_called()
        self.assertFalse(Delivered.objects.exists())

        next_issue.date = self.issue.date + timedelta(days=1)
        next_issue.save()
        call_command("batch_send_to_portico")
        self.sftp.put.assert_called_once()
        self.assertEqual(Delivered.objects.get().issue, self.issue)
