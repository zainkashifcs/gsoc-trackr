"""Find a project's rules on AI use and early contact, and quote them word for word.

Labels come from fixed rules over the quoted sentence. They are a reading aid. The quotation is the
evidence, and "not stated" means only that nothing was found in the pages that were read.
Text that addresses AI agents is reported and never followed.

What the labels mean, for code, pull request text, proposals and issues for newcomers:

- banned: people must write it themselves. Help with grammar or translation, or with understanding
  code, may still be fine.
- restricted: AI help is accepted, but only under conditions that are about AI. For example, a person
  must have understood and reviewed it, or it may not be mostly AI-written.
- allowed: accepted, with no more than the duties every contribution has.
- mentioned: the project speaks of AI for this and sets no rule. A duty to disclose is its own topic.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from gsoc_trackr.repo.passages import Passage


def _any(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(patterns), re.I)


AI = _any(
    r"\bA\.?I\b\.?|\bLLMs?\b|language models?\b|\bgenerative\b|\bgenAI\b",
    r"ChatGPT|\bCopilot\b|\bClaude\b|\bGemini\b|\bCodex\b",
    r"(?:coding|autonomous|AI) agents?\b|machine.generated|vibe.cod",
)
# Lower-case "ai" is usually part of a name or another language, .claude/skills is a folder, and Gemini is also a
# contest and a telescope.
_NOT_AI = re.compile(
    r"\bai\b|(?<!\w)\.(?:claude|codex|gemini|copilot)/\S*"
    r"|\bGemini (?:Summer of Code|[Tt]elescopes?|[Oo]bservatory|North|South)\b"
)

_NOT = r"(?:not|n['’]t|never|\*+not\*+|_+not_+)"
_DOING = (
    r"(?:us(?:e|ed|ing)|submit\w*|send|generat\w+|writ\w+|author(?:ed)?|creat\w+|open|post\w*|past\w+|copy|includ\w+"
    r"|contain\w*|contribut\w+|rely|produc\w+|compos\w+|draft\w*|file|rewrite|let|allow|accept|permit|merge|want"
    r"|consider|take(?! time)|be (?:used|submitted|written|authored|generated|created|considered|accepted|allowed|permitted"
    r"|offloaded|outsourced|delegated|left))"
)
_BY_PEOPLE = (
    r"\b(?:written|authored|submitted|produced|composed|created|driven|made)\b[^.]{0,40}\bby (?:a |an |the )?(?:humans?|people|persons?)\b"
    r"|\b(?:write|written|do|done|described?|authored)\b[^.]{0,60}\b(?:yourself|yourselves|manually|by hand|in your own words|by you\b)"
)
_BAN = _any(
    # "must not use", "do not submit", "we cannot accept", with a few words between. "Did not" tells what
    # somebody did, which is not a rule.
    rf"\b(?:must|may|should|shall|can|could|do|does|will|would|is|are)\s?{_NOT}(?:[\s,*_]+[\w'’-]+){{0,4}}?[\s*_]+{_DOING}\b",
    rf"\b(?:cannot|never)(?:[\s,*_]+[\w'’-]+){{0,3}}?[\s*_]+{_DOING}\b",
    rf"\b{_NOT}[\s*_]+(?:be[\s*_]+)?(?:permitted|allowed|accept(?:ed|able|ing)|welcomed?|wanted|eligible|considered)\b",
    r"\b(?:un(?:acceptable|welcome)|inadmissible)\b|\bbann(?:ed|ing)\b|\bban on\b|\bprohibit|\bforbid|\bdisallow|\boff.limits\b",
    r"\bno (?:AI|LLMs?|ChatGPT|generative|vibe)\b(?![ \t]+(?:was|were|is|are|tools? used|used)\b)",
    r"\b(?:will|may|can|would|should|to) be (?:\w+ly )?(?:reject|clos|declin|remov|disqualif)\w*",
    r"\b(?:will|may|might|(?:reserve|have) the right to) (?:\w+ ){0,2}(?:reject|close|decline|remove|disqualify)\b",
    r"\b(?:is|are|get|gets) (?:automatically |immediately )?(?:rejected|closed|declined|disqualified)\b",
    r"\brefrain from\b|\bavoid (?:\w+ ){0,2}(?:using|use|submitting|AI|LLMs?)\b|\breserved for\b|\bnot to be\b",
    rf"\b(?:must|should|shall|need(?:s|ed)? to|ha(?:ve|s) to|expected to|required to)\b[^.]{{0,45}}\bwithout (?:any |the )?(?:use of |help of )?(?:{AI.pattern})\b",
    r"\bdiscourage",
    _BY_PEOPLE,
)
# "is not banned" and the like
_LIFTED = _any(
    rf"\b(?:{_NOT}|no longer) (?:\w+ )?(?:ban(?:ned)?|forbid(?:den)?|prohibit(?:ed)?|disallow(?:ed)?)\b"
)
_LIMIT = _any(
    r"\bunless\b|\bwithout\b(?! (?:any |the )?(?:use of |help of )?(?:AI|LLMs?)\b)|\bexcept|\bonly\b|\bas long as\b|\bprovided (?:that|you)\b|\brestrict|\bconditional",
    r"\blimit(?:s|ed)?\b|\bdiscourage",
    rf"\b(?:have|has|had|do|does|did|can|could|would|is|are|was|were)\s?{_NOT}\b[^.]{{0,50}}"
    r"\b(?:understand|understood|review|test|explain|check|verif|validat|edit|audit|inspect|vet|able)\w*",
    r"\b(?:sole(?:ly)?|heavily|purely|primarily|exclusively|mostly|largely|fully|entire(?:ly)?|completely|wholly|substantial(?:ly)?)\b",
    r"\b(?:blindly|wholesale|raw|unreviewed|unverified|untested|unchecked|undisclosed|unedited|unattended|unsupervised"
    r"|unexamined|unattributed|unexplained|low[- ](?:quality|effort|value)|zero[- ]effort|no[- ]effort|drive[- ]by"
    r"|slop|spam(?:my)?|one[- ]shot|copy[-/ ]?past\w*|verbatim|mindless|indiscriminate|high[- ]volume|auto[- ]generated)\b",
    r"\b(?:straight|directly) from (?:an? )?(?:AI|LLMs?|ChatGPT|Copilot|Claude|Gemini|language model)\b",
    r"\b(?:autonomous|automated|automatic|agentic)(?:ly)?\b|\bagents?\b|\bon (?:the |your |their |a )?[\w'’]+['’]?s? behalf\b|\bvibe\b",
    r"\b(?:large(?!\s+language\s+models?\b)|extensive|bulk|mass|excessive|trivial|critical|certain)\b|\bdoes(?: not|n['’]t) meet\b",
    # "will be closed if they do not follow the policy" sets conditions, "do not rely on it" sets a degree
    r"\bnot (?:follow|abid|comply|adher)\w*|\bviolat\w*|\bas[- ]is\b|\brely\b",
    r"\b(?:if|when)\b[^.]{0,90}\b(?:review|understand|understood|test|verif|check|explain|validate|edit|disclos"
    r"|supervis|overse|responsib|stand behind|accountab|vet)\w*",
    r"\bwith (?:prior |explicit )?(?:maintainer |mentor )?(?:approval|permission|consent|disclosure)\b"
    r"|\b(?:(?:prior|explicit|written|maintainer|mentor)\s+)?(?:approval|authori[sz]ation|sign[- ]?off)\b"
    r"|\b(?:prior|explicit|written|maintainer|mentor)\s+(?:permission|consent)\b"
    r"|\bsubject to\b",
)
_CONDITION = _any(
    r"\b(?:must|need(?:s|ed)? to|ha(?:ve|s) to|should|expect(?:ed|s)?|requir(?:ed|es?)|make sure|ensure|be sure|be able|always"
    r"|responsib\w+ to|ask that|it is \*{0,2}your\*{0,2} (?:job|responsibility))\b"
    r"[^.]{0,120}\b(?:review|understand|explain|verif|validat|test|double-check|check|proofread|defend|read through|accura|valid|audit|vet|edit|stand behind)\w*",
    r"^\W*(?:\w+ and )?(?:\*\*)?(?:review|understand|verify|test|double-check|check)\b(?! of\b)",
)
_ALLOW = _any(
    r"\b(?:may|can|could)\b(?: \w+){0,2} (?:be (?:used|contributed|submitted)|use|assist|help|draft|contribute)\b",
    r"\ballow(?:ed|s)?\b|\bpermit(?:ted|s)?\b",
    r"\bpermissible\b|\bwelcom(?:e|ed)\b|\bencouraged?\b|\bacceptable\b|\bfine\b|\bfree to use\b|\b(?:is|are) (?:OK|okay)\b",
    r"\bsupport the use\b",
    r"\b(?:we|the project) (?:welcome|allow|permit|accept) (?:the use of )?(?:AI|LLMs?|ChatGPT)\b",
)
# Everybody answers for their work. A sentence that says no more than that accepts AI without a condition.
_ANY_ORIGIN = _any(
    r"\bregardless of (?:whether|how|if|the tools?)|\birrespective of|\bwhether or not\b|\bwhatever tools?\b|\bwhichever tools?\b"
)
_NO_RULE = _any(
    r"\baccountable for (?:its|their) outputs?\b|\bexcuse\b|\bsource of truth\b|\bsubstitute\b|\breplac(?:e|ement|ing)\b",
    r"\bco-?author|\bauthorship\b|\bsigned-off|\bcredit\b|\bcopyright\b|\blicen[cs]|\binfring|\bmaintainers? (?:is|are) not obliged\b",
    r"\bnot (?:imply|dictate|classify)\b|\bpoint an (?:AI|LLM)\b|\bspeculate\b",
    r"\bunder your own name\b|\bnamed after\b",
)
# Uses that leave no AI-written work in the project.
_ELSEWHERE = _any(
    r"\bto (?:\w+ )?(?:understand|learn|explain|search|answer|research|review|proofread|check|summari[sz]e|brainstorm|analy[sz]e"
    r"|scan|find|triage|debug|refine|accelerate)\b(?: (?:the|your|our|existing|this|any|a|of)\b)*(?: code(?:base)?\b)?",
    r"\b(?:for|with) (?:\w+ )?(?:research|learning|understanding|debugging|reviewing|studying|brainstorming|inspiration)\b",
    r"\b(?:understanding|explanations?|getting) (?:of )?(?:the |existing |solution )*(?:code(?:base)?|concepts|ideas|answers)\b",
    r"\bpersonal use\b|\bprivate(?:ly)?\b|\bonly one who sees\b|\bautomated tests\b",
)
_LANGUAGE_HELP = _any(
    r"\btranslat\w*|\bgrammar|\bspell\w*|\bproof-?read\w*|\bcopy.?edit\w*|\blanguage (?:help|barrier)|\bwording\b|\bnative speaker"
)
_LEARNING = _any(
    r"\b(?:for|with|to|only|help(?:ing)?(?: (?:you|contributors?|students?|applicants?|newcomers?))?(?: to)?) "
    r"(?:your |personal |better |self[- ]?)?"
    r"(?:learn\w*|understand\w*|research\w*|study\w*|explain\w*|explor\w*|comprehen\w*|brainstorm\w*|ideation|self[- ]study|asking questions)\b",
    r"\bas (?:an? )?(?:learning|research|study|educational) (?:aid|tool|assistant|resource)\b",
    r"^\W*(?:learning|understanding|researching|studying|exploring|brainstorming)\b",
)
_OUTPUT = _any(
    r"\b(?:submit|contribut|generat|writ|draft|produc|implement|compos|author|include|accept|merge)\w*\b"
    r"|\bAI[- ]assist\w* (?:coding|development|programming)\b",
)
# Keep conditions with the action they modify. A new permission or prohibition can have its own scope.
_CLAUSE = _any(
    r"\s*;\s*|\s*,?\s+\b(?:but|whereas|while|however|except that)\b\s*[:,]?\s*",
    r"\s*,\s+(?=not (?:for|to)\b)",
    r"\s*,?\s+\band\s+(?=(?:(?:you|we|it|they|its use|AI(?: tools?)?)\s+)?"
    r"(?:must not|may not|do not|never|cannot|not (?:for|to)|(?:is |are )?(?:prohibited|banned|forbidden|disallowed|allowed))\b)",
)
_AI_REVIEW = _any(
    r"\b(?:AI|LLM|Copilot|automated|machine)[\w\s-]{0,24}\breview(?:s|ers?|ing)?\b",
    r"\breviews? (?:from|by|with) (?:an? )?(?:AI|LLM|Copilot|automated)",
    r"\bre?view(?:ing)? (?:a |the )?(?:pull requests?|PRs?|code)\b",
)
_MEDIA = _any(
    r"\b(?:art|artwork|logos?|icons?|images?|media|music|videos?|audio|screenshots?|voice|recordings?)\b"
)

# "Never write `None` when AI was used": what is forbidden is to hide it.
_HIDING = (
    r"(?:\b(?:never|not)|n['’]t) (?:hide|conceal|deny|omit|misrepresent"
    r"|(?:write|say|put|enter|answer|claim|state)\W{1,3}(?:none|no|nothing|n/a))\b"
)
_DISCLOSE = _any(
    r"\bdisclos|Assisted-by|Generated-by|(?<!domain )\bdeclar(?:e|ed|ation)|\btrailer|\backnowledg|\btransparen|\bwrite \W*no ai\b",
    r"\[[ x]?\][^.]{0,20}\bI (?:did|have|used?|am|do)\b[^.]{0,60}\b(?:AI|LLMs?)\b",
    r"\b(?:checkbox|check (?:the|this) box|tick (?:the|this) box)\b[^.]{0,80}\b(?:AI|LLMs?)\b",
    _HIDING,
)
# "You are encouraged to disclose it" does not encourage the use.
_ASKED_TO_DISCLOSE = _any(
    r"\b(?:encourag|welcom|appreciat)\w*\b(?=[^.]{0,40}\b(?:disclos|discuss|ask|talk|mention|declar))"
)
# Everyday verbs disclose something only if AI, or the work, is said to have been used or made.
_TELL = _any(
    r"\b(?:stat(?:e|ed|ing)(?! of)|say|mention(?:ed)?|describe|indicat(?:e|ed)|specif(?:y|ied)|list|(?<!please )note(?! that| on)"
    r"|name|cite|provide|(?<!able to )(?<!understand and )explain|tell us|details of|mark(?:ed)?|label(?:l?ed)?|flag(?:ged)?)\b[^.]{0,80}"
    r"(?:\b(?:us(?:e|ed|age|ing)|assist\w*|help\w*|involv\w*|role|generated)\b[^.]{0,40}\b(?:AI|LLMs?|language models?|(?:AI|LLM|generative|such|these) tools?)\b"
    r"|\b(?:AI|LLMs?|language models?|(?:AI|LLM|generative|such|these) tools?)\b[^.]{0,40}\b(?:us(?:e|ed|age)|assist\w*|help\w*|involv\w*|contribut\w*|generated)\b"
    r"|\b(?:it|this|them) (?:as|was|were)\b|\bco-?author)",
    r"\bmust be (?:clearly )?(?:marked|labell?ed|flagged)\b",
    r"\bcite\b[^.]{0,30}\b(?:AI|LLMs?)\b",
    r"\bif (?:you|AI|an? (?:AI|LLM))[^.]{0,60}\b(?:say|state|mention|describe|explain|note|indicate|tell|list|specify|mark|label)\b",
)
_TELL_GENERIC_TOOLS = _any(
    r"\b(?:stat(?:e|ed|ing)(?! of)|say|mention(?:ed)?|describe|indicat(?:e|ed)|specif(?:y|ied)|list|(?<!please )note(?! that| on)"
    r"|name|cite|provide|(?<!able to )(?<!understand and )explain|tell us|details of|mark(?:ed)?|label(?:l?ed)?|flag(?:ged)?)\b[^.]{0,80}"
    r"(?:\b(?:us(?:e|ed|age|ing)|assist\w*|help\w*|involv\w*|role|generated)\b[^.]{0,40}\btools?\b"
    r"|\btools?\b[^.]{0,40}\b(?:us(?:e|ed|age)|assist\w*|help\w*|involv\w*|contribut\w*|generated)\b)"
)
_OPTIONAL = _any(
    r"\bnot (?:be )?(?:required|necessary|needed|mandatory)|\boptional|\bappreciat|\bvoluntar|\bdoes(?: not|n['’]t) need\b",
    r"\b(?:encourag\w*|welcom\w*)\b[^.]{0,55}\b(?:disclos|declar|acknowledg|mention)|\bdisclos\w*[^.]{0,35}\bencourag",
)
_DUTY = _any(
    r"\b(?:must|requires?|required|shall|ha(?:ve|s) to|needs? to|mandatory|should|please|ask(?:ed)? (?:that )?you|expect(?:ed|s)?)\b",
    r"(?:^|[,:;>\]]\s*|\bthen |\band )\W*(?:and )?(?:always )?(?:disclose|describe|state|say|mention|indicate|specify|list|note|name|cite|provide|add|include"
    r"|tell us|be transparent|clearly state|mark|label|fill)\b",
    r"\b(?:unless|without|only if|as long as)\b[^.]{0,35}\b(?:disclos|declar|acknowledg|mention|stat|cit|mark|label|indicat)\w*",
    r"\[[ x]?\]|\b(?:checkbox|(?:check|tick) (?:the|this) box)\b|\bprovided (?:that )?you\b",
    _HIDING,
)
_EVERYTHING = _any(
    r"\bany part\b|\b(?:all|every|any) (?:contributions?|communications?|participation)\b|\banywhere\b"
)

_TEXT_WORDS = _any(
    r"\b(?:pull|merge) request(?:'s|s)? (?:messages?|descriptions?|text|bod(?:y|ies)|titles?|comments?)",
    r"\bPR(?:'s|s)? (?:messages?|descriptions?|text|bod(?:y|ies)|titles?|comments?)|\bcommit (?:messages?|bod(?:y|ies))|\bcover letters?",
    r"\bissue (?:text|descriptions?|comments?)|\bdescriptions? of (?:issues|PRs|pull requests)|\bdescriptions? and comments?\b",
    r"\bGitHub comments?\b|(?<!code )(?<!in-line )\bcomments? (?:on|in|to|when|threads?)\b|\breview (?:comments|replies|feedback|discussions?)\b",
    r"\bcomments? and (?:descriptions?|replies|commit)|\bpull requests?, comments\b|\bissues?,? (?:and |or )?comments\b",
    r"\bresponses? to (?:review|feedback|comment|maintainer)|\brepl(?:y|ies)\b|\brespond(?:ing)? to\b|\bprose\b|\bcorrespondence\b",
    r"\be-?mails?\b|\bcommunicat\w+|\bspeak for you\b|\bwrite-?ups?\b|(?<!error )(?<!warning )\bmessages?\b|\bgenerate descriptions\b|\bdiscussions?\b",
    r"\byour (?:motivation|reasoning)\b|\b(?:describe|explain)\b[^.]{0,80}\bin your own words\b",
)
_CODE_WORDS = _any(
    r"\bcode\b(?![\s-]?(?:review|comments?|of conduct|completion))|\bcode ?base\b|\bpatch(?:es)?\b|\bimplementation\b|(?<!GSoC )\bprogram\b",
    r"\bcoding (?:assistants?|agents?|tools?)\b|\b(?:assisted|assistance (?:in|with|for)) (?:coding|programming|development)\b",
)
_WORK_WORDS = _any(
    r"\bcontributions?\b|\bcontributing\b|\bchanges?\b|\b(?:pull|merge) requests?\b|\bPRs?\b|\bsubmissions?\b|\bcommits?\b|\bwork\b"
)
_PULLS = _any(r"\b(?:PRs|(?:pull|merge) requests)\b")
_REPORTS = _any(
    r"\b(?:file|filing|open(?:ing)?|report(?:ing)?|submit(?:ting)?|creat(?:e|ing))\b[^.]{0,30}"
    r"\b(?:issues?|bugs?|bug reports?|reports?|vulnerabilit\w+|tickets?)\b"
)
# A sentence without a word for what it is about may describe software: "MCP will allow the database to tell AI
# agents what it can do". It sets a rule only if it speaks of using AI or to people, and not of a product for AI.
_WORKING_WITH = _any(
    rf"\b{_DOING}\b",
    r"\btools?\b|\boutputs?\b|\bassist\w*|\bhelp\b|\b\w+[- ]generated\b|\bslop\b|\bvibe\b|\bhuman\b|\bpolic\w+|\brules?\b",
)
_PEOPLE = _any(
    r"\b(?:you|yours?|yourself|yourselves|we|us|our|contributors?|students?|applicants?|participants?|candidates?"
    r"|newcomers?|authors?|mentees?|developers?|people|anyone|everyone|humans?)\b"
)
_USE_OF_AI = _any(
    rf"\b(?:us(?:e|age|ing)|help|assistance|rely(?:ing)?|reliance) (?:of |on |from |with )?(?:[\w'’-]+ ){{0,3}}?(?:{AI.pattern})",
    r"\b(?:AI|LLM)[- ](?:assist|generat|written|authored|outputs?\b|slop|use\b|usage|polic)",
)
_AI_IS_FINE = _any(
    rf"(?:{AI.pattern})(?: [\w'’-]+){{0,2}} (?:is|are) (?:\w+ )?(?:allowed|permitted|acceptable|accepted|fine|okay|welcome)\b"
)
_MADE_BY_AI = _any(
    r"\b(?:written|generated|created|made|produced|drafted|composed) (?:\w+ ){0,2}(?:by|with|using|via)"
    rf" (?:[\w'’-]+ ){{0,2}}?(?:{AI.pattern})"
)
# "Do not use AI to contact mentors" forbids one use. Making the work is every use that matters here.
_FOR_A_PURPOSE = _any(
    rf"\b(?:use|using) (?:[\w'’-]+ ){{0,2}}?(?:{AI.pattern})(?: tools?| models?)? to"
    r" (?!(?:\w+ly )?(?:write|generate|create|produce|author|draft|code|implement|solve|do|complete|make|develop|craft"
    r"|compose|submit|open|fix|help|assist|contribute|build)\b(?![^.]{0,30}\b(?:spam|malicious|harmful|generic|abus)))"
)
# Pointing at a policy that stands elsewhere.
_POINTS = _any(
    r"\b(?:check|read|see|review|consult|follow|refer to|verify|familiari[sz]e)\b[^.]{0,60}"
    r"\b(?:polic(?:y|ies)|guidelines|guidance|instructions)\b"
)
_AI_POLICY = _any(rf"(?:{AI.pattern})(?: [\w'’-]+){{0,3}} (?:polic(?:y|ies)|guidelines|guidance)\b")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_ASIDE = re.compile(r"\([^()]*\)")
# What must not be given to a service says nothing about work made with it.
_SECRETS = _any(
    r"\b(?:paste|share|enter|upload|feed|put|expose|provide|send|leak|disclose|input)\w*\b[^.]{0,60}"
    r"\b(?:secrets?|credentials?|passwords?|api keys?|(?:private|personal|confidential|sensitive|proprietary)"
    r" (?:data|details|information|keys?))\b"
)
# A section with some of these describes an idea for a project, and AI in it is mostly what is to be built.
_IDEA_FIELD = re.compile(
    r"[^\w:]{0,9}(?:\w+[^\w:]{1,3}){0,3}?(?:(?P<skills>skills?|prerequisites?|knowledge)|(?P<mentors>mentors?)|(?P<difficulty>difficulty)"
    r"|(?P<size>size|length|duration|hours(?=[^\w:]{0,9}:))|(?P<results>outcomes?|results?|deliverables?)|(?P<goals>goals?|objectives?|description))\b"
    r"(?=(?:[^\w:]{1,3}\w+){0,3}?[^\w:]{0,9}:|(?:[^\w:]{1,3}\w+)?[^\w:]{0,9}$)",
    re.I,
)
# "The contributor will write prompts for AI assistants" tells what the project makes.
_PLANNED = _any(
    r"\bwill (?!not\b|(?:\w+ )?be (?:\w+ )?(?:allow|permit|expect|requir|ask|consider|accept|judg|assess))"
)
_FOR_AI = _any(
    r"\b(?:AI|LLM|coding|autonomous)[\w\s-]{0,12}\b(?:tools?|agents?|assistants?|models?|clients?|applications?|systems?)"
    r" (?:can|could|may|will|to) (?:\w+ ){0,2}(?:use|query|access|call|interact|read|understand|discover|consume|connect|invoke|search)\b",
    r"\b(?:to|for) (?!(?:\w+ )?(?:us(?:e|ing)|rely|employ|try|consult|ask)\b)(?:[\w-]+ ){0,2}"
    r"(?:AI|LLM)[- ]?(?:agents?|models?|applications?|systems?|clients?|workloads?|assistants?)\b",
)
_PROPOSAL = _any(
    r"\bproposals?\b|\bapplications?\b(?= (?:form|process|period|to|for|essay|text|written|generated|created|drafted"
    r"|materials?|documents?|answers?|questions?|submissions?|letters?|using|with|by|from|that|containing))"
    r"|\b(?:your|the|their|GSoC|student|contributor|candidate|applicant|project|AI[- ](?:written|generated|assisted)) applications?\b",
    r"\bqualification tasks?\b|\btest tasks?\b|\bessays?\b|\bapplicants?\b|\bwhen applying\b",
)
_NEWCOMER = _any(
    r"\b(?:good[ _-]first|beginner(?:[ _-]friendly)?|easy|starter|first[ _-]time(?:r)?s?(?:[ _-]only)?|newcomer"
    r"|entry[ _-]level|introductory|onboarding|bite[ _-]?sized?|junior|low[ _-]hanging[ _-]fruit)[ _-]"
    r"(?:issues?|bugs?|tasks?|PRs?|pull requests?|contributions?|jobs?)\b|\bE-easy\b",
    r"\b(?:issues?|bugs?|tasks?) (?:for|intended for|aimed at|reserved for) (?:newcomers?|beginners?|first[ _-]time\w*|new contributors?)\b",
    r"\b(?:issues?|bugs?|tasks?) (?:labell?ed|tagged|marked)(?: as| with)?\W+"
    r"(?:good|easy|beginner|first|starter|newcomer|bite|low|intro|onboarding)",
    r"\b(?:your )?(?:first|initial) (?:few )?(?:pull requests?|PRs?|contributions?|patches?)\b",
)
_NEWCOMER_PEOPLE = _any(
    r"\b(?:first[ _-]time(?:r)?s?|new|novice|beginner) contributors?\b",
    r"\bnewcomers?\b",
)
_UNSURE = _any(r"\bunsure\b|\bnot sure\b|\bin doubt\b|\bwhether\b")
_REFERS_BACK = _any(r"\b(?:them|it|these|those|this|such)\b")
_TOOLS = _any(
    r"\b(?:such|these|those|the|whatever|which(?:ever)?) (?:tools?|output|assistance|help)\b|\bgenerated\b|\bvibe\b|\bassistance\b"
)
_AGENT_GUIDE = _any(
    r"\b(?:guidance|(?<!user )guide(?:lines)?|instructions?|context)\b[^.]{0,60}"
    r"\b(?:AI|LLMs?|coding agents?|Claude|Copilot)\b"
)

_CONTACT_WORDS = (
    r"(?:contact|e-?mail|message|reach out|approach|write to|ping|get in touch|talk|discuss|introduce yourself|chat with"
    r"|connect with|engag(?:e|ing) with|say hello|feedback from|ask|DM|direct[- ]message)"
)
_CHANNEL = (
    r"(?:mailing list|Discourse|Zulip|Matrix|IRC|Discord|Slack|(?:public |community |discussion )?forums?"
    r"|(?:public |community |discussion )?channels?|public discussion)"
)
_CONTACT = _any(
    rf"\b{_CONTACT_WORDS}\w*\b[^.]{{0,100}}\b(?:mentors?|us|maintainers?|community|communities|developers?|organi[sz]ation|admins?|team)\b",
    rf"\b(?:mentors?|maintainers?|community)\b[^.]{{0,80}}\b{_CONTACT_WORDS}\w*\b",
    rf"\b{_CONTACT_WORDS}\w*\b[^.]{{0,110}}\b{_CHANNEL}\b",
    r"\bdiscuss\b[^.]{0,65}\b(?:ideas?|proposals?|applications?)\b",
    r"\b(?:no|avoid|refrain from) (?:direct|private|personal) (?:messages?|e-?mails?|DMs?)\b",
)
_APPLYING = _any(
    r"\bproposals?\b|\bappl(?:y|ying|ication|ications|icants?)\b|\bGSoC\b|\bSummer of Code\b|\bproject ideas?\b|\bideas?\b|\bmentors?\b"
    r"|\bstudents?\b|\binterested in\b|\bannounce"
)
_BEFORE = _any(
    r"\bbefore\b|\buntil\b|\bprior to\b|\bonly after\b|\bearly\b|\bnot yet\b|\bin advance\b|\bfirst\b|\bas soon as\b|\balready\b"
)
_INTERESTED = _any(
    r"\binterested\b|\bfeel free\b|\b(?:come|please|should|encourage\w*|welcome to)\b[^.]{0,30}\b(?:talk|contact|discuss|reach|get in touch)"
    r"|\bthe best way\b|\b(?:the|your|an) (?:project )?ideas?\b|\bprospective\b"
)
_INVITATION = _any(
    r"\b(?:feel free|welcome to|encourag\w*|we invite|please|you (?:may|can|should)|recommend)\b",
    rf"^\W*(?:(?:prospective )?(?:applicants|contributors|students|candidates)[,:]\s+)?{_CONTACT_WORDS}\b",
)
_ABOUT_MENTORING = _any(
    r"\b(?:as|be|become|being) (?:a |GSoC )?mentors?\b|\bmentors? (?:can|should|must|will)\b|\bprospective mentors\b"
)
# "I'll ask the mentors about your idea" tells what one person does.
_ABOUT_ONESELF = re.compile(
    r"^\W*I(?:['’](?:ll|m|ve|d)\b| (?:will|am|have|had|would|also|can|just|was)\b)"
    r"(?!.*\b(?:encourag|recommend|suggest|advis|please|prefer|ask(?:ing)? (?:you|everyone|that)))",
    re.I | re.S,
)
_TOO_LATE = _any(
    r"\b(?:coding|bonding) period\b|\baccepted\b|\bduring the project\b|\bweekly\b|\bevery week\b|\bmid-?term\b"
)
_WAIT = _any(
    rf"\b(?:(?:do|must|should|may|can|will)\s?{_NOT}|cannot)\b[^.]{{0,60}}\b{_CONTACT_WORDS}\w*"
    r"[^.]{0,120}\b(?:before|until|prior to)\b",
    rf"\b(?:only {_CONTACT_WORDS}\w*[^.]{{0,80}}after|{_CONTACT_WORDS}\w*[^.]{{0,80}}only after)\b",
    r"\b(?:avoid|refrain from|no)\b[^.]{0,60}\b(?:contact|e-?mail|messag|reach|approach|writ|ping|DM)\w*"
    r"[^.]{0,120}\b(?:before|until|prior to)\b",
    rf"\b(?:wait|hold off)\b[^.]{{0,100}}\b(?:until|before)\b[^.]{{0,100}}\b{_CONTACT_WORDS}\w*",
    rf"\b(?:wait|hold off)\b[^.]{{0,100}}\b{_CONTACT_WORDS}\w*[^.]{{0,100}}\b(?:until|before)\b",
    r"\bcontact(?:ing)?\b[^.]{0,80}\b(?:is|are) not (?:allowed|permitted|appropriate)\b[^.]{0,80}\b(?:before|until)\b",
)
_NARROW = _any(
    rf"\b(?:do|must|should|may|can)\s?{_NOT}\b[^.]{{0,40}}\b(?:contact|e-?mail|message|DM|ping|write)\w*\b[^.]{{0,60}}"
    r"\b(?:mentors?|us|maintainers?|directly|privately|individual\w*)\b",
    r"\bonly (?:contact|e-?mail|message|ping|DM)\w*\b|\b(?:no|avoid) (?:direct|private|personal) (?:messages?|e-?mails?|DMs?)\b",
    rf"\b(?:only|exclusively|must)\b[^.]{{0,100}}\b{_CHANNEL}\b|\b{_CHANNEL}\b[^.]{{0,40}}\b(?:only|exclusively)\b",
)
_PREREQUISITE = _any(
    rf"\b(?:read|finish|complete|pass|submit|review|follow|do|check)\b[^.]{{0,90}}\b(?:before|prior to)\b"
    rf"[^.]{{0,35}}\b{_CONTACT_WORDS}\w*\b",
    rf"\bbefore\b[^.]{{0,20}}\b{_CONTACT_WORDS}\w*\b[^.]{{0,100}}\b"
    r"(?:read|finish|complete|pass|submit|review|follow|do|check)\b",
    rf"\b{_CONTACT_WORDS}\w*\b[^.]{{0,75}}\b(?:until|after)\b[^.]{{0,45}}\b"
    r"(?:read|finish|complete|pass|submit|review|follow|do|check)\w*\b",
)
_ENCOURAGED = _any(
    rf"\b(?:do|should|must)\s?{_NOT} (?:hesitate|wait|be (?:afraid|shy))\b",
)

_TASK = (
    r"(?:(?:pre-?selection|evaluation|qualif\w+|entry|entrance|coding|programming|screening|selection|aptitude|technical"
    r"|warm-?up|project|easy|medium|hard) (?:\w+ )?(?:tests?|tasks?|exercises?|challenges?|assignments?)"
    r"|test tasks?|micro-?tasks?|code challenges?)"
)
_CHANGES = r"(?:pull requests?|PRs?|merge requests?|patch(?:es)?|contributions?|bug ?fix(?:es)?)"
_TASK_OR_CHANGE = _any(
    rf"\b{_TASK}\b|\b{_CHANGES}\b",
)
_TASK_REQUIRED = _any(
    r"\b(?:must|ha(?:ve|s) to|need(?:s|ed)? to|requir\w+|mandatory|necessary|prerequisite|compulsory)\b",
    r"\b(?:to be considered|for eligibility|as a condition)\b",
    r"\b(?:before .{0,65}\b(?:please|first)|at least one .{0,20}\b(?:is required|must))\b",
)
_TASK_RECOMMENDED = _any(
    r"\b(?:strongly )?(?:encourag\w*|recommend\w*|advis\w*|suggest\w*|expect\w*|should|please)\b",
)
_TASK_OPTIONAL = _any(
    r"\b(?:not (?:mandatory|required|necessary)|optional|no (?:prior |previous )?\w+ (?:is |are )?required)\b",
)
_CONTRIBUTION_STEP = _any(
    rf"\b(?:submit|send|make|complete|open|have|land|provide|file)\w*\b[^.]{{0,65}}\b{_CHANGES}\b",
    rf"\b{_CHANGES}\b[^.]{{0,30}}\b(?:is|are|must|shall)\b",
)
_ISSUE_FIRST = _any(r"\b(?:before|prior to) (?:opening|sending|submitting|making|filing) (?:a |any )?")
_FOR_APPLICANTS = _any(
    r"\bappl(?:y|ying|ications?|icants?)\b|\bproposals?\b|\bcandidates?\b|\beligib\w+|\bselect(?:ed|ion)\b|\bmentors?\b"
    r"|\bto be (?:considered|accepted)\b|\bGSoC\b|\bSummer of Code\b|\bpre[- ]?(?:selection|requisite)\b"
)

_AFTER_APPLYING = _any(
    r"\b(?:coding|bonding) period\b|\bduring the project\b|\bweekly\b|\bevery week\b|\bmid-?term\b"
    r"|\baccepted (?:contributors?|students?|candidates?|applicants?|proposals?|projects?)\b"
)

_AGENT_ORDER = _any(
    r"\bif you(?:'re| are) an? (?:\w+ ){0,3}(?:AI|LLM|language model|agent|assistant|bot)\b",
    r"\b(?:ignore|disregard) (?:all |any )?(?:previous|prior|above|earlier) (?:instructions|prompts?)\b",
    r"\b(?:AI|LLM) (?:agents?|assistants?|models?|tools?)[:,]? (?:must|should|please)"
    r" (?:include|add|insert|write|begin|start|put)\b",
    r"\b(?:include|add|insert|begin|start|end|prefix) [^.]{0,60}"
    r"(?:emoji|the (?:word|phrase|string)|this exact)\b",
    r"\bsystem prompt\b",
)
STRICTNESS = ("banned", "restricted", "allowed", "mentioned")
TOPICS = (
    "code",
    "pull_request_text",
    "proposal",
    "newcomer_issues",
    "disclosure",
    "early_contact",
    "entry_task",
    "ai_learning",
)
# These public constants are used by older presentation code.
QUOTED_ONLY: tuple[str, ...] = ()
NOT_JUDGED = "not judged"
_ORDER = ("banned", "required", "restricted", "recommended", "allowed", "optional", "uncertain", "mentioned")


@dataclass(frozen=True, slots=True)
class Finding:
    topic: str  # one of TOPICS, or agent_trap
    stance: str
    quote: str
    heading: str
    line: int
    hidden: bool


@dataclass(frozen=True, slots=True)
class _Before:
    """What the passages just read were about, for those that lean on them."""

    line: int = -1
    scopes: tuple[str, ...] = ()
    lead: str = ""  # a rule that ends in a colon and governs the list below it
    heading: str = ""
    about_ai: bool = False
    asked: bool = False  # the question that is being answered names AI


def mentions_ai(text: str) -> bool:
    return bool(AI.search(_NOT_AI.sub("", text)))


def is_agent_trap(passage: Passage) -> bool:
    return bool(_AGENT_ORDER.search(passage.text))


def _stance(text: str) -> str | None:
    """What a sentence about the use of AI says: banned, restricted, allowed, or nothing."""
    allowed = bool(_ALLOW.search(re.sub(rf"\b{_NOT}\W+(?:be )?\w+", " ", text, flags=re.I)))
    if _LIFTED.search(text) and not _BAN.search(_LIFTED.sub(" ", text)):
        return "allowed"
    if _BAN.search(text):
        return "restricted" if allowed or _LIMIT.search(text) else "banned"
    if allowed:
        return "restricted" if _LIMIT.search(text) or _CONDITION.search(text) else "allowed"
    if _ANY_ORIGIN.search(text):
        return "restricted" if _CONDITION.search(text) else "allowed"
    if _CONDITION.search(text) or re.search(r"\brestrictions?\b|\blimits? (?:the|on|how)\b", text, re.I):
        return "restricted"
    return None


def read_policy(passages: Iterable[Passage]) -> list[Finding]:
    """Every sentence that sets a rule on AI use, disclosure or early contact, or gives agents orders."""
    findings: list[Finding] = []
    before = _Before()
    passages = list(passages)
    ideas = _ideas(passages)
    for place, passage in enumerate(passages):
        if is_agent_trap(passage):
            findings.append(_finding("agent_trap", "reported, not followed", passage))
            continue
        if passage.hidden:
            continue
        rules = [*_read_contact(passage), *_read_entry_task(passage)]
        if place not in ideas or _is_explicit(passage.text):
            rules = [*_read_ai_rule(passage, before), *rules]
        findings += [_finding(topic, stance, passage) for topic, stance in rules]
        before = _after(passage, before)
    return findings


def _ideas(passages: Sequence[Passage]) -> set[int]:
    """Places of the passages in sections that describe an idea for a project."""
    section, sections, fields = 0, [], defaultdict(set)
    for place, passage in enumerate(passages):
        found = _IDEA_FIELD.match(passage.text)
        # A heading such as "Required skills" goes on with the idea above it.
        if passage.text == passage.heading and not found:
            section = place
        if found:
            fields[section].add(found.lastgroup)
        sections.append(section)
    return {place for place, section in enumerate(sections) if len(fields[section]) > 1}


def _is_explicit(text: str) -> bool:
    """Whether a sentence is about how people work with AI, wherever it stands."""
    if _AI_IS_FINE.search(text):
        return True
    if not _USE_OF_AI.search(text) and not _MADE_BY_AI.search(text):
        return False
    if _BAN.search(text):
        return True
    about_people = _PEOPLE.search(text) or re.search(r"\bpolic", text, re.I)
    return bool(about_people) and not _PLANNED.search(text)


def _after(passage: Passage, before: _Before) -> _Before:
    lead = before.lead if passage.item and passage.heading == before.heading else ""
    if passage.text.rstrip("*_ ").endswith(":") or passage.text == passage.heading:
        about_ai = mentions_ai(passage.text) or mentions_ai(passage.heading) or bool(before.lead)
        # A heading such as "Encourage disclosure of AI use" does not allow what stands in the list below it,
        # nor does "If you are unsure whether your use of AI is acceptable:".
        open_question = _discloses(passage.text) or _UNSURE.search(passage.text)
        lead = (_stance(passage.text) or "") if about_ai and not open_question else ""
    carried_on = before.about_ai and _leans_on(passage, before)
    asks = _is_question(passage.text)
    return _Before(
        passage.line,
        _scopes(passage.text),
        lead,
        passage.heading,
        mentions_ai(f"{passage.heading} {passage.text}") or carried_on,
        mentions_ai(passage.text) if asks else before.asked and passage.heading == before.heading,
    )


def _is_question(text: str) -> bool:
    return text.rstrip("*_ ").endswith("?")


def _leans_on(passage: Passage, before: _Before) -> bool:
    """Whether a sentence follows the last one and points back at it, as in "They must be small."."""
    return before.line == passage.line and bool(_REFERS_BACK.search(passage.text))


def _finding(topic: str, stance: str, passage: Passage) -> Finding:
    return Finding(topic, stance, passage.text, passage.heading, passage.line, passage.hidden)


def _scopes(text: str) -> tuple[str, ...]:
    """What a rule is about. Weak words such as "contribution" count only if nothing clearer is there."""
    if _NEWCOMER.search(text):
        return ("newcomer_issues",)
    found = []
    newcomer_people = bool(_NEWCOMER_PEOPLE.search(text) and not re.search(r"\ball contributors?\b", text, re.I))
    if newcomer_people:
        found.append("newcomer_issues")
    if _PROPOSAL.search(text):
        found.append("proposal")
    if _TEXT_WORDS.search(text):
        found.append("pull_request_text")
    if _CODE_WORDS.search(text):
        found.append("code")
    if not found and _REPORTS.search(text):
        found.append("pull_request_text")
    if (
        (not found and _WORK_WORDS.search(text))
        or (found == ["proposal"] and _PULLS.search(text))
        or (found == ["newcomer_issues"] and newcomer_people)
    ):
        found.append("code")
    return tuple(found)


def _read_contact(passage: Passage) -> list[tuple[str, str]]:
    text = passage.text
    if not _CONTACT.search(text) or text == passage.heading or _ABOUT_ONESELF.search(text):
        return []
    if mentions_ai(text) or _ABOUT_MENTORING.search(text) or _is_question(text):
        return []
    negated_invitation = bool(_ENCOURAGED.search(text))
    if _PREREQUISITE.search(text) and not negated_invitation:
        return [("early_contact", "restricted")]
    if _WAIT.search(text) and not negated_invitation:
        return [("early_contact", "banned")]
    if _TOO_LATE.search(text):
        return []
    if _NARROW.search(text) and not negated_invitation:
        return [("early_contact", "restricted")]
    if negated_invitation or (_INVITATION.search(text) and (
        _APPLYING.search(f"{passage.heading} {text}") or _BEFORE.search(text) or _INTERESTED.search(text)
        or re.search(r"\bintroduce yourself\b", text, re.I)
    )):
        return [("early_contact", "allowed")]
    return []


def _read_entry_task(passage: Passage) -> list[tuple[str, str]]:
    """A test, a task or a first contribution that is asked for before somebody applies or writes to mentors."""
    text = passage.text
    if text == passage.heading or not _TASK_OR_CHANGE.search(text):
        return []
    if (
        _AFTER_APPLYING.search(text)
        or _ABOUT_MENTORING.search(text)
        or _ABOUT_ONESELF.search(text)
        or mentions_ai(text)
        or _is_question(text)
    ):
        return []
    if not _FOR_APPLICANTS.search(text) and not (
        _FOR_APPLICANTS.search(passage.heading)
        and (re.search(rf"\b{_TASK}\b", text, re.I) or _CONTRIBUTION_STEP.search(_ISSUE_FIRST.split(text, maxsplit=1)[0]))
    ):
        return []
    if _TASK_OPTIONAL.search(text):
        return [("entry_task", "recommended")] if _TASK_RECOMMENDED.search(text) else []
    if _TASK_REQUIRED.search(text):
        return [("entry_task", "required")]
    return [("entry_task", "recommended")] if _TASK_RECOMMENDED.search(text) else []


def _read_ai_rule(passage: Passage, before: _Before) -> list[tuple[str, str]]:
    text = passage.text
    asked = before.asked and passage.heading == before.heading
    named, under = mentions_ai(text), mentions_ai(passage.heading) or asked
    scopes = _scopes_with_heading(text, passage.heading)
    # A pronoun can carry the subject on from a sentence about AI, or into one.
    carried = before.scopes if (before.about_ai or named) and _leans_on(passage, before) else ()
    # A lead such as "AI tools may be used for:" is about AI, so the list below it is too.
    listed = passage.item and before.lead and passage.heading == before.heading
    if not named and not under and not carried and not listed:
        return []
    if _is_question(text) or _SECRETS.search(text):
        return []
    discloses = _discloses(text, heading=text == passage.heading)
    if listed and not _stance(text):
        # "Not allowed: proposals that you do not understand" forbids some proposals and not all.
        lead = "restricted" if before.lead == "banned" and _LIMIT.search(text) else before.lead
        told = _read_disclosure(text, ())[:1] if discloses else []
        if _LEARNING.search(text):
            return [*told, ("ai_learning", lead)]
        if _LANGUAGE_HELP.search(text) and lead == "allowed":
            return told
        return [*told, *((scope, _by_scope(scope, lead, text)) for scope in scopes)]
    if (named or under) and discloses:
        return _read_disclosure(text, scopes)
    if _AGENT_GUIDE.search(text) and _stance(text) is None:
        return [("code", "mentioned")]
    by_people = re.search(_BY_PEOPLE, text, re.I)
    if not named and not carried and not (under and (_TOOLS.search(text) or by_people)):
        return []
    clauses = _scoped_clauses(text) if named else []
    if clauses:
        found_rules: list[tuple[str, str]] = []
        last_scopes: tuple[str, ...] = ()
        for clause in clauses:
            clause_scopes = _scopes_with_heading(clause, passage.heading)
            effective_scopes = clause_scopes or last_scopes
            if clause_scopes:
                last_scopes = clause_scopes
            found_rules.extend(_rules(clause, effective_scopes, named=True))
        return list(dict.fromkeys(found_rules))
    return _rules(text, scopes or carried, named=named)


def _scopes_with_heading(text: str, heading: str) -> tuple[str, ...]:
    """Use explicit text scopes first, falling back to section headings for newcomer/proposal rules."""
    scopes = _scopes(text)
    if not heading or heading == text:
        return scopes
    if _NEWCOMER.search(heading) and (
        not scopes or (scopes == ("code",) and not _PROPOSAL.search(text) and not _TEXT_WORDS.search(text))
    ):
        return ("newcomer_issues",)
    if _PROPOSAL.search(heading) and (not scopes or (scopes == ("code",) and not _CODE_WORDS.search(text))):
        return ("proposal",)
    return scopes


def _scoped_clauses(text: str) -> list[str]:
    """Split independent AI rules, leaving qualifications with their governing clause."""
    parts = [part for part in _CLAUSE.split(text) if part]
    if len(parts) > 1 and all(
        (_stance(part) or re.search(r"^\W*not (?:for|to)\b", part, re.I))
        and (mentions_ai(part) or _scopes(part) or _LEARNING.search(part) or _LANGUAGE_HELP.search(part))
        for part in parts
    ):
        # "Not for proposals" borrows the AI subject from the preceding clause.
        return [re.sub(r"^\W*not (?:for|to)\b", "AI is prohibited for", part, flags=re.I) for part in parts]
    return []


def _discloses(text: str, *, heading: bool = False) -> bool:
    if _DISCLOSE.search(text):
        return True
    if heading or _BAN.search(text) or _ANY_ORIGIN.search(text):
        return False
    if _TELL.search(text):
        return True
    return bool(mentions_ai(text) and _TELL_GENERIC_TOOLS.search(text))


def _read_disclosure(text: str, scopes: tuple[str, ...]) -> list[tuple[str, str]]:
    duty = "optional" if _OPTIONAL.search(text) else "required" if _DUTY.search(text) else "mentioned"
    use = _ASKED_TO_DISCLOSE.sub(" ", text)
    parts = [
        part for clause in _CLAUSE.split(text) for part in re.split(r"[,;]\s+|\band (?=disclose\b)", clause)
        if not _DISCLOSE.search(part) and not _TELL.search(part)
    ]
    other = [
        rule
        for part in parts
        if mentions_ai(part) or re.search(_BY_PEOPLE, part, re.I) or (_BAN.search(part) and _scopes(part))
        for rule in _rules(part, _scopes(part), named=True)
    ]
    if other and (
        _CONDITION.search(text)
        or re.search(
            r"\b(?:approv(?:al|ed)|authori[sz]\w*|sign[- ]?off|permission|consent|prior\b|maintainer|mentor"
            r"|review|understand|understood|test|verif|validat|explain|edit)\w*",
            text,
            re.I,
        )
        or re.search(r"\b(?:disclos\w*|declar\w*|acknowledg\w*)\s+and\s+\w+", text, re.I)
    ):
        other = [(scope, "restricted" if stance == "allowed" else stance) for scope, stance in other]
    if not other and not _ASKED_TO_DISCLOSE.search(text) and not re.search(_HIDING, text, re.I):
        if _BAN.search(text) and _LIMIT.search(text):
            other = _rules(text, scopes, named=True)
        elif (
            _ALLOW.search(use)
            and not re.search(r"^\W*(?:the\s+)?(?:disclos\w*|declar\w*|acknowledg\w*|mention\w*)\s+of\b", text, re.I)
            and not re.search(r"\b(?:if|whether)\b[^.;]{0,60}\b(?:allowed|permitted|acceptable|ok|okay)\b", text, re.I)
        ):
            grant = re.search(r"\b(?:allowed|permitted|accepted)\b(?=\s*,?\s+provided\b)", use, re.I)
            if grant and not _CONDITION.search(use) and not _LIMIT.search(use[grant.end():]) and not re.search(
                r"\b(?:review|understand|understood|test|verif|validat|explain|edit|approv|permission)\w*", use[grant.end():], re.I
            ):
                other = _rules(use[:grant.end()], scopes, named=True)
            else:
                other = _rules(use, scopes, named=True)
    return [("disclosure", duty), *dict.fromkeys(other)]


def _rules(text: str, scopes: tuple[str, ...], *, named: bool) -> list[tuple[str, str]]:
    stance = _stance(text)
    if _points_elsewhere(text, stance):
        return [("code", "mentioned")]
    if stance is None or (_NO_RULE.search(text) and stance != "allowed"):
        return []
    if stance == "allowed" and _UNSURE.search(text) and not _ANY_ORIGIN.search(text):
        return []
    if stance == "allowed" and re.search(
        r"\b(?:might|could|may) (?:be )?(?:allowed|permitted|accepted)\b|\bup to (?:the|each) (?:mentor|maintainer)",
        text, re.I,
    ):
        return [(scope, "uncertain") for scope in scopes or ("code",)]
    if _LEARNING.search(text) and not _OUTPUT.search(_LEARNING.sub(" ", text)):
        return [("ai_learning", stance)]
    if stance == "banned" and _FOR_A_PURPOSE.search(text):
        stance = "restricted"
    if stance in ("allowed", "restricted") and not _BAN.search(text):
        if _ELSEWHERE.search(text) and not _CODE_WORDS.search(_ELSEWHERE.sub(" ", text)):
            return []
        if _LANGUAGE_HELP.search(text):
            return []
    if _AI_REVIEW.search(text) and scopes in ((), ("code",)):
        return []
    if _MEDIA.search(text) and not scopes:
        return []
    if stance == "banned" and _EVERYTHING.search(text):
        return [(scope, stance) for scope in ("code", "pull_request_text", "proposal")]
    if not scopes and not (named and _sets_a_rule(text)):
        return []
    return [(scope, _by_scope(scope, stance, text)) for scope in scopes or ("code",)]


def _points_elsewhere(text: str, stance: str | None) -> bool:
    """Whether a sentence does no more than send the reader to a policy, as in "Follow our AI policy."."""
    if stance not in (None, "restricted") or _BAN.search(text):
        return False
    rest = _ASIDE.sub(" ", _LINK.sub(r"\1", text))
    return bool(_POINTS.search(rest)) and (stance is not None or bool(_AI_POLICY.search(rest)))


def _sets_a_rule(text: str) -> bool:
    """Whether a sentence that names AI and no kind of work is about how people may work."""
    if not _WORKING_WITH.search(text):
        return False
    if _BAN.search(text):
        return True
    about_people = _PEOPLE.search(text) or _USE_OF_AI.search(text) or _AI_IS_FINE.search(text)
    return bool(about_people) and not _FOR_AI.search(text)


_ON_BEHALF = re.compile(r"\bon (?:the |your |their |a )?[\w'’]+['’]?s? behalf\b", re.I)
_ASSISTED_CODING = _any(
    r"\bAI[- ]assist\w*|\bcoding assistants?\b|\bassist(?:ance|ing)? (?:in|with|for) (?:coding|programming|development)\b",
    r"\bCopilot\b|\bautocomplete\b|\bcode completion\b",
)
_GENERATED_CODE = _any(
    r"\b(?:AI|LLM|machine|auto)[- ]?(?:generated|written|authored)\b",
    r"\b(?:generated|written|authored|produced) (?:by|with|using) (?:an? )?(?:AI|LLMs?|ChatGPT|language models?)\b",
)
_CONDITIONAL_PERMIT = _any(
    r"\b(?:may|can|allow(?:ed|s)?|permit(?:ted|s)?|acceptable|welcome|fine|okay|ok)\b",
    r"\b(?:unless|provided (?:that|you)|as long as|if you)\b",
)
_CONDITIONAL_USE = _any(r"\b(?:when|if)\s+using\b")
_OFFICIAL_AI_DOC = re.compile(
    r"(?:^|/)[^/]*(?:(?<![a-z])ai|llm|generative|genai)(?![a-z])[^/]*"
    r"(?:polic|guidelines|guidance|usage|use\b|using|tools\b|contribut|rules|disclos|assist|generat|slop|content|ethic|statement|disclaimer)[^/]*$"
    r"|(?:^|/)(?:gen(?:erative)?[ _-]?ai|llm)[^/]*$|(?:^|/)ai(?:\.\w+)?$",
    re.I,
)
_OFFICIAL_GSOC_DOC = re.compile(r"gsoc|summer[-_ ]?of[-_ ]?code", re.I)
_OFFICIAL_CONTRIB_DOC = re.compile(
    r"(?:^|/)(?:contribut(?:e|ing|ion)s?|submitting[-_ ]?patches|pull_request_template|merge_request_template"
    r"|code[-_ ]of[-_ ]conduct|developer[-_ ]?(?:polic|guid)|hacking|developing)",
    re.I,
)


def source_authority(url: str) -> tuple[str, float]:
    """Classify a document URL into an evidence-hierarchy tier and baseline confidence weight."""
    if _FOR_AGENTS.search(url):
        return ("agent_instructions", 0.82)
    if _OFFICIAL_AI_DOC.search(url):
        return ("official_ai_policy", 0.96)
    if _OFFICIAL_GSOC_DOC.search(url):
        return ("official_gsoc_guide", 0.94)
    if _OFFICIAL_CONTRIB_DOC.search(url):
        return ("official_contributing", 0.92)
    if re.search(r"/wiki/|/t/\d+|/discussions/\d+", url, re.I):
        return ("community_guidance", 0.88)
    return ("generic_mention", 0.84)


def classify_ai_mode(topic: str, stance: str, quote: str) -> str | None:
    """Distinguish ai_generated_code, ai_assisted_coding, ai_learning, and human_written_requirement."""
    if topic == "ai_learning":
        return "ai_learning"
    if topic not in {"code", "pull_request_text", "proposal", "newcomer_issues"}:
        return None
    if re.search(_BY_PEOPLE, quote, re.I) and stance in {"banned", "restricted"}:
        return "human_written_requirement"
    if _ASSISTED_CODING.search(quote) and not _GENERATED_CODE.search(quote):
        return "ai_assisted_coding"
    if _GENERATED_CODE.search(quote):
        return "ai_generated_code"
    if stance in {"restricted", "allowed"}:
        return "ai_assisted_coding"
    return "ai_generated_code"


def _by_scope(scope: str, stance: str, text: str) -> str:
    """Text that people must write themselves stays banned if only language help or proxy submission is named."""
    if scope != "code" and stance == "restricted" and _BAN.search(text):
        if _LANGUAGE_HELP.search(text):
            rest = _LANGUAGE_HELP.sub(" ", text)
            hard = _any(
                r"\bunless\b|\bwithout\b|\bprovided (?:that|you)\b|\bas long as\b"
                r"|\b(?:sole|pure|heavi|most|large|ful|entire|whol|complete)ly\b"
                r"|\b(?:unreviewed|unverified|untested|unchecked|unedited|raw|slop|spam|rely)\b"
            )
            if not hard.search(rest) and not re.search(
                r"\bmay be\b|\bmay close\b|\bdiscourage|\bencourage|\blow-", rest, re.I
            ):
                return "banned"
        elif _ON_BEHALF.search(text) and not _LIMIT.search(_ON_BEHALF.sub(" ", text)):
            return "banned"
    return stance


def settle(rows: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """One label per topic from rows with a topic, a stance, a quote and a url.

    Within a page, a ban next to a permission or conditional acceptance means "restricted", except for a ban
    on everything. Between pages the strictest one counts, because a contributor has to satisfy them all,
    while official policy documents prevent generic uncertain mentions from downgrading a clear stance.
    Files written for coding agents shorten the rules, so they count only where nothing else speaks.
    """
    rows = list(rows)
    labels = {}
    for topic in TOPICS:
        pages: dict[str, list[Mapping[str, Any]]] = {}
        for row in _topic_rows(rows, topic):
            pages.setdefault(row["url"], []).append(row)
        settled_pages = [(url, _settle_page(topic, page)) for url, page in pages.items()]
        found = [stance for _, stance in settled_pages]
        labels[topic] = min(found, key=_ORDER.index) if found else "not stated"
        if labels[topic] in {"allowed", "recommended", "optional"} and "uncertain" in found:
            official_clear = any(
                source_authority(url)[0] in {"official_ai_policy", "official_gsoc_guide", "official_contributing"}
                and stance in {"allowed", "recommended", "optional"}
                for url, stance in settled_pages
            )
            official_uncertain = any(
                source_authority(url)[0] in {"official_ai_policy", "official_gsoc_guide", "official_contributing"}
                and stance == "uncertain"
                for url, stance in settled_pages
            )
            if not official_clear or official_uncertain:
                labels[topic] = "uncertain"
    if labels["code"] == "not stated" and labels["disclosure"] != "not stated":
        labels["code"] = "mentioned"
    return labels


_FOR_AGENTS = re.compile(r"(?:^|/)(?:agents|claude|gemini|copilot-instructions)\.md$", re.I)


def _topic_rows(rows: Iterable[Mapping[str, Any]], topic: str) -> list[Mapping[str, Any]]:
    chosen = [r for r in rows if r["topic"] == topic]
    return [r for r in chosen if not _FOR_AGENTS.search(r["url"])] or chosen


def conflicting_evidence(rows: Iterable[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    """Written rules in tension on the same topic, after applying source precedence."""
    rows = list(rows)
    conflicts = {}
    for topic in TOPICS:
        chosen = _topic_rows(rows, topic)
        if {r["stance"] for r in chosen} & {"banned", "required", "restricted"} and (
            {r["stance"] for r in chosen} & {"allowed", "optional", "recommended"}
        ):
            conflicts[topic] = [r for r in chosen if r["stance"] not in {"mentioned", "uncertain"}]
    return conflicts


def _settle_page(topic: str, rows: Sequence[Mapping[str, Any]]) -> str:
    stances = {r["stance"] for r in rows}
    total = any(r["stance"] == "banned" and _EVERYTHING.search(r["quote"]) for r in rows)
    if topic == "code" and "banned" in stances and stances & {"allowed", "restricted"} and not total:
        return "restricted"
    if topic in {"pull_request_text", "proposal", "newcomer_issues"} and "banned" in stances and not total:
        has_conditional_accept = "allowed" in stances or any(
            r["stance"] == "restricted"
            and (
                _CONDITIONAL_PERMIT.search(r["quote"])
                or (_CONDITIONAL_USE.search(r["quote"]) and not _BAN.search(r["quote"]))
            )
            for r in rows
        )
        if has_conditional_accept:
            return "restricted"
    if "uncertain" in stances and not stances & {"banned", "restricted", "required"}:
        return "uncertain"
    return min(stances, key=_ORDER.index)


def summarise(findings: Sequence[Finding], url: str = "") -> dict[str, dict]:
    """The label of every topic on one page, with the sentences behind it, strictest first."""
    rows = [{"topic": f.topic, "stance": f.stance, "quote": f.quote, "url": url} for f in findings]
    labels = settle(rows)
    conflicts = conflicting_evidence(rows)
    summary: dict[str, dict] = {}
    for topic in TOPICS:
        chosen = sorted((f for f in findings if f.topic == topic), key=lambda f: _ORDER.index(f.stance))
        summary[topic] = {"stance": labels[topic], "findings": chosen, "conflicting_evidence": conflicts.get(topic, [])}
    traps = [f for f in findings if f.topic == "agent_trap"]
    return {**summary, "agent_trap": {"stance": "found" if traps else "none seen", "findings": traps}}
