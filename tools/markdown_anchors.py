"""Shared GitHub-style heading anchors for generated Markdown and link checks."""
import re


def slug(text):
    text = re.sub(r'<[^>]*>', '', text)
    text = re.sub(r'`([^`]*)`', r'\1', text)
    text = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'\*\*?([^*]*)\*\*?', r'\1', text)
    return re.sub(r'[^\w一-鿿\- ]', '', text.strip().lower()).replace(' ', '-')


class Slugger:
    def __init__(self):
        self.used = {}

    def add(self, text):
        base = result = slug(text)
        while result in self.used:
            self.used[base] += 1
            result = '%s-%d' % (base, self.used[base])
        self.used[result] = 0
        return result


def heading_anchors(markdown):
    """Yield (level, title, anchor), excluding headings inside fenced code."""
    slugger, fence = Slugger(), None
    for line in markdown.splitlines():
        marker = re.match(r'^ {0,3}(`{3,}|~{3,})', line)
        if marker:
            token = marker.group(1)
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence) and not line[marker.end():].strip():
                fence = None
            continue
        if fence is not None:
            continue
        match = re.match(r'^ {0,3}(#{1,6})[ \t]+(.+?)\s*$', line)
        if match:
            title = re.sub(r'[ \t]+#+[ \t]*$', '', match.group(2))
            yield len(match.group(1)), title, slugger.add(title)
