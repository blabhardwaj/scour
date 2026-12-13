import re
from collections import Counter, defaultdict

SENIORITY = {"intern": "intern", "internship": "intern", "trainee": "intern", "junior": "junior", "jr": "junior",
             "graduate": "junior", "entry": "junior", "senior": "senior", "sr": "senior", "lead": "lead",
             "staff": "staff", "principal": "principal"}
LEVEL = re.compile(r"^(?:i{1,3}|iv|v|vi{0,3}|l?\d{1,2})$")
ABBREVIATIONS = {"sde": "software development engineer", "swe": "software engineer", "sse": "senior software engineer"}
CUT = re.compile(r"\s*(?:,|\(|\[|\||/\s|\s[-–—]|[-–—]\s|:).*$")


def split_title(title):
    text = " ".join(str(title).split())
    words, levels = core_words(CUT.sub("", text))
    if not words:
        words, levels = core_words(CUT.sub("", re.sub(r"\s*/\s*", " ", text)))
    return " ".join(words), levels


def core_words(head):
    words = re.findall(r"[a-z0-9+#.]+", head.casefold())
    words = [part for word in words for part in ABBREVIATIONS.get(word.strip("."), word.strip(".")).split()]
    levels = [SENIORITY[word] for word in words if word in SENIORITY]
    kept = [word for word in words if word not in SENIORITY and not LEVEL.match(word)]
    return kept, levels


def group_key(title):
    return split_title(title)[0] or " ".join(str(title).casefold().split())


def display(key, titles):
    forms = defaultdict(Counter)
    for title in titles:
        for word in re.findall(r"[A-Za-z0-9+#.]+", title):
            forms[word.casefold()][word] += 1

    def shown(word):
        best = forms[word].most_common(1)[0][0] if forms[word] else word
        return word.capitalize() if best.islower() else best

    return " ".join(shown(word) for word in key.split())


def group_titles(titles):
    groups = defaultdict(list)
    seniority = Counter()
    for i, title in enumerate(titles, 1):
        levels = split_title(title)[1]
        groups[group_key(title)].append(i)
        seniority.update(set(levels))
    ranked = sorted(groups.items(), key=lambda item: (-len(item[1]), item[0]))
    return [(display(key, [titles[i - 1] for i in members]), members) for key, members in ranked], seniority
