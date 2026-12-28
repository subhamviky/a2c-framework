"""Does the label of a pull request prove a maintainer's allowance? (v1.20.0, A2C-084)

aidlc-verify takes a maintainer's allowance for one pull request. In CI it comes from a label, but a
label has no owner: whoever may edit the pull request can set it, an app or a coding agent too, and it
stays there when more commits arrive. So the workflow aidlc-verify.yml asks GitHub who set the label,
and when. A label counts only when

  - it is on the pull request now, and the timeline shows who set it last;
  - that was a person: no bot, and no app that acts for a person;
  - the person may write to the repository, and did not open the pull request;
  - it was set after the last push, for the commit that is checked, and the pull request was not moved
    to another base branch since.

What cannot be read or is not clear gives no allowance. The dates in a commit are written by its author,
so the time of the last push comes from the activity GitHub records for the branch, not from the commit.

    python -I -m a2c_allowance --pull 41 --head <sha> --want infra --want regeneration

It reads GITHUB_REPOSITORY, GITHUB_API_URL and GITHUB_TOKEN (contents: read and pull-requests: read), and
two settings an administrator of the repository can make (Settings > Actions > Variables):

  AIDLC_MAINTAINERS      optional: logins, separated by commas or spaces. Only their labels count
  AIDLC_SOLE_MAINTAINER  optional: the login of the only maintainer. An administrator with this login may
                         also allow a pull request of their own. Every other rule stays

Exit status 0 with the answer (also in GITHUB_OUTPUT: infra=true), 2 on a usage error.
"""
import argparse
import os
import re
import sys
from datetime import datetime
from typing import Any, Collection, Dict, List, Mapping, Tuple
from urllib.parse import quote

from a2c_signed_push import Http, github_http

__all__ = ['LABELS', 'AllowanceError', 'PullRequest', 'main']

LABELS = {'infra': 'aidlc:allow-infra', 'regeneration': 'aidlc:regeneration',
          'fewer-tests': 'aidlc:allow-fewer-tests'}
# after one of these, the maintainer's decision was about something else
MOVED = {'committed', 'head_ref_force_pushed', 'head_ref_restored', 'base_ref_changed', 'base_ref_force_pushed',
         'automatic_base_change_succeeded'}
PAGE, MAX_PAGES = 100, 50


class AllowanceError(RuntimeError):
    """GitHub's answer is missing or not clear, so nothing is allowed."""


def _time(text: Any) -> datetime:
    return datetime.fromisoformat(str(text).replace('Z', '+00:00'))


class PullRequest:
    """What GitHub says about one pull request, read once."""

    def __init__(self, http: Http, repository: str, number: int, head: str) -> None:
        self.http, self.repository = http, repository
        pull = self._get(f'/repos/{repository}/pulls/{number}', 'the pull request')
        try:
            self.author = str(pull['user']['login'])
            current, ref, home = pull['head']['sha'], pull['head']['ref'], pull['head']['repo']['full_name']
        except (KeyError, TypeError) as e:
            raise AllowanceError(f'the answer about the pull request has no {e}') from e
        if current != head:
            raise AllowanceError(f'this run checks {head[:12]}, but the pull request is at {str(current)[:12]} now')
        self.events: List[Dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
            part = self._get(f'/repos/{repository}/issues/{number}/timeline?per_page={PAGE}&page={page}', 'the timeline')
            if not isinstance(part, list) or any(not isinstance(e, dict) for e in part):
                raise AllowanceError('the timeline is not a list of events')
            self.events += part
            if len(part) < PAGE:
                break
        else:
            raise AllowanceError(f'the timeline has more than {PAGE * MAX_PAGES} events')
        if not any(e.get('event') == 'committed' and e.get('sha') == head for e in self.events):
            raise AllowanceError(f'the timeline does not show the commit {head[:12]} yet')
        activity = self._get(f'/repos/{home}/activity?ref={quote(f"refs/heads/{ref}", safe="")}&per_page=1',
                             'the last push to the branch')
        try:
            if activity[0]['after'] != head:
                raise AllowanceError(f'the last push GitHub shows for {ref} is not {head[:12]}')
            self.pushed = _time(activity[0]['timestamp'])
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise AllowanceError(f'GitHub does not show the last push to {ref}') from e

    def _get(self, path: str, what: str) -> Any:
        try:
            status, answer = self.http('GET', path, None)
        except (OSError, ValueError) as e:
            raise AllowanceError(f'{what} cannot be read: {type(e).__name__}') from e
        if status != 200:
            why = answer.get('message', '') if isinstance(answer, dict) else ''
            raise AllowanceError(f'{what} cannot be read: GitHub answered {status} {why}'.rstrip()
                                 + ('. The calling job needs `permissions: contents: read, pull-requests: read`'
                                    if status in (401, 403, 404) else ''))
        return answer

    def allows(self, label: str, maintainers: Collection[str] = (), sole: str = '') -> Tuple[bool, str]:
        """(does the label count, why)."""
        at, event = next(((i, e) for i, e in reversed(list(enumerate(self.events)))
                          if e.get('event') in ('labeled', 'unlabeled') and (e.get('label') or {}).get('name') == label),
                         (-1, {}))
        if event.get('event') != 'labeled':
            return False, 'the label is not on the pull request'
        actor = event.get('actor') or {}
        login, me = str(actor.get('login') or ''), str(actor.get('login') or '').lower()
        again = 'A maintainer must look at the changes, remove the label and set it again'
        if not login or actor.get('type') != 'User' or me.endswith('[bot]'):
            return False, f'it was set by {login or "nobody known"}, which is not a person'
        if event.get('performed_via_github_app', '') is not None:        # an app or agent with the person's login
            return False, f'it was set by an app in the name of {login}. Set it yourself on the page of the pull request'
        try:
            before = _time(event.get('created_at')) <= self.pushed
        except (ValueError, TypeError):
            return False, 'the timeline does not say when it was set'
        if before or any(e.get('event') in MOVED for e in self.events[at + 1:]):
            return False, f'it was set before the last push or change of the base branch. {again}'
        own = me == self.author.lower()
        if own and me != sole.strip().lower():
            return False, (f'it was set by {login}, who opened the pull request. Another maintainer must set it (for a '
                           'repository with one maintainer, see AIDLC_SOLE_MAINTAINER in the documentation)')
        if maintainers and me not in {m.lower() for m in maintainers}:
            return False, f'it was set by {login}, who is not in AIDLC_MAINTAINERS'
        answer = self._get(f'/repos/{self.repository}/collaborators/{quote(login, safe="")}/permission', f'the role of {login}')
        role = answer.get('permission') if isinstance(answer, dict) else None
        if role not in (('admin',) if own else ('admin', 'maintain', 'write')):
            return False, f'it was set by {login}, whose role in the repository is {role or "not known"}'
        return True, f'set by {login} after the last push' + (', the only maintainer, who also opened the pull request' if own else '')


def _names(text: str) -> List[str]:
    return [name for name in re.split(r'[\s,]+', text) if name]


def answers(wanted: Collection[str], number: str, head: str, env: Mapping[str, str], http: Http) -> Dict[str, Tuple[bool, str]]:
    """{allowance: (granted, why)}. Every doubt is a no."""
    try:
        if not number.isdigit() or not head:
            raise AllowanceError('this run is not for a pull request')
        pull = PullRequest(http, env.get('GITHUB_REPOSITORY', ''), int(number), head)
    except AllowanceError as e:
        return {name: (False, str(e)) for name in wanted}
    out = {}
    for name in wanted:
        try:
            out[name] = pull.allows(LABELS[name], _names(env.get('AIDLC_MAINTAINERS', '')),
                                    env.get('AIDLC_SOLE_MAINTAINER', ''))
        except AllowanceError as e:
            out[name] = (False, str(e))
    return out


def main(argv=None, http: Http = None) -> int:
    parser = argparse.ArgumentParser(prog='a2c_allowance', description=__doc__.split('\n')[0])
    parser.add_argument('--pull', default='', help='the number of the pull request')
    parser.add_argument('--head', default='', help='the commit of the pull request that this run checks')
    parser.add_argument('--want', action='append', choices=sorted(LABELS), default=[], help='an allowance to look for')
    args = parser.parse_args(argv)
    token = os.environ.get('GITHUB_TOKEN', '')
    if not os.environ.get('GITHUB_REPOSITORY') or not token:
        print('GITHUB_REPOSITORY and GITHUB_TOKEN are needed', file=sys.stderr)
        return 2
    http = http or github_http(os.environ.get('GITHUB_API_URL', 'https://api.github.com'), token)
    found = answers(args.want, args.pull, args.head, os.environ, http)
    lines = []
    for name, (granted, why) in found.items():
        why = ' '.join(why.split())
        print(f'::notice::{LABELS[name]} counts: {why}' if granted else f'::warning::{LABELS[name]} gives no allowance: {why}')
        lines.append(f'- `{LABELS[name]}` {"counts" if granted else "gives no allowance"}: {why}')
    for variable, text in (('GITHUB_OUTPUT', [f'{n}={str(g).lower()}' for n, (g, _) in found.items()]),
                           ('GITHUB_STEP_SUMMARY', lines)):
        if os.environ.get(variable) and text:
            with open(os.environ[variable], 'a', encoding='utf-8') as fh:
                fh.write('\n'.join(text) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
