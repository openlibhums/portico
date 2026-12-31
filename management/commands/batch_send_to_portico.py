from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from journal import models as jm
from plugins.portico import logic, models


class Command(BaseCommand):
    """
    Sends an issue archive to Portico
    """

    help = "Sends an all unsent issues to Portico for archiving"

    def handle(self, *args, **options):
        now = timezone.now()
        continuous = getattr(settings, 'PORTICO_CONTINUOUS_JOURNALS', ())
        issues = jm.Issue.objects.filter(
            date__lte=now,
        ).select_related('journal', 'issue_type')

        for issue in issues:
            print('Processing {}'.format(issue))
            if models.Delivered.objects.filter(issue=issue).exists():
                print('Issue has previously been delivered to Portico')
                continue

            if (
                issue.journal.code in continuous
                and issue.issue_type
                and issue.issue_type.code == 'issue'
                and not issue.journal.serial_issues().filter(
                    date__gt=issue.date,
                    date__lte=now,
                ).exists()
            ):
                continue

            try:
                call_command('send_to_portico', issue.pk)
            except logic.EmptyIssue as error:
                self.stdout.write(str(error))
                continue
            models.Delivered.objects.create(issue=issue)
