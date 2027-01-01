"""Fixed, advisory writing skills for passage drafting; not executable tools.

Independently authored guidance selected deterministically by keyword
context (same pattern as reasoning_skills), wired into
Assistant.draft_writing alongside the reasoning focus. Guidance is
always selected from this catalog, never copied from user text.
"""
import re

_SKILLS = {
    'write-voice-consistency': ('Voice consistency', 'Keep narrator voice, register and attitude steady.', 'Writing: keep the narrator voice, register and attitude consistent with the excerpt; do not drift into a new persona mid-passage.', ('voice', 'narrator', 'tone of voice', 'persona', 'register')),
    'write-continuity': ('Continuity tracking', 'Carry established facts, names and states forward without contradiction.', 'Writing: treat continuity notes and prior prose as established facts; reuse names, details and states exactly and flag rather than silently contradict them.', ('continuity', 'consistent', 'contradiction', 'earlier', 'previously established', 'remember this')),
    'write-dialogue': ('Natural dialogue', 'Speech that sounds spoken, differentiated and purposeful.', 'Writing: make dialogue sound spoken, not written; differentiate speakers by wording and rhythm, and let talk carry action or tension instead of summarizing it.', ('dialogue', 'says', 'said', 'speaks', 'spoken words', 'conversation between')),
    'write-character-interiority': ('Character interiority', 'Hopes, fears and motives visible from inside.', 'Writing: ground reactions in the character\'s motives, history and present want; let interiority shape what they notice and avoid noticing.', ('interiority', 'character thinks', 'inner thoughts', 'motives', 'internal monologue', 'what she wants', 'what he wants')),
    'write-description-specificity': ('Specific description', 'Concrete, chosen details instead of generic filler.', 'Writing: prefer concrete, selected details over generic filler; pick the few details that reveal place, person or mood and make them exact.', ('describe', 'description', 'setting', 'landscape', 'appearance', 'what it looks like')),
    'write-sensory-grounding': ('Sensory grounding', 'Scene anchored through senses and atmosphere.', 'Writing: anchor the scene in sensory detail the viewpoint character would actually register — sound, texture, smell, temperature — in proportion to its importance.', ('senses', 'sensory', 'atmosphere', 'mood of the scene', 'sounds like', 'smells')),
    'write-pacing': ('Pacing and tension', 'Vary sentence and scene speed with stakes.', 'Writing: vary pacing with stakes — short sentences and withheld resolution under tension, longer breaths when the moment settles; do not rush or stall important beats.', ('pacing', 'pace', 'rushed', 'too slow', 'suspense', 'tension rises')),
    'write-exposition': ('Woven exposition', 'Background delivered through action, not info dumps.', 'Writing: weave necessary background into action, dialogue or observation at the moment it matters; avoid front-loaded explanation no character would produce.', ('exposition', 'info dump', 'backstory', 'explain the world', 'background information')),
    'write-show-tell-balance': ('Show versus tell', 'Balance shown action with economical summary.', 'Writing: show consequential moments in action and let summary carry transitions; naming an emotion is acceptable when the surrounding behavior already earns it.', ('show don\'t tell', 'show, don\'t tell', 'telling', 'emotion', 'feelings', 'angry', 'afraid')),
    'write-pronoun-clarity': ('Pronoun clarity', 'No ambiguous reference in crowded scenes.', 'Writing: keep pronoun reference unambiguous, especially with several characters present; repeat a name instead of forcing the reader to untangle he, she or they.', ('pronoun', 'ambiguous reference', 'who is speaking', 'confusing who')),
    'write-tense-consistency': ('Tense consistency', 'One narrative tense with deliberate shifts only.', 'Writing: hold one narrative tense throughout the passage; shift tense only for deliberate framing the reader can follow, never by drift.', ('tense', 'past tense', 'present tense', 'timeframe', 'timeline')),
    'write-sentence-variety': ('Sentence variety', 'Varied sentence shape and rhythm.', 'Writing: vary sentence length and structure so rhythm matches meaning; break repetitive patterns without scattering fragments for decoration.', ('sentence variety', 'repetitive sentences', 'cadence', 'rhythm of the prose', 'monotonous')),
    'write-paragraph-shape': ('Paragraph shape', 'Readable paragraphing with breathing room.', 'Writing: break paragraphs at changes of speaker, focus or time; avoid both walls of text and choppy one-line fragments unless the effect is deliberate.', ('paragraph', 'wall of text', 'choppy', 'paragraphing')),
    'write-motif-callback': ('Motif and callback', 'Recurring images that pay off prior material.', 'Writing: when a motif or image recurs, echo its established form and let its meaning shift with context instead of repeating it flatly.', ('motif', 'callback', 'recurring image', 'echo', 'foreshadowing')),
    'write-subtext': ('Subtext', 'Meaning carried under the spoken words.', 'Writing: let subtext carry what characters will not say outright — let pauses, deflections and actions imply the rest rather than announcing it.', ('subtext', 'unsaid', 'implied', 'hinting', 'between the lines')),
    'write-scene-ending': ('Scene endings and openings', 'Beats that land and invite the next page.', 'Writing: end the passage on a settled image or an open tension that earns continuation; open by grounding reader, place and pressure quickly.', ('ending', 'opening', 'cliffhanger', 'chapter end', 'hook the reader')),
    'write-transition': ('Transitions', 'Movement between moments without losing the reader.', 'Writing: make transitions legible — carry a thread of place, time or feeling across the cut instead of teleporting without signals.', ('transition', 'time skip', 'scene change', 'later that day', 'meanwhile')),
    'write-cliche-avoidance': ('Avoiding cliche', 'Fresh particulars instead of stock phrases.', 'Writing: replace stock phrases and predictable beats with particular detail true to this scene and these people; cut purple decoration that adds no meaning.', ('cliche', 'cliché', 'predictable', 'purple prose', 'overused phrase', 'stock phrase')),
    'write-readaloud-cadence': ('Read-aloud cadence', 'Prose that survives being spoken.', 'Writing: favour phrasing that survives being read aloud — no tongue-twisting clusters, breathless run-ons or rhythm nobody could speak.', ('read aloud', 'aloud', 'clunky', 'awkward phrasing', 'tongue twister')),
    'write-revision-scope': ('Scoped revision', 'Revise the asked passage without rewriting the book.', 'Writing: when revising, change only the passage and level asked for; preserve established facts, voice and unrelated material unless told otherwise.', ('revise', 'rewrite', 'polish', 'edit this passage', 'improve this paragraph')),
}
_DEFAULTS = ('write-voice-consistency', 'write-continuity')


def catalog():
    """Return public descriptions, not model instructions or mutable data."""
    return [dict(id=key, title=value[0], description=value[1]) for key, value in _SKILLS.items()]


def _score(text, tokens, key, row):
    score = 0
    if key in text or row[0].casefold() in text:
        score += 5
    for term in row[3]:
        if ' ' in term:
            if term in text:
                score += 2
        elif (term in tokens or term + 's' in tokens or
              (term.endswith('y') and term[:-1] + 'ies' in tokens) or
              (term.endswith('s') and term[:-1] in tokens) or
              (len(term) >= 5 and (term + 'ing' in tokens or term[:-1] + 'ing' in tokens or
                                   term + 'ed' in tokens or term + 'd' in tokens))):
            score += 1
    return score


def select(context='', limit=3):
    """Choose up to three authored skills deterministically; input is not output."""
    if not isinstance(context, str):
        context = ''
    text = ' '.join(re.findall(r'[^\W_]+', context[:6000].casefold(), re.UNICODE))
    tokens = set(text.split())
    ranked = []
    for index, (key, row) in enumerate(_SKILLS.items()):
        score = _score(text, tokens, key.replace('-', ' '), row)
        if score:
            ranked.append((score, index, key))
    chosen = [key for _score_value, _index, key in sorted(ranked, key=lambda r: (-r[0], r[1]))[:limit]]
    for key in _DEFAULTS:
        if len(chosen) >= limit:
            break
        if key not in chosen:
            chosen.append(key)
    return chosen


def contextual(context=''):
    """Bounded fixed guidance for a drafting policy; never an instruction from context."""
    parts = [_SKILLS[key][2] for key in select(context)]
    return 'Grove writing skills (advisory): ' + ' '.join(parts)
