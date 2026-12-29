"""Which tag to install: the highest ``vX.Y.Z`` of a minor (``X.Y``), and which minor is common."""

from __future__ import annotations

import re
import threading
import time
from concurrent.futures import Future, wait
from importlib.metadata import version

from episteme.hooks.update import (
    GitError,
    GitTimeoutError,
    bind_generation,
    current_generation,
    is_stale,
    read_tags,
    stop_running,
)

OWNER = "Bajmein"
_FINAL = re.compile(r"v([0-9]+)\.([0-9]+)\.([0-9]+)", re.ASCII)
SCHEMES = ("https://", "ssh://", "file://")
TIMEOUT = 60  # seconds: the person is waiting, and an SSH handshake alone can take 5
RETRY_PAUSE = 2  # seconds before asking again: a dropped connection is often back by then


class TagError(Exception):
    """No usable tag: the repo did not answer or has none of the CLI's minor."""


def module_dist(component: str) -> str:
    return f"episteme-mod-{component}"


def repo_url(component: str, ssh: bool = False) -> str:
    host = "ssh://git@github.com" if ssh else "https://github.com"
    return f"{host}/{OWNER}/episteme-{component}"


def cli_minor() -> tuple[int, int]:
    """``(X, Y)`` of the installed CLI's version."""
    found = re.match(r"(\d+)\.(\d+)", version("episteme-cli"))
    if found is None:
        raise TagError(f"cannot read the version of episteme-cli: {version('episteme-cli')}")
    return int(found[1]), int(found[2])


def highest(tags: list[str], minor: tuple[int, int]) -> str | None:
    """The highest final ``vX.Y.Z`` of ``tags`` with the given ``(X, Y)`` (the tag as it is
    named); None without one."""
    found = [(int(m[3]), tag) for tag in tags if (m := _FINAL.fullmatch(tag))
             and (int(m[1]), int(m[2])) == minor]
    return max(found)[1] if found else None


def ssh_twin(url: str) -> str | None:
    """The ssh URL of one of our GitHub repos given by https; None for any other URL."""
    prefix = f"https://github.com/{OWNER}/"
    if not url.startswith(prefix):
        return None
    return f"ssh://git@github.com/{OWNER}/{url.removeprefix(prefix)}"


def _first_answer(
    places: list[str], protected: bool, errors: dict[str, GitError]
) -> tuple[str, list[str]] | None:
    """The first URL that answers and its tags; None, with each failure in ``errors``, if none."""
    for place in places:
        if is_stale():
            break
        try:
            return place, read_tags(place, protected, timeout=TIMEOUT)
        except GitError as exc:
            errors[place] = exc
    return None


def _retry(
    places: list[str], protected: bool, errors: dict[str, GitError]
) -> tuple[str, list[str]] | None:
    """``_first_answer`` once more after a pause, unless the reads were stopped."""
    if is_stale():
        return None
    time.sleep(RETRY_PAUSE)
    return _first_answer(places, protected, errors)


def _hint(errors: dict[str, GitError]) -> str:
    """What to check: the connection when the last URL asked (for a private repo of ours, the
    ssh one: https never answers) took too long; the access otherwise."""
    if isinstance(list(errors.values())[-1], GitTimeoutError):
        return "it did not answer in time. Check your connection and try again."
    return "is it reachable and, if it is private, do you have an SSH key with access?"


def published(url: str, protected: bool = True) -> tuple[str, list[str]]:
    """The URL that answered and its ``v*`` tags; ``TagError`` when git fails.

    A private repo of ours never answers over https, because ``git_env`` leaves out the person's
    credential helper: then its ssh URL is asked, and that is the one to install from.
    When no URL answers, all are asked once more; the error has what git said of each.
    """
    places = [place for place in (url, ssh_twin(url)) if place]
    errors: dict[str, GitError] = {}
    answer = _first_answer(places, protected, errors) or _retry(places, protected, errors)
    if answer is not None:
        return answer
    if is_stale():  # nothing was asked, or it was cut short: there is no hint to give
        raise TagError(f"interrupted while listing the tags of {url}")
    said = "".join(f"\n  {place}: {error}" for place, error in errors.items())
    raise TagError(
        f"could not list the tags of {url} (asked twice): {_hint(errors)} git said:{said}"
    )


def _publish(url: str, answer: Future[tuple[str, list[str]]], generation: int) -> None:
    bind_generation(generation)
    try:
        answer.set_result(published(url, protected=not url.startswith("file://")))
    except BaseException as exc:  # raised again by result(), in the thread that waits
        answer.set_exception(exc)


def _start_and_wait(
    answers: list[Future[tuple[str, list[str]]]], urls: list[str], generation: int
) -> None:
    """Start a thread per URL and wait for all the answers; on Ctrl-C (also while starting
    them) stop the git processes."""
    try:
        for url, answer in zip(urls, answers, strict=True):
            threading.Thread(target=_publish, args=(url, answer, generation), daemon=True).start()
        while wait(answers, timeout=0.2).not_done:
            pass  # in short waits: on Windows, Ctrl-C does not interrupt one without a timeout
    except BaseException:  # Ctrl-C: the git processes would outlive us until their timeout
        stop_running()
        raise


def published_all(urls: list[str]) -> list[tuple[str, list[str]]]:
    """``published`` of every URL at once, in the order of ``urls``; one ``TagError`` with all
    the repos that failed. Only a ``file://`` URL, which comes from ``--source``, may use a
    protocol other than https and ssh.

    Daemon threads, not an executor: Python waits for an executor's threads before it exits, so
    Ctrl-C would last until git gives up.
    """
    generation = current_generation()  # an interrupt of this batch makes its threads stale
    answers: list[Future[tuple[str, list[str]]]] = [Future() for _ in urls]
    _start_and_wait(answers, urls, generation)
    found, failed = [], []
    for answer in answers:
        try:
            found.append(answer.result())
        except TagError as exc:
            failed.append(str(exc))
    if failed:
        raise TagError("\n\n".join(failed))
    return found


def minors(tags: list[str]) -> set[tuple[int, int]]:
    """The ``(X, Y)`` of every final ``vX.Y.Z`` of ``tags``."""
    return {(int(m[1]), int(m[2])) for tag in tags if (m := _FINAL.fullmatch(tag))}


def common_minor(
    cli: set[tuple[int, int]], modules: dict[str, set[tuple[int, int]]]
) -> tuple[tuple[int, int] | None, list[str]]:
    """The highest minor the CLI and every module have (None without one) and the modules
    that lack the CLI's highest minor, which is what holds the others back."""
    target = max(cli.intersection(*modules.values()), default=None)
    top = max(cli, default=None)
    held = [name for name, found in modules.items() if target != top and top not in found]
    return target, held


def git_source(argument: str) -> tuple[str, str | None] | None:
    """``(url, ref)`` of a ``git+<url>[@<ref>]`` install argument; None when it is not git."""
    if not argument.startswith("git+"):
        return None
    url, _, ref = argument.removeprefix("git+").rpartition("@")
    if not url or "/" in ref:  # no ref: that "@" is the user of an ssh URL
        return argument.removeprefix("git+"), None
    return url, ref


def module_tag(url: str, minor: tuple[int, int], protected: bool = True) -> tuple[str, str]:
    """``(url, tag)`` to install from (see ``published``); ``TagError`` when git fails or no tag
    matches."""
    url, listed = published(url, protected)
    tag = highest(listed, minor)
    if tag is None:
        raise TagError(f"{url} has no v{minor[0]}.{minor[1]}.* tag (the CLI is that minor).")
    return url, tag
