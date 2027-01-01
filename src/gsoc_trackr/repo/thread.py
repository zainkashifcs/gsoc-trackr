"""What people write under an issue: who wants it, whether it may be done, and what it waits for.

These are reading aids. Every answer that rests on a sentence shows the sentence and its date, because a
pattern can misread it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import timedelta
from typing import TYPE_CHECKING

from gsoc_trackr.text import clip
from gsoc_trackr.timeutil import parse_utc

if TYPE_CHECKING:
    from gsoc_trackr.repo.issues import Issue

# A bot that agrees assigns the person, so the command alone is no more than a request.
_ASKS_BOT = r"^\s*@[\w-]*bot,? (?:claim|take|assign)\b"
ASK = re.compile(
    rf"{_ASKS_BOT}"
    r"|\b(?:can|could|may|shall|should) (?:i|we) (?:please )?(?:work|take|have|pick|try|start|do|fix|be assigned|get)\b"
    r"|\b(?:please |kindly )?assign (?:it |this |the issue )?(?:to )?me\b"
    r"|\bis (?:this|it) (?:still )?(?:available|open|up for grabs)\b"
    r"|\b(?:i would|i'd|we'd|i want|i wish|and would) (?:like |love )?to"
    r" (?:work|take|try|fix|contribute|help|solve|tackle|pick|investigate|implement|address|resolve|explore|handle|look into)\b"
    r"|\binterested in (?:working|taking|fixing|solving|contributing)"
    r"|\b(?:happy|glad|willing|keen) to (?:work on|take (?:this|it)|(?:open|submit|send|create|make|prepare) an? (?:pr|pull request|patch|fix))\b"
    r"|\bbe open to (?:me \w+ing|an? (?:pr|pull request|patch|fix|contribution))\b",
    re.I | re.M,
)
# From people with a role in the project only this is a request, because they also ask for logs and opinions.
WANTS = re.compile(
    rf"{_ASKS_BOT}"
    r"|\b(?:i would|i'd|i want|and would) (?:like |love )?to (?:work on|take (?:this|it)|pick (?:this|it)|tackle|contribute)\b"
    r"|\bi(?:'m| am) interested in (?:working|taking|fixing|solving|contributing)\b"
    r"|\b(?:can|could|may) i (?:please )?(?:work on|take (?:this|it)|pick (?:this|it)|be assigned"
    r"|(?:open|submit|send|create|make) an? (?:pr|pull request|patch))\b"
    r"|\bassign (?:it |this |the issue )?(?:to )?me\b",
    re.I | re.M,
)
# "I'll open another issue for the docs" is about something else.
_SOMETHING_ELSE = (
    r"(?! (?:at )?(?:an?|another) (?:[\w-]+ ){0,2}(?:issues?|tickets?|discussion|thread|look|question)\b)"
)
_WILL_TAKE = (
    r"\bi(?:'ll| will| can| am going to|'m going to) (?:go ahead and )?"
    rf"(?:work|take|pick|fix|handle|tackle|do|start|submit|open|send|try to fix)\b{_SOMETHING_ELSE}"
)
_MINE = (
    r"\bi(?:'m| am| have|'ve)? (?:currently |already |now )?(?:been )?(?:working|started|looking into (?:it|this) and)\b"
    rf"|{_WILL_TAKE}"
)
WILL_TAKE = re.compile(_WILL_TAKE, re.I)
MINE = re.compile(_MINE, re.I)
TAKE = re.compile(
    rf"{_MINE}|\b(?<!interested in )(?<!nobody )(?<!nobody is )(?<!no one )(?<!no one is )(?<!not )"
    r"working on (?:it|this|a (?:fix|pr|patch))\b"
    r"|(?:^\s*|\b(?:i'm|i am|we're|we are) (?:now |also )?)(?:taking|picking up)\b(?! (?:an?|into|care|place|time|the time|part|over from)\b)"
    r"|(?:^|\b(?:work|start|started|am|are|is|be|get|getting|jump|jumping|right|still|already|all) |'(?:m|re) )on it\b"
    r"|^\s*[/.!](?:assign|take|claim)\b|^\s*take\s*$",
    re.I | re.M,
)
# Weaker than a claim: what somebody says they will do next.
INTENDS = re.compile(
    r"\b(?:i(?:'ll| will|(?:'m| am) (?:going|planning|hoping|about) to| plan(?:ned)? to| intend to| hope to)|let me)"
    r" (?:(?:then|now|also|just|first|soon|try to|try and|start by|take a|have a) )*"
    r"(?:look|check|investigat|dig|implement|add(?! that\b)|mak|writ|prepar|creat|rais|updat|chang|test|reproduc|debug|explor"
    r"|get started|begin|put together|come up|follow up with|address|solv|resolv|improv|remov|replac|refactor"
    rf"|do\b|fix|work|take (?:this|it|on)\b|build|finish|continu|submit|send|open)\w*\b{_SOMETHING_ELSE}",
    re.I,
)
GIVEN = re.compile(
    r"\b(?:(?<!\bbe )(?<!get )(?<!not )assigned (?:it |this )?to"
    r"|(?<!i'll )(?<!i will )(?<!i can )(?<!can i )(?<!should i )(?<!may i )(?<!we )(?<!we'll )(?<!let's )go ahead"
    r"|all yours|it's yours|feel free to (?:take|work|open|submit|pick))\b|^\s*/assign(?= @)",
    re.I | re.M,
)
# Somebody gives up what is theirs.
GIVES_UP = re.compile(
    r"\b(?:i|we)(?:'m| am|'re| are)? no longer (?:\w+ )?(?:work\w*|able|have|interested|available|planning)\b"
    r"|\b(?:i|we)(?:'m| am|'re| are) not (?:\w+ )?working on (?:it|this)\b"
    r"|\b(?:i|we) (?:\w+ ){0,2}?(?:can't|cannot|can not|won't be able to) (?:work|continue|finish|complete|do|take|get to)\b"
    r"|(?:^|[,;.] ?)can't (?:work|continue)\b|\bgiving (?:this|it) up\b|\bdropping this\b"
    r"|\bunassign\w* (?:me|myself)\b|^\s*/unassign\b"
    r"|^\s*@[\w-]*bot,? (?:abandon|unclaim|unassign|release)\b",
    re.I | re.M,
)
# Said of somebody.
UNASSIGNED = re.compile(r"\bunassign\w*\b(?! (?:yourself|myself)\b)", re.I)
RELEASED = re.compile(
    r"\b(?:no longer (?:working|able)|can't (?:work|continue)|won't be able|giving (?:this|it) up|dropping this)\b",
    re.I,
)
OFFERED = re.compile(r"\bfree to take\b|\bup for grabs again\b", re.I)
# Only from maintainers: they see no fault or do not want the change.
_NO_FAULT = re.compile(
    r"\b(?:not|isn't|wasn't|don't (?:see|think (?:this|it|that) is)|do not (?:see|think (?:this|it|that) is)|can't see|no)"
    r" (?:really |actually |necessarily |strictly |technically )?(?:an? |any )?(?:real |actual )?"
    r"(?:issue|bug|problem|defect)s?\b(?! (?:report|template|tracker|number|with|for|if|when|to|in|on|of)\b)"
    r"|\bworks? as (?:expected|intended|designed)\b|\bworking as (?:expected|intended|designed)\b"
    r"|\b(?:is|it's|are|was) (?:by design|intentional|deliberate|on purpose)\b"
    r"|\b(?:is|it's|are|was) (?:the )?expected(?: behaviou?r\b|(?=[.,;!)]|$))"
    r"|\b(?:we|i) (?:won't|will not|don't want to|do not want to|don't plan to|do not plan to|are not going to|have no plans to)"
    r" (?:fix|implement|support|add|accept|merge|change|do|pursue|take)\b"
    r"|\bout of scope\b|\bunimportant\b|\bnot worth (?:fixing|doing|changing|it\b|the (?:effort|trouble|time|risk))"
    r"|\bnot (?:that |very |so |really )?important(?= (?:issue|bug|problem|enough)|[.,;!)]|$)",
    re.I,
)
# Only from maintainers: it is not for newcomers, or for nobody yet.
_NOT_OFFERED = re.compile(
    r"\battempt(?:ed|ing) to claim\b"
    r"|\b(?:not|aren't|isn't) (?:currently |yet |really )?(?:accepting|taking|looking for)\b[^.!?\n]{0,80}?"
    r"\b(?:contribut\w+|pull requests?|prs?|newcomers?|beginners?)\b"
    r"|\bplease (?:do not|don't) (?:start |begin )?(?:work(?:ing)? on|claim|pick up|(?:open|submit|send) an? (?:pr|pull request) for)"
    r" (?:this|it)\b"
    r"|\bnot (?:really )?an? (?:good|suitable|ideal|great) (?:first|beginner|newcomer|starter) (?:issue|task|bug)\b",
    re.I,
)
_QUOTED = re.compile(r"^>[^\n]*$|```.*?```|<!--.*?-->", re.M | re.S)
# A comment that was pasted from an editor or sent by mail may be written in HTML.
_BLOCK = re.compile(
    r"</?(?:html|body|p|div|br|hr|li|ul|ol|h[1-6]|table|thead|tbody|tr|blockquote|pre|details|summary)\b[^>\n]*>",
    re.I,
)
_INLINE = re.compile(
    r"</?(?:span|code|strong|em|img|sub|sup|kbd|font|td|th)\b[^>\n]*>|</a>|<a [^>\n]*>"
    r"|(?:</|(?<![\w:])<)[bius]>",
    re.I,
)
_ISSUE = r"(?:this|it|both|issue|bug|problem|crash|error|feature)"
_IS = r"(?: (?:is|was|are|were|has been|have been|looks?|seems?|appears?|got|may be|might be)|'s)"
_LIKELY = (
    r"(?: (?:to|have|be|been|like|already|now|also|actually|probably|likely|mostly|largely|basically|all|an?|or|safely"
    r"|long|since|just|indeed|maybe|has|it|it's|this|is|was|finally|and|closed))"
)
_OVER = r"(?:fixed|resolved|solved|addressed|implemented|completed|done|obsolete|outdated|superseded|invalid)"
_REFERENCE = r"(?:#\d+|https://github\.com/\S+/(?:pull|issues)/\d+|[\w-]+/[\w.-]+#\d+)"
_CLOSE_END = r"(?= (?:this|it|the issue|now|as|because|since|then|too|here|i (?:guess|think))\b|[.,;?!)]|$)"
_CLOSE = re.compile(
    r"\b(?:can|could|should|shall|may) (?:we |this |it |i |you |that |these |the issue |this issue |this one |now "
    rf"|probably |safely |maybe |also |then |please |just )*(?:be )?closed?\b{_CLOSE_END}"
    r"|\b(?:ok(?:ay)?|safe|good|fine|ready|happy|inclined|vote|propose|suggest) (?:to |for )?(?:be )?clos(?:e|ed|ing)\b"
    rf"{_CLOSE_END}|(?:^|[,;] )closing (?:this|as|since|because|in favou?r)\b"
    r"|\b(?:i(?:'ll| will|'m going to| am going to)|we(?:'ll| will)|let's|let me) (?:\w+ )?close\b"
    rf"(?! (?:this|the|that|my) (?:pr|pull request|mr)\b){_CLOSE_END}",
    re.I,
)
_DONE = re.compile(
    rf"\b{_ISSUE}(?: \w+){{0,3}}?{_IS}{_LIKELY}{{0,5}} {_OVER}\b(?! (?:to|for|as|when|if|only|so|via|through|using|like"
    r"|with \w+ing|because|in the \w+ fork)\b)"
    rf"|\b{_ISSUE}(?: \w+){{0,2}}? no longer (?:relevant|needed|applies|applicable|valid|necessary|required)\b"
    r"|\bno longer (?:an? (?:issue|problem|bug)|reproducible|reproduces?|overlaps?|happens?|occurs?)\b"
    r"|\b(?:can(?:no|')t|cannot|could not|couldn't|unable to|not able to|can no longer) (?:be )?reproduced?\b"
    r"|\bnot reproducible\b|\bduplicate of (?:#|https?:)|\bsupersede[sd] (?:this|by)\b"
    rf"|^(?:already |now |probably |was |is |i think )?{_OVER} (?:in|by|via|on|with) (?:the )?"
    r"(?:#\d|https?://|master|main\b|v?\d|latest|current|release)"
    r"|\bworks (?:fine |correctly |as expected |well |for me )?(?:now|on (?:master|main|latest)|in (?:the )?(?:latest|current))\b"
    r"|\bwon't fix\b(?! \w)|\bwontfix\b|\bworking as intended\b",
    re.I,
)
_STILL = re.compile(
    r"\bstill (?:\w+ )?(?:happen|an? (?:issue|problem|bug)|present|reproduc|relevant|valid|broken|occur|fail|exist|need"
    r"|open|not|there|seeing|see |persist|appl|affect|wrong|missing|the case|want)"
    r"|\bnot (?:yet |been |fully |completely |really |seem to be |be )*"
    r"(?:fixed|done|resolved|solved|implemented|addressed|completed|closed)\b"
    # "It can be reopened if somebody needs it" is said when an issue is closed.
    r"|(?<!can be )(?<!could be )(?<!may be )(?<!free to )(?<!happy to )(?<!please )\bre-?open(?:ed|ing|s)?\b"
    r"(?![^.!?\n]{0,40}\b(?:if|when|in case|should)\b)"
    r"|\bisn't (?:yet )?(?:fixed|done|resolved|solved|implemented|addressed)\b"
    r"|\bi can (?:still )?reproduce\b|\b(?:shouldn't|don't|do not|not) (?:\w+ )?close\b"
    r"|\b(?:leav|keep)(?:e|ing)? (?:this|it)(?: issue)? open\b",
    re.I,
)
# A sentence that starts like this speaks of a condition or asks.
_CONDITION = re.compile(
    r"\b(?:once|until|when|whenever|if|unless|before|after|would|whether|as soon as|how|partially|partly)\b",
    re.I,
)
_WAITS = re.compile(
    rf"\bblocked (?:by|on):? (?:\w+ ){{0,4}}?{_REFERENCE}|\[blocked (?:by|on)\b"
    rf"|\b(?:depends|dependent|depending) on:? (?:\w+ ){{0,4}}?{_REFERENCE}"
    rf"|\bwait(?:ing)? (?:for|on|until) (?:\w+ ){{0,4}}?{_REFERENCE}"
    rf"|\b(?:after|once|until) (?:\w+ ){{0,3}}?{_REFERENCE} (?:\w+ ){{0,3}}?(?:merged|merges|lands|landed|resolved|fixed|closed|done|in)\b",
    re.I,
)
_KEPT = re.compile(r"\bkeep(?:ing)? (?:this|it)(?: issue)? open\b[^.]{0,60}\b(?:until|as an?)\b", re.I)


def plain(text: str) -> str:
    """Without quotations, code blocks, HTML and marks for bold text."""
    text = _INLINE.sub("", _BLOCK.sub("\n", _QUOTED.sub("", text)))
    text = re.sub(r"[*_~]{2,3}", "", text)
    return text.replace("’", "'")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", plain(text)) if s.strip()]


def still_open(text: str) -> bool:
    return bool(_STILL.search(plain(text)))


def says_done(text: str) -> str | None:
    """The sentence that says the issue is done, obsolete, a duplicate or ready to be closed."""
    if still_open(text):
        return None
    for sentence in _sentences(text):
        found = _CLOSE.search(sentence)
        if not found and not sentence.endswith("?"):
            found = _DONE.search(sentence)
        if found and not _CONDITION.search(sentence[: found.start()]) and not _later(sentence[found.end() :]):
            return sentence
    return None


def says_no(text: str) -> str | None:
    """The sentence in which a maintainer sees no fault, turns the change down or does not offer it."""
    for sentence in _sentences(text):
        found = _NO_FAULT.search(sentence) or _NOT_OFFERED.search(sentence)
        if found and not sentence.endswith("?") and not _CONDITION.search(sentence[: found.start()]):
            return sentence
    return None


def _later(rest: str) -> bool:
    """Whether what follows makes it a condition, as in "can be closed once it is merged"."""
    return bool(
        re.match(r"\W*(?:(?:it|this|the issue)\W+)?(?:once|when|if|after|until|unless)\b", rest, re.I)
    )


def waits_for(title: str, body: str, comments: Iterable[tuple[bool, str]]) -> str | None:
    """The sentence that names other work as a condition. Of comments, only those by maintainers name one."""
    said = [(True, title), (True, body), *comments]
    for maintainer, text in said:
        for sentence in _sentences(text):
            if (maintainer and _WAITS.search(sentence)) or _KEPT.search(sentence):
                return sentence
    return None


def shorten(text: str, most: int = 200) -> str:
    """One line without the names of people, cut at a word."""
    return clip(" ".join(re.sub(r"(?<!\w)@[\w-]+", "@…", plain(text)).split()), most)


_REPLACED = re.compile(
    rf"\b(?:duplicate of|superseded by|replaced by|closed in favou?r of)[: ]+{_REFERENCE}", re.I
)
_CONTACT = re.compile(
    r"\b(?:contact|ask|discuss|coordinate|comment|check with|reach out|talk to|get approval|seek approval)"
    r"\b[^.!?\n]{0,90}\b(?:first|before|prior to)\b"
    r"|\b(?:before|prior to)\b[^.!?\n]{0,85}\b(?:contact|ask|discuss|coordinate|comment|reach out|approval|talk to)\b"
    r"|\b(?:prior approval|maintainer approval|discussion) (?:is )?required\b", re.I
)
_IMPLEMENTATION = re.compile(
    r"\b(?:active branch|(?:working|implemented|pushed|fix|implementation|work in progress) "
    r"(?:on|in|to|at) (?:my |the |a )?(?:branch|https?://\S+/(?:tree|pull)/\S+))"
    r"|\b(?:opened|submitted|created|working on|see|draft|open) (?:a |my )?(?:pr|pull request) #\d+"
    r"|\b(?:pr|pull request) #\d+ (?:is )?(?:open|in progress|under review)", re.I
)
_CONFIRM = re.compile(
    r"\b(?:i (?:can |could |have )?(?:also )?reproduce[d]?|confirmed(?:[:,]|\b (?:this|bug|regression))"
    r"|(?:this|it|that)(?:'s| is) (?:indeed |definitely )?a (?:bug|regression)|bug confirmed)\b", re.I
)


def stale_assignment(issue: Issue, now: str) -> bool:
    """GitHub's issue update includes assignments. Use later discussion if available."""
    last = max([issue.updated_at, *(c.at for c in issue.comments)])
    return bool(
        issue.assignees
        and not any(p.state == "OPEN" for p in issue.pulls)
        and parse_utc(now) - parse_utc(last) > timedelta(days=90)
    )


def opportunity_kind(
    title: str, labels: Iterable[str], *, maintainer_texts: Iterable[str] = ()
) -> str:
    """A bug label or a contributor's suspicion alone does not establish confirmation."""
    subject = " ".join((title, *labels))
    for text in maintainer_texts:
        for sentence in _sentences(text):
            if not sentence.endswith("?") and not says_no(sentence) and _CONFIRM.search(sentence):
                return "confirmed_bug"
    if re.search(r"\b(?:gsoc|google summer of code)\b", subject, re.I):
        return "gsoc_continuation"
    if re.search(r"\b(?:docs?|documentation|readme|tutorial)\b", subject, re.I):
        return "docs_requested"
    if re.search(r"\b(?:tech(?:nical)?[ -]debt|refactor\w*|clean[ -]?up|maintenance)\b", subject, re.I):
        return "technical_debt"
    if re.search(r"\b(?:feature(?: request)?|enhancement|add support)\b", subject, re.I):
        return "feature_request"
    return "speculative"


def thread_status(issue: Issue, now: str, legacy: str) -> str:
    """Interpret the available evidence, preserving the separate legacy claim decision."""
    if issue.locked or any(p.state == "MERGED" and p.repo.lower() == issue.repo.lower() for p in issue.pulls):
        return "unavailable"
    if any(re.fullmatch(r"(?:duplicate|superseded|won'?t[ -]?fix|closed|not planned)", s, re.I) for s in issue.labels):
        return "unavailable"
    rejected = replaced = contact = active = False
    for staff, text in [
        (issue.by_maintainer, issue.title), (issue.by_maintainer, issue.body),
        *((c.maintainer, c.text) for c in issue.comments),
    ]:
        for sentence in _sentences(text):
            if still_open(sentence):
                replaced = False
                if staff:
                    rejected = False
            if staff and GIVEN.search(sentence):
                rejected = False
            if sentence.endswith("?"):
                continue
            if staff:
                contact |= bool(_CONTACT.search(sentence))
                rejected |= bool(says_no(sentence) or re.search(r"\b(?:wontfix|won't fix|closing as not planned)\b", sentence, re.I))
            if re.search(r"\b(?:possible|possibly|maybe|might|not|isn't|no longer)\b", sentence, re.I):
                continue
            replaced |= bool(_REPLACED.search(sentence))
            active |= bool(_IMPLEMENTATION.search(sentence))
    if rejected or replaced:
        return "unavailable"
    if active or any(p.state == "OPEN" for p in issue.pulls):
        return "active_implementation"
    if stale_assignment(issue, now):
        return "requires_confirmation"
    if legacy == "taken":
        return "claimed"
    if contact or issue.comments_from or issue.links_missing or legacy != "free":
        return "requires_confirmation"
    return "evidence_suggests_available"
