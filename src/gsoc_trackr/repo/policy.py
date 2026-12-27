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
    r"\bno (?:AI|LLM|generative|vibe)\b(?![\w\s-]{0,20}\b(?:was|were|is|are|tools? used|used?)\b)",
    r"\b(?:will|may|can|would|should|to) be (?:\w+ly )?(?:reject|clos|declin|remov|disqualif)\w*",
    r"\b(?:will|may|might|(?:reserve|have) the right to) (?:\w+ ){0,2}(?:reject|close|decline|remove|disqualify)\b",
    r"\b(?:is|are|get|gets) (?:automatically |immediately )?(?:rejected|closed|declined|disqualified)\b",
    r"\brefrain from\b|\bavoid (?:\w+ ){0,2}(?:using|use|submitting|AI|LLMs?)\b|\breserved for\b|\bnot to be\b",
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
    rf"\b(?:have|has|had|do|does|did|can|could|would)\s?{_NOT}\b[^.]{{0,40}}\b(?:understand|understood|review|test|explain|check|verif|able)\w*",
    r"\b(?:sole(?:ly)?|heavily|purely|primarily|exclusively|mostly|largely|fully|entire(?:ly)?|completely|wholly|substantial(?:ly)?)\b",
    r"\b(?:blindly|wholesale|raw|unreviewed|unverified|untested|unchecked|undisclosed|low[- ](?:quality|effort|value)|slop|spam|one-shot)\b",
    r"\b(?:autonomous|automated|automatic|agentic)(?:ly)?\b|\bagents?\b|\bon (?:the |your |their |a )?[\w'’]+['’]?s? behalf\b|\bvibe\b",
    r"\b(?:large|extensive|bulk|mass|excessive|trivial|critical|certain)\b|\bdoes(?: not|n['’]t) meet\b",
    # "will be closed if they do not follow the policy" sets conditions, "do not rely on it" sets a degree
    r"\bnot (?:follow|abid|comply|adher)\w*|\bviolat\w*|\bas[- ]is\b|\brely\b",
)
_CONDITION = _any(
    r"\b(?:must|need(?:s|ed)? to|ha(?:ve|s) to|should|expect(?:ed|s)?|requir(?:ed|es?)|make sure|ensure|be sure|be able|always"
    r"|responsib\w+ to|ask that|it is \*{0,2}your\*{0,2} (?:job|responsibility))\b"
    r"[^.]{0,120}\b(?:review|understand|explain|verif|validat|test|double-check|check|proofread|defend|read through|accura|valid)\w*",
    r"^\W*(?:\w+ and )?(?:\*\*)?(?:review|understand|verify|test|double-check|check)\b(?! of\b)",
)
_ALLOW = _any(
    r"\b(?:may|can|could)\b(?: \w+){0,2} (?:be (?:used|contributed|submitted)|use|assist|help|draft|contribute)\b",
    r"\ballow(?:ed|s)?\b|\bpermit(?:ted|s)?\b",
    r"\bpermissible\b|\bwelcom(?:e|ed)\b|\bencouraged?\b|\bacceptable\b|\bfine\b|\bfree to use\b|\b(?:is|are) (?:OK|okay)\b",
    r"\bsupport the use\b",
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
    r"\bdisclos|Assisted-by|(?<!domain )\bdeclar(?:e|ed|ation)|\btrailer|\backnowledg|\btransparen|\bwrite \W*no ai\b",
    r"\[[ x]?\][^.]{0,20}\bI (?:did|have|used?|am|do)\b[^.]{0,60}\b(?:AI|LLMs?)\b",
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
    r"(?:\b(?:us(?:e|ed|age|ing)|assist\w*|help\w*|involv\w*|role|generated)\b[^.]{0,40}\b(?:AI|LLMs?|language models?|tools?)\b"
    r"|\b(?:AI|LLMs?|language models?|tools?)\b[^.]{0,40}\b(?:us(?:e|ed|age)|assist\w*|help\w*|involv\w*|contribut\w*|generated)\b"
    r"|\b(?:it|this|them) (?:as|was|were)\b|\bco-?author)",
    r"\bmust be (?:clearly )?(?:marked|labell?ed|flagged)\b",
    r"\bcite\b[^.]{0,30}\b(?:AI|LLMs?)\b",
    r"\bif (?:you|AI|an? (?:AI|LLM))[^.]{0,60}\b(?:say|state|mention|describe|explain|note|indicate|tell|list|specify|mark|label)\b",
)
_OPTIONAL = _any(
    r"\bnot (?:be )?(?:required|necessary|needed|mandatory)|\boptional|\bappreciated\b|\bvoluntar|\bdoes(?: not|n['’]t) need\b"
)
_DUTY = _any(
    r"\b(?:must|requires?|required|shall|ha(?:ve|s) to|needs? to|mandatory|should|please|ask(?:ed)? (?:that )?you|expect(?:ed|s)?)\b",
    r"(?:^|[,:;>\]]\s*|\bthen |\band )\W*(?:and )?(?:always )?(?:disclose|describe|state|say|mention|indicate|specify|list|note|name|cite|provide|add|include"
    r"|tell us|be transparent|clearly state|mark|label|fill)\b",
    r"\[[ x]?\]|\bprovided (?:that )?you\b",  # a box to tick, or a condition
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
    r"\bproposals?\b|\bapplications?\b(?= (?:form|process|period|to|for|essay|text|written|generated|created))"
    r"|\b(?:your|the|their|GSoC|AI[- ](?:written|generated)) applications?\b",
    r"\bqualification tasks?\b|\btest tasks?\b|\bessays?\b|\bapplicants?\b",
)
_NEWCOMER = _any(
    r"good[ -]first[ -](?:issues?|PRs?|bugs?)|beginner(?:-friendly)? (?:issues?|bugs?)|\bE-easy\b|\b(?:easy|starter) (?:issues?|bugs?)\b",
    r"\b(?:issues?|bugs?) (?:labell?ed|tagged|marked)(?: as| with)?\W+(?:good|easy|beginner|first|starter)",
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
    r"|connect with|engag(?:e|ing) with|say hello|feedback from|ask)"
)
_CONTACT = _any(
    rf"\b{_CONTACT_WORDS}\w*\b[^.]{{0,100}}\b(?:mentors?|us|maintainers?|community|communities|developers?|organi[sz]ation|admins?|team)\b",
    rf"\b(?:mentors?|maintainers?|community)\b[^.]{{0,80}}\b{_CONTACT_WORDS}\w*\b",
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
    rf"\b(?:please |kindly )?(?:do|must|should|may|can|will)\s?{_NOT}\b[^.]{{0,60}}\b(?:contact|e-?mail|message|reach|approach|write|ping|get in touch)\w*"
    r"[^.]{0,120}\b(?:before|until|prior to)\b",
    r"\bonly (?:contact|e-?mail|message|reach out|approach|write|ping)\w*[^.]{0,80}\bafter\b",
    r"\bavoid\b[^.]{0,60}\b(?:contact|e-?mail|messag|reach|approach|writ|ping)\w*[^.]{0,120}\b(?:before|until|prior to)\b",
    r"\b(?:wait|hold off)\b[^.]{0,60}\b(?:until|before)\b[^.]{0,80}\b(?:contact|e-?mail|message|reach|approach|ping)\w*",
    r"\bcontact(?:ing)?\b[^.]{0,80}\b(?:is|are) not (?:allowed|permitted|appropriate)\b",
)
_NARROW = _any(
    rf"\b(?:do|must|should|may|can)\s?{_NOT}\b[^.]{{0,40}}\b(?:contact|e-?mail|message|DM|ping|write)\w*\b[^.]{{0,60}}"
    r"\b(?:mentors?|us|maintainers?|directly|privately|individual\w*)\b",
    r"\bonly (?:contact|e-?mail|message|ping|DM)\w*\b|\b(?:no|avoid) (?:direct|private|personal) (?:messages?|e-?mails?|DMs?)\b",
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
_DEMAND = r"(?:must|ha(?:ve|s) to|need(?:s|ed)? to|requir\w+|mandatory|expect\w*|should|please|ask(?:s|ed)?)"
_ENTRY_TASK = _any(
    rf"\b{_DEMAND}\b[^.]{{0,100}}\b{_TASK}\b",
    rf"\b{_TASK}\b[^.]{{0,100}}\b(?:must|requir\w+|mandatory|necessary|prerequisite|compulsory|solutions?)\b",
    rf"\b(?:{_DEMAND}|at least)\b[^.]{{0,80}}\b(?:one|two|three|1|2|3|some|prior|previous|merged|accepted|a (?:small|first|few))\b"
    rf"[^.]{{0,30}}\b{_CHANGES}\b",
    rf"\b{_CHANGES}\b[^.]{{0,60}}\b(?:is|are) (?:required|mandatory|a (?:prerequisite|requirement|must))\b",
)
_FOR_APPLICANTS = _any(
    r"\bappl(?:y|ying|ications?|icants?)\b|\bproposals?\b|\bcandidates?\b|\beligib\w+|\bselect(?:ed|ion)\b|\bmentors?\b"
    r"|\bto be (?:considered|accepted)\b|\bGSoC\b|\bSummer of Code\b"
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
)
# In the benchmark 8 of 10 labels on early contact were wrong, so its sentences are shown without one. The
# label still decides their order, strictest first. Nobody has measured those on tasks before applying.
QUOTED_ONLY = ("early_contact", "entry_task")
NOT_JUDGED = "not judged"
_ORDER = ("required", *STRICTNESS)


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
    if _LIFTED.search(text):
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
    if _PROPOSAL.search(text):
        found.append("proposal")
    if _TEXT_WORDS.search(text):
        found.append("pull_request_text")
    if _CODE_WORDS.search(text):
        found.append("code")
    if not found and _REPORTS.search(text):
        found.append("pull_request_text")
    if (not found and _WORK_WORDS.search(text)) or (found == ["proposal"] and _PULLS.search(text)):
        found.append("code")
    return tuple(found)


def _read_contact(passage: Passage) -> list[tuple[str, str]]:
    text = passage.text
    if not _CONTACT.search(text) or passage.text == passage.heading or _ABOUT_ONESELF.search(text):
        return []
    if _WAIT.search(text) and not _ENCOURAGED.search(text):
        return [("early_contact", "banned")]
    if not (_APPLYING.search(text) or _APPLYING.search(passage.heading)) or _TOO_LATE.search(text):
        return []
    if _ABOUT_MENTORING.search(text):
        return []
    if _NARROW.search(text) and not _ENCOURAGED.search(text):
        return [("early_contact", "restricted")]
    return [("early_contact", "allowed")] if _BEFORE.search(text) or _INTERESTED.search(text) else []


def _read_entry_task(passage: Passage) -> list[tuple[str, str]]:
    """A test, a task or a first contribution that is asked for before somebody applies or writes to mentors."""
    text = passage.text
    if passage.text == passage.heading or not (_ENTRY_TASK.search(text) and _FOR_APPLICANTS.search(text)):
        return []
    if (
        _AFTER_APPLYING.search(text)
        or _ABOUT_MENTORING.search(text)
        or _ABOUT_ONESELF.search(text)
        or mentions_ai(text)
    ):
        return []
    return [("entry_task", "required")]


def _read_ai_rule(passage: Passage, before: _Before) -> list[tuple[str, str]]:
    text = passage.text
    asked = before.asked and passage.heading == before.heading
    named, under = mentions_ai(text), mentions_ai(passage.heading) or asked
    scopes = _scopes(text)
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
        return [*told, *((scope, _by_scope(scope, lead, text)) for scope in scopes)]
    if scopes == ("newcomer_issues",) and _stance(text):
        return _rules(text, scopes, named=named)
    if (named or under) and discloses:
        return _read_disclosure(text, scopes)
    if _AGENT_GUIDE.search(text) and _stance(text) is None:
        return [("code", "mentioned")]
    by_people = re.search(_BY_PEOPLE, text, re.I)
    if not named and not carried and not (under and (_TOOLS.search(text) or by_people)):
        return []
    return _rules(text, scopes or carried, named=named)


def _discloses(text: str, *, heading: bool = False) -> bool:
    if _DISCLOSE.search(text):
        return True
    if heading or _BAN.search(text) or _ANY_ORIGIN.search(text):
        return False
    return bool(_TELL.search(text))


def _read_disclosure(text: str, scopes: tuple[str, ...]) -> list[tuple[str, str]]:
    duty = "mentioned" if _OPTIONAL.search(text) or not _DUTY.search(text) else "required"
    use = _ASKED_TO_DISCLOSE.sub(" ", text)
    also = _stance(use) == "allowed" or (_ALLOW.search(use) and not _BAN.search(use))
    # "Do not let AI write your proposal, and disclose any other use" is two rules in one sentence.
    parts = [
        part for part in re.split(r"[,:;]\s", text) if not _DISCLOSE.search(part) and not _TELL.search(part)
    ]
    bans = [
        rule
        for part in parts
        if (_BAN.search(part) and mentions_ai(part)) or re.search(_BY_PEOPLE, part, re.I)
        for rule in _rules(part, _scopes(part), named=mentions_ai(part))
    ]
    grants = [(scope, "allowed") for scope in scopes or ("code",)] if also and not bans else []
    return [("disclosure", duty), *dict.fromkeys(bans), *grants]


def _rules(text: str, scopes: tuple[str, ...], *, named: bool) -> list[tuple[str, str]]:
    stance = _stance(text)
    if _points_elsewhere(text, stance):
        return [("code", "mentioned")]
    if stance is None or (_NO_RULE.search(text) and stance != "allowed"):
        return []
    if stance == "allowed" and _UNSURE.search(text) and not _ANY_ORIGIN.search(text):
        return []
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


def _by_scope(scope: str, stance: str, text: str) -> str:
    """Text that people must write themselves stays banned if only help with language is excepted."""
    if scope != "code" and stance == "restricted" and _BAN.search(text):
        rest = _LANGUAGE_HELP.sub(" ", text)
        hard = _any(
            r"\bunless\b|\bwithout\b|\b(?:sole|pure|heavi|most|large|ful|entire|whol|complete)ly\b|\bslop\b|\brely\b"
        )
        if not hard.search(rest) and not re.search(
            r"\bmay be\b|\bmay close\b|\bdiscourage|\bencourage|\blow-", rest, re.I
        ):
            return "banned"
    return stance


def settle(rows: Iterable[Mapping[str, str]]) -> dict[str, str]:
    """One label per topic from rows with a topic, a stance, a quote and a url.

    Within a page, a ban next to a permission or a condition means "restricted", except for a ban on
    everything. Between pages the strictest one counts, because a contributor has to satisfy them all.
    Files written for coding agents shorten the rules, so they count only where nothing else speaks.
    """
    rows = list(rows)
    labels = {}
    for topic in TOPICS:
        chosen = [r for r in rows if r["topic"] == topic]
        for_people = [r for r in chosen if not _FOR_AGENTS.search(r["url"])]
        pages: dict[str, list[Mapping[str, str]]] = {}
        for row in for_people or chosen:
            pages.setdefault(row["url"], []).append(row)
        found = [_settle_page(topic, page) for page in pages.values()]
        labels[topic] = min(found, key=_ORDER.index) if found else "not stated"
    if labels["code"] == "not stated" and labels["disclosure"] != "not stated":
        labels["code"] = "mentioned"
    return labels


_FOR_AGENTS = re.compile(r"(?:^|/)(?:agents|claude|gemini|copilot-instructions)\.md$", re.I)


def _settle_page(topic: str, rows: Sequence[Mapping[str, str]]) -> str:
    stances = {r["stance"] for r in rows}
    total = any(r["stance"] == "banned" and _EVERYTHING.search(r["quote"]) for r in rows)
    if topic == "code" and "banned" in stances and stances & {"allowed", "restricted"} and not total:
        return "restricted"
    return min(stances, key=_ORDER.index)


def summarise(findings: Sequence[Finding], url: str = "") -> dict[str, dict]:
    """The label of every topic on one page, with the sentences behind it, strictest first."""
    labels = settle({"topic": f.topic, "stance": f.stance, "quote": f.quote, "url": url} for f in findings)
    summary: dict[str, dict] = {}
    for topic in TOPICS:
        chosen = sorted((f for f in findings if f.topic == topic), key=lambda f: _ORDER.index(f.stance))
        summary[topic] = {"stance": labels[topic], "findings": chosen}
    traps = [f for f in findings if f.topic == "agent_trap"]
    return {**summary, "agent_trap": {"stance": "found" if traps else "none seen", "findings": traps}}
